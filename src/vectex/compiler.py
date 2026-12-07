"""Compiler interfaces and built-in TeX implementations."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from .exceptions import CompilationError, ConfigurationError, _quoted_source
from .process import find_executable, run_process

_DOCUMENT_CLASS_RE = re.compile(r"\\documentclass\s*(?:\[([^]]*)\]\s*)?\{([^}]+)\}")
_DEFAULT_PREAMBLE = "\\documentclass[border=0pt]{standalone}\n\\usepackage{amsmath}"
_DISPLAY_GAP_RE = re.compile(r"(?:\s|%[^\r\n]*(?:\r\n?|\n|$))*")
_DISPLAY_TOKEN_RE = re.compile(
    r"%[^\r\n]*(?:\r\n?|\n|$)|\\[A-Za-z@]+|\\[^\r\n]|\$\$|[{}]"
)
# What can break a prose label into rows: \\, \\*, or \\[space], as LaTeX reads
# them, and the tokens that say whether one is inside mathematics or braces.
_ROW_TOKEN_RE = re.compile(
    r"%[^\r\n]*(?:\r\n?|\n|$)"
    r"|\\\\\*?(?:\s*\[(?P<space>[^\]]*)\])?"
    r"|\\[A-Za-z@]+|\\[^\r\n]|\$|[{}]"
)
# The first line of a TeX error: "! message", or "file:line: message" under
# -file-line-error. "==> Fatal error occurred" follows it and is not one.
_TEX_ERROR_RE = re.compile(r"^(?:!|(?P<file>.+?):(?P<line>\d+):) (?P<message>\S.*)$")


@dataclass(frozen=True, slots=True)
class CompileRequest:
    """Inputs shared by compiler implementations."""

    source: str
    workdir: Path
    timeout: float
    preamble: str = ""
    extra_args: tuple[str, ...] = ()
    executable: str | None = None
    record_inputs: bool = False


@dataclass(frozen=True, slots=True)
class CompilationResult:
    """A successfully compiled intermediate artifact."""

    path: Path
    format: str
    engine: str
    argv: tuple[str, ...]
    stdout: str
    stderr: str
    baseline_ratios: tuple[float | None, ...] = ()
    page_count: int = 1


@runtime_checkable
class Compiler(Protocol):
    """Extensible source-compiler interface.

    Custom objects may additionally provide ``identity() -> str`` to enable
    disk caching. The identity must cover their implementation and configuration.
    """

    @property
    def name(self) -> str: ...

    def compile(self, request: CompileRequest) -> CompilationResult: ...


class TeXCompiler:
    """Compile an expression with pdflatex, xelatex, or lualatex."""

    _SUPPORTED = frozenset({"pdflatex", "xelatex", "lualatex"})

    def __init__(self, engine: str) -> None:
        if engine not in self._SUPPORTED:
            raise ConfigurationError(f"Unsupported TeX engine: {engine!r}")
        self._name = engine

    @property
    def name(self) -> str:
        return self._name

    def compile(self, request: CompileRequest) -> CompilationResult:
        return self.compile_many((request,))

    def compile_many(self, requests: Sequence[CompileRequest]) -> CompilationResult:
        """Compile multiple expressions as separate PDF pages in one process."""
        if not requests:
            raise ConfigurationError("compile_many requires at least one request")
        request = requests[0]
        _validate_batch_requests(requests)
        executable = find_executable(self.name, request.executable or self.name)
        output_path = request.workdir / "document.pdf"
        sources = tuple(item.source for item in requests)
        document, spans = _tex_document(sources, request.preamble)
        (request.workdir / "document.tex").write_text(document, encoding="utf-8")
        argv = (
            executable,
            "-interaction=nonstopmode",
            "-halt-on-error",
            "-file-line-error",
            "-no-shell-escape",
            *(("-recorder",) if request.record_inputs else ()),
            f"-output-directory={request.workdir}",
            *request.extra_args,
            # Relative to the working directory, so that TeX's error lines are
            # not prefixed, and wrapped at 79 columns, by a temporary path.
            "document.tex",
        )
        completed = run_process(
            argv,
            cwd=request.workdir,
            timeout=request.timeout,
            error_type=CompilationError,
            diagnose=lambda stdout, stderr: _tex_error_report(
                f"{stdout}\n{stderr}", sources, spans
            ),
        )
        if not output_path.is_file():
            raise CompilationError(
                "compiler reported success but did not create document.pdf",
                argv=argv,
                stdout=completed.stdout,
                stderr=completed.stderr,
            )
        ratios = _read_baseline_ratios(
            request.workdir / "document.vectex-metrics", len(requests)
        )
        if not _uses_cropped_pages(request.preamble):
            ratios = (None,) * len(requests)
        return CompilationResult(
            path=output_path,
            format="pdf",
            engine=self.name,
            argv=argv,
            stdout=completed.stdout,
            stderr=completed.stderr,
            baseline_ratios=ratios,
            page_count=len(requests),
        )


def _tex_document_many(sources: Sequence[str], preamble: str) -> str:
    return _tex_document(sources, preamble)[0]


def _tex_document(
    sources: Sequence[str], preamble: str
) -> tuple[str, tuple[tuple[int, int], ...]]:
    """The batch document, and the first and last line of each source's page."""
    preamble = _resolve_tex_preamble(preamble, ())
    cropped = _uses_cropped_pages(preamble)
    header = f"{preamble if preamble.strip() else _DEFAULT_PREAMBLE}\n"
    if cropped:
        header += (
            "\\usepackage[active,tightpage]{preview}\n\\setlength\\PreviewBorder{0pt}\n"
            + _METRICS_PREAMBLE
            + _PDFTEX_FLOOR
        )
    else:
        header += _METRICS_PREAMBLE
    if any(
        _is_box_compatible_body(source.strip())
        and _prose_rows(source.strip()) is not None
        for source in sources
    ):
        header += _ROWS_PREAMBLE
    header += "\\pagestyle{empty}\n\\begin{document}\n"
    pages = []
    spans = []
    line = header.count("\n") + 1
    for index, source in enumerate(sources):
        content = _measured_tex_body(index, source)
        if cropped:
            page = f"\\begin{{preview}}\n{content}\n\\end{{preview}}\n"
            first = line
        else:
            page = ("\\newpage\n" if index else "") + content
            first = line + bool(index)
        spans.append((first, line + page.rstrip("\n").count("\n")))
        pages.append(page)
        line += page.count("\n")
    document = (
        header + "".join(pages) + "\\immediate\\closeout\\vectexmetrics\n"
        "\\end{document}\n"
    )
    return document, tuple(spans)


