from __future__ import annotations

import inspect
import warnings
from collections.abc import Iterator
from pathlib import Path

import pytest

import vectex
from vectex import CompilationResult, ConversionResult


class FakeCompiler:
    name = "pdflatex"

    def __init__(self) -> None:
        self.workdir: Path | None = None
        self.request = None

    def compile(self, request):
        self.workdir = request.workdir
        self.request = request
        path = request.workdir / "fake.pdf"
        path.write_bytes(b"pdf")
        return CompilationResult(path, "pdf", self.name, ("fake-tex",), "", "")


class BatchCompiler(FakeCompiler):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def compile(self, request):
        self.calls += 1
        result = super().compile(request)
        return CompilationResult(
            result.path,
            result.format,
            result.engine,
            result.argv,
            result.stdout,
            result.stderr,
            (0.75,),
        )

    def compile_many(self, requests):
        self.calls += 1
        self.workdir = requests[0].workdir
        path = self.workdir / "fake.pdf"
        path.write_bytes(b"pdf")
        return CompilationResult(
            path,
            "pdf",
            self.name,
            ("fake-tex",),
            "",
            "",
            (0.75,) * len(requests),
            len(requests),
        )


class FakeConverter:
    name = "dvisvgm"

    def __init__(self, svg: bytes) -> None:
        self.svg = svg
        self.request = None

    def convert(self, request):
        self.request = request
        path = request.workdir / "fake.svg"
        path.write_bytes(self.svg)
        return ConversionResult(path, self.name, ("fake-svg",), "", "")


class RecordingTeXCompiler(vectex.TeXCompiler):
    def __init__(self) -> None:
        super().__init__("pdflatex")
        self.request = None

    def compile(self, request):
        self.request = request
        path = request.workdir / "fake.pdf"
        path.write_bytes(b"pdf")
        return CompilationResult(path, "pdf", self.name, ("pdflatex",), "", "")


class BatchConverter(FakeConverter):
    def __init__(self, svg: bytes) -> None:
        super().__init__(svg)
        self.calls = 0

    def convert(self, request):
        self.calls += 1
        return super().convert(request)

    def convert_many(self, request):
        self.calls += 1
        results = []
        for page in range(request.compiled.page_count):
            path = request.workdir / f"fake-{page}.svg"
            path.write_bytes(self.svg)
            results.append(ConversionResult(path, self.name, ("fake-svg",), "", ""))
        return tuple(results)


def test_render_vertical_slice_and_temp_cleanup(simple_svg: bytes) -> None:
    compiler = FakeCompiler()
    converter = FakeConverter(simple_svg)
    fragment = vectex.render(
        "$E = mc^2$",
        engine=compiler,
        converter=converter,
        scale=1.5,
        timeout=9,
        preamble="\\documentclass{standalone}\n\\usepackage{amsmath}",
        compiler_args=("--trusted",),
        converter_args=("--exact",),
        id_prefix="api",
        textext_preamble_file="/opt/vectex/preamble.tex",
    )
    assert fragment.source == "$E = mc^2$"
    assert fragment.width == 15
    assert compiler.request.timeout == 9
    assert compiler.request.preamble == (
        "\\documentclass{standalone}\n\\usepackage{amsmath}"
    )
    assert compiler.request.extra_args == ("--trusted",)
    assert converter.request.extra_args == ("--exact",)
    assert compiler.workdir is not None
    assert not compiler.workdir.exists()
    assert "$E = mc^2$" in fragment.to_svg()


