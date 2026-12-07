from __future__ import annotations

import os
import shutil
import warnings

import pytest

import vectex

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("VECTEX_RUN_INTEGRATION") != "1",
        reason="set VECTEX_RUN_INTEGRATION=1 to run external-tool tests",
    ),
]


@pytest.mark.parametrize("engine", ["pdflatex", "xelatex", "lualatex"])
def test_real_tex_engines_and_dvisvgm(engine: str) -> None:
    if shutil.which(engine) is None or shutil.which("dvisvgm") is None:
        pytest.skip(f"{engine} and dvisvgm are required")
    fragment = vectex.render(r"$E = mc^2$", engine=engine)
    assert fragment.width > 0
    assert fragment.width < 100
    assert fragment.height < 100
    assert fragment.baseline is not None
    assert fragment.to_svg().startswith("<g")


def test_fragment_width_of_one_inch_is_72_pdf_points() -> None:
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    rule = vectex.render(r"\rule{1in}{1mm}")
    assert rule.width == pytest.approx(72, abs=0.001)
    assert rule.width_px == pytest.approx(96, abs=0.002)


def test_real_document_body_mixes_prose_and_mathematics() -> None:
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    fragment = vectex.render(r"energy $E = mc^2$", engine="pdflatex")
    assert fragment.width > vectex.render(r"$E = mc^2$").width
    assert fragment.baseline is not None


@pytest.mark.parametrize(
    "source",
    [
        r"$$E = mc^2$$",
        r"\[E = mc^2\]",
        r"\begin{align*}E &= mc^2\end{align*}",
    ],
)
def test_real_display_math_bodies(source: str) -> None:
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    fragment = vectex.render(source)
    assert fragment.width > 0
    assert fragment.width < 100
    assert fragment.height > 0
    assert fragment.baseline is None


def test_real_split_and_batch_match_individual_renders() -> None:
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    items = [
        vectex.RenderItem("$x$"),
        vectex.RenderItem("$g$"),
        vectex.RenderItem(r"$\begin{aligned}a&=b+c\\&=d\end{aligned}$"),
        vectex.RenderItem(r"\bfseries first\\second"),
        vectex.RenderItem(r"\verb|a\\b|\\next"),
    ]
    batch = vectex.render_many(items)
    individual = tuple(vectex.render(item.source) for item in items)
    assert [fragment.to_svg() for fragment in batch] == [
        fragment.to_svg() for fragment in individual
    ]


def test_real_batch_of_more_than_nine_pages() -> None:
    # dvisvgm numbers the pages of a 12-page batch 01..12, not 1..12.
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    sources = [f"$x_{{{index}}}$" for index in range(12)]
    batch = vectex.render_many(sources)
    assert [fragment.source for fragment in batch] == sources
    # Two-digit subscripts are wider, so the pages were not mixed up.
    assert batch[11].width > batch[9].width
    assert all(fragment.baseline is not None for fragment in batch)


def test_real_batch_places_labels_without_depth_like_individual_renders() -> None:
    # pdfTeX positioned the first glyph of a page whose baseline lies on the
    # bottom edge from where the previous page's text ended: every label with
    # no depth after the first was shifted left by its predecessor's width.
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    items = [
        vectex.RenderItem(source) for source in ("$aaaaaaaa$", "$x$", r"$2\Delta$")
    ]
    batch = vectex.render_many(items)
    individual = tuple(vectex.render(item.source) for item in items)
    assert [fragment.to_svg() for fragment in batch] == [
        fragment.to_svg() for fragment in individual
    ]


def test_real_color_recolours_glyphs_and_rules_alike() -> None:
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    fragment = vectex.render(r"$\frac{a}{\sqrt{b}}$", color="#7a1fa2")
    root = fragment.to_lxml()
    assert (root.get("color"), root.get("fill")) == ("#7a1fa2", "currentColor")
    strokes = {el.get("stroke") for el in root.iter() if el.get("stroke")}
    assert strokes == {"currentColor"}  # the fraction bar and the radical's rule


