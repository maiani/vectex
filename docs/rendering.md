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
implement Vectex's public `Compiler` and `Converter` protocols.

## Built-in pipeline

The bundled pathway compiles each source page to PDF and converts it with
`dvisvgm`, which reads PDF through MuPDF's `mutool` or a Ghostscript older than
10.01. With a newer Ghostscript and no `mutool`, dvisvgm exits with status 252
and the render raises `ConversionError`; install `mutool` (`mupdf-tools` on
Debian and Ubuntu). It is the only built-in converter pathway; applications that need a
different intermediate format or SVG converter can provide their own
`Compiler` and `Converter` implementations.

For inline or prose TeX bodies, VecTeX derives `fragment.baseline` from the
measured height and depth of the typeset box. Display and other vertical bodies
cannot be measured in that box and therefore have no baseline unless the caller
supplies `baseline=` explicitly.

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
shell. A failed command or timeout raises a structured `CompilationError` or
`ConversionError` containing the command context: `argv`, `returncode`,
`stdout`, `stderr`, and `timed_out`.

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
Prefer `\[...\]` to the plain-TeX `$$...$$` spelling. `amsmath` is loaded
automatically, so complete display environments can be used directly and inner
environments can be given their normal TeX context:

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

Adjacent display blocks such as `\[a\]\[b\]` render as one cropped stack.
Each row uses display-style mathematics and is centered within the widest row;
the gap between row boxes is the document's `\abovedisplayskip`. Both `\[...\]`
and `$$...$$` work, including mixed sequences and intervening comments. A single
display retains its existing framing. Display stacks have no measured baseline.
Use `align*` for alignment points, or `render_many()` for separate fragments.
This framing applies to a whole sequence of display blocks; bodies that mix
prose and displays are passed through to TeX.

By default, TeX uses a zero-border `standalone` document cropped to the content
and loads `amsmath`. A nonempty `preamble` replaces the entire default and must
contain `\documentclass`; `preamble=r"\documentclass{article}"` therefore
produces a full page intentionally. Use `size_pt=7` for a semantic font size or
`scale=0.7` for direct geometric scaling. They are alternatives, as are
`preamble` and `extra_packages`.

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
PREAMBLE = r"""\documentclass[border=2pt]{standalone}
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

`dvisvgm` does not translate PDF shadings in its native PDF mode, so
`\shade`, `ball color`, and gradient fills can produce a correctly sized fragment
containing no painted geometry. Use flat fills, or
build the gradient in the destination document. Ordinary `\fill` colours,
patterns, opacity, and `pgfplots` axes convert normally.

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

`render_many()` typesets all requested sources as separately cropped pages in
one compiler process and converts them in one dvisvgm process:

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

`render()` accepts a `RenderItem` too, so one record can describe a label
whether it is rendered alone or as part of a batch. `cache_dir`, `refresh`, and
`unique_ids` describe how a call is executed rather than what it produces, and
stay on the call.

Enable the opt-in disk cache with `cache_dir=".cache"` or the
`VECTEX_CACHE_DIR` environment variable. A second process can reuse a valid
entry without compiling or converting again; executable version probes still
run once per process. Records are checksummed and
atomically replaced; corrupt or partial records become cache misses.

Cache keys cover the source, the options, and the identity of the installed
tools: built-in components report the resolved path and reported version of
their executable, so records compiled before a TeX or dvisvgm upgrade are not
served afterwards. Custom compiler and converter objects can also use the cache
if each provides a no-argument `identity()` method returning a nonempty string.
Named built-in components and identified custom objects may be mixed.
The identity must uniquely identify the implementation, its version, and all
output-affecting configuration not already passed as render options, including
any external tool versions it relies on. It must be stable across instances and
processes, and must change when that implementation or configuration changes:

```python
class MyCompiler:
    # name and compile(request) implement the Compiler protocol.
    def identity(self) -> str:
        return "my-project-compiler:v2;template=paper-2026"
```

Missing identity methods or non-string/empty results raise `ConfigurationError`
before compilation when caching is enabled. With caching disabled, the original
compiler and converter protocols suffice. Custom batch rendering still requires
`compile_many()` and `convert_many()` on the respective components.

Enabling the cache, taking a cache hit, or refreshing a record leaves the SVG
IDs and serialization unchanged for the same rendering inputs and tool output.
Pass `refresh=True` to recompile and replace one record without discarding the
rest, or call `vectex.clear_cache(".cache")` to remove all versioned VecTeX
entries.

The CLI exposes the same render-cache controls:

```console
vectex '$E = mc^2$' --cache-dir .vectex-cache
vectex '$E = mc^2$' --cache-dir .vectex-cache --refresh
```

## TexText compatibility

TexText-compatible attributes are emitted by default. Keep the outer group
intact when inserting the result into an SVG, and select that whole group before
editing in TexText. Pass `textext_compatible=False` to omit these attributes.

`preamble` stores preamble content in VecTeX metadata. If a TexText edit must
reuse a shared preamble file, also provide `textext_preamble_file` with a path
that will be available on the editing machine.

VecTeX tests the TexText metadata and detection contract. A complete
Inkscape/TexText GUI round trip remains an optional system-level integration
check rather than a library requirement.

## Trust boundary

LaTeX is not a sandbox. VecTeX disables TeX shell escape for its
built-in TeX engines, but trusted source may still read files or consume
resources according to compiler capabilities. Use an OS or container sandbox
when processing untrusted input.

The SVG normalizer rejects scripts, event handlers, external resources,
animation, document stylesheets, unresolved references, and other unsafe or
non-portable constructs.
CSS escapes and comments in styles or resource-bearing presentation attributes
are unsupported and rejected, as is `xml:base`. References are checked before
unused definitions are removed. Viewports and scaled geometry must be finite,
and an explicit `id_prefix` must be nonempty.
