from __future__ import annotations

import json

import pytest

import vectex
from vectex import _cache_policy
from vectex.converter import dvisvgm_libraries
from vectex.exceptions import (
    CompilationError,
    ConfigurationError,
    ConversionError,
    MissingExecutableError,
)

TOOLS = {"pdflatex": "/tex/bin/pdflatex", "dvisvgm": "/tex/bin/dvisvgm"}
VERSIONS = {
    "/tex/bin/pdflatex": ["pdfTeX 3.141592653-2.6-1.40.28 (TeX Live 2025)", "kpathsea"],
    "/tex/bin/dvisvgm": ["dvisvgm 3.6"],
}
LIBRARIES = {"Ghostscript": "10.06.0", "freetype": "2.14.2", "mutool": "1.27.0"}


@pytest.fixture
def tools(monkeypatch) -> list[dict]:
    """Fake tools on PATH and a render that records what it was asked."""
    calls: list[dict] = []
    monkeypatch.setattr("vectex.environment.shutil.which", TOOLS.get)
    monkeypatch.setattr(
        "vectex.environment.tool_report", lambda path, *flags: VERSIONS[path]
    )
    monkeypatch.setattr("vectex.environment.dvisvgm_libraries", lambda path: LIBRARIES)
    monkeypatch.setattr(
        "vectex.environment.render",
        lambda source, **kwargs: calls.append(
            {"source": source, "cache": _cache_policy.settings()[0], **kwargs}
        ),
    )
    return calls


def test_a_working_setup_is_reported_tool_by_tool(tools: list[dict]) -> None:
    report = vectex.check_environment()

    assert report.ok
    assert report.engine == vectex.Tool(
        "pdflatex",
        "/tex/bin/pdflatex",
        "pdfTeX 3.141592653-2.6-1.40.28 (TeX Live 2025)",
    )
    assert report.converter == vectex.Tool("dvisvgm", "/tex/bin/dvisvgm", "dvisvgm 3.6")
    assert report.pdf_readers == {"mutool": "1.27.0", "Ghostscript": "10.06.0"}
    assert str(report).splitlines()[1:] == [
        "engine     pdflatex  /tex/bin/pdflatex  "
        "pdfTeX 3.141592653-2.6-1.40.28 (TeX Live 2025)",
        "converter  dvisvgm   /tex/bin/dvisvgm   dvisvgm 3.6",
        "PDF input  mutool 1.27.0, Ghostscript 10.06.0",
        "render     ok",
    ]


def test_the_report_is_plain_data_for_provenance(tools: list[dict]) -> None:
    data = vectex.check_environment().as_dict()

    assert json.loads(json.dumps(data)) == data
    assert data["ok"] is True
    assert data["engine"]["version"].startswith("pdfTeX")
    assert data["vectex"] == vectex.__version__


def test_the_test_render_uses_the_given_configuration_without_the_cache(
    tools: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SVG_CACHE_DIR")  # the cache would otherwise be on
    vectex.check_environment(
        r"$\bm{x}$",
        engine="pdflatex",
        extra_packages=["bm"],
        executable_overrides={"pdflatex": "pdflatex"},
        timeout=5.0,
    )

    (call,) = tools
    assert call["source"] == r"$\bm{x}$"
    assert call["extra_packages"] == ("bm",)
    assert call["executable_overrides"] == {"pdflatex": "pdflatex"}
    assert call["cache"] == "off"
    assert call["timeout"] == 5.0


def test_a_missing_tool_is_reported_not_raised(monkeypatch, tools: list[dict]) -> None:
    monkeypatch.setattr(
        "vectex.environment.shutil.which", {"pdflatex": TOOLS["pdflatex"]}.get
    )

    def render(source, **kwargs):
        raise MissingExecutableError("dvisvgm", "dvisvgm")

    monkeypatch.setattr("vectex.environment.render", render)
    report = vectex.check_environment()

    assert not report.ok
    assert report.converter == vectex.Tool("dvisvgm", None, None)
    assert report.pdf_readers == {}
    assert "converter  dvisvgm   not found" in str(report)
    assert "render     failed: Cannot find the 'dvisvgm' executable" in str(report)


def test_a_machine_without_tex_is_reported(monkeypatch, tools: list[dict]) -> None:
    # The case the check exists for: nothing found, so no row has a path column.
    monkeypatch.setattr("vectex.environment.shutil.which", lambda name: None)

    def render(source, **kwargs):
        raise MissingExecutableError("pdflatex", "pdflatex")

    monkeypatch.setattr("vectex.environment.render", render)
    lines = str(vectex.check_environment()).splitlines()

    assert lines[1:4] == [
        "engine     pdflatex  not found",
        "converter  dvisvgm   not found",
        "PDF input  none reported",
    ]
    assert lines[4].startswith(
        "render     failed: Cannot find the 'pdflatex' executable"
    )


def test_a_tex_error_is_shown_with_its_report(monkeypatch, tools: list[dict]) -> None:
    def render(source, **kwargs):
        raise CompilationError(
            "process exited with status 1",
            argv=["pdflatex"],
            diagnostic="TeX error: Undefined control sequence.",
        )

    monkeypatch.setattr("vectex.environment.render", render)
    lines = str(vectex.check_environment()).splitlines()

    assert lines[-2:] == [
        "render     failed: compilation failed: process exited with status 1",
        "    TeX error: Undefined control sequence.",
    ]


def test_a_conversion_failure_without_mutool_points_to_it(
    monkeypatch, tools: list[dict]
) -> None:
    monkeypatch.setattr(
        "vectex.environment.dvisvgm_libraries", lambda path: {"Ghostscript": "10.06.0"}
    )

    def render(source, **kwargs):
        raise ConversionError("process exited with status 252", argv=["dvisvgm"])

    monkeypatch.setattr("vectex.environment.render", render)
    report = vectex.check_environment()

    assert report.render_error is not None and "mupdf-tools" in report.render_error


def test_a_configuration_error_is_the_callers(monkeypatch, tools: list[dict]) -> None:
    def render(source, **kwargs):
        raise ConfigurationError("Unsupported TeX engine: 'foo'")

    monkeypatch.setattr("vectex.environment.render", render)
    with pytest.raises(ConfigurationError, match="foo"):
        vectex.check_environment(engine="foo")


def test_dvisvgm_libraries_are_read_from_its_version_report(monkeypatch) -> None:
    report = [
        "dvisvgm 3.6 (x86_64-pc-linux-gnu)",
        "---------------------------------",
        "brotli:      1.2.0",
        "Ghostscript: 10.06.0",
        "mutool:      1.27.0",
    ]
    monkeypatch.setattr("vectex.converter.tool_report", lambda path, *flags: report)

    assert dvisvgm_libraries("/tex/bin/dvisvgm") == {
        "brotli": "1.2.0",
        "Ghostscript": "10.06.0",
        "mutool": "1.27.0",
    }