def test_extra_package_names_generate_tex_declarations(simple_svg: bytes) -> None:
    compiler = RecordingTeXCompiler()

    fragment = vectex.render(
        "$x$",
        engine=compiler,
        converter=FakeConverter(simple_svg),
        extra_packages=("bm", "siunitx"),
    )

    assert compiler.request is not None
    assert compiler.request.preamble == (
        "\\documentclass[border=0pt]{standalone}\n"
        "\\usepackage{amsmath}\n"
        "\\usepackage{bm}\n"
        "\\usepackage{siunitx}"
    )
    assert fragment.metadata["compiler_options"]["extra_packages"] == [
        "bm",
        "siunitx",
    ]
    assert fragment.metadata["compiler_options"]["preamble"] == ""


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"source": ""}, "source"),
        ({"source": "x", "timeout": 0}, "timeout"),
        ({"source": "x", "compiler_args": "--bad"}, "compiler_args"),
        ({"source": "x", "textext_alignment": ""}, "alignment"),
        ({"source": "x", "preamble": r"\usepackage{bm}"}, "documentclass"),
        (
            {
                "source": "x",
                "preamble": r"\documentclass{standalone}",
                "extra_packages": ("bm",),
            },
            "alternatives",
        ),
        ({"source": "x", "extra_packages": "bm"}, "extra_packages"),
        ({"source": "x", "baseline": "top"}, "baseline"),
        ({"source": "x", "baseline": float("nan")}, "baseline"),
        (
            {"source": "x", "extra_packages": (r"bm}\input{bad",)},
            "extra_packages",
        ),
    ],
)
def test_render_rejects_bad_options(
    simple_svg: bytes, kwargs: dict, message: str
) -> None:
    compiler = FakeCompiler()
    converter = FakeConverter(simple_svg)
    with pytest.raises(vectex.ConfigurationError, match=message):
        vectex.render(engine=compiler, converter=converter, **kwargs)


def test_default_ids_are_deterministic_and_unique_ids_are_available(
    simple_svg: bytes,
) -> None:
    compiler = FakeCompiler()
    converter = FakeConverter(simple_svg)
    first = vectex.render("x", engine=compiler, converter=converter)
    second = vectex.render("x", engine=compiler, converter=converter)
    other = vectex.render("y", engine=compiler, converter=converter)
    unique = vectex.render("x", engine=compiler, converter=converter, unique_ids=True)
    assert first.to_svg() == second.to_svg()
    assert first.to_lxml().get("id") != other.to_lxml().get("id")
    assert first.to_lxml().get("id") != unique.to_lxml().get("id")


def test_a_blank_source_is_named(simple_svg: bytes) -> None:
    options = {"engine": FakeCompiler(), "converter": FakeConverter(simple_svg)}
    with pytest.raises(vectex.ConfigurationError, match=r"^source must be"):
        vectex.render("  ", **options)
    with pytest.raises(vectex.ConfigurationError, match="source 2 of 3 must be"):
        vectex.render_many(["x", "\n", "y"], **options)
    with pytest.raises(vectex.ConfigurationError, match="use render"):
        vectex.render_many("x", **options)


def test_default_ids_are_stable_across_releases(simple_svg: bytes) -> None:
    # Committed figures should diff only when their content changes. This is
    # the id VecTeX 0.4.1 gave the same render; changing it churns every id.
    fragment = vectex.render(
        "$x$", engine=FakeCompiler(), converter=FakeConverter(simple_svg)
    )
    assert fragment.to_lxml().get("id") == "vx87add55942ab-root"


def test_executable_overrides_do_not_change_ids(simple_svg: bytes) -> None:
    # Where a tool lives says nothing about what it draws: a CI machine with
    # overrides and a laptop without them must produce the same bytes.
    options = {"engine": FakeCompiler(), "converter": FakeConverter(simple_svg)}
    plain = vectex.render("x", **options)
    located = vectex.render(
        "x", executable_overrides={"pdflatex": "/opt/tex/pdflatex"}, **options
    )
    assert located.to_svg() == plain.to_svg()


def test_size_pt_and_scale_are_alternatives(simple_svg: bytes) -> None:
    fragment = vectex.render(
        "x", engine=FakeCompiler(), converter=FakeConverter(simple_svg), size_pt=7
    )
    assert fragment.scale == 0.7
    assert fragment.width == 7
    class_sized = vectex.render(
        "x",
        engine=FakeCompiler(),
        converter=FakeConverter(simple_svg),
        preamble=r"\documentclass [12pt] {article}",
        size_pt=6,
    )
    assert class_sized.scale == 0.5
    with pytest.raises(vectex.ConfigurationError, match="alternatives"):
        vectex.render(
            "x",
            engine=FakeCompiler(),
            converter=FakeConverter(simple_svg),
            scale=1,
            size_pt=7,
        )