def _tex_error_report(
    log: str, sources: Sequence[str], spans: Sequence[tuple[int, int]]
) -> str:
    """The first TeX error in *log* with its context, placed in the batch.

    The banner and package list that precede it are left out; where no error
    can be found, the end of the log is the best summary.
    """
    lines = log.splitlines()
    found = next(
        (
            (position, match)
            for position, text in enumerate(lines)
            if (match := _TEX_ERROR_RE.match(text)) is not None
        ),
        None,
    )
    if found is None:
        return "\n".join(line for line in lines[-15:] if line.strip())
    position, match = found
    where = ""
    if match["file"] is not None and Path(match["file"]).name != "document.tex":
        where = f" in {match['file']}:{match['line']}"
    elif match["file"] is not None and len(sources) > 1:
        number = int(match["line"])
        for index, (first, last) in enumerate(spans):
            if first <= number <= last:
                where = (
                    f" in source {index + 1} of {len(sources)}, "
                    f"{_quoted_source(sources[index])}"
                )
    report = [f"TeX error{where}: {match['message']}"]
    # TeX shows where it stopped as pairs of lines, "<kind> text before" or
    # "l.<n> text before", then the text after, indented to the break.
    after_context = False
    for text in lines[position + 1 : position + 12]:
        if _TEX_ERROR_RE.match(text) or "==> Fatal error" in text:
            break
        if text.startswith("<") or re.match(r"l\.\d+ ", text):
            report.append(text.rstrip())
            after_context = True
        elif after_context and text.strip():
            report.append(text.rstrip())
            after_context = False
        else:
            after_context = False
    return "\n".join(report)


