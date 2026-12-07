# Changelog

All notable changes to this project are documented in this file.

The format is based on
[Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Planned version: 1.0.0 (stable).

### Added

- The disk cache is on by default, in the platform cache folder
  (`~/.cache/vectex` on Linux). `SVG_CACHE_DIR` moves it or, set to `off`,
  turns it off; VecView reads the same variable. `render_cache("use" |
  "refresh" | "off", cache_dir=...)` sets it for a block of code, and the
  CLI's `--cache-dir`, `--refresh`, and `--no-cache` for one command.

- `fragment.with_id_prefix("panel-b-energy")` gives a rendered label its own
  IDs for another placement in the same SVG. It updates references to glyphs,
  clips, and paint definitions without another TeX run.

- `check_environment()` and `vectex --check` report the TeX engine and dvisvgm
  a render would use, with their paths and versions and what dvisvgm reads PDF
  through, then prove it with a test render using the given engine, preamble,
  and packages. A failure comes back with its TeX diagnostic; on the command
  line it exits with status 1. `report.as_dict()` is JSON-ready, to record as
  provenance beside a figure.

- Python 3.15 is supported. Linux CI tests the supported range at its ends,
  now 3.12 and 3.15; macOS and Windows stay on 3.14.

### Changed

- A cache record holds a whole TeX run, since its pages share definitions
  and counters. It is reused only while every file the run read, and
  what TeX could find in its search trees, are unchanged, so an edited macro
  file, an updated package, or a new file that would shadow one renders
  afresh. With XeTeX and LuaTeX, the system fonts count too. VecTeX is
  identified by a digest of its installed files and each tool by a digest of
  its executable, so unreleased code and a reinstalled tool are keyed by what
  they are, not by a version number.
- Records go in a `vectex/` folder of the cache directory, and the least
  recently used are removed beyond 256 MiB.
- `unique_ids=True` and custom components without `identity()` render
  without the cache instead of raising `ConfigurationError`.
- The `examples` extra asks for CairoSVG 2.8, which no longer cuts `--png`
  output a pixel short of the requested size.

### Removed

- `cache_dir=` and `refresh=` on `render()` and `render_many()`,
  `clear_cache()`, and the `VECTEX_CACHE_DIR` variable. Use `render_cache()`
  and `SVG_CACHE_DIR`; to clear the cache, delete its folder.

## [0.5.0] - 2026-11-09

### Added

- `cache_dir=False`, and `--no-cache` on the command line, turn the disk cache
  off for one call even when `VECTEX_CACHE_DIR` is set, so such a call can use
  `unique_ids=True` or an unidentified custom component.
- A `\\` in a prose label, outside mathematics and braces, breaks it into rows
  centered on the widest, a `\baselineskip` apart, with `\\[6pt]` adding
  space as in LaTeX. The fragment's baseline is the first row's, so a
  two-line label aligns with one-line neighbours by its first line. Before, TeX
  dropped the break and ran the lines together.
- `EmptyRenderWarning` reports normalized SVGs with no graphical elements
  outside definitions, including cached renders. It flags shading-only drawings
  dropped by dvisvgm; callers can promote it to an error or suppress it for
  intentionally blank content. It does not detect partial rendering loss. The
  message names the source and the warning points at the calling line, so
  each empty label in a figure build is reported, not just the first.
- Custom compiler and converter objects can use the disk cache by providing
  `identity() -> str`, a stable, nonempty implementation/configuration identity.
  Invalid or missing identities are rejected before compilation when caching
  is enabled; uncached custom components need no new methods.

### Changed

- Default ids no longer depend on `executable_overrides`: where a tool is
  installed is not part of the output, so a machine with overrides and one
  without produce the same bytes. Overrides still invalidate cache records.
  Fragments rendered with overrides get new ids; all others keep the ids 0.4
  gave them. Cache records are recompiled once.
- A TeX failure's message leads with the TeX error and its context instead of
  the whole log, and in a batch names the failing source, as in
  `TeX error in source 2 of 3, '$\\foo$': Undefined control sequence.` The full
  log is still the exception's `stdout`. TeX now receives its input as a path
  relative to the working directory, which keeps error lines short.
- The CLI reports a TeX error, a converter failure, or a missing tool with
  status 1 and no usage text; only an invalid option is reported as one, with
  status 2.

### Fixed

- Prose line breaks preserve literal backslashes, dollar signs, percent signs,
  and braces inside `\verb` and URL commands, while recognizing breaks after
  those arguments. Font and color declarations now continue across rows with
  their normal TeX scope. Multiline labels use the standard `varwidth` package;
  older cached fragments are recompiled once.
- `render_many()` works for batches of ten or more sources. dvisvgm numbers
  such pages `01`, `02`, ..., and VecTeX looked for `1`, `2`, ..., so every
  batch that large failed with `ConversionError`.
- A non-numeric `baseline=` raises `ConfigurationError` instead of `TypeError`.
- A cache that cannot be written, being read-only, full, or not a directory, no
  longer fails the render after TeX and dvisvgm have succeeded. The fragments
  are returned and VecTeX warns once per call with the new `CacheWarning`; the
  `vectex` command prints it, like `EmptyRenderWarning`, as a `Warning:` line.
- The package's Documentation link points to the docs on GitHub; the old
  address returned 404.
- A blank source in a batch is named by its position, a missing executable
  given by path is no longer reported as missing "on PATH", and the CLI help
  says that `--scale` and `--size-pt` are alternatives and that `--timeout`
  applies to each external process.
- `\verb`, and `\url` with a `%` or `#` in it, work in inline and prose labels.
  The measured box read the whole body as a macro argument, which fixes
  catcodes before these commands can change them, so compilation failed.
- Adjacent `\[...\]` and `$$...$$` display blocks now form a cropped stack of
  centered rows instead of being rewritten as one malformed formula. Mixed
  delimiters, comments, and nested math environments are supported.
- Enabling the disk cache no longer changes SVG IDs or serialized output.
  Tool identity still invalidates cache records without entering the output
  namespace. Older records are recompiled once.
- A trailing TeX `%` comment no longer consumes the measurement wrapper's
  closing brace. Comment contents no longer confuse inline/display detection,
  and a leading comment no longer prevents environment cropping.
- Referenced nested SVG definitions retain dependencies used by their enclosing
  group, such as gradient fills.
- Empty ID prefixes raise `ConfigurationError` instead of producing random
  IDs. Non-finite viewport dimensions and overflowing scaled geometry are
  rejected instead of producing invalid SVG.

### Security

- Reject CSS escapes and comments in styles and resource-bearing presentation
  attributes, and reject `xml:base`, which can redirect local references.
- Validate unresolved references even in unused definitions before pruning.

## [0.4.1] - 2026-10-16

### Fixed

- `render_many` could return a different fragment for the same input from one
  process to the next. dvisvgm writes the glyph definitions of a multi-page
  conversion in an order that varies between runs, and ids are numbered in
  document order, so the ids changed with it. Definitions now follow the
  order the label first uses them, whatever order the converter wrote.

## [0.4.0] - 2026-10-08

### Added

- `x`, `y`, `anchor`, and `valign` on `to_svg_py()` and `to_drawsvg()`: the
  wrapper places the label with one point of its box at `(x, y)` -- `anchor`
  across (`start`, `middle`, `end`), `valign` down (`top`, `middle`,
  `bottom`, `baseline`). The defaults keep the top-left corner at the origin,
  and the markup unchanged. Aligning on a baseline the fragment has not
  measured raises `ConfigurationError`.

## [0.3.0] - 2026-10-07

0.2.0 and 0.2.1 were tagged but never published, so on PyPI this release
follows 0.1.0 and also brings everything listed under them.

### Added

- `color=` on `render`, `render_many`, and `RenderItem`, and `--color` on the
  command line: one CSS colour for the whole label, glyphs and rules alike,
  set on the outer group. Parts coloured in the TeX source keep theirs, and a
  batch in several colours is still one compilation.
- `width_px`, `height_px`, and `baseline_px`: the fragment's geometry in CSS
  px, the user unit of svg.py and drawsvg documents.

### Changed

- TeX's default black, in fills and strokes, is now `currentColor`, and the
  outer group's fill is too: a label takes the CSS `color` of where it is
  placed, its fraction bars and radicals included, which used to stay black.
  Recolour with `color`, not `fill`: the label's own fill now takes precedence
  over a `fill` on an enclosing group.
- `to_svg_py()` and `to_drawsvg()` scale the label from TeX points to CSS px by
  default, so it keeps its size in a px document instead of drawing at three
  quarters of it; `unit="pt"` keeps the canonical group.
- The install instructions name MuPDF's `mutool`, which dvisvgm needs to read
  PDF when Ghostscript is 10.01 or newer, as on current Linux distributions.
- Disk cache records written by an earlier version are misses, since the same
  options now produce a different fragment.
- Use ty for type checking in development and CI instead of mypy.

### Fixed

- `render_many` with pdflatex placed every label without depth after the first
  -- `$x$`, `$2\Delta$` -- shifted left by the previous label's width, partly
  outside its own crop. pdfTeX positions the first glyph of a page whose
  baseline lies on the bottom edge from where the previous page's text ended;
  the crop now reaches a thousandth of a point below such a baseline, and the
  baseline stays exact. Fragments from a batch are again identical to
  individual renders.
- `to_svg_py()` wrappers compare by their markup. Each call used to define a
  new wrapper class, so two wrappers of the same fragment were never equal,
  while two wrappers from one class were equal whatever they held.

## [0.2.1] - 2026-10-05

### Changed

- Prose spells the project VecTeX; the distribution, import, and command names
  stay `vectex`. The sibling projects are now FigWorks (formerly FigForge) and
  VecWire (formerly cirquit).

## [0.2.0] - 2026-10-05

### Added

- A `py.typed` marker, so the annotations VecTeX already checks internally now
  reach consumers. Without it every downstream `import vectex` resolved to
  `Any`, silently voiding type checking against this package.
- Continuous integration against a real TeX toolchain. The `integration` job
  installs TeX Live, verifies that `pdflatex`, `xelatex`, `lualatex`, and
  `dvisvgm` are all present — the tests skip themselves when one is missing, so
  an unchecked install would report a green, empty run — and then runs the
  integration suite. It runs on pushes, on releases, and nightly, but not on
  pull requests, where installing TeX would dominate the run.
- Unit tests on macOS and Windows, covering the platform-dependent halves of
  executable lookup and path handling.
- A documented stability policy and platform support matrix in the README and
  the documentation: what the public API is, what may still change before 1.0,
  and which platforms continuous integration actually exercises.
- An `examples/` directory that doubles as an end-to-end test suite.
  `bloch_sphere.py` renders a TikZ Bloch sphere from a full preamble;
  `figure_labels.py` renders a batch of maths labels in one compilation and
  demonstrates the persistent cache. Each exposes a `build()` and an
  `--output-dir`, and `tests/test_examples.py` globs the directory and runs
  every script, so a new example needs no registration and a broken one fails
  the suite. The integration CI job renders them and uploads the pictures as
  build artifacts.
- A TikZ section in the rendering guide and the README, including that
  `extra_packages` cannot express `\usetikzlibrary` and that `dvisvgm`
  silently drops PDF shadings.

### Changed

- **Python 3.12 is now the floor**, raised from 3.11, matching the sibling
  projects. Ruff and mypy target 3.12 accordingly, and `run_process` uses PEP
  695 type-parameter syntax.
- The package is classified `Development Status :: 4 - Beta`, and declares the
  operating systems continuous integration covers.

### Fixed

- `to_svg_document()` declares its `width` and `height` in `pt`. Fragment
  geometry is in TeX points, but the unitless lengths read as CSS px, so any
  consumer honouring the document's size drew labels at 3/4 of their size.
- Surrounding whitespace in a source no longer changes what is rendered. A
  trailing newline — which every triple-quoted Python string has — became a
  paragraph break inside the tight local paragraph used for environment
  bodies, silently producing a full US Letter page instead of a cropped
  fragment; on an inline body it widened the measured box by one space.

## [0.1.0] - 2026-08-30

### Added

- The `vectex` CLI renders a TeX document body to stdout as an SVG `<g>`
  fragment; `--as-doc` selects a standalone SVG document, and `--output PATH`
  writes either selected form to a file. It provides `--help`, `--version`, and
  options for file or standard-input source, inline or file-backed preambles,
  the render cache, engine, size, scale, timeout, ID prefix, and repeatable
  `--executable NAME=PATH` tool overrides.
- `RenderItem` as a single record for everything that shapes a fragment.
  `render()` accepts one, and `render_many()` groups items that share a
  compilation, so a batch keeps one invocation when only sizes differ and
  splits when a preamble, engine, or converter does.
- `VectexFragment.to_svg_document()` and `write_svg_document()` for a
  standalone, backend-free SVG document; `to_svg()` remains the raw `<g>`
  fragment.
- `refresh=True` on `render()` and `render_many()` to recompile and replace one
  cache record without clearing the rest.
- Cache keys that identify the installed tools, so records compiled before a
  TeX or dvisvgm upgrade are not served afterwards. Components may declare an
  `identity()` of their own.
- A placement recipe in the fragments guide covering anchors and baselines.
- MIT licensing for the project and Python distribution.
- User documentation built with Zensical.
- Cropped TeX fragments with measured inline baselines and direct `size_pt`
  sizing.
- Safe package-name convenience through `extra_packages=(...)` and repeatable
  CLI `--extra-package NAME`, without requiring a custom preamble. A nonempty
  `preamble` is the complete preamble, must contain `\documentclass`, and is
  mutually exclusive with `extra_packages`.
- Deterministic SVG namespaces with an opt-in unique-ID mode.
- Checksummed persistent caching and one-process `render_many` batches.
- Inherited label colour for easy styling after insertion.
- Support for Python 3.11 and newer.
- One canonical package version shared by `vectex.__version__`, the CLI, and
  `pyproject.toml` metadata.
- Literal TeX document-body input, as in TexText, using normal delimiters and
  environments without automatic math wrapping.