def test_render_many_uses_one_batch_invocation_and_derives_baseline(
    simple_svg: bytes,
) -> None:
    compiler = BatchCompiler()
    converter = BatchConverter(simple_svg)
    fragments = vectex.render_many(
        ["x", "g"], engine=compiler, converter=converter, id_prefix="batch"
    )
    assert compiler.calls == 1
    assert converter.calls == 1
    assert [fragment.baseline for fragment in fragments] == [3.0, 3.0]
    assert [fragment.to_lxml().get("id") for fragment in fragments] == [
        "batch-0-root",
        "batch-1-root",
    ]


def test_disk_cache_rebuilds_a_corrupt_record(
    monkeypatch: pytest.MonkeyPatch, cache: Path, simple_svg: bytes
) -> None:
    compiler = BatchCompiler()
    converter = BatchConverter(simple_svg)
    monkeypatch.setattr("vectex.api.TeXCompiler", lambda _name: compiler)
    monkeypatch.setattr("vectex.api.converter_from_name", lambda _name: converter)
    first = vectex.render("x")
    second = vectex.render("x")
    assert first.to_svg() == second.to_svg()
    assert compiler.calls == 1
    record = next((cache / "vectex").glob("*.json"))
    record.write_text("partial", encoding="utf-8")
    assert vectex.render("x").to_svg() == first.to_svg()
    assert compiler.calls == 2
    assert vectex.render("x").to_svg() == first.to_svg()
    assert compiler.calls == 2


@pytest.fixture
def cache(tmp_path: Path) -> Iterator[Path]:
    """Cache this test's renders under *tmp_path*."""
    with vectex.render_cache(cache_dir=tmp_path):
        yield tmp_path


class IdentifiedCompiler(BatchCompiler):
    """A compiler that reports its own identity, as installed tools do."""

    def __init__(self, identity: str = "fake-tex-1") -> None:
        super().__init__()
        self.reported = identity

    def identity(self) -> str:
        return self.reported


class IdentifiedConverter(BatchConverter):
    def identity(self) -> str:
        return "fake-converter-1"


def test_source_is_a_literal_document_body(simple_svg: bytes) -> None:
    compiler = FakeCompiler()
    fragment = vectex.render(
        "$x^2$", engine=compiler, converter=FakeConverter(simple_svg)
    )
    assert compiler.request.source == "$x^2$"
    assert "\\\\(\\\\displaystyle" not in fragment.to_svg()


def test_public_rendering_contract_has_no_math_mode() -> None:
    assert "math_mode" not in inspect.signature(vectex.render).parameters
    assert "math_mode" not in inspect.signature(vectex.render_many).parameters
    assert "math_mode" not in vectex.RenderItem.__dataclass_fields__
    assert "math_mode" not in vectex.CompileRequest.__dataclass_fields__


def test_render_many_accepts_per_item_overrides(simple_svg: bytes) -> None:
    compiler = BatchCompiler()
    converter = BatchConverter(simple_svg)
    small, large = vectex.render_many(
        [
            vectex.RenderItem("x", size_pt=5),
            vectex.RenderItem("y", size_pt=10),
        ],
        engine=compiler,
        converter=converter,
        size_pt=20,
    )
    assert compiler.calls == 1
    assert small.scale == 0.5
    assert large.scale == 1.0
    assert large.width == 2 * small.width


def test_color_is_an_item_option_and_part_of_the_cache_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, simple_svg: bytes
) -> None:
    compiler = BatchCompiler()
    converter = BatchConverter(simple_svg)
    plain, purple = vectex.render_many(
        [vectex.RenderItem("x"), vectex.RenderItem("y", color="#7a1fa2")],
        engine=compiler,
        converter=converter,
    )
    assert compiler.calls == 1  # colour does not split the compilation
    assert plain.to_lxml().get("color") is None
    assert purple.to_lxml().get("color") == "#7a1fa2"
    identified = IdentifiedCompiler()
    monkeypatch.setattr("vectex.api.TeXCompiler", lambda _name: identified)
    monkeypatch.setattr(
        "vectex.api.converter_from_name", lambda _name: IdentifiedConverter(simple_svg)
    )
    with vectex.render_cache(cache_dir=tmp_path):
        vectex.render("x")
        blue = vectex.render("x", color="#1f5fa8")
    assert identified.calls == 2
    assert blue.to_lxml().get("color") == "#1f5fa8"