def test_real_batch_mixes_sizes_in_one_compilation() -> None:
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    small, large = vectex.render_many(
        [
            vectex.RenderItem("$x$", size_pt=5),
            vectex.RenderItem("$x$", size_pt=10),
        ]
    )
    assert large.width == pytest.approx(2 * small.width)
    assert large.baseline == pytest.approx(2 * small.baseline)


def test_real_batch_groups_items_with_their_own_preamble() -> None:
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    shared, private = vectex.render_many(
        [
            vectex.RenderItem("$x$", size_pt=7),
            vectex.RenderItem(r"$\bm{n}$", size_pt=7, extra_packages=("bm",)),
        ]
    )
    assert shared.width > 0
    assert private.width > 0
    assert (
        private.to_svg()
        == vectex.render(
            vectex.RenderItem(r"$\bm{n}$", size_pt=7, extra_packages=("bm",))
        ).to_svg()
    )


def test_real_package_name_convenience() -> None:
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    fragment = vectex.render(r"$\bm{n}$", extra_packages=("bm",))
    assert fragment.width > 0
    assert fragment.metadata["compiler_options"]["extra_packages"] == ["bm"]


def test_real_tikz_picture_crops_to_the_drawing() -> None:
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    # The trailing newline is the regression: it once defeated cropping and
    # returned a full US Letter page instead of the picture.
    fragment = vectex.render(
        "\\begin{tikzpicture}\\draw (0,0) circle (1);\\end{tikzpicture}\n",
        extra_packages=["tikz"],
    )
    assert 0 < fragment.width < 100
    assert 0 < fragment.height < 100
    assert fragment.to_svg().startswith("<g")


@pytest.mark.parametrize(
    "source, plain",
    [
        ("$x$% trailing comment", "$x$"),
        ("$x$% \\[ $$ \\begin{align*}\n", "$x$"),
        ("$x$\n% a comment-only line\n$y$", "$x$ $y$"),
        (r"50\%", r"50\%"),
        ("% $\n\\begin{align*}a&=b\\end{align*}", r"\begin{align*}a&=b\end{align*}"),
    ],
)
def test_real_comments_preserve_geometry_and_editable_source(source, plain) -> None:
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    fragment = vectex.render(source)
    expected = vectex.render(plain)
    assert (fragment.width, fragment.height, fragment.baseline) == pytest.approx(
        (expected.width, expected.height, expected.baseline)
    )
    assert fragment.source == source


def test_real_cached_batches_preserve_output(tmp_path) -> None:
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    sources = ["$x$", "$g$", r"$\frac{a}{b}$"]
    expected = [fragment.to_svg() for fragment in vectex.render_many(sources)]
    with vectex.render_cache(cache_dir=tmp_path):
        vectex.render(sources[1])
        for mode in ("use", "use", "refresh"):
            with vectex.render_cache(mode):
                actual = vectex.render_many(sources)
            assert [fragment.to_svg() for fragment in actual] == expected


@pytest.mark.parametrize("engine", ["pdflatex", "xelatex", "lualatex"])
@pytest.mark.parametrize(
    "delimiters", [(r"\[", r"\]"), ("$$", "$$"), ("mixed", "mixed")]
)
def test_real_adjacent_displays_are_cropped_and_batch_stable(
    engine, delimiters
) -> None:
    if shutil.which(engine) is None or shutil.which("dvisvgm") is None:
        pytest.skip(f"{engine} and dvisvgm are required")
    bodies = [r"\frac{a}{b}", r"x^2+y^2"]
    opening, closing = delimiters
    sources = (
        [rf"\[{bodies[0]}\]", f"$${bodies[1]}$$"]
        if opening == "mixed"
        else [f"{opening}{body}{closing}" for body in bodies]
    )
    source = "\n".join(sources)
    fragments = vectex.render_many([source, *sources], engine=engine)
    combined, first, second = fragments
    assert combined.width == pytest.approx(max(first.width, second.width), abs=0.002)
    assert first.height + second.height < combined.height < 100
    assert combined.baseline is None
    assert combined.source == source
    assert combined.to_svg() == vectex.render(source, engine=engine).to_svg()
    assert combined.to_svg() == vectex.render(source, engine=engine).to_svg()