_METRICS_PREAMBLE = r"""
\makeatletter
\newwrite\vectexmetrics
\immediate\openout\vectexmetrics=\jobname.vectex-metrics
\newsavebox{\vectexbox}
\newdimen\vectexfloor
\newcommand{\vectexmeasure}[1]{%
  \def\vectexindex{#1}%
  \setbox\vectexbox\hbox\bgroup\color@setgroup}
\newcommand{\vectexmeasured}{%
  \color@endgroup\egroup
  \immediate\write\vectexmetrics{\vectexindex,\strip@pt\ht\vectexbox,%
    \strip@pt\dimexpr\dp\vectexbox+\vectexfloor\relax}%
  \usebox{\vectexbox}}
\makeatother
"""
# \vectexmeasure{i} <body> \vectexmeasured is \sbox{\vectexbox}{<body>} with
# the body left in place rather than read as an argument, which would fix its
# catcodes first and break \verb, or \url with a % in it.


# Typeset rows once as one paragraph, then let varwidth center them at their
# natural width. End the content group in horizontal mode so color restores
# stay inside the last line, where varwidth can rebox them. Keep the paragraph's
# final line-spacing settings when closing that group (e.g. after \Large).
# The symmetric fill glue outranks the fil glue inserted by a normal \\.
_ROWS_PREAMBLE = r"""
\usepackage{varwidth}
\makeatletter
\newcommand{\vectexrows}{\begin{varwidth}[t]{\maxdimen}%
  \centering\leftskip=0pt plus1fill\rightskip=0pt plus1fill
  \let\\\@normalcr\noindent\begingroup}
\newcommand{\vectexendrows}{%
  \edef\vectexfinish{\endgroup
    \baselineskip=\the\baselineskip\relax
    \lineskip=\the\lineskip\relax
    \lineskiplimit=\the\lineskiplimit\relax}%
  \vectexfinish\end{varwidth}}
\makeatother
"""


# pdfTeX misplaces the first glyph of a page whose baseline lies exactly on the
# page's bottom edge, as a cropped label with no depth does: it positions the
# glyph from where the previous page's text ended, so every page of a batch
# after the first came out shifted left by the previous label's width.  Cropping
# a thousandth of a point below such a baseline keeps it off the edge, and the
# measured depth includes it so the baseline stays exact.  LaTeX also defines
# \pdftexversion under LuaTeX, which does no harm and keeps the engines alike.
_PDFTEX_FLOOR = r"""\ifdefined\pdftexversion \vectexfloor=0.001pt \fi
\edef\PreviewBbAdjust{0pt -\the\vectexfloor\space 0pt 0pt}
"""


def _measured_tex_body(index: int, source: str) -> str:
    # Surrounding whitespace is not content, and leaving it in place changes the
    # rendered geometry: a trailing newline becomes a paragraph break inside the
    # zero-width group below, which defeats cropping and yields a full page,
    # while a trailing space widens a measured box by a space.
    source = source.strip()
    if _is_box_compatible_body(source):
        rows = _prose_rows(source)
        body = _ended(source) if rows is None else _row_stack(*rows)
        return f"\\vectexmeasure{{{index}}}{body}\\vectexmeasured"
    tightened = _tightened_display_body(source)
    if tightened is not None:
        return tightened
    # Display environments otherwise contribute the surrounding line width to
    # the preview page.  A zero-width local paragraph lets preview/dvisvgm crop
    # to their painted content.
    if _without_tex_comments(source).lstrip().startswith(r"\begin{"):
        return f"{{\\hsize=0pt\\displaywidth=0pt\\relax\n{source}\n}}"
    return source


def _ended(body: str) -> str:
    """End a final comment, so that what follows the body is not commented out."""
    if any(
        match.group().startswith("%") and match.end() == len(body)
        for match in _body_tokens(body)
    ):
        return body + "\n"
    return body