def test_cache_records_track_the_toolchain(
    monkeypatch: pytest.MonkeyPatch, cache: Path, simple_svg: bytes
) -> None:
    compiler = IdentifiedCompiler()
    converter = IdentifiedConverter(simple_svg)
    monkeypatch.setattr("vectex.api.TeXCompiler", lambda _name: compiler)
    monkeypatch.setattr("vectex.api.converter_from_name", lambda _name: converter)
    vectex.render("x")
    vectex.render("x")
    assert compiler.calls == 1
    compiler.reported = "fake-tex-2"  # the installation changed under the cache
    vectex.render("x")
    assert compiler.calls == 2
    assert len(list((cache / "vectex").glob("*.json"))) == 2


def test_cache_does_not_change_svg_ids_or_serialization(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, simple_svg: bytes
) -> None:
    compiler = IdentifiedCompiler()
    converter = IdentifiedConverter(simple_svg)
    monkeypatch.setattr("vectex.api.TeXCompiler", lambda _name: compiler)
    monkeypatch.setattr("vectex.api.converter_from_name", lambda _name: converter)
    expected = vectex.render("x").to_svg()
    with vectex.render_cache(cache_dir=tmp_path):
        assert vectex.render("x").to_svg() == expected
        assert vectex.render("x").to_svg() == expected
        with vectex.render_cache("refresh"):
            assert vectex.render("x").to_svg() == expected
        compiler.reported = "fake-tex-2"
        assert vectex.render("x").to_svg() == expected
    monkeypatch.setenv("SVG_CACHE_DIR", str(tmp_path))
    assert vectex.render("x").to_svg() == expected
    assert compiler.calls == 4


def test_custom_components_cache_by_identity(tmp_path, simple_svg) -> None:
    compiler = IdentifiedCompiler()
    converter = IdentifiedConverter(simple_svg)
    options = {"engine": compiler, "converter": converter}
    expected = vectex.render("x", **options).to_svg()
    with vectex.render_cache(cache_dir=tmp_path):
        first = vectex.render("x", **options)
        cached = vectex.render("x", **options)
        assert compiler.calls == converter.calls == 2
        assert first.to_svg() == cached.to_svg() == expected
        # A fresh instance with the same implementation identity reuses the record.
        fresh = IdentifiedCompiler()
        vectex.render("x", engine=fresh, converter=converter)
        assert fresh.calls == 0
        compiler.reported = "fake-tex-2"
        vectex.render("x", **options)
        assert compiler.calls == 3
        with vectex.render_cache("refresh"):
            vectex.render("x", **options)
        assert compiler.calls == 4


@pytest.mark.parametrize("kind", ["compiler", "converter"])
def test_opaque_components_render_without_caching(cache, simple_svg, kind) -> None:
    compiler = BatchCompiler() if kind == "compiler" else IdentifiedCompiler()
    converter = (
        BatchConverter(simple_svg)
        if kind == "converter"
        else IdentifiedConverter(simple_svg)
    )
    vectex.render("x", engine=compiler, converter=converter)
    assert compiler.calls == converter.calls == 1
    assert not list(cache.iterdir())


@pytest.mark.parametrize("identity", [None, "", "  ", 1, {"version": "1"}])
def test_custom_cache_rejects_invalid_identity(cache, simple_svg, identity) -> None:
    compiler = IdentifiedCompiler(identity)
    converter = IdentifiedConverter(simple_svg)
    with pytest.raises(vectex.ConfigurationError, match="non-empty string"):
        vectex.render("x", engine=compiler, converter=converter)
    assert compiler.calls == converter.calls == 0


def test_custom_converter_identity_invalidates_batch_cache(cache, simple_svg) -> None:
    class VersionedConverter(IdentifiedConverter):
        reported = "svg-1"

        def identity(self):
            return self.reported

    compiler = IdentifiedCompiler()
    converter = VersionedConverter(simple_svg)
    options = {"engine": compiler, "converter": converter}
    first = vectex.render_many(["x", "y"], **options)
    second = vectex.render_many(["x", "y"], **options)
    assert compiler.calls == converter.calls == 1
    assert [f.to_svg() for f in first] == [f.to_svg() for f in second]
    converter.reported = "svg-2"
    vectex.render_many(["x", "y"], **options)
    assert compiler.calls == converter.calls == 2