def test_real_display_sequence_preserves_comments_and_inner_environments() -> None:
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    source = (
        "% leading\n\\[\\begin{aligned}a&=b\\\\c&=d\\end{aligned}% \\]\n\\]"
        "\n% between\n\\[x\\]% trailing"
    )
    fragment = vectex.render(source)
    assert 0 < fragment.width < 100
    assert 20 < fragment.height < 100
    assert fragment.source == source
    assert fragment.baseline is None


def test_real_shading_only_picture_warns_on_render_and_cache_hit(tmp_path) -> None:
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    source = (
        r"\begin{tikzpicture}\shade[ball color=blue] (0,0) circle (1);\end{tikzpicture}"
    )
    for _ in range(2):
        with (
            pytest.warns(vectex.EmptyRenderWarning, match="shadings"),
            vectex.render_cache(cache_dir=tmp_path),
        ):
            fragment = vectex.render(source, extra_packages=["tikz"])
        assert fragment.width > 0
        assert fragment.source == source


def test_real_flat_fill_does_not_warn() -> None:
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    with warnings.catch_warnings():
        warnings.simplefilter("error", vectex.EmptyRenderWarning)
        vectex.render(
            r"\begin{tikzpicture}\fill[blue] (0,0) circle (1);\end{tikzpicture}",
            extra_packages=["tikz"],
        )


@pytest.mark.parametrize(
    ("source", "packages"),
    [
        (r"\verb|a_b%c|", ()),
        (r"data: \url{https://example.org/a%20b_c#d}", ("url",)),
    ],
)
def test_real_catcode_changing_commands_are_measured(source, packages) -> None:
    # The measured box must not read the body as a macro argument first.
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    fragment = vectex.render(source, extra_packages=packages)
    assert fragment.width > 0
    assert fragment.baseline is not None


def test_real_tex_error_names_the_failing_source() -> None:
    if shutil.which("pdflatex") is None or shutil.which("dvisvgm") is None:
        pytest.skip("pdflatex and dvisvgm are required")
    with pytest.raises(vectex.CompilationError) as error:
        vectex.render_many(["$a$", r"$\foo$", "$c$"])
    message = str(error.value)
    assert r"TeX error in source 2 of 3, '$\\foo$': Undefined control" in message
    assert "This is pdfTeX" not in message  # the banner stays in stdout
    assert "This is pdfTeX" in error.value.stdout


@pytest.mark.parametrize("engine", ["pdflatex", "xelatex", "lualatex"])
def test_real_line_breaks_make_centered_rows_on_the_first_baseline(engine) -> None:
    if shutil.which(engine) is None or shutil.which("dvisvgm") is None:
        pytest.skip(f"{engine} and dvisvgm are required")
    first, second, rows, spaced = vectex.render_many(
        [
            "qubit",
            "frequency $f_{01}$",
            r"qubit\\frequency $f_{01}$",
            r"qubit\\[6pt]frequency $f_{01}$",
        ],
        engine=engine,
    )
    assert rows.width == pytest.approx(max(first.width, second.width), abs=0.01)
    assert rows.baseline == pytest.approx(first.baseline, abs=0.01)
    # The rows are a \baselineskip (12 pt at 10 pt) apart, plus what \\[...] asks.
    second_depth = second.height - second.baseline
    assert rows.height == pytest.approx(first.baseline + 12 + second_depth, abs=0.1)
    assert spaced.height - rows.height == pytest.approx(6, abs=0.1)


