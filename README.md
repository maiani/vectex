# VecTeX

[![Test](https://github.com/maiani/vectex/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/maiani/vectex/actions/workflows/test.yml)
[![PyPI](https://img.shields.io/pypi/v/vectex.svg)](https://pypi.org/project/vectex/)
[![Python](https://img.shields.io/badge/python-%3E%3D3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-3DA639)](https://github.com/maiani/vectex/blob/v0.6.0/LICENSE)

**VecTeX is a Python library for including LaTeX in figures you generate from
code.**

Call `vectex.render()` in your figure script with an equation, an axis label,
or a TikZ picture. It returns a self-contained SVG fragment with dimensions
you can use for layout and, for inline labels, a measured baseline. Place
the fragment directly in an SVG drawing or pass it to FigWorks, svg.py, or
drawsvg. The TeX source travels with the artwork, so a coauthor can edit the
equation later in Inkscape with TexText.

[Quick start](#quick-start) · [Typesetting](#typesetting) ·
[Placement](#place-a-label) ·
[Batch rendering and disk cache](#batch-rendering-and-disk-cache) ·
[Examples](#examples) · [Documentation](https://vectex.readthedocs.io/) ·
[The suite](#the-suite) ·
[Report an issue](https://github.com/maiani/vectex/issues)

<p align="center">
  <a href="https://github.com/maiani/vectex/blob/v0.6.0/docs/readme_figure.py"><img src="https://raw.githubusercontent.com/maiani/vectex/v0.6.0/docs/images/readme.svg" alt="The time-dependent Schrödinger equation, with its kinetic and potential energy terms, typeset by TeX" width="640"></a>
</p>

The Schrödinger equation above is one display-math group. Its fraction bars,
symbols, and delimiters are vectors, and the original equation is embedded
beside them.
[Python source](https://github.com/maiani/vectex/blob/v0.6.0/docs/readme_figure.py)

## Install

VecTeX requires Python 3.12 or newer. Install it with pip, or add it to a uv or
pixi project.

```bash
python -m pip install vectex
# or
uv add vectex
# or, in a pixi project with Python 3.12+
pixi add --pypi vectex
```

Rendering needs a TeX engine (`pdflatex`, `xelatex`, or `lualatex`) and
`dvisvgm` on your path. The default setup uses the `standalone` class and the
`amsmath`, `preview`, and `varwidth` packages. With a current Ghostscript,
dvisvgm also needs MuPDF’s `mutool` to read PDF. On Debian and Ubuntu, install
the tools with apt.

```bash
sudo apt install texlive-latex-extra dvisvgm mupdf-tools
sudo apt install texlive-xetex texlive-luatex   # for XeLaTeX and LuaLaTeX
```

## Quick start

Draw two energy levels and label their separation with a typeset equation.
The same Python script generates the diagram and its label.

```python
from pathlib import Path

import vectex

frequency = vectex.render(
    r"$f_{01} = (E_1 - E_0)/h$", size_pt=8.0, id_prefix="frequency"
)
figure = f"""<svg xmlns="http://www.w3.org/2000/svg"
    width="130pt" height="32pt" viewBox="0 0 130 32">
  <path d="M4 6h24 M4 26h24 M16 6v20" fill="none" stroke="black"/>
  <g transform="translate(34 {16 - frequency.height / 2})">{frequency.to_svg()}</g>
</svg>"""
Path("transition.svg").write_text(figure, encoding="utf-8")
```

The drawing uses PDF points, so `frequency.height` lets the script center the
equation between the levels. `frequency.to_svg()` inserts the group directly
into the figure. To save the equation on its own, use
`frequency.write_svg_document("frequency.svg")`.

The equation has the SVG ID `frequency-root`. Its default black glyphs and
rules follow the enclosing SVG’s CSS `color`. In Inkscape, select the whole
group and open TexText to edit the formula. When the equation uses a custom
preamble, give TexText the path to that preamble on the editing machine.
[TexText editing](https://github.com/maiani/vectex/blob/v0.6.0/docs/rendering.md#textext-compatibility)

## Typesetting

Pass the same LaTeX body you would write in a paper, including inline math
(`$...$`), display math (`\[...\]`), prose, and complete environments.
For a two-line axis title, write the line break where it belongs. For a pair
of energy levels that should move together in a diagram, use adjacent displays.

```python
axis_title = vectex.render(r"qubit frequency\\$f_{01}$ (GHz)")
levels = vectex.render(r"\[E_0=-\Delta/2\]\[E_1=+\Delta/2\]")
```

The axis title has two centered rows and aligns with neighboring labels on
the first row’s baseline. The display equations form one tightly cropped
stack, with each row centered on the wider equation. Use `align*` to align
rows at an equals sign. Prose labels preserve literal `\verb` arguments and,
with the `url` package loaded, addresses containing `%` or `#`.

Use `extra_packages=("bm",)` for a bold math symbol, or `("tikz",)` for a
`tikzpicture`. For package options, TikZ libraries, or a paper’s macros,
supply a complete `preamble` containing a document class. The default
`standalone` class crops to the material. The `article` class gives a full page.
`size_pt=8` scales the class’s nominal type size to 8 pt. Use `scale=0.8` for
a direct geometric scale, which also scales TikZ lengths and line widths.
[Rendering guide](https://github.com/maiani/vectex/blob/v0.6.0/docs/rendering.md#tex-input)

## Place a label

| When you need | Use |
| --- | --- |
| A standalone SVG for a file or figure composer | `fragment.write_svg_document(path)` or `fragment.to_svg_document()` |
| A group to insert into an existing SVG | `fragment.to_svg()` for markup or `fragment.to_lxml()` for a fresh element |
| A label positioned in an svg.py or drawsvg drawing | `fragment.to_svg_py(...)` or `fragment.to_drawsvg(...)` |
| Width, height, and baseline in CSS pixels | `fragment.width_px`, `fragment.height_px`, and `fragment.baseline_px` |

For example, two inline labels can share a baseline even when only one has a
descender. Install the optional adapter with
`python -m pip install 'vectex[drawsvg]'`.

```python
import drawsvg
import vectex

left, right = vectex.render_many([r"$x$", r"$g$"], size_pt=10)
drawing = drawsvg.Drawing(80, 30)
drawing.append(left.to_drawsvg(x=20, y=18, valign="baseline"))
drawing.append(right.to_drawsvg(x=50, y=18, valign="baseline"))
drawing.save_svg("labels.svg")
```

The bare `width`, `height`, and `baseline` values use PDF points (72 per inch,
TeX `bp`). A measured baseline runs down from the top edge of the cropped box.
Display equations have `baseline=None` unless you supply one. The svg.py adapter
installs with `vectex[svg-py]`, and `vectex[all]` installs both adapters.
[Fragment and placement guide](https://github.com/maiani/vectex/blob/v0.6.0/docs/fragments.md)

Both adapters accept `x`, `y`, `anchor`, and `valign`. For example,
`frequency.to_svg_py(x=80, y=18, anchor="end", valign="baseline")` puts the
right edge at 80 px and the baseline at 18 px. Use `unit="pt"` in a drawing
whose user units are PDF points.

## What survives in the SVG

- **Color.** Set `color="#7a1fa2"` at render time or set CSS `color` on a
  containing group later. Default-black glyphs, fraction bars, and radical
  strokes follow `currentColor`. Other colors explicitly set in TeX keep
  their values.
- **IDs and references.** VecTeX assigns a deterministic prefix, copies the
  glyph and paint definitions the drawing uses, and rewrites `href`,
  `xlink:href`, and `url(#...)` references, including those in inline styles.
  Supply `id_prefix` to name an object for later selection. For an uncached
  render where you want fresh random IDs, use `unique_ids=True`.
- **Editable source.** The outer group carries TexText’s source, scale,
  alignment, and preamble-file attributes. Set `textext_preamble_file` to the
  shared file used for editing, or use the CLI’s `--preamble-file` to read it
  and record its path. `textext_compatible=False` omits those attributes.
- **Render metadata.** `frequency.metadata` exposes the versioned record
  embedded in the SVG, including the source, engine, converter, preamble
  options, dimensions, and baseline. Both the dictionary and the element
  returned by `to_lxml()` are independent copies.

The normalizer checks internal references and rejects duplicate IDs, scripts,
event handlers, stylesheets, and external resource references before the SVG
reaches a destination document.
[Fragment guarantees](https://github.com/maiani/vectex/blob/v0.6.0/docs/fragments.md#portability)

### In the development checkout

To place the same equation in several panels, render it once and give each
copy its own IDs. Here is a second placement of the quick-start equation.

```python
detail = frequency.with_id_prefix("detail-frequency")
```

The copy’s outer group is `detail-frequency-root`, and its glyph references
point to its own definitions. Both copies retain the equation’s source and
baseline.

## Batch rendering and disk cache

A figure can use several label sizes and colors in one TeX run. Put the
exceptions on individual `RenderItem`s and the shared settings on the call.

```python
gap, temperature = vectex.render_many(
    [
        vectex.RenderItem(r"$2\Delta$", size_pt=10, color="#7a1fa2"),
        r"temperature $T$ (K)",
    ],
    size_pt=8,
    id_prefix="axis",
)
```

These come back in input order as `axis-0-root` and `axis-1-root`, each with
its own crop and baseline. A different engine or preamble starts another
compilation group.

VecTeX keeps each TeX run on disk, by default in the platform cache folder
(`~/.cache/vectex` on Linux), so a later process gets the same labels, bytes
and IDs, without running TeX. A change to VecTeX, to the TeX installation, or
to any file TeX read, such as your own macros, renders afresh. Set
`SVG_CACHE_DIR` to another folder, or to `off`. In code, a block under
`vectex.render_cache("refresh")` renders afresh and replaces its records.
[Batch and cache options](https://github.com/maiani/vectex/blob/v0.6.0/docs/rendering.md#batches-and-persistent-cache)

If you passed `cache_dir=` or `refresh=True` to `render()` or `render_many()` in
0.5, move those settings to a `render_cache()` block. For example, to refresh
an equation in a project-local cache:

```python
with vectex.render_cache("refresh", cache_dir=".cache"):
    gap = vectex.render(r"$2\Delta$")
```

## Command line

For a one-off equation, the `vectex` command can write a standalone SVG.

```bash
vectex '$f_{01} = (E_1 - E_0)/h$' --size-pt 8 --id-prefix frequency --as-doc -o frequency.svg
```

Omit `--as-doc` to emit the group alone. Use `--input equation.tex` to read a
LaTeX body from a file, or `-` to read standard input.

## Toolchain and diagnostics

Choose an engine with `engine="lualatex"` or `--engine lualatex`. For a
specific installation, use `executable_overrides` or `--executable NAME=PATH`.
Python callers can pass `compiler_args` and `converter_args`, set a timeout
per process, or supply their own `Compiler` and `Converter` objects. A custom
component can participate in disk caching by supplying a stable `identity()`.
[Custom components](https://github.com/maiani/vectex/blob/v0.6.0/docs/rendering.md#custom-components)

If one label in a batch fails to compile, the diagnostic names the source and
its position and shows the TeX error in context. `CompilationError` and
`ConversionError` expose the argument list, exit status, stdout, stderr, and
timeout flag. A missing tool raises `MissingExecutableError`. The CLI exits
with status 1 for a rendering failure and 2 for an invalid option.
[Errors](https://github.com/maiani/vectex/blob/v0.6.0/docs/rendering.md#errors)

In the development checkout, `vectex --check '$\bm{x}$' --extra-package bm`
reports the engine, converter, versions, and available PDF readers, then
test-renders that formula with the requested package. In Python,
`report = vectex.check_environment()` runs the check. Record `report.as_dict()`
beside a figure to keep its rendering environment with the result.

## Examples

From the repository root, render either example to `examples/out/`.

- **Bloch sphere.** Vary the polar and azimuthal angles to draw a qubit state,
  its projections, and its Dirac labels as one editable TikZ picture.
  [Source](https://github.com/maiani/vectex/blob/v0.6.0/examples/bloch_sphere.py)
- **Figure labels.** Render a matrix, a two-line axis title, and five other
  labels in one compilation. The script prints their widths and baselines
  and times a second run from the disk cache.
  [Source](https://github.com/maiani/vectex/blob/v0.6.0/examples/figure_labels.py)

```bash
python examples/bloch_sphere.py --theta 50 --phi 40
python examples/figure_labels.py
```

**TikZ shading.** dvisvgm can drop PDF shadings such as `ball color`. The Bloch
sphere uses a flat fill. Patterns, opacity, and ordinary `pgfplots` paths also
work. VecTeX emits `EmptyRenderWarning` for a wholly empty drawing, including on
cache hits. Use `warnings.simplefilter("error", vectex.EmptyRenderWarning)` to
fail a figure build on that warning. Partial shading loss still needs visual
inspection.
[TikZ pictures](https://github.com/maiani/vectex/blob/v0.6.0/docs/rendering.md#tikz-pictures)

## The suite

[FigWorks](https://github.com/maiani/figworks) composes VecTeX equations
and TikZ drawings with plots and [VecView](https://github.com/maiani/vecview)
3D scenes. A FigWorks panel accepts a VecTeX fragment directly through
`to_svg_document()`.

```python
panel.add(frequency, id="transition-label", fit="none")
```

`fit="none"` preserves the equation’s physical size. VecTeX can also be used
independently in any application that accepts SVG.

## Stability and development

The 0.6 series is beta. The public surface consists of the names in
`vectex.__all__` and the `vectex` CLI. Patch releases preserve that interface.
Before 1.0, breaking changes are recorded in the changelog. With the same
source, options, VecTeX version, fonts, and rendering toolchain, the default
output is byte-identical across runs.
[Changelog](https://github.com/maiani/vectex/blob/v0.6.0/CHANGELOG.md)

CI runs unit tests on Linux (Python 3.12 and 3.15), macOS, and Windows (3.14).
Linux also runs examples and integration tests against all three TeX engines and
dvisvgm. When rendering untrusted TeX, run the toolchain in an OS or container
sandbox. The built-in engines disable shell escape, but TeX can still read
files.
[Trust boundary](https://github.com/maiani/vectex/blob/v0.6.0/docs/rendering.md#trust-boundary)

```bash
uv sync --all-extras
uv run ruff format --check .
uv run ruff check .
uv run rumdl check .
uv run ty check
uv run pytest
VECTEX_RUN_INTEGRATION=1 uv run pytest -m integration
```

[Rendering and errors](https://github.com/maiani/vectex/blob/v0.6.0/docs/rendering.md)
·
[Fragment metadata](https://github.com/maiani/vectex/blob/v0.6.0/docs/fragments.md#metadata)
·
[Development and packaging](https://github.com/maiani/vectex/blob/v0.6.0/docs/development.md)
·
[MIT license](https://github.com/maiani/vectex/blob/v0.6.0/LICENSE)