def _prose_rows(source: str) -> tuple[tuple[str, ...], tuple[str | None, ...]] | None:
    """Split a prose body at its line breaks, if it has any, into rows.

    Only a ``\\\\`` outside mathematics, braces, and literal arguments breaks
    the label; one in ``\\shortstack{a\\\\b}`` or an ``aligned`` block keeps
    its meaning. Returns the rows and, for each break, the extra space
    ``\\\\[...]`` asks for.
    """
    rows: list[str] = []
    spaces: list[str | None] = []
    depth, math, start = 0, False, 0
    for match in _body_tokens(source):
        part = match.group()
        if part == "{":
            depth += 1
        elif part == "}":
            depth -= 1
        elif part in ("$", r"\(", r"\)"):
            math = not math if part == "$" else part == r"\("
        elif part.startswith("\\\\") and not depth and not math:
            rows.append(source[start : match.start()])
            spaces.append(match.group("space"))
            start = match.end()
    rows.append(source[start:])
    # A final break ends no line, as at the end of a paragraph.
    if len(rows) > 1 and not _without_tex_comments(rows[-1]).strip():
        rows.pop()
        spaces.pop()
    return (tuple(rows), tuple(spaces)) if len(rows) > 1 else None


def _body_tokens(source: str) -> Iterator[re.Match[str]]:
    """Inspect ordinary TeX tokens without interpreting literal arguments."""
    position = 0
    while (match := _ROW_TOKEN_RE.search(source, position)) is not None:
        position = match.end()
        literal_end = _literal_end(source, match.group(), position)
        if literal_end is None:
            yield match
        else:
            position = literal_end


def _literal_end(source: str, command: str, position: int) -> int | None:
    """Skip the literal argument of standard catcode-changing commands."""
    if command == r"\verb":
        if source[position : position + 1] == "*":
            position += 1
    elif command in (r"\url", r"\path", r"\nolinkurl"):
        while position < len(source) and source[position].isspace():
            position += 1
        if source[position : position + 1] == "{":
            depth = 1
            position += 1
            while position < len(source) and depth:
                if source[position] == "{":
                    depth += 1
                elif source[position] == "}":
                    depth -= 1
                position += 1
            return position
    else:
        return None
    if position == len(source):
        return position
    delimiter = source[position]
    end = source.find(delimiter, position + 1)
    # Leave malformed literal arguments to TeX rather than rewriting them.
    return len(source) if end == -1 else end + 1


def _row_stack(rows: Sequence[str], spaces: Sequence[str | None]) -> str:
    """Centered rows, a baseline apart, measured by the first row's baseline."""
    body = _ended(rows[0].strip())
    for row, space in zip(rows[1:], spaces, strict=True):
        body += "\\\\"
        if space is not None:
            body += f"[{space}]"
        body += "\n" + _ended(row.strip())
    return "\\vectexrows\n" + body + "\\vectexendrows"


def _tightened_display_body(source: str) -> str | None:
    """Frame complete display blocks, stacking multiple blocks at natural width."""
    bodies = _display_bodies(source)
    if bodies is None:
        return None
    rows = [rf"\(\displaystyle {body}\)" for body in bodies]
    if len(rows) == 1:
        return rows[0]
    # A zero-width paragraph loses the display's actual width. TeX's alignment
    # measures each row once and centers it within the widest row instead.
    separator = "\\cr\n\\noalign{\\vskip\\abovedisplayskip}\n"
    return (
        "\\vbox{\\offinterlineskip\\halign{\\hfil#\\hfil\\cr\n"
        + separator.join("{" + row + "}" for row in rows)
        + "\\cr\n}}"
    )


def _display_bodies(source: str) -> tuple[str, ...] | None:
    """Recognize only a whole sequence of display blocks, not arbitrary TeX."""
    bodies = []
    position = 0
    while True:
        gap = _DISPLAY_GAP_RE.match(source, position)
        if gap is not None:
            position = gap.end()
        if position == len(source):
            return tuple(bodies) if bodies else None
        opening = source[position : position + 2]
        if opening not in (r"\[", "$$"):
            return None
        closing = r"\]" if opening == r"\[" else "$$"
        start = position + 2
        depth = 0
        for match in _DISPLAY_TOKEN_RE.finditer(source, start):
            part = match.group()
            if part == "{":
                depth += 1
            elif part == "}":
                depth -= 1
                if depth < 0:
                    return None
            elif depth == 0 and part in (r"\[", r"\]", "$$"):
                if part != closing:
                    return None
                bodies.append(source[start : match.start()])
                position = match.end()
                break
        else:
            return None


def _without_tex_comments(source: str) -> str:
    """Ignore comment contents for inspection, preserving command boundaries."""
    parts = []
    start = 0
    for match in _body_tokens(source):
        if match.group().startswith("%"):
            parts.extend((source[start : match.start()], " "))
            start = match.end()
    parts.append(source[start:])
    return "".join(parts)