@pytest.mark.parametrize("engine", ["pdflatex", "xelatex", "lualatex"])
@pytest.mark.parametrize(
    ("literal", "package"),
    [
        (r"\verb|a\\b|", "url"),
        (r"\verb|$$\[\begin{x}|", "url"),
        (r"\verb*|a%${b}|", "url"),
        (r"\url{https://example.org/a%20b}", "url"),
        (r"\path|a\\b%$|", "url"),
        (r"\nolinkurl{https://example.org/a%20b}", "hyperref"),
    ],
)
def test_real_literal_arguments_preserve_outer_line_breaks(
    engine, literal, package
) -> None:
    if shutil.which(engine) is None or shutil.which("dvisvgm") is None:
        pytest.skip(f"{engine} and dvisvgm are required")
    first, second, rows = vectex.render_many(
        [literal, "next", literal + r"\\next"],
        engine=engine,
        extra_packages=[package],
    )
    assert rows.width == pytest.approx(max(first.width, second.width), abs=0.02)
    assert rows.baseline == pytest.approx(first.baseline, abs=0.02)
    assert rows.height == pytest.approx(
        first.baseline + 12 + second.height - second.baseline, abs=0.1
    )


@pytest.mark.parametrize("engine", ["pdflatex", "xelatex", "lualatex"])
@pytest.mark.parametrize("style, spacing", [(r"\bfseries", 12), (r"\Large", 18)])
def test_real_font_declarations_continue_across_rows(engine, style, spacing) -> None:
    if shutil.which(engine) is None or shutil.which("dvisvgm") is None:
        pytest.skip(f"{engine} and dvisvgm are required")
    first, second, rows = vectex.render_many(
        [style + " first", style + " second", style + r" first\\second"],
        engine=engine,
    )
    assert rows.width == pytest.approx(second.width, abs=0.02)
    assert rows.baseline == pytest.approx(first.baseline, abs=0.02)
    assert rows.height == pytest.approx(
        first.baseline + spacing + second.height - second.baseline, abs=0.15
    )


@pytest.mark.parametrize("engine", ["pdflatex", "xelatex", "lualatex"])
def test_real_color_declarations_continue_across_rows(engine) -> None:
    if shutil.which(engine) is None or shutil.which("dvisvgm") is None:
        pytest.skip(f"{engine} and dvisvgm are required")
    plain, red, changed, scoped = vectex.render_many(
        [
            r"a\\a\\a",
            r"\color{red}a\\a\\a",
            r"a\\\color{red}a\\a",
            r"{\color{red}a}\\a\\a",
        ],
        engine=engine,
        extra_packages=["xcolor"],
    )
    for fragment, expected in [
        (red, ["#f00"] * 3),
        (changed, ["currentColor", "#f00", "#f00"]),
        (scoped, ["#f00", "currentColor", "currentColor"]),
    ]:
        assert (fragment.width, fragment.height, fragment.baseline) == pytest.approx(
            (plain.width, plain.height, plain.baseline), abs=0.02
        )
        fills = []
        for glyph in fragment.to_lxml().iter("{http://www.w3.org/2000/svg}use"):
            fills.append(
                next(
                    node.get("fill")
                    for node in (glyph, *glyph.iterancestors())
                    if node.get("fill") is not None
                )
            )
        assert fills == expected


@pytest.mark.parametrize("engine", ["pdflatex", "xelatex", "lualatex"])
def test_real_rows_have_the_same_horizontal_center(engine) -> None:
    if shutil.which(engine) is None or shutil.which("dvisvgm") is None:
        pytest.skip(f"{engine} and dvisvgm are required")
    fragment = vectex.render(r"a\\aaa", engine=engine)
    glyphs = list(fragment.to_lxml().iter("{http://www.w3.org/2000/svg}use"))
    assert len(glyphs) == 4
    # The upper 'a' sits directly above the middle 'a' of the lower row.
    assert float(glyphs[0].get("x")) == pytest.approx(
        float(glyphs[2].get("x")), abs=0.02
    )


