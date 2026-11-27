# VecTeX

VecTeX compiles LaTeX source into a self-contained,
editable SVG `<g>` fragment. It provides the rendering and normalization
boundary behind TexText without requiring Inkscape or access to a destination
SVG document.

The returned outer group remains recognizable by TexText after a caller inserts
it into an Inkscape SVG. VecTeX also records versioned metadata that is useful
to applications that manage their own editing workflow.

## Related projects

VecTeX is developed alongside [FigWorks](https://github.com/maiani/figworks),
which composes multi-panel figures, and two other producers of editable SVG:
[VecView](https://github.com/maiani/vecview) (layered 3D schematics) and
[VecWire](https://github.com/maiani/vecwire) (circuit schematics). All four
share one premise: figures generated from code, with stable ids and
byte-identical output, that stay editable in Inkscape.

VecTeX does not depend on any of them. A composition tool needs only
`VectexFragment.to_svg_document()`, so the integration costs no import in either
direction, and VecTeX works the same against any destination that accepts SVG.

## Install

VecTeX requires Python 3.12 or newer and installs with `lxml` and Typer:

```console
python -m pip install vectex
```

Optional adapters are available as extras:

```console
python -m pip install 'vectex[svg-py]'
python -m pip install 'vectex[drawsvg]'
python -m pip install 'vectex[all]'
```

`svg.py` is imported as `svg`; `drawsvg` is imported as `drawsvg`.

Rendering also needs:

- a TeX engine on `PATH`: `pdflatex`, `xelatex`, or `lualatex`;
- the `standalone` class and the `preview`, `amsmath`, and `varwidth` packages;
- `dvisvgm` on `PATH`. It reads PDF through MuPDF's `mutool` or a Ghostscript
  older than 10.01, so with a current Ghostscript install `mutool` too.

TeX Live and MiKTeX ship all of the TeX pieces. On Debian and Ubuntu,
`texlive-latex-extra` brings `standalone` and `varwidth` and, through its dependency
`preview-latex-style`, `preview`:

```console
sudo apt install texlive-latex-extra dvisvgm mupdf-tools
sudo apt install texlive-xetex texlive-luatex   # only for xelatex and lualatex
```

Then `vectex --check` reports the engine and dvisvgm VecTeX finds and
test-renders a formula; see [Checking the environment](rendering.md#checking-the-environment).

## Quick start

```python
import vectex

fragment = vectex.render(r"$E = mc^2$", engine="pdflatex")

print(fragment.width, fragment.height, fragment.view_box)
svg_group = fragment.to_svg()
```

The standard pipeline is:

```text
source -> TeX -> PDF -> dvisvgm -> SVG -> normalized <g>
```

Built-in components discover their executables from `PATH`; see
[Rendering](rendering.md) for explicit executable paths and other
configuration.

## Guarantees

On success, VecTeX returns one normalized SVG group with local IDs rewritten,
unsafe SVG features rejected, and independent copies available to callers. See
[Fragments](fragments.md) for the full object contract.

## Stability

VecTeX is beta: the API is settled enough to build on, and remaining churn is
documented rather than silent.

The supported surface is the names exported in `vectex.__all__` and the `vectex`
command line; module layout and private helpers may change in any release. The
package ships a `py.typed` marker, so consumers type-check against that surface.
Versioning follows Semantic Versioning, and any pre-1.0 break is listed under
`Changed` or `Removed` in the changelog.

Support is bounded by what continuous integration exercises: unit tests on Linux
(3.12 and 3.15), macOS, and Windows, and the real TeX toolchain — pdflatex,
xelatex, lualatex, and dvisvgm — on Linux only. Rendering is expected to work
anywhere TeX is on `PATH`; on macOS and Windows that is untested rather than
unsupported, so a failure there is a bug worth reporting.

## License

VecTeX is distributed under the [MIT License](https://opensource.org/license/mit).
