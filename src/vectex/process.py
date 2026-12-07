"""Safe, shared external-process helpers."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from collections.abc import Callable, Sequence
from functools import cache
from pathlib import Path

from .exceptions import ExternalToolError, MissingExecutableError


def find_executable(tool: str, executable: str) -> str:
    """Resolve *executable* explicitly or raise a structured error."""
    resolved = shutil.which(executable)
    if resolved is None:
        raise MissingExecutableError(tool, executable)
    return resolved


def tool_identity(executable: str, *, timeout: float = 10.0) -> str:
    """Identify the executable selected by PATH, including in-place replacements."""
    path = Path(shutil.which(executable) or executable).resolve()
    try:
        stat = path.stat()
    except OSError:
        return str(path)
    return _installed_tool(
        path,
        (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns),
        timeout,
    )


@cache
def _installed_tool(path: Path, stamp: tuple[int, ...], timeout: float) -> str:
    with path.open("rb") as binary:
        digest = hashlib.file_digest(binary, "sha256").hexdigest()
    flag = "-V1" if path.stem == "dvisvgm" else "--version"
    return "|".join((str(path), digest, *tool_report(str(path), flag, timeout=timeout)))


def tool_report(executable: str, *flags: str, timeout: float = 10.0) -> list[str]:
    """The lines a tool prints when asked about itself, or none if it cannot say."""
    try:
        completed = subprocess.run(
            [executable, *flags],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return (completed.stdout or completed.stderr or "").strip().splitlines()


def run_process[ProcessFailure: ExternalToolError](
    argv: Sequence[str],
    *,
    cwd: Path,
    timeout: float,
    error_type: type[ProcessFailure],
    diagnose: Callable[[str, str], str | None] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run an argv list without a shell and translate failures.

    *diagnose* receives a failed run's stdout and stderr and may return the
    part of them worth reading, which then stands in for them in the message.
    """
    args = [str(arg) for arg in argv]
    try:
        completed = subprocess.run(
            args,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = _text(exc.stdout)
        stderr = _text(exc.stderr)
        raise error_type(
            f"timed out after {timeout:g} seconds",
            argv=args,
            stdout=stdout,
            stderr=stderr,
            timed_out=True,
            diagnostic=diagnose(stdout, stderr) if diagnose else None,
        ) from exc
    if completed.returncode != 0:
        raise error_type(
            f"process exited with status {completed.returncode}",
            argv=args,
            returncode=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            diagnostic=(
                diagnose(completed.stdout, completed.stderr) if diagnose else None
            ),
        )
    return completed


def _text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode(errors="replace")
    return value
