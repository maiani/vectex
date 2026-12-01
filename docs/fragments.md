# Fragments

`vectex.render()` returns an immutable `VectexFragment`. It preserves a
canonical normalized SVG serialization while providing safe copies for callers.

```python
fragment = vectex.render(r"$\int_0^1 x\,dx$")

svg_text = fragment.to_svg()
group = fragment.to_lxml()
metadata = fragment.metadata
```

The public fields are `source`, `engine`, `converter`, `scale`, `width`,
`height`, `view_box`, and `baseline`. For box-compatible inline and prose TeX,
the baseline is derived from measured height and depth; it is expressed
downward from the fragment's top edge and scales with the fragment. A label
broken into rows by `\\` is measured by its first row. Display and
other vertical TeX bodies, and every body under a document class other than
`standalone`, have `baseline=None` unless the caller supplies one explicitly.

A caller's `baseline=` replaces any measured baseline. It is in PDF points
below the top of the cropped box at scale 1, and is multiplied by the effective
scale like the rest of the geometry:

```python
fragment = vectex.render("$x$", size_pt=20, baseline=5)
fragment.baseline  # 10.0: 5 pt at scale 2
```

It must be a finite number but is not checked against the box, so a value
outside it is kept as given.

## Placing a fragment

`width`, `height`, and the optional `baseline` are the whole placement
interface. The fragment origin is its cropped top-left corner. Dimensions are
in PDF points (72 per inch, written `bp` in TeX). A one-inch TeX rule thus has
`width == 72` and `width_px == 96`. The `width_px`, `height_px`, and
`baseline_px` properties give the lengths used by svg.py and drawsvg documents.

Those two wrappers can also place the label for you. `x` and `y`, in the
wrapper's unit, are where one point of its box goes: `anchor` names it across
(`"start"`, `"middle"`, `"end"`) and `valign` down (`"top"`, `"middle"`,
`"bottom"`, `"baseline"`). By default the top-left corner goes to the origin:

```python
label = vectex.render(r"$E = mc^2$", size_pt=9)
drawing.append(label.to_drawsvg(x=40, y=120, anchor="middle", valign="baseline"))
svg_py_elements.append(label.to_svg_py(x=40, y=120, valign="baseline"))
```

`valign="baseline"` needs a measured baseline and raises `ConfigurationError`
for a fragment without one, such as display maths; pass `baseline=` when
rendering it, or align it by its box. Placement is one translation on the
wrapper, so the canonical group inside is unchanged.

Prefer baseline alignment when labels must read as one line: a word with a
descender aligned by the bottom of its box sits optically higher than a word
without one, because the box, not the type, is what got aligned.

## Integration boundary

VecTeX creates a normalized fragment and reports its geometry, and its wrappers
can offset the label by that geometry. The caller owns insertion into a
destination document, layout, replacement, GUI behavior, and Inkscape
selection management. The returned outer group should remain
intact when TexText compatibility is needed.

## Serialization and copies

`to_svg()` returns the deterministic canonical serialization. `to_lxml()`
parses and returns a fresh, mutable `lxml` group every time, so appending or
editing the returned element cannot change the original fragment.
`to_svg_document()` wraps the group in a complete standalone SVG document (an
XML header and an `<svg>` root whose `width` and `height` are in pt and whose
`viewBox` spans the fragment) that can be opened or served directly, and
`write_svg_document(path)` writes that same document to a file; neither needs
an object-model backend.

The same two forms are available from the command line: `vectex '$E = mc^2$'`
prints the fragment, while `vectex '$E = mc^2$' --as-doc` prints a standalone
document. `-o PATH` writes the selected form to a file, so
`vectex '$E = mc^2$' --as-doc -o einstein.svg` writes a standalone document
and `vectex '$E = mc^2$' -o label.svg` writes the fragment.
Use `--input PATH` for UTF-8 source files or the positional `-` to read source
from standard input.

When their optional dependencies are installed, `to_svg_py()` and
`to_drawsvg()` return insertable wrappers for `svg.py` and `drawsvg`. Both
documents measure in CSS px, so by default the wrappers scale the label from PDF
points to px (96/72). The placed label is `width_px` by `height_px`.
`unit="pt"` gives the canonical group unscaled. Two
`svg.py` wrappers are equal exactly when they hold the same markup, so a
document built from them compares and deduplicates as plain `svg.py` would.

## Portability

VecTeX copies only the definitions required by visible SVG content, in the
order that content first uses them whatever order the converter wrote, and
rewrites local IDs and references to one prefix: the outer group is
`<prefix>-root`, the group inside it `<prefix>-viewport`, and every other id
`<prefix>-0`, `<prefix>-1`, … in document order.

