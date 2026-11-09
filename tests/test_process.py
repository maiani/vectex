from __future__ import annotations

import itertools
import re
import subprocess
from pathlib import Path

import pytest

from vectex import (
    CompilationError,
    CompilationResult,
    CompileRequest,
    ConfigurationError,
    ConversionError,
    ConvertRequest,
    DvisvgmConverter,
    MissingExecutableError,
    TeXCompiler,
)
from vectex.compiler import (
    _display_bodies,
    _ended,
    _is_box_compatible_body,
    _prose_rows,
    _tex_document,
    _tex_document_many,
    _tex_error_report,
)
from vectex.process import find_executable, run_process


def completed(argv: tuple[str, ...]) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(argv, 0, "standard output", "diagnostics")


def test_tex_compiler_constructs_safe_argv(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[tuple[str, ...]] = []
    monkeypatch.setattr(
        "vectex.compiler.find_executable", lambda _tool, _exe: "/bin/pdflatex"
    )

    def fake_run(argv, **kwargs):
        seen.append(tuple(argv))
        (tmp_path / "document.pdf").write_bytes(b"pdf")
        assert kwargs["cwd"] == tmp_path
        assert kwargs["timeout"] == 7
        return completed(tuple(argv))

    monkeypatch.setattr("vectex.compiler.run_process", fake_run)
    result = TeXCompiler("pdflatex").compile(
        CompileRequest(
            source="x^2",
            workdir=tmp_path,
            timeout=7,
            preamble="\\documentclass{article}\n\\usepackage{amsmath}",
            extra_args=("--extra",),
        )
    )
    assert result.path == tmp_path / "document.pdf"
    assert seen[0][0] == "/bin/pdflatex"
    assert "-no-shell-escape" in seen[0]
    assert "--extra" in seen[0]
    assert seen[0][-1].endswith("document.tex")
    tex = (tmp_path / "document.tex").read_text()
    assert "\\vectexmeasure{0}x^2\\vectexmeasured" in tex


def test_default_document_crops_and_explicit_class_wins() -> None:
    default = _tex_document_many(("x",), "")
    explicit = _tex_document_many(("x",), r"\documentclass{article}")
    assert r"\documentclass[border=0pt]{standalone}" in default
    assert r"\usepackage{amsmath}" in default
    assert r"\begin{preview}" in default
    assert explicit.startswith(r"\documentclass{article}")
    assert r"\usepackage{amsmath}" not in explicit
    assert r"\begin{preview}" not in explicit


def test_partial_preamble_is_rejected() -> None:
    with pytest.raises(ConfigurationError, match="documentclass"):
        _tex_document_many(("x",), r"\usepackage{bm}")


def test_explicit_full_page_does_not_report_a_box_relative_baseline(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        "vectex.compiler.find_executable", lambda _tool, _exe: "/bin/pdflatex"
    )

    def fake_run(argv, **_kwargs):
        (tmp_path / "document.pdf").write_bytes(b"pdf")
        (tmp_path / "document.vectex-metrics").write_text("0,4,1\n")
        return completed(tuple(argv))

    monkeypatch.setattr("vectex.compiler.run_process", fake_run)
    result = TeXCompiler("pdflatex").compile(
        CompileRequest(
            source="x",
            workdir=tmp_path,
            timeout=1,
            preamble=r"\documentclass{article}",
        )
    )
    assert result.baseline_ratios == (None,)


@pytest.mark.parametrize(
    "source",
    ["text $x$", r"\(x\)", r"$\begin{pmatrix}a&b\end{pmatrix}$"],
)
def test_inline_tex_bodies_are_box_compatible(source: str) -> None:
    assert _is_box_compatible_body(source)
    document = _tex_document_many((source,), "")
    assert f"\\vectexmeasure{{0}}{source}\\vectexmeasured" in document


@pytest.mark.parametrize(
    "source",
    [
        "$$x$$",
        r"\[x\]",
        r"\begin{align*}a&=b\end{align*}",
        "first paragraph\n\nsecond paragraph",
        r"first\par second",
    ],
)
def test_display_and_vertical_tex_bodies_are_not_boxed(source: str) -> None:
    assert not _is_box_compatible_body(source)
    document = _tex_document_many((source,), "")
    assert "\\vectexmeasure{0}" not in document


@pytest.mark.parametrize(
    "source",
    [r"\begin{align*}a&=b\end{align*}"],
)
def test_display_math_uses_a_tight_local_paragraph(source: str) -> None:
    document = _tex_document_many((source,), "")
    assert r"\hsize=0pt\displaywidth=0pt" in document


@pytest.mark.parametrize(
    ("source", "tight"),
    [("$$x$$", r"\(\displaystyle x\)"), (r"\[x\]", r"\(\displaystyle x\)")],
)
def test_outer_display_delimiters_use_tight_equivalent_framing(
    source: str, tight: str
) -> None:
    document = _tex_document_many((source,), "")
    assert tight in document


@pytest.mark.parametrize(
    "source, bodies",
    [
        (r"\[a\]\[b\]", ("a", "b")),
        ("$$a$$$$b$$", ("a", "b")),
        (r"\[a\] $$b$$", ("a", "b")),
        ("% leading\n\\[a% \\]\n\\]% between\n\\[b\\]% end", ("a% \\]\n", "b")),
        (r"\[\text{\]}\]\[b\]", (r"\text{\]}", "b")),
        (r"\[\text{\%}\]\[b\]", (r"\text{\%}", "b")),
    ],
)
def test_display_blocks_are_parsed_without_eating_adjacent_delimiters(
    source, bodies
) -> None:
    assert _display_bodies(source) == bodies
    document = _tex_document_many((source,), "")
    assert r"\halign" in document
    assert r"\vectexmeasure{0}" not in document
    for body in bodies:
        assert rf"\(\displaystyle {body}\)" in document


@pytest.mark.parametrize(
    "source", [r"\[x\] text \[y\]", r"\[x", r"\[x$$", r"\[x}\]", "plain"]
)
def test_non_display_sequences_are_left_to_tex(source) -> None:
    assert _display_bodies(source) is None


@pytest.mark.parametrize(
    "source",
    [
        "\\begin{align*}a&=b\\end{align*}\n",
        "\\begin{align*}a&=b\\end{align*}\n\n",
        "\n\\begin{align*}a&=b\\end{align*}  \n",
    ],
)
def test_surrounding_whitespace_never_reaches_the_tight_paragraph(source: str) -> None:
    """A trailing newline became a blank line inside the zero-width group.

    TeX reads that as a paragraph break, which defeated cropping entirely and
    produced a full page instead of a fragment.
    """
    document = _tex_document_many((source,), "")
    body = source.strip()
    assert f"{{\\hsize=0pt\\displaywidth=0pt\\relax\n{body}\n}}" in document


def test_trailing_whitespace_does_not_change_a_measured_box() -> None:
    """Trailing whitespace widened a measured box by one space."""
    assert _tex_document_many(("$x$",), "") == _tex_document_many(("$x$\n",), "")


@pytest.mark.parametrize("ending", ["", "\n", "\r\n"])
def test_trailing_comment_cannot_swallow_the_closing_macro(ending: str) -> None:
    document = _tex_document_many((f"$x$% comment{ending}",), "")
    assert "\\vectexmeasure{0}$x$% comment\n\\vectexmeasured" in document


def test_comment_delimiters_do_not_change_body_classification() -> None:
    assert _is_box_compatible_body("$x$% \\[ $$ \\begin{align*}\n")
    assert _is_box_compatible_body("$x$\n% a comment-only line\n$y$")
    assert not _is_box_compatible_body("% $\n\\begin{align*}x&=y\\end{align*}")
    document = _tex_document_many((r"50\%",), "")
    assert r"\vectexmeasure{0}50\%\vectexmeasured" in document


def test_vertical_prose_does_not_use_a_zero_width_paragraph() -> None:
    document = _tex_document_many(("first paragraph\n\nsecond paragraph",), "")
    assert r"\hsize=0pt\displaywidth=0pt" not in document


def test_dvisvgm_constructs_safe_argv(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pdf = tmp_path / "document.pdf"
    pdf.write_bytes(b"pdf")
    compiled = CompilationResult(pdf, "pdf", "pdflatex", (), "", "")
    monkeypatch.setattr(
        "vectex.converter.find_executable", lambda _tool, _exe: "/bin/dvisvgm"
    )

    def fake_run(argv, **_kwargs):
        (tmp_path / "document.svg").write_text('<svg viewBox="0 0 1 1"/>')
        return completed(tuple(argv))

    monkeypatch.setattr("vectex.converter.run_process", fake_run)
    result = DvisvgmConverter().convert(
        ConvertRequest(compiled, tmp_path, 4, ("--precision=5",))
    )
    assert result.argv[0] == "/bin/dvisvgm"
    assert "--pdf" in result.argv
    assert "--no-fonts" in result.argv
    assert "--precision=5" in result.argv


def _dvisvgm_output_name(pattern: str, page: int, pages: int) -> str:
    """Expand %p as dvisvgm documents it: an explicit width, else that of %P."""

    def expand(match: re.Match[str]) -> str:
        width = int(match.group(1) or len(str(pages)))
        return f"{page:0{width}d}"

    return re.sub(r"%(\d?)p", expand, pattern)


@pytest.mark.parametrize("pages", [3, 12, 105])
def test_dvisvgm_batch_finds_every_page_it_names(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, pages: int
) -> None:
    pdf = tmp_path / "document.pdf"
    pdf.write_bytes(b"pdf")
    compiled = CompilationResult(pdf, "pdf", "pdflatex", (), "", "", page_count=pages)
    monkeypatch.setattr(
        "vectex.converter.find_executable", lambda _tool, _exe: "/bin/dvisvgm"
    )

    def fake_run(argv, **_kwargs):
        pattern = next(a for a in argv if a.startswith("--output="))[9:]
        for page in range(1, pages + 1):
            Path(_dvisvgm_output_name(pattern, page, pages)).write_text(
                f'<svg viewBox="0 0 {page} 1"/>'
            )
        return completed(tuple(argv))

    monkeypatch.setattr("vectex.converter.run_process", fake_run)
    results = DvisvgmConverter().convert_many(ConvertRequest(compiled, tmp_path, 4))
    assert len(results) == pages
    assert [r.path.read_text() for r in results] == [
        f'<svg viewBox="0 0 {page} 1"/>' for page in range(1, pages + 1)
    ]


def test_missing_executable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda _name: None)
    with pytest.raises(MissingExecutableError) as error:
        find_executable("pdflatex", "missing-pdflatex")
    assert error.value.tool == "pdflatex"
    assert error.value.executable == "missing-pdflatex"


def test_missing_explicit_path_is_not_looked_for_on_path() -> None:
    by_name = str(MissingExecutableError("pdflatex", "pdflatex"))
    by_path = str(MissingExecutableError("pdflatex", "/opt/tex/pdflatex"))
    assert "on PATH" in by_name
    assert "on PATH" not in by_path
    assert "Check the executable override" in by_path


def test_nonzero_process_error_contains_diagnostics(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: subprocess.CompletedProcess(
            ["tool"], 2, "stdout detail", "stderr detail"
        ),
    )
    with pytest.raises(CompilationError) as error:
        run_process(
            ["tool", "input"], cwd=tmp_path, timeout=1, error_type=CompilationError
        )
    assert error.value.returncode == 2
    assert error.value.argv == ("tool", "input")
    assert error.value.stderr == "stderr detail"
    assert "stderr detail" in str(error.value)


def test_timeout_is_structured(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def timeout(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(["tool"], 2, output=b"partial", stderr=b"late")

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(ConversionError) as error:
        run_process(["tool"], cwd=tmp_path, timeout=2, error_type=ConversionError)
    assert error.value.timed_out
    assert error.value.stdout == "partial"
    assert "timed out" in str(error.value)


def test_cropped_pages_keep_a_depthless_baseline_off_the_bottom_edge() -> None:
    # Under pdfTeX the crop reaches a thousandth of a point below the baseline,
    # and the measured depth includes it so the baseline stays exact.
    cropped = _tex_document_many(("$x$", "$y$"), "")
    assert r"\ifdefined\pdftexversion \vectexfloor=0.001pt \fi" in cropped
    assert r"\edef\PreviewBbAdjust{0pt -\the\vectexfloor\space 0pt 0pt}" in cropped
    assert r"\dimexpr\dp\vectexbox+\vectexfloor\relax" in cropped
    full_page = _tex_document_many(("$x$",), r"\documentclass{article}")
    assert "PreviewBbAdjust" not in full_page


_UNDEFINED_LOG = """\
This is pdfTeX, Version 3.141592653-2.6-1.40.28 (TeX Live 2025)
(./document.tex
LaTeX2e <2025-11-01>
(/usr/share/texlive/texmf-dist/tex/latex/standalone/standalone.cls)
Preview: Tightpage 0 -66 0 0
[1{/var/lib/texmf/fonts/map/pdftex/updmap/pdftex.map}]
./document.tex:{line}: Undefined control sequence.
<recently read> \\foo 
                     
l.{line} \\vectexmeasure{1}$\\foo
                           $\\vectexmeasured
./document.tex:{line}:  ==> Fatal error occurred, no output PDF 
file produced!
Transcript written on document.log.
"""  # The trailing spaces are TeX's; the report strips them.


def test_tex_error_report_leads_with_the_error_and_names_the_source() -> None:
    sources = ("$a$", r"$\foo$", "$c$")
    document, spans = _tex_document(sources, "")
    line = spans[1][0] + 1  # the line inside the preview environment
    assert r"$\foo$" in document.splitlines()[line - 1]
    report = _tex_error_report(
        _UNDEFINED_LOG.replace("{line}", str(line)), sources, spans
    )
    assert report.splitlines() == [
        r"TeX error in source 2 of 3, '$\\foo$': Undefined control sequence.",
        r"<recently read> \foo",
        rf"l.{line} \vectexmeasure{{1}}$\foo",
        r"                           $\vectexmeasured",
    ]


def test_tex_error_report_of_one_source_or_another_file() -> None:
    _, spans = _tex_document(("$x$",), "")
    single = _tex_error_report(
        _UNDEFINED_LOG.replace("{line}", str(spans[0][0])), ("x",), spans
    )
    assert single.startswith("TeX error: Undefined control sequence.")
    package = _tex_error_report(
        "/texmf/tex/latex/foo/foo.sty:12: Missing number.\n", ("x", "y"), spans * 2
    )
    assert package == "TeX error in /texmf/tex/latex/foo/foo.sty:12: Missing number."
    latex = _tex_error_report(
        "! LaTeX Error: File `nosuchpkg.sty' not found.\n\n"
        "Type X to quit or <RETURN> to proceed,\n"
        "./document.tex:4: Emergency stop.\n",
        ("x",),
        spans,
    )
    assert latex == "TeX error: LaTeX Error: File `nosuchpkg.sty' not found."


def test_tex_error_report_without_an_error_keeps_the_end_of_the_log() -> None:
    log = "\n".join(f"line {number}" for number in range(40))
    report = _tex_error_report(log, ("x",), ((1, 1),))
    assert report.splitlines() == [f"line {number}" for number in range(25, 40)]


@pytest.mark.parametrize("preamble", ["", r"\documentclass{article}"])
def test_tex_document_spans_cover_each_source(preamble: str) -> None:
    sources = ("$a$", "first\n$b$ second", r"\begin{align*}c&=d\end{align*}")
    document, spans = _tex_document(sources, preamble)
    lines = document.splitlines()
    assert document == _tex_document_many(sources, preamble)
    for source, (first, last) in zip(sources, spans, strict=True):
        assert first <= last
        page = "\n".join(lines[first - 1 : last])
        assert all(part in page for part in source.splitlines())
    assert all(a[1] < b[0] for a, b in itertools.pairwise(spans))


def test_run_process_lets_the_tool_summarize_its_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: subprocess.CompletedProcess(
            ["tool"], 1, "banner\npackages\n! the error", ""
        ),
    )
    with pytest.raises(CompilationError) as error:
        run_process(
            ["tool"],
            cwd=tmp_path,
            timeout=1,
            error_type=CompilationError,
            diagnose=lambda stdout, _stderr: stdout.splitlines()[-1],
        )
    assert str(error.value) == (
        "compilation failed: process exited with status 1\n! the error"
    )
    assert error.value.stdout == "banner\npackages\n! the error"


@pytest.mark.parametrize(
    ("source", "rows", "spaces"),
    [
        (r"a\\b", ("a", "b"), (None,)),
        (r"a \\[6pt] b\\*c", ("a ", " b", "c"), ("6pt", None)),
        (r"a\\b\\", ("a", "b"), (None,)),  # a final break ends no line
        (r"\$5\\b", (r"\$5", "b"), (None,)),  # an escaped dollar is not math
        (r"\verb|a\\b|\\c", (r"\verb|a\\b|", "c"), (None,)),
        (r"\verb*$a%{b$\\c", (r"\verb*$a%{b$", "c"), (None,)),
        (r"\verb|$|\\c", (r"\verb|$|", "c"), (None,)),
        (r"\url{a%20b}\\c", (r"\url{a%20b}", "c"), (None,)),
        (r"\url {a{b}%c}\\d", (r"\url {a{b}%c}", "d"), (None,)),
        (r"\path|a\\b%$|\\c", (r"\path|a\\b%$|", "c"), (None,)),
        (r"\nolinkurl{a%20b}\\c", (r"\nolinkurl{a%20b}", "c"), (None,)),
        ("a % no break: \\\\\nb\\\\c", ("a % no break: \\\\\nb", "c"), (None,)),
    ],
)
def test_prose_line_breaks_split_a_label_into_rows(source, rows, spaces) -> None:
    assert _prose_rows(source) == (rows, spaces)


@pytest.mark.parametrize(
    "source",
    [
        "one line",
        r"a\\",
        r"$a\\b$",
        r"\(a\\b\)",
        r"\shortstack{a\\b}",
        r"\verb|a\\b|",
        r"\verb*+a\\b+",
        r"\url|a\\b%$|",
        r"$\begin{aligned}a&=b\\c&=d\end{aligned}$",
        "a % \\\\ in a comment",
    ],
)
def test_breaks_inside_math_braces_or_comments_keep_their_meaning(source) -> None:
    assert _prose_rows(source) is None


def test_rows_are_centered_and_measured_by_the_first_row() -> None:
    document = _tex_document_many(("first % note\n\\\\[2pt]second",), "")
    assert (
        "\\vectexmeasure{0}\\vectexrows\n"
        "first % note\n\\\\[2pt]\nsecond\\vectexendrows"
        "\\vectexmeasured"
    ) in document
    assert r"\usepackage{varwidth}" in document
    assert r"\usepackage{varwidth}" not in _tex_document_many(("one line",), "")


@pytest.mark.parametrize("source", [r"\verb|a%b|", r"\url{a%20b}"])
def test_literal_percent_does_not_add_space_to_the_measured_body(source) -> None:
    assert _ended(source) == source
    assert _ended(source + "% comment") == source + "% comment\n"


@pytest.mark.parametrize(
    "source", [r"\verb|$$\[\begin{x}|", r"\url{a%20b} $x$", r"\verb|a%b|"]
)
def test_literal_content_does_not_change_body_classification(source) -> None:
    assert _is_box_compatible_body(source)
    assert _is_box_compatible_body(source + r"\\next")
    assert not _is_box_compatible_body(source + r"\par next")