def test_named_builtin_and_custom_components_can_share_cache(
    monkeypatch, cache, simple_svg
) -> None:
    compiler = IdentifiedCompiler()
    converter = IdentifiedConverter(simple_svg)
    monkeypatch.setattr("vectex.api.TeXCompiler", lambda _name: compiler)
    first = vectex.render("x", converter=converter)
    second = vectex.render("x", converter=converter)
    assert first.to_svg() == second.to_svg()
    assert compiler.calls == converter.calls == 1


def test_empty_render_warning_survives_cache_hits(cache) -> None:
    compiler = IdentifiedCompiler()
    converter = IdentifiedConverter(b'<svg viewBox="0 0 20 10"><defs/><g/></svg>')
    for _ in range(2):
        with pytest.warns(vectex.EmptyRenderWarning, match="no graphical elements"):
            vectex.render("x", engine=compiler, converter=converter)
    assert compiler.calls == converter.calls == 1


def test_empty_render_warnings_name_the_source_and_point_at_the_caller(
    cache,
) -> None:
    compiler = IdentifiedCompiler()
    converter = IdentifiedConverter(b'<svg viewBox="0 0 20 10"><g/></svg>')
    options = {"engine": compiler, "converter": converter}
    with warnings.catch_warnings(record=True) as caught:
        # Python's default filter shows a warning once per message and line.
        warnings.simplefilter("default")
        for source in (r"\phantom{a}", r"\phantom{b}"):
            vectex.render(source, **options)
        vectex.render_many([r"\phantom{a}"], **options)  # a cache hit
    assert compiler.calls == 2
    assert [str(w.message).split(" as ")[0] for w in caught] == [
        r"VecTeX rendered '\\phantom{a}'",
        r"VecTeX rendered '\\phantom{b}'",
        r"VecTeX rendered '\\phantom{a}'",
    ]
    assert {w.filename for w in caught} == {__file__}


def test_refresh_recompiles_and_replaces_the_record(
    monkeypatch: pytest.MonkeyPatch, cache: Path, simple_svg: bytes
) -> None:
    compiler = IdentifiedCompiler()
    converter = IdentifiedConverter(simple_svg)
    monkeypatch.setattr("vectex.api.TeXCompiler", lambda _name: compiler)
    monkeypatch.setattr("vectex.api.converter_from_name", lambda _name: converter)
    vectex.render("x")
    with vectex.render_cache("refresh"):
        vectex.render("x")
    assert compiler.calls == 2
    assert len(list((cache / "vectex").glob("*.json"))) == 1


def test_render_accepts_a_render_item(simple_svg: bytes) -> None:
    compiler = FakeCompiler()
    fragment = vectex.render(
        vectex.RenderItem("x", size_pt=5),
        engine=compiler,
        converter=FakeConverter(simple_svg),
        size_pt=20,
    )
    assert fragment.scale == 0.5


def test_render_many_groups_by_compilation_and_keeps_order(simple_svg: bytes) -> None:
    shared = BatchCompiler()
    private = BatchCompiler()
    converter = BatchConverter(simple_svg)
    first, second, third = vectex.render_many(
        [
            "x",
            vectex.RenderItem("y", extra_packages=("amssymb",)),
            vectex.RenderItem("z", engine=private),
        ],
        engine=shared,
        converter=converter,
    )
    # One group per distinct compilation: two on the shared engine, one on its own.
    assert shared.calls == 2
    assert private.calls == 1
    assert [first.source, second.source, third.source] == ["x", "y", "z"]


def test_render_many_shares_one_run_for_size_only_differences(
    simple_svg: bytes,
) -> None:
    compiler = BatchCompiler()
    converter = BatchConverter(simple_svg)
    fragments = vectex.render_many(
        [
            vectex.RenderItem("x", size_pt=5),
            vectex.RenderItem("y", size_pt=10),
            vectex.RenderItem("z"),
        ],
        engine=compiler,
        converter=converter,
    )
    assert compiler.calls == 1
    assert converter.calls == 1
    assert [fragment.scale for fragment in fragments] == [0.5, 1.0, 1.0]


