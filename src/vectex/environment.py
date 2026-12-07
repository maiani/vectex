"""What VecTeX finds on this machine, and whether it can render with it."""

from __future__ import annotations

import platform
import shutil
import warnings
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from ._cache_policy import render_cache
from .api import render
from .converter import dvisvgm_libraries
from .exceptions import ConfigurationError, ConversionError, VectexError
from .process import tool_report

# dvisvgm reads PDF through one of these; which it has decides whether it can.
_PDF_READERS = ("mutool", "Ghostscript")


@dataclass(frozen=True)
class Tool:
    """An external program VecTeX runs: where it was found, and what it reports."""

    name: str
    path: str | None
    version: str | None


@dataclass(frozen=True)
class EnvironmentReport:
    """The tools a render would use, and whether a test render succeeded with them.

    ``as_dict()`` is plain data, ready to record beside a figure as provenance:
    a regenerated figure can differ because the TeX installation did.
    """

    vectex: str
    python: str
    platform: str
    engine: Tool
    converter: Tool
    pdf_readers: dict[str, str]
    render_error: str | None

    @property
    def ok(self) -> bool:
        """Whether the test render succeeded."""
        return self.render_error is None

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "ok": self.ok}

    def __str__(self) -> str:
        def row(label: str, tool: Tool) -> list[str]:
            found = [tool.path, tool.version or ""] if tool.path else ["not found"]
            return [label, tool.name, *found]

        rows = [row("engine", self.engine), row("converter", self.converter)]
        readers = ", ".join(
            f"{name} {version}" for name, version in self.pdf_readers.items()
        )
        rows.append(["PDF input", readers or "none reported"])
        # Pad every column but a row's last, which runs on.
        # A column can be empty: with neither tool found, no row has a path.
        widths = [
            max((len(r[i]) for r in rows if len(r) > i + 1), default=0)
            for i in range(3)
        ]
        lines = [f"VecTeX {self.vectex}, Python {self.python}, {self.platform}"]
        for r in rows:
            cells = [
                c.ljust(widths[i]) if i < len(r) - 1 else c for i, c in enumerate(r)
            ]
            lines.append("  ".join(cells).rstrip())
        lines.append(f"{'render'.ljust(widths[0])}  {self._render_text()}")
        return "\n".join(lines)

    def _render_text(self) -> str:
        if self.render_error is None:
            return "ok"
        first, *rest = self.render_error.splitlines() or [""]
        return "\n".join([f"failed: {first}", *(f"    {line}" for line in rest)])


def _tool(name: str, executable: str) -> Tool:
    path = shutil.which(executable)
    if path is None:
        return Tool(name, None, None)
    version = tool_report(path, "--version")
    return Tool(name, path, version[0].strip() if version else None)


def check_environment(
    source: str = r"$E = mc^2$",
    *,
    engine: str = "pdflatex",
    preamble: str = "",
    extra_packages: Sequence[str] = (),
    executable_overrides: Mapping[str, str] | None = None,
    timeout: float = 30.0,
) -> EnvironmentReport:
    """Report the TeX engine and dvisvgm a render would use, and test-render *source*.

    The options are :func:`~vectex.render`'s, so the check covers the
    configuration a project renders with: its engine, its preamble, the
    packages it loads.  The test render bypasses the cache.  A failure is
    reported, not raised, except a configuration error, which is the caller's.

    Raises:
        ConfigurationError: If the options are invalid, as :func:`render` would.
    """
    from . import __version__

    overrides = dict(executable_overrides or {})
    engine_tool = _tool(engine, overrides.get(engine, engine))
    converter = _tool("dvisvgm", overrides.get("dvisvgm", "dvisvgm"))
    libraries = dvisvgm_libraries(converter.path) if converter.path else {}
    readers = {name: libraries[name] for name in _PDF_READERS if name in libraries}
    error = None
    try:
        with warnings.catch_warnings(), render_cache("off"):
            warnings.simplefilter("ignore")
            render(
                source,
                engine=engine,
                preamble=preamble,
                extra_packages=tuple(extra_packages),
                executable_overrides=overrides or None,
                timeout=timeout,
            )
    except ConfigurationError:
        raise
    except VectexError as exc:
        error = str(exc)
        if isinstance(exc, ConversionError) and "mutool" not in readers:
            error += (
                "\ndvisvgm reads PDF through MuPDF's mutool or a Ghostscript older "
                "than 10.01; install mutool (mupdf-tools on Debian and Ubuntu)."
            )
    return EnvironmentReport(
        vectex=__version__,
        python=platform.python_version(),
        platform=platform.platform(terse=True),
        engine=engine_tool,
        converter=converter,
        pdf_readers=readers,
        render_error=error,
    )