def test_real_environment_check_passes() -> None:
    if not (shutil.which("pdflatex") and shutil.which("dvisvgm")):
        pytest.skip("pdflatex and dvisvgm are required")
    report = vectex.check_environment()
    assert report.ok, str(report)
    assert report.engine.version and report.converter.version


def test_recorded_macro_edit_and_batch_state(tmp_path):
    if not shutil.which("pdflatex") or not shutil.which("dvisvgm"):
        pytest.skip("pdflatex and dvisvgm are required")
    macro = tmp_path / "notation.tex"
    macro.write_text(r"\def\mylabel{I}")
    with vectex.render_cache(cache_dir=tmp_path / "cache"):
        source = rf"\input{{{macro.as_posix()}}}\mylabel"
        first = vectex.render(source)
        macro.write_text(r"\def\mylabel{WWWW}")
        after = vectex.render(source)
        assert after.width > first.width
        with vectex.render_cache("off"):
            assert after.to_svg() == vectex.render(source).to_svg()

        define = r"\gdef\batchlabel{WWWW}A"
        read = r"\ifdefined\batchlabel\batchlabel\else I\fi"
        alone = vectex.render(read)
        batch = vectex.render_many([define, read])
        assert batch[1].width > alone.width
        assert vectex.render(read).to_svg() == alone.to_svg()
        assert vectex.render_many([define, read])[1].to_svg() == batch[1].to_svg()


def _counted_compilations(monkeypatch) -> list[None]:
    calls: list[None] = []
    original = vectex.api._render_uncached

    def counted(*args, **kwargs):
        calls.append(None)
        return original(*args, **kwargs)

    monkeypatch.setattr("vectex.api._render_uncached", counted)
    return calls


def test_new_higher_priority_input_takes_effect(tmp_path, monkeypatch):
    if not shutil.which("pdflatex") or not shutil.which("dvisvgm"):
        pytest.skip("pdflatex and dvisvgm are required")
    high = tmp_path / "high"
    low = tmp_path / "low"
    high.mkdir()
    low.mkdir()
    monkeypatch.setenv("TEXINPUTS", os.pathsep.join((str(high), str(low), "")))
    (low / "notation.tex").write_text(r"\def\mylabel{I}")
    compilations = _counted_compilations(monkeypatch)
    with vectex.render_cache(cache_dir=tmp_path / "cache"):
        source = r"\input{notation.tex}\mylabel"
        before = vectex.render(source)
        assert vectex.render(source).to_svg() == before.to_svg()
        assert len(compilations) == 1  # a TEXINPUTS search path still caches
        (high / "notation.tex").write_text(r"\def\mylabel{WWWW}")
        after = vectex.render(source)
        assert after.width > before.width
        with vectex.render_cache("off"):
            assert after.to_svg() == vectex.render(source).to_svg()


def test_new_optional_file_in_the_personal_tree_takes_effect(tmp_path, monkeypatch):
    if not shutil.which("pdflatex") or not shutil.which("dvisvgm"):
        pytest.skip("pdflatex and dvisvgm are required")
    home = tmp_path / "texmf"
    (home / "tex" / "latex").mkdir(parents=True)
    monkeypatch.setenv("TEXMFHOME", str(home))
    compilations = _counted_compilations(monkeypatch)
    # TeX records the files it read, not the ones it looked for and missed.
    source = r"\IfFileExists{vxoptional.tex}{\input{vxoptional.tex}}{\def\mylabel{I}}"
    source += r"\mylabel"
    with vectex.render_cache(cache_dir=tmp_path / "cache"):
        before = vectex.render(source)
        assert vectex.render(source).to_svg() == before.to_svg()
        assert len(compilations) == 1  # a personal tree no longer turns caching off
        (home / "tex" / "latex" / "vxoptional.tex").write_text(r"\def\mylabel{WWWW}")
        after = vectex.render(source)
        assert after.width > before.width
        with vectex.render_cache("off"):
            assert after.to_svg() == vectex.render(source).to_svg()