def test_an_unwritable_cache_costs_only_its_records(tmp_path, simple_svg) -> None:
    # A file where the cache directory should be: every write fails.
    blocked = tmp_path / "cache"
    blocked.write_text("not a directory")
    compiler = IdentifiedCompiler()
    converter = IdentifiedConverter(simple_svg)
    with (
        pytest.warns(vectex.CacheWarning, match="could not write its cache") as w,
        vectex.render_cache(cache_dir=blocked),
    ):
        fragments = vectex.render_many(
            ["x", "y", "z"], engine=compiler, converter=converter
        )
    assert [f.source for f in fragments] == ["x", "y", "z"]
    assert len(w) == 1  # once per call, not once per record
    assert w[0].filename == __file__


def test_a_full_disk_is_named_in_the_cache_warning(
    monkeypatch, cache, simple_svg
) -> None:
    def full(*_args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("vectex.cache.store", full)
    options = {
        "engine": IdentifiedCompiler(),
        "converter": IdentifiedConverter(simple_svg),
    }
    with pytest.warns(vectex.CacheWarning, match="No space left on device"):
        fragment = vectex.render("x", **options)
    assert fragment.source == "x"


def test_an_off_block_skips_the_environment_cache(
    monkeypatch, tmp_path, simple_svg
) -> None:
    monkeypatch.setenv("SVG_CACHE_DIR", str(tmp_path))
    compiler = IdentifiedCompiler()
    options = {"engine": compiler, "converter": IdentifiedConverter(simple_svg)}
    with vectex.render_cache("off"):
        vectex.render("x", **options)
        vectex.render("x", **options)
    assert compiler.calls == 2
    assert not (tmp_path / "vectex").exists()
    vectex.render("x", unique_ids=True, **options)  # random ids are never stored
    assert not (tmp_path / "vectex").exists()
    with pytest.raises(ValueError, match="unknown render cache mode"):
        with vectex.render_cache("never"):  # ty: ignore[invalid-argument-type]
            pass


def test_scoped_cache_modes_restore_on_exit(tmp_path, simple_svg):
    compiler = IdentifiedCompiler()
    converter = IdentifiedConverter(simple_svg)

    def label():
        return vectex.render("x", engine=compiler, converter=converter).to_svg()

    with vectex.render_cache(cache_dir=tmp_path):
        expected = label()
        assert label() == expected and compiler.calls == 1
        with vectex.render_cache("refresh"):
            assert label() == expected and compiler.calls == 2
        with vectex.render_cache("off"):
            assert label() == expected and compiler.calls == 3
            with vectex.render_cache():  # inherits the directory, not the mode
                assert label() == expected and compiler.calls == 3
        assert label() == expected and compiler.calls == 3
    assert label() == expected and compiler.calls == 4  # SVG_CACHE_DIR=off here
    assert len(list((tmp_path / "vectex").glob("*.json"))) == 1


def test_off_in_the_environment_holds_unless_a_block_names_a_folder(
    tmp_path, monkeypatch, simple_svg
):
    from vectex import _cache_policy

    monkeypatch.setattr(_cache_policy, "_platform_root", lambda: tmp_path / "platform")
    compiler = IdentifiedCompiler()
    options = {"engine": compiler, "converter": IdentifiedConverter(simple_svg)}
    for mode in ("use", "refresh"):
        with vectex.render_cache(mode):
            vectex.render("x", **options)
            vectex.render("x", **options)
    assert compiler.calls == 4
    assert not (tmp_path / "platform").exists()
    with vectex.render_cache(cache_dir=tmp_path / "named"):
        vectex.render("x", **options)
        vectex.render("x", **options)
    assert compiler.calls == 5


def test_the_cache_is_on_by_default_in_the_platform_folder(
    tmp_path, monkeypatch, simple_svg
):
    from vectex import _cache_policy

    monkeypatch.setattr(_cache_policy, "_platform_root", lambda: tmp_path)
    monkeypatch.delenv("SVG_CACHE_DIR")
    compiler = IdentifiedCompiler()
    options = {"engine": compiler, "converter": IdentifiedConverter(simple_svg)}
    assert (
        vectex.render("x", **options).to_svg() == vectex.render("x", **options).to_svg()
    )
    assert compiler.calls == 1
    assert len(list((tmp_path / "vectex").glob("*.json"))) == 1
