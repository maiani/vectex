# Rendering

`vectex.render()` compiles source in a fresh temporary directory, converts its
PDF result with dvisvgm, and returns a normalized `VectexFragment`.

```python
import vectex

fragment = vectex.render(
    r"the rank $\operatorname{rank}(A)$",
    engine="pdflatex",
    timeout=20,
)
```

## Engines and converter

Built-in engine names are `pdflatex`, `xelatex`, and `lualatex`; the
built-in converter is `dvisvgm`. Applications may instead supply objects that
implement VecTeX's public `Compiler` and `Converter` protocols; see
[Custom components](#custom-components).

## Built-in pipeline

The bundled pathway compiles each source page to PDF and converts it with
`dvisvgm`, which reads PDF through MuPDF's `mutool` or a Ghostscript older than
10.01. With a newer Ghostscript and no `mutool`, dvisvgm exits with status 252
and the render raises `ConversionError`; install `mutool` (`mupdf-tools` on
Debian and Ubuntu). It is the only built-in converter pathway; applications
that need a different intermediate format or SVG converter can provide their
own [components](#custom-components).

For inline or prose TeX bodies, VecTeX derives `fragment.baseline` from the
measured height and depth of the typeset box. Display and other vertical bodies
cannot be measured in that box and therefore have no baseline unless the caller
supplies `baseline=` explicitly ([Fragments](fragments.md) gives its units).
Under a document class other than `standalone`, no body is measured, inline
ones included.

To make executable locations explicit, pass a mapping keyed by the component
name:

```python
fragment = vectex.render(
    "$x+y$",
    executable_overrides={
        "pdflatex": "/opt/texlive/bin/pdflatex",
        "dvisvgm": "/opt/texlive/bin/dvisvgm",
    },
    compiler_args=("--synctex=0",),
    converter_args=("--precision=6",),
)
```

Arguments are sequences, never shell command strings. VecTeX does not invoke a
shell. `timeout` (30 seconds by default) limits each external process
separately, TeX and then dvisvgm, and is part of neither the cache key nor the
ids. A failed command or timeout raises a structured `CompilationError` or
`ConversionError` containing the command context: `argv`, `returncode`,
`stdout`, `stderr`, and `timed_out`. [Errors](#errors) lists every exception.

The message of a TeX failure leaves out the banner and package list and leads
with the first TeX error and the context TeX prints for it. When the error lies
in one source of a batch, the message names it:

```text
compilation failed: process exited with status 1
TeX error in source 2 of 3, '$\\foo$': Undefined control sequence.
<recently read> \foo
l.28 \vectexmeasure{1}$\foo
                           $\vectexmeasured
```

The `l.` lines show the document VecTeX built, so a label appears between
`\vectexmeasure{n}` and `\vectexmeasured`. The full log is the exception's
`stdout`.

The CLI has the corresponding repeatable `--executable NAME=PATH` option:

```console
vectex '$E = mc^2$' \
  --executable pdflatex=/opt/texlive/bin/pdflatex \
  --executable dvisvgm=/opt/texlive/bin/dvisvgm
```

For source that is inconvenient to quote at a shell, pass a UTF-8 file or read
standard input explicitly with `-`:

```console
vectex --input equation.tex --as-doc -o equation.svg
printf '%s\n' '$E = mc^2$' | vectex - --as-doc > einstein.svg
```

`--preamble-file preamble.tex` is the file-backed alternative to `--preamble`.
VecTeX reads its UTF-8 content and records the absolute path in the fragment's
TexText compatibility metadata. Either form must provide a complete preamble
containing `\documentclass`.

For ordinary LaTeX packages, use package names instead of constructing a whole
preamble:

```python
label = vectex.render(r"$\bm{n}$", extra_packages=("bm", "siunitx"))
```

The CLI equivalent is repeatable:

```console
vectex '$\bm{n}$' --extra-package bm --extra-package siunitx
```

Package entries accept names only and generate `\usepackage{NAME}`. Use a
complete `preamble` or `--preamble-file` when package options, a different
document class, or other declarations are needed. The complete-preamble and
`extra_packages` paths are mutually exclusive.

## TeX input

TeX source is always a literal document body, the same convention TexText uses.
Write a label the way it would be written in a paper:

```python
label = vectex.render(r"$\omega_c$")
heading = vectex.render(r"\[\sum_i x_i\]")
```

`$...$` marks inline mathematics and `\[...\]` marks display mathematics.
Prefer `\[...\]` to the plain-TeX `$$...$$` spelling. The default preamble
loads `amsmath`, so complete display environments can be used directly and
inner environments can be given their normal TeX context; a custom `preamble`
must load `amsmath` itself:

```python
aligned = vectex.render(r"\[\begin{aligned}a &= b \\ c &= d\end{aligned}\]")
equations = vectex.render(r"\begin{align*}a &= b \\ c &= d\end{align*}")
```

TeX comments are preserved in the editable source, including a trailing `%`
comment. Comment contents do not determine whether the body is measured as
inline mathematics or cropped as an environment.

Inline and prose bodies are measured in place rather than passed to a macro as
an argument, so commands that change catcodes, such as `\verb|a_b|` or
`\url{https://example.org/a%20b}`, work in a label.

A `\\` in a prose or inline label breaks it into rows, as it would a paragraph:
`r"qubit\\frequency $f_{01}$"` renders two lines centered on the wider. Rows are
a `\baselineskip` apart, and `\\[6pt]` adds space as in LaTeX. The fragment's
baseline is the first row's, so a two-line label aligns with one-line labels
by its first line. Only a break outside mathematics and braces makes rows: in
`$\begin{aligned}...\end{aligned}$`, `\shortstack{a\\b}`, or a `tabular`, it
keeps its usual meaning, and those remain the way to align rows differently.
Literal arguments of `\verb` (including `\verb*`), `\url`, `\path`, and
`\nolinkurl` are left intact: `r"\verb|a\\b|\\next"` prints the backslashes
on the first line and `next` on the second. Formatting declarations such as
`\bfseries` and `\color{red}` continue across breaks until their TeX group ends.
VecTeX loads the standard `varwidth` package for these multiline labels, so
TeX typesets the rows as one paragraph and centers them at their natural width.

Adjacent display blocks such as `\[a\]\[b\]` render as one cropped stack.
Each row uses display-style mathematics and is centered within the widest row;
the gap between row boxes is the document's `\abovedisplayskip`. Both `\[...\]`
and `$$...$$` work, including mixed sequences and intervening comments. A single
display is typeset in display style and cropped to its width. Displays, single
or stacked, have no measured baseline. Use `align*` for alignment points, or
`render_many()` for separate fragments.
This framing applies to a whole sequence of display blocks; bodies that mix
prose and displays are passed through to TeX.

The default preamble loads the `standalone` class and `amsmath`. A nonempty
`preamble` replaces it entirely and must contain `\documentclass`. With
`standalone`, VecTeX adds the `preview` package and crops every page tightly to
what TeX typesets, so a `border=` class option has no effect. Any other class,
such as `preamble=r"\documentclass{article}"`, produces full pages, and then no
fragment has a measured baseline.

`size_pt=7` scales the fragment by 7 over the class's nominal size: 10 pt, or
the size a `\documentclass` option such as `11pt` names. It is a geometric
scale, not a TeX font size: TeX still typesets at the class size, so TikZ
lengths and line widths shrink along with the text. `scale=0.7` gives the
factor directly. The two are alternatives, as are `preamble` and
`extra_packages`.

## TikZ pictures

A `tikzpicture` is an ordinary document body, so it renders like any other
source. Simple pictures need only the package:

```python
arrow = vectex.render(
    r"\begin{tikzpicture}\draw[->] (0,0) -- (2,1);\end{tikzpicture}",
    extra_packages=["tikz"],
)
```

`extra_packages` emits `\usepackage` lines and nothing else, so anything that
needs `\usetikzlibrary`, `\pgfplotsset`, or package options requires a complete
`preamble` — which replaces the default and must contain `\documentclass`:

```python
PREAMBLE = r"""\documentclass{standalone}
\usepackage{tikz}
\usepackage{amsmath}
\usetikzlibrary{arrows.meta}"""
```

A worked example lives in
[`examples/bloch_sphere.py`](https://github.com/maiani/vectex/blob/main/examples/bloch_sphere.py):
a Bloch sphere with axes, a state vector, angle arcs, and Dirac-notation
labels, rendered to one cropped fragment of about 163 x 206 pt. Run it during
development, and pass `--theta` and `--phi` to move the state:

```console
uv run python examples/bloch_sphere.py --theta 50 --phi 40
```

The examples are executable documentation: `tests/test_examples.py` runs each
of them whenever the real-tool tests are enabled, so an example that stops
working fails the suite rather than rotting in the repository.

### Shadings are not converted

`dvisvgm` does not translate PDF shadings in its native PDF mode, so `\shade`,
`ball color`, and gradient fills can produce a correctly sized fragment
containing no painted geometry. Use flat fills, or build the gradient in the
destination document. Ordinary `\fill` colours, patterns, opacity, and
`pgfplots` axes convert normally.

VecTeX emits `EmptyRenderWarning` when the normalized SVG contains no graphical
elements outside definitions, including on cache hits. The fragment is still
returned, since intentionally blank TeX is valid. The message quotes the source
and the warning is attributed to the line that called `render()` or
`render_many()`, so every empty label in a build is reported, not just the
first. To make this a failure in a figure build:

```python
import warnings
import vectex

warnings.simplefilter("error", vectex.EmptyRenderWarning)
```

Use `"ignore"` instead of `"error"` for intentionally blank renders. This is a
structural check, not a visibility test: it cannot detect a missing shading if
other shapes survive, or evaluate clipping, opacity, and invisible geometry.
It does not add shading support to the converter.

## Batches and persistent cache

`render_many()` typesets the sources as separately cropped pages, with one
compiler process and one dvisvgm process per compilation group; plain strings
all share one group:

```python
labels = vectex.render_many([r"$\omega_c$", r"$E_{\rm zpf}$", "input"])
```

A source may also be a `RenderItem` carrying its own options; those left as
`None` take the batch value. Items that share a compilation -- the same engine,
converter, preamble, extra packages, timeout, process arguments, and executable
overrides -- are compiled together, and an item that differs simply forms its
own group.
Fragments come back in input order:

```python
labels = vectex.render_many(
    [
        vectex.RenderItem(r"$\omega_c$", size_pt=7),
        vectex.RenderItem("altermagnet", size_pt=6),
    ],
    extra_packages=("lmodern",),
)
```

An item's options merge with the batch's by these rules:

- `None` means "take the batch value", so an item cannot clear a batch
  `color`, `baseline`, or `id_prefix`; render it in a call of its own instead.
- Setting either `scale` or `size_pt` on an item replaces the batch pair, so a
  batch `size_pt` and an item `scale` do not collide.
- A batch `id_prefix` gets the suffix `-{index}`, the item's input position,
  when the batch has more than one item: `labels-0-root`, `labels-1-root`. A
  batch of one keeps it as given, `labels-root`. An item's own `id_prefix` is
  used verbatim.

`render()` accepts a `RenderItem` too, so one record can describe a label
whether it is rendered alone or as part of a batch. `unique_ids` describes how
a call is executed rather than what it produces, and stays on the call.

VecTeX keeps each TeX run on disk, so a later process returns the same
fragments without running TeX. The cache is on by default, in the platform
cache folder: `~/.cache/vectex` on Linux, `~/Library/Caches/vectex` on macOS,
and `%LOCALAPPDATA%\vectex` on Windows. `SVG_CACHE_DIR` names another folder,
whose `vectex/` subfolder then holds the records, and `SVG_CACHE_DIR=off`
turns the cache off. VecView reads the same variable.

`vectex.render_cache()` sets the cache for a block of code:

```python
with vectex.render_cache("refresh"):
    labels = vectex.render_many([r"$x$", r"$y$"])  # afresh, records replaced
with vectex.render_cache("off"):
    stamp = vectex.render(r"\today")  # neither read nor stored
with vectex.render_cache(cache_dir=".cache"):
    labels = vectex.render_many([r"$x$", r"$y$"])
```

With `SVG_CACHE_DIR=off`, a block caches only if it names its own `cache_dir`,
so the variable reliably turns caching off for tests and benchmarks. `"use"`,
the default mode, reuses records and stores misses. `"refresh"` renders afresh
and replaces the records. `"off"` neither reads nor writes. A block without
`cache_dir` keeps the enclosing directory, and leaving a block restores the
enclosing settings. Beyond 256 MiB, the least recently used records are removed.

Each record holds the ordered fragments of one TeX run, metrics included,
because definitions and counters carry between its pages. It is reused only
while everything that shaped it is unchanged:

- the sources and render options;
- VecTeX's own code, by a digest of its installed files, so a checkout of
  unreleased work is keyed by what it contains;
- the TeX engine, dvisvgm, and mutool, by a digest of each executable and
  its version report, and the environment variables the converter reads;
- every file the TeX run read, by digest: packages, fonts, the format, and
  your own macro files;
- what TeX could find besides: the `ls-R` databases of the installed trees,
  and the listings of personal trees such as `~/texmf` and of directories
  named by TeX variables such as `TEXINPUTS`. A new file that would shadow a
  package, or an optional file a package looks for, renders afresh too;
- with XeTeX and LuaTeX, the system fonts that `fc-list` reports, since those
  engines do not record the fonts they load.

Without `kpsewhich` to describe its trees, or `fc-list` for XeTeX and LuaTeX,
the built-in compiler renders without the cache. So do random IDs
(`unique_ids=True`) and custom components without an identity. Output that
depends on the date or time, such as `\today`, is not keyed: render it with
the cache off. A cold build, a cache hit, and a refresh give the same fragment
IDs. An unwritable cache emits `CacheWarning` and returns the rendered
fragments.

The CLI has the same controls:

```console
vectex '$E = mc^2$' --cache-dir .vectex-cache
vectex '$E = mc^2$' --refresh
vectex '$E = mc^2$' --no-cache   # even with SVG_CACHE_DIR set
```

## Custom components

An object passed as `engine=` or `converter=` replaces the built-in component.
A compiler has a `name` and `compile(request)`, which takes a `CompileRequest`
and returns a `CompilationResult`; a converter has a `name` and
`convert(request)`, which takes a `ConvertRequest` and returns a
`ConversionResult` naming the SVG file it wrote. A compilation group of more
than one item, in `render_many()`, also needs:

- `compile_many(requests)`, returning one `CompilationResult` for the whole
  group, with `page_count` set to the number of requests and, where the
  compiler measures them, `baseline_ratios`: for each page, the baseline's
  distance from the top as a fraction of the page height, or `None`;
- `convert_many(request)`, returning one `ConversionResult` per page, in page
  order.

An empty `CompileRequest.preamble` means the caller passed none, and the
component should use its own default. `request.executable` is the
`executable_overrides` entry keyed by the component's `name`, or `None`. A
converter may set `data-baseline` on the root `<svg>` of its output, as a
distance below the top of the view box in its user units; it takes precedence
over `baseline_ratios`, and a caller's `baseline=` over both.

TexText knows only the built-in engine names, so a compiler with any other name
needs `textext_compatible=False`. Custom components can also use the cache if
each provides a no-argument `identity()` method returning a nonempty string.
Named built-in components and identified custom objects may be mixed. The
identity must uniquely identify the implementation, its version, and all
output-affecting configuration not already passed as render options, including
any external tool versions it relies on. It must be stable across instances and
processes, and must change when that implementation or configuration changes.
Components without an identity method render afresh. An invalid return value
raises `ConfigurationError` when caching is enabled.

This compiler wraps the built-in one to supply a house preamble wherever the
caller passes none, and identifies itself by that preamble and the `pdflatex`
version:

```python
import dataclasses
import subprocess
from collections.abc import Sequence

import vectex

HOUSE_PREAMBLE = r"""\documentclass{standalone}
\usepackage{amsmath}
\usepackage{bm}"""


class HouseCompiler:
    name = "house-pdflatex"

    def __init__(self) -> None:
        self._tex = vectex.TeXCompiler("pdflatex")
        version = subprocess.run(
            ["pdflatex", "--version"], capture_output=True, text=True, check=True
        ).stdout.splitlines()[0]
        self._identity = f"house-pdflatex 1|{version}|{HOUSE_PREAMBLE}"

    def compile(self, request: vectex.CompileRequest) -> vectex.CompilationResult:
        return self.compile_many([request])

    def compile_many(
        self, requests: Sequence[vectex.CompileRequest]
    ) -> vectex.CompilationResult:
        return self._tex.compile_many(
            [
                dataclasses.replace(r, preamble=r.preamble or HOUSE_PREAMBLE)
                for r in requests
            ]
        )

    def identity(self) -> str:
        return self._identity


house = HouseCompiler()
label = vectex.render(r"$\bm{n}$", engine=house, textext_compatible=False)
labels = vectex.render_many(
    [r"$\bm{k}$", r"$\bm{q}$"],
    engine=house,
    textext_compatible=False,
)
```

## TexText compatibility

TexText-compatible attributes are emitted by default. Keep the outer group
intact when inserting the result into an SVG, and select that whole group before
editing in TexText. Pass `textext_compatible=False` to omit these attributes.

`preamble` stores preamble content in VecTeX metadata. If a TexText edit must
reuse a shared preamble file, also provide `textext_preamble_file` with a path
that will be available on the editing machine.

`textext_alignment`, `"middle center"` by default, is written to
`textext:alignment` as given; VecTeX checks only that it is nonempty. TexText's
own values run from `"top left"` to `"bottom right"`.

VecTeX tests the TexText metadata and detection contract. A complete
Inkscape/TexText GUI round trip remains an optional system-level integration
check rather than a library requirement.

## Trust boundary

LaTeX is not a sandbox. VecTeX disables TeX shell escape for its
built-in TeX engines, but TeX source may still read files or consume
resources according to compiler capabilities. Use an OS or container sandbox
when processing untrusted input.

The SVG normalizer rejects scripts, event handlers, external resources,
animation, document stylesheets and `class` attributes, unresolved references,
and other unsafe or non-portable constructs.
CSS escapes and comments in styles or resource-bearing presentation attributes
are unsupported and rejected, as is `xml:base`. References are checked before
unused definitions are removed. Viewports and scaled geometry must be finite,
and an explicit `id_prefix` must be a valid id prefix, as
[Fragments](fragments.md#portability) describes.

## Checking the environment

Whether a render works depends on more than Python: the TeX installation, its
packages and fonts, and dvisvgm with something to read PDF through.
`check_environment` reports all of that, and proves it with a test render:

```python
report = vectex.check_environment()
print(report)  # the table that `vectex --check` prints
report.ok  # whether the test render succeeded
report.engine, report.converter  # Tool(name, path, version); path None if not found
report.pdf_readers  # {"mutool": "1.27.0", "Ghostscript": "10.06.0"}
```

It takes `render`'s `engine`, `preamble`, `extra_packages`,
`executable_overrides`, and `timeout`, and a source to render in place of its
own formula, so it checks the configuration a project actually uses; the test
render bypasses the cache. A failed render is reported in `render_error`, with
the TeX diagnostic, and not raised; an invalid option still raises
`ConfigurationError`. `report.as_dict()` is plain, JSON-ready data: recorded
beside a figure, it says which TeX produced it, since a regenerated figure can
differ when the installation does.

On the command line, `vectex --check` prints the report and exits with status 1
when the test render fails, so a build can stop early. Give it a source and
options to check those:

```bash
vectex --check '$\bm{x}$' --extra-package bm
```

## Errors

Every VecTeX error derives from `VectexError`, so `except vectex.VectexError`
catches them all:

| Exception | Also a | Raised when |
| --- | --- | --- |
| `ConfigurationError` | `ValueError` | an option is invalid, or a custom component does not follow the protocol |
| `MissingExecutableError` | `FileNotFoundError` | a compiler or converter executable cannot be found |
| `CompilationError` | | TeX exits nonzero, times out, or writes no PDF |
| `ConversionError` | | dvisvgm exits nonzero, times out, or writes no SVG |
| `InvalidSVGError` | `ValueError` | the normalizer cannot use the converter's SVG: for example, it does not parse, has no usable viewport, or has a duplicate id or an unresolved reference |
| `UnsafeSVGError` | `ValueError` | the normalizer finds unsafe content in the converter's SVG: for example, a script, a stylesheet or `class` attribute, or an external reference |
| `UnsupportedBackendError` | `ImportError` | `to_svg_py()` or `to_drawsvg()` is called without its extra installed |

`MissingExecutableError` is neither a `CompilationError` nor a
`ConversionError`, so catching those misses it; its `tool` and `executable` name
what was looked for. `CompilationError` and `ConversionError` carry `argv`,
`returncode` (`None` after a timeout or a missing output file), `stdout`,
`stderr`, `timed_out`, and `stage`, which is `"compilation"` or `"conversion"`.

Two warnings report what went wrong without failing the render, and the
fragments are still returned: `EmptyRenderWarning` when nothing visible was
drawn (see [Shadings are not converted](#shadings-are-not-converted)), and
`CacheWarning` when the disk cache could not be written. Both point at the
line that called VecTeX. The `vectex` command prints them as `Warning:` lines,
and exits with status 2 for a `ConfigurationError` and status 1 for any other
VecTeX error.
