"""Public exception hierarchy for VecTeX."""

from __future__ import annotations

import os
from collections.abc import Sequence


class VectexError(Exception):
    """Base class for all expected VecTeX failures."""


def _quoted_source(source: str) -> str:
    """A short, one-line quotation of a TeX source for messages."""
    text = " ".join(source.split())
    return repr(text if len(text) <= 60 else f"{text[:57]}...")


class EmptyRenderWarning(UserWarning):
    """A normalized fragment contains no graphical elements to render."""


class ConfigurationError(VectexError, ValueError):
    """A render option or component configuration is invalid."""


class MissingExecutableError(VectexError, FileNotFoundError):
    """A required external executable cannot be found."""

    def __init__(self, tool: str, executable: str) -> None:
        self.tool = tool
        self.executable = executable
        if os.path.dirname(executable):
            message = f"Cannot find the {tool!r} executable {executable!r}. "
            message += "Check the executable override."
        else:
            message = f"Cannot find the {tool!r} executable {executable!r} on PATH. "
            message += "Install it or pass an executable override."
        super().__init__(message)


class ExternalToolError(VectexError):
    """Base class for structured subprocess failures."""

    stage = "external tool"

    def __init__(
        self,
        message: str,
        *,
        argv: Sequence[str],
        returncode: int | None = None,
        stdout: str = "",
        stderr: str = "",
        timed_out: bool = False,
        diagnostic: str | None = None,
    ) -> None:
        self.argv = tuple(argv)
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        self.timed_out = timed_out
        # A tool that knows its own output can summarize it; the full output
        # stays on stdout and stderr either way.
        if diagnostic is None:
            diagnostic = stderr.strip() or stdout.strip()
        detail = f"{self.stage} failed: {message}"
        if diagnostic:
            detail += f"\n{diagnostic}"
        super().__init__(detail)


class CompilationError(ExternalToolError):
    """A source compiler failed or produced no usable artifact."""

    stage = "compilation"


class ConversionError(ExternalToolError):
    """An SVG converter failed or produced no usable artifact."""

    stage = "conversion"


class InvalidSVGError(VectexError, ValueError):
    """Converter output is not structurally valid SVG."""


class UnsafeSVGError(VectexError, ValueError):
    """Converter output contains active or non-self-contained content."""


class UnsupportedBackendError(VectexError, ImportError):
    """An optional backend is unavailable or unsupported."""
