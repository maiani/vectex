"""Small, versioned on-disk cache for normalized fragments."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from contextlib import suppress
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import _cache_policy as policy
from .fragment import VectexFragment

_VERSION = 1


def cache_root() -> Path | None:
    """The directory for this render's records, or None with the cache off."""
    root = policy.settings()[1]
    return None if root is None else root / "vectex"


@lru_cache(maxsize=2048)
def _digest(path: Path, stamp: tuple[int, ...]) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def file_digest(path: Path) -> str:
    stat = path.stat()
    return _digest(
        path,
        (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns),
    )


def recorded_inputs(workdir: Path, started_ns: int) -> dict[str, str] | None:
    """Hash external inputs, skipping records whose inputs changed during TeX."""
    directory = workdir
    inputs: dict[str, str] = {}
    seen_input = False
    try:
        for line in (workdir / "document.fls").read_text().splitlines():
            kind, _, value = line.partition(" ")
            if kind == "PWD":
                directory = Path(value)
            elif kind == "INPUT":
                seen_input = True
                path = Path(os.path.abspath(directory / value))
                if not path.is_relative_to(workdir) and str(path) not in inputs:
                    inputs[str(path)] = file_digest(path)
                    stat = path.stat()
                    if max(stat.st_mtime_ns, stat.st_ctime_ns) >= started_ns:
                        return None
        return inputs if seen_input else None
    except (OSError, UnicodeError):
        return None


# Variables kpathsea and fontconfig read, by name: search paths and font setup.
_TEX_VARIABLE = re.compile(r"TEX|KPATHSEA|INPUTS|FONT")


def search_state(executable: str, engine: str) -> str | None:
    """Fingerprint what a TeX run could find beyond the files it read.

    A new file can change a run without changing any recorded one, by shadowing
    it or by being an optional file a package looks for. TeX finds files in its
    installed trees through their ls-R databases, which every package install
    rewrites, and elsewhere by searching the disk, so the fingerprint covers the
    databases and the listings of the other trees and of directories named by
    TeX variables. XeTeX and LuaTeX also load system fonts the recorder leaves
    out. None when the installation cannot describe its trees.
    """
    environment = tuple(
        sorted((k, v) for k, v in os.environ.items() if _TEX_VARIABLE.search(k))
    )
    trees = _texmf_trees(_kpsewhich(executable), engine, environment)
    fonts = _system_fonts(environment) if engine != "pdflatex" else ""
    if trees is None or fonts is None:
        return None
    digest = hashlib.sha256(repr((environment, fonts)).encode())
    for tree in trees:
        if tree.startswith("!!"):  # searched only through its database
            for name in ("ls-R", "ls-r"):
                digest.update(_stamp(Path(tree[2:]) / name))
        else:
            _listing(digest, Path(tree), recursive=True)
    for _, value in environment:
        for entry in value.split(os.pathsep):
            entry = os.path.expanduser(entry.removeprefix("!!"))
            if os.path.isabs(entry) and not any(c in entry for c in "${}"):
                _listing(digest, Path(entry), recursive=entry.endswith("//"))
    return digest.hexdigest()


def _kpsewhich(executable: str) -> str | None:
    """The kpsewhich of the installation that provides *executable*."""
    found = shutil.which(executable)
    if found:
        sibling = (
            Path(found)
            .resolve()
            .with_name("kpsewhich.exe" if os.name == "nt" else "kpsewhich")
        )
        if sibling.is_file():
            return str(sibling)
    return shutil.which("kpsewhich")