Without `id_prefix`, the prefix is `vx` and twelve hex digits hashed from the
inputs that shape the output: the source, `preamble` or `extra_packages`, the
engine and converter names, `compiler_args` and `converter_args`, `scale` or
`size_pt`, `baseline`, `color`, and the TexText options. The timeout,
executable overrides, cache settings, and installed tools do not enter it;
overrides and tool identity only decide whether a cached record is reused.
Identical calls therefore serialize identically.

An explicit `id_prefix` starts with a letter or underscore and continues with
letters, digits, `_`, `.`, or `-` (`^[A-Za-z_][A-Za-z0-9_.-]*$`); anything else
raises `ConfigurationError`. `id_prefix="einstein"` produces
`id="einstein-root"`, and the CLI accepts the same value through
`--id-prefix einstein`. In a `render_many` batch of more than one item, a batch
prefix gets an input-position suffix
([Rendering](rendering.md#batches-and-persistent-cache) has the rules).

Ids must be unique within a document, so a render inserted more than once into
one SVG needs a different prefix for each copy. Use `with_id_prefix()` on an
already rendered fragment, including one returned from the disk cache:

```python
energy_a = vectex.render(r"$E = mc^2$", id_prefix="energy-a")
energy_b = energy_a.with_id_prefix("energy-b")
```

The two groups are `energy-a-root` and `energy-b-root`. Each refers to its own
glyphs and paint definitions. The method accepts the same explicit prefixes as
`render()` and preserves the geometry, source, and TexText edit attributes.

At render time, `unique_ids=True` draws a random prefix, so the
output changes on every run and a build is no longer byte-identical; it cannot
be combined with `id_prefix` or with a disk cache, including one enabled
through `VECTEX_CACHE_DIR`, and either raises `ConfigurationError`; pass
`cache_dir=False` with it to turn such a cache off for the call.

## Colour

TeX draws in black by default, and VecTeX makes that black follow the CSS
colour instead: the outer group's fill and every default-black fill and stroke
are `currentColor`. A label is therefore black wherever nothing sets a colour,
and takes the `color` of the element it is placed in -- glyphs and rules alike,
so a fraction bar or a radical's rule recolours with the symbols around it:

```python
purple = vectex.render(r"$\frac{\mu}{2}$", color="#7a1fa2")  # baked in
plain = vectex.render(r"$\frac{\mu}{2}$")  # follows where it is placed:
# <g color="#7a1fa2"> ... plain ... </g>
```

`color=` takes one CSS colour and sets it on the outer group, so the fragment
carries it everywhere it goes; `RenderItem(color=...)` colours one label of a
batch, and the CLI takes `--color`. Colour does not affect compilation, so a
batch of labels in different colours is still one TeX run.

Parts coloured in the TeX source keep their colour: with
`extra_packages=("xcolor",)`, `\color{red}` or `\textcolor[HTML]{1F5FA8}{...}`
paints exactly what it covers, rules included, and the rest follows the label's
colour. An explicit black, such as `\textcolor{black}{...}`, cannot be told
apart from TeX's default and follows the label's colour too; a near-black such
as `\textcolor[HTML]{010101}{...}` stays as written. Set colour with `color`,
not `fill`: the label's own `currentColor` fill takes precedence over a `fill`
on the group around it.

## Metadata

The outer group's first child is a `<metadata>` element holding one record in
the namespace `https://vectex.dev/ns/metadata/1` (`vectex.VECTEX_NS`). For
`vectex.render("$x$")` it reads, indented here:

```xml
<metadata>
  <vectex:fragment baseline="4.28900384067024" converter="dvisvgm"
      engine="pdflatex" height="4.29" scale="1" version="1"
      viewBox="0 0 5.694 4.29" width="5.694">
    <vectex:source>$x$</vectex:source>
    <vectex:options>
      <vectex:compiler encoding="json">{"args":[],"extra_packages":[],"preamble":"","size_pt":null}</vectex:compiler>
      <vectex:converter encoding="json">{"args":[]}</vectex:converter>
    </vectex:options>
  </vectex:fragment>
</metadata>
```

`version` is the format version, `vectex.METADATA_VERSION`, and `baseline` is
present only when the fragment has one. The compiler options record the
compiler arguments, the extra packages, the `preamble` as passed (empty for the
default), and `size_pt`; the converter options record the converter arguments.
`fragment.metadata` returns the same record as a new dictionary with the keys
`version`, `source`, `engine`, `converter`, `scale`, `width`, `height`,
`view_box`, `baseline` (`None` when absent), `compiler_options`, and
`converter_options`.

`color`, `id_prefix`, `timeout`, the TexText options, and executable overrides
are not recorded. The record supplements the TexText-compatible attributes on
the outer group rather than replacing them.

TexText can preserve only a preamble *file path* in its compatibility
attributes. VecTeX preserves the actual `preamble` content in its own metadata;
pass `textext_preamble_file` as well when later TexText editing must load those
same packages or definitions.