def _is_box_compatible_body(source: str) -> bool:
    """Return whether a literal TeX body is safe to measure in an ``\\sbox``."""
    source = _without_tex_comments(source)
    in_inline_math = False
    index = 0
    while index < len(source):
        if source.startswith("$$", index):
            return False
        character = source[index]
        if character == "\\":
            if source.startswith(r"\[", index):
                return False
            if source.startswith(r"\(", index):
                in_inline_math = True
                index += 2
                continue
            if source.startswith(r"\)", index):
                in_inline_math = False
                index += 2
                continue
            command = re.match(r"\\([A-Za-z@]+|.)", source[index:])
            if command is not None:
                name = command.group(1)
                end = index + len(command.group(0))
                literal_end = _literal_end(source, command.group(0), end)
                if literal_end is not None:
                    index = literal_end
                    continue
                if not in_inline_math and name in {"begin", "par"}:
                    return False
                index = end
                continue
        elif character == "$":
            in_inline_math = not in_inline_math
        elif character == "\n" and not in_inline_math:
            if re.match(r"\n[ \t]*\n", source[index:]):
                return False
        index += 1
    return True


def _read_baseline_ratios(path: Path, count: int) -> tuple[float | None, ...]:
    ratios: list[float | None] = [None] * count
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return tuple(ratios)
    for line in lines:
        fields = line.strip().split(",")
        try:
            index = int(fields[0])
        except (IndexError, ValueError):
            continue
        if not 0 <= index < count:
            continue
        try:
            height, depth = float(fields[1]), float(fields[2])
        except (IndexError, ValueError):
            continue
        total = height + depth
        ratios[index] = height / total if total > 0 else None
    return tuple(ratios)


def _validate_batch_requests(requests: Sequence[CompileRequest]) -> None:
    first = requests[0]
    for request in requests[1:]:
        if (
            request.workdir != first.workdir
            or request.timeout != first.timeout
            or request.preamble != first.preamble
            or request.extra_args != first.extra_args
            or request.executable != first.executable
        ):
            raise ConfigurationError("batch compiler requests must share all options")


def _resolve_tex_preamble(preamble: str, extra_packages: Sequence[str]) -> str:
    """Resolve the complete custom preamble or default-preamble packages."""
    if preamble.strip() and extra_packages:
        raise ConfigurationError("preamble and extra_packages are alternatives")
    if preamble.strip() and _document_class(preamble) is None:
        raise ConfigurationError(
            "preamble must be empty or contain a complete TeX preamble "
            "with \\documentclass"
        )
    declarations = "\n".join(f"\\usepackage{{{name}}}" for name in extra_packages)
    if not declarations:
        return preamble
    return f"{_DEFAULT_PREAMBLE}\n{declarations}"


def _document_class(preamble: str) -> tuple[str, tuple[str, ...]] | None:
    code = _without_tex_comments(preamble)
    match = _DOCUMENT_CLASS_RE.search(code)
    if match is None:
        return None
    options = tuple(
        option.strip() for option in (match.group(1) or "").split(",") if option.strip()
    )
    return match.group(2).strip(), options


def _uses_cropped_pages(preamble: str) -> bool:
    document_class = _document_class(preamble)
    return document_class is None or document_class[0] == "standalone"


def tex_base_size(preamble: str) -> float:
    """Return the document class's nominal point size, defaulting to 10 pt."""
    document_class = _document_class(preamble)
    if document_class is not None:
        for option in document_class[1]:
            match = re.fullmatch(r"(\d+(?:\.\d+)?)pt", option)
            if match:
                return float(match.group(1))
    return 10.0


def normalize_args(args: Sequence[str], *, option: str) -> tuple[str, ...]:
    """Validate subprocess arguments without accepting command strings."""
    if isinstance(args, (str, bytes)):
        raise ConfigurationError(f"{option} must be a sequence of argument strings")
    normalized = tuple(args)
    if not all(isinstance(arg, str) and "\x00" not in arg for arg in normalized):
        raise ConfigurationError(f"{option} must contain only NUL-free strings")
    return normalized