@lru_cache(maxsize=16)
def _texmf_trees(
    kpsewhich: str | None, engine: str, environment: tuple[tuple[str, str], ...]
) -> tuple[str, ...] | None:
    if kpsewhich is None:
        return None
    try:
        completed = subprocess.run(
            [kpsewhich, f"-progname={engine}", "-expand-braces=$TEXMF"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    trees = tuple(tree for tree in completed.stdout.strip().split(os.pathsep) if tree)
    return trees or None


@lru_cache(maxsize=16)
def _system_fonts(environment: tuple[tuple[str, str], ...]) -> str | None:
    """Digest the font files fontconfig offers, or None without fontconfig."""
    tool = shutil.which("fc-list")
    if tool is None:
        return None
    try:
        completed = subprocess.run(
            [tool, "-f", "%{file}\n"],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    digest = hashlib.sha256()
    for path in sorted(set(completed.stdout.splitlines())):
        digest.update(path.encode() + b"\0" + _stamp(Path(path)))
    return digest.hexdigest()


def _stamp(path: Path) -> bytes:
    try:
        stat = path.stat()
    except OSError:
        return b"absent\n"
    return f"{stat.st_size}:{stat.st_mtime_ns}\n".encode()


def _listing(digest: Any, root: Path, *, recursive: bool) -> None:
    """Add the names TeX could find under *root* to *digest*."""
    digest.update(os.fsencode(root) + b"\0")
    for directory, subdirectories, files in os.walk(root):
        subdirectories.sort()
        if not recursive:
            subdirectories.clear()
        relative = os.fsencode(os.path.relpath(directory, root))
        digest.update(relative + b"\0" + b"\0".join(sorted(map(os.fsencode, files))))
        digest.update(b"\n")


def load(root: Path, key: str, count: int) -> tuple[VectexFragment, ...] | None:
    path = root / f"{key}.json"
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        payload = record["payload"]
        checksum = hashlib.sha256((key + _json(payload)).encode()).hexdigest()
        if record["version"] != _VERSION or record["checksum"] != checksum:
            return None
        if any(
            file_digest(Path(p)) != digest for p, digest in payload["inputs"].items()
        ):
            return None
        if len(payload["fragments"]) != count:
            return None
        result = tuple(_decode(fragment) for fragment in payload["fragments"])
        with suppress(OSError):
            os.utime(path, None)
        return result
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        return None


def _decode(payload: dict[str, Any]) -> VectexFragment:
    raw_view_box = payload["view_box"]
    if not isinstance(raw_view_box, list) or len(raw_view_box) != 4:
        raise ValueError("invalid cached view box")
    view_box = (
        float(raw_view_box[0]),
        float(raw_view_box[1]),
        float(raw_view_box[2]),
        float(raw_view_box[3]),
    )
    return VectexFragment(
        _serialized=payload["svg"].encode("utf-8"),
        source=payload["source"],
        engine=payload["engine"],
        converter=payload["converter"],
        scale=float(payload["scale"]),
        width=float(payload["width"]),
        height=float(payload["height"]),
        view_box=view_box,
        baseline=(None if payload["baseline"] is None else float(payload["baseline"])),
        _metadata_json=payload["metadata"],
    )


def _encode(fragment: VectexFragment) -> dict[str, Any]:
    return {
        "baseline": fragment.baseline,
        "converter": fragment.converter,
        "engine": fragment.engine,
        "height": fragment.height,
        "metadata": _json(fragment.metadata),
        "scale": fragment.scale,
        "source": fragment.source,
        "svg": fragment.to_svg(),
        "view_box": list(fragment.view_box),
        "width": fragment.width,
    }


def store(
    root: Path, key: str, fragments: tuple[VectexFragment, ...], inputs: dict[str, str]
) -> None:
    """Atomically publish every page of one ordered compilation."""
    root.mkdir(parents=True, exist_ok=True)
    payload = {
        "fragments": [_encode(fragment) for fragment in fragments],
        "inputs": inputs,
    }
    checksum = hashlib.sha256((key + _json(payload)).encode()).hexdigest()
    record = _json({"checksum": checksum, "payload": payload, "version": _VERSION})
    fd, temporary = tempfile.mkstemp(prefix=".vectex-", suffix=".tmp", dir=root)
    temporary_path = Path(temporary)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(record)
            handle.flush()
            os.fsync(handle.fileno())
        temporary_path.replace(root / f"{key}.json")
        policy.prune(root, ".json")
    finally:
        temporary_path.unlink(missing_ok=True)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
