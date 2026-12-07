"""High-level rendering API."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from lxml import etree

from . import _cache_policy, cache
from .compiler import (
    Compiler,
    CompileRequest,
    TeXCompiler,
    _resolve_tex_preamble,
    normalize_args,
    tex_base_size,
)
from .converter import Converter, ConvertRequest, DvisvgmConverter, converter_from_name
from .exceptions import CacheWarning, ConfigurationError, _warn
from .fragment import VectexFragment
from .normalizer import Normalizer, _warn_if_empty
from .process import tool_identity

_TEXTEXT_ENGINES = frozenset({"pdflatex", "xelatex", "lualatex"})
_PACKAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


@dataclass(frozen=True)
class RenderItem:
    """One source together with the options that shape its fragment.

    Every option that determines what is produced can be set here. Options left
    as ``None`` take the value passed to :func:`render` or :func:`render_many`.
    ``unique_ids`` describes how a call is executed rather than what it
    produces, and stays on the call itself.

    :func:`render_many` groups items that share a compilation -- the same
    engine, converter, preamble, extra packages, timeout, process arguments and
    executable overrides -- and runs one compiler and converter invocation per group.
    """

    source: str
    engine: str | Compiler | None = None
    converter: str | Converter | None = None
    scale: float | None = None
    size_pt: float | None = None
    timeout: float | None = None
    preamble: str | None = None
    extra_packages: Sequence[str] | None = None
    compiler_args: Sequence[str] | None = None
    converter_args: Sequence[str] | None = None
    executable_overrides: Mapping[str, str] | None = None
    id_prefix: str | None = None
    baseline: float | None = None
    textext_compatible: bool | None = None
    textext_preamble_file: str | None = None
    textext_alignment: str | None = None
    color: str | None = None


@dataclass(frozen=True)
class _Resolved:
    """One item with every option resolved to a concrete value."""

    source: str
    compiler: Compiler
    converter: Converter
    timeout: float
    preamble: str
    preamble_input: str
    extra_packages: tuple[str, ...]
    scale: float
    size_pt: float | None
    baseline: float | None
    id_prefix: str | None
    compiler_args: tuple[str, ...]
    converter_args: tuple[str, ...]
    overrides: Mapping[str, str]
    textext_compatible: bool
    textext_preamble_file: str
    textext_alignment: str
    color: str | None
    compilation: tuple[Any, ...]
    cacheable: bool


def render(
    source: str | RenderItem,
    *,
    engine: str | Compiler = "pdflatex",
    converter: str | Converter = "dvisvgm",
    scale: float | None = None,
    size_pt: float | None = None,
    timeout: float = 30.0,
    preamble: str = "",
    extra_packages: Sequence[str] = (),
    compiler_args: Sequence[str] = (),
    converter_args: Sequence[str] = (),
    executable_overrides: Mapping[str, str] | None = None,
    id_prefix: str | None = None,
    unique_ids: bool = False,
    baseline: float | None = None,
    textext_compatible: bool = True,
    textext_preamble_file: str = "",
    textext_alignment: str = "middle center",
    color: str | None = None,
) -> VectexFragment:
    """Compile *source* as a literal TeX document body and return one SVG fragment.

    Use normal TeX delimiters such as ``$...$`` or ``\\[...\\]`` for mathematics.
    *source* may also be a :class:`RenderItem`, whose options override the
    keywords here.

    The fragment's geometry is in PDF points (TeX ``bp``). *scale* multiplies it, and
    *size_pt* is the alternative that scales to a nominal size: ``size_pt``
    over the class size, 10 pt by default; TeX still typesets at the class
    size. *color* is a CSS colour for everything TeX draws in its default
    black. *baseline* replaces the measured baseline, in points down from the
    top at scale 1. Ids are ``<id_prefix>-root`` and so on; by default the
    prefix is derived from the source and the options that shape the output,
    and *unique_ids* draws a random one instead.

    A nonempty *preamble* is complete and contains ``\\documentclass``;
    *extra_packages* is its mutually exclusive convenience alternative.
    *engine* is ``"pdflatex"``, ``"xelatex"``, ``"lualatex"``, or a
    :class:`Compiler`; *converter* is ``"dvisvgm"`` or a :class:`Converter`.
    *timeout* applies to each external process. *compiler_args*,
    *converter_args*, and *executable_overrides* (component name to
    executable) adjust how the tools run.

    Fragments are cached on disk, by default in the platform cache folder;
    :func:`render_cache` and the ``SVG_CACHE_DIR`` environment variable move
    the cache, refresh it, or turn it off. A cache that cannot be written
    costs only its records: the render goes on and warns with
    :class:`CacheWarning`. The ``textext_*`` options fill the TexText
    attributes of the outer group.

    Raises :class:`ConfigurationError` for an invalid option,
    :class:`MissingExecutableError` for a missing tool, and
    :class:`CompilationError` or :class:`ConversionError` when a tool fails.
    Warns with :class:`EmptyRenderWarning` when nothing visible was drawn.
    """
    return render_many(
        (source,),
        engine=engine,
        converter=converter,
        scale=scale,
        size_pt=size_pt,
        timeout=timeout,
        preamble=preamble,
        extra_packages=extra_packages,
        compiler_args=compiler_args,
        converter_args=converter_args,
        executable_overrides=executable_overrides,
        id_prefix=id_prefix,
        unique_ids=unique_ids,
        baseline=baseline,
        textext_compatible=textext_compatible,
        textext_preamble_file=textext_preamble_file,
        textext_alignment=textext_alignment,
        color=color,
    )[0]


def render_many(
    sources: Sequence[str | RenderItem],
    *,
    engine: str | Compiler = "pdflatex",
    converter: str | Converter = "dvisvgm",
    scale: float | None = None,
    size_pt: float | None = None,
    timeout: float = 30.0,
    preamble: str = "",
    extra_packages: Sequence[str] = (),
    compiler_args: Sequence[str] = (),
    converter_args: Sequence[str] = (),
    executable_overrides: Mapping[str, str] | None = None,
    id_prefix: str | None = None,
    unique_ids: bool = False,
    baseline: float | None = None,
    textext_compatible: bool = True,
    textext_preamble_file: str = "",
    textext_alignment: str = "middle center",
    color: str | None = None,
) -> tuple[VectexFragment, ...]:
    """Render several sources, sharing invocations wherever the options allow.

    The options are those of :func:`render`, applied to every source. A source
    may be a string or a :class:`RenderItem` carrying its own options.
    Items that share a compilation are compiled together, so a batch of labels
    differing only in size still costs one compiler and one converter run,
    while an item with its own preamble simply forms its own group. Fragments
    are returned in input order.
    """
    if not isinstance(unique_ids, bool):
        raise ConfigurationError("unique_ids must be a boolean")
    defaults = RenderItem(
        source="",
        engine=engine,
        converter=converter,
        scale=scale,
        size_pt=size_pt,
        timeout=timeout,
        preamble=preamble,
        extra_packages=extra_packages,
        compiler_args=compiler_args,
        converter_args=converter_args,
        executable_overrides=executable_overrides,
        id_prefix=id_prefix,
        baseline=baseline,
        textext_compatible=textext_compatible,
        textext_preamble_file=textext_preamble_file,
        textext_alignment=textext_alignment,
        color=color,
    )
    entries = _entries(sources)
    components: dict[Any, Compiler | Converter] = {}
    items = tuple(
        _resolve(entry, defaults, index, len(entries), components)
        for index, entry in enumerate(entries)
    )
    if unique_ids and any(item.id_prefix is not None for item in items):
        raise ConfigurationError("id_prefix and unique_ids are alternatives")

    root = cache.cache_root()
    refresh = _cache_policy.settings()[0] == "refresh"
    results: list[VectexFragment | None] = [None] * len(items)
    for indices in _compilation_groups(items, range(len(items))):
        group = tuple(items[i] for i in indices)
        key = None
        if (
            root is not None
            and not unique_ids
            and all(item.cacheable for item in group)
        ):
            try:
                key = _group_key(group)
            except OSError:
                key = None  # An unreadable renderer or executable can still run.
        fragments = (
            cache.load(root, key, len(group)) if root and key and not refresh else None
        )
        if fragments is None:
            prefixes = tuple(
                _prefix(item.id_prefix, unique_ids, _cache_key(item, cached=False))
                for item in group
            )
            fragments, inputs = _render_uncached(
                group, prefixes, record=key is not None
            )
            if root is not None and key is not None and inputs is not None:
                try:
                    cache.store(root, key, fragments, inputs)
                except OSError as exc:
                    _warn(
                        f"VecTeX could not write its cache at {str(root)!r} "
                        f"({exc.strerror or exc}); rendering continues.",
                        CacheWarning,
                    )
                    root = None
        else:
            for fragment in fragments:
                _warn_if_empty(fragment.to_lxml(), fragment.source)
        for i, fragment in zip(indices, fragments, strict=True):
            results[i] = fragment
    if any(fragment is None for fragment in results):  # pragma: no cover
        raise AssertionError("internal render result was not populated")
    return cast(tuple[VectexFragment, ...], tuple(results))


def _render_uncached(
    items: tuple[_Resolved, ...], prefixes: tuple[str, ...], *, record: bool
) -> tuple[tuple[VectexFragment, ...], dict[str, str] | None]:
    """Compile and normalize one group of items sharing a compilation."""
    shared = items[0]
    compiler_impl = shared.compiler
    converter_impl = shared.converter
    with tempfile.TemporaryDirectory(prefix="vectex-") as temporary:
        workdir = Path(temporary)
        started_ns = time.time_ns()
        requests = tuple(
            CompileRequest(
                source=item.source,
                workdir=workdir,
                record_inputs=record,
                timeout=shared.timeout,
                preamble=shared.preamble,
                extra_args=shared.compiler_args,
                executable=shared.overrides.get(compiler_impl.name),
            )
            for item in items
        )
        if len(requests) == 1:
            compiled = compiler_impl.compile(requests[0])
        else:
            compile_many = getattr(compiler_impl, "compile_many", None)
            if not callable(compile_many):
                raise ConfigurationError("compiler does not support render_many")
            compiled = compile_many(requests)
        convert_request = ConvertRequest(
            compiled=compiled,
            workdir=workdir,
            timeout=shared.timeout,
            extra_args=shared.converter_args,
            executable=shared.overrides.get(converter_impl.name),
        )
        if len(requests) == 1:
            converted = (converter_impl.convert(convert_request),)
        else:
            convert_many = getattr(converter_impl, "convert_many", None)
            if not callable(convert_many):
                raise ConfigurationError("converter does not support render_many")
            converted = tuple(convert_many(convert_request))
        if len(converted) != len(items):
            raise ConfigurationError("converter returned the wrong number of pages")
        ratios = compiled.baseline_ratios or (None,) * len(items)
        fragments = []
        for item, prefix, page, ratio in zip(
            items, prefixes, converted, ratios, strict=True
        ):
            try:
                svg = page.path.read_bytes()
            except OSError as exc:
                raise ConfigurationError(
                    f"converter result cannot be read: {page.path}"
                ) from exc
            fragments.append(
                Normalizer().normalize(
                    svg,
                    source=item.source,
                    engine=compiler_impl.name,
                    converter=converter_impl.name,
                    scale=item.scale,
                    baseline=item.baseline,
                    baseline_ratio=ratio,
                    compiler_options={
                        "args": list(shared.compiler_args),
                        "extra_packages": list(item.extra_packages),
                        "preamble": item.preamble_input,
                        "size_pt": item.size_pt,
                    },
                    converter_options={"args": list(shared.converter_args)},
                    id_prefix=prefix,
                    textext_compatible=item.textext_compatible,
                    textext_source=item.source,
                    textext_preamble_file=item.textext_preamble_file,
                    textext_alignment=item.textext_alignment,
                    color=item.color,
                )
            )
        inputs = (
            cache.recorded_inputs(workdir, started_ns)
            if record and type(compiler_impl) is TeXCompiler
            else {}
        )
        return tuple(fragments), inputs


def _entries(value: Sequence[str | RenderItem]) -> tuple[RenderItem, ...]:
    """Normalize a batch of plain sources or per-item records."""
    if isinstance(value, (str, bytes, RenderItem)):
        raise ConfigurationError(
            "sources must be a sequence of strings or RenderItems; "
            "use render() for one source"
        )
    entries = tuple(
        entry if isinstance(entry, RenderItem) else RenderItem(entry) for entry in value
    )
    if not entries:
        raise ConfigurationError("sources must not be empty")
    for position, entry in enumerate(entries, start=1):
        if not isinstance(entry.source, str) or not entry.source.strip():
            where = "" if len(entries) == 1 else f" {position} of {len(entries)}"
            raise ConfigurationError(
                f"source{where} must be a non-blank string, got {entry.source!r}"
            )
    return entries


def _resolve(
    entry: RenderItem,
    defaults: RenderItem,
    index: int,
    count: int,
    components: dict[Any, Compiler | Converter],
) -> _Resolved:
    """Merge one entry with the batch defaults and validate the result."""

    def chosen(name: str) -> Any:
        value = getattr(entry, name)
        return getattr(defaults, name) if value is None else value

    preamble_input = chosen("preamble")
    if not isinstance(preamble_input, str):
        raise ConfigurationError("preamble must be a string")
    extra_packages = _extra_package_names(chosen("extra_packages"))
    textext_compatible = chosen("textext_compatible")
    if not isinstance(textext_compatible, bool):
        raise ConfigurationError("textext_compatible must be a boolean")
    textext_preamble_file = chosen("textext_preamble_file")
    if not isinstance(textext_preamble_file, str):
        raise ConfigurationError("textext_preamble_file must be a string")
    textext_alignment = chosen("textext_alignment")
    if not isinstance(textext_alignment, str) or not textext_alignment.strip():
        raise ConfigurationError("textext_alignment must be a non-empty string")
    color = chosen("color")
    if color is not None and not isinstance(color, str):
        raise ConfigurationError("color must be a string or None")

    engine_spec = chosen("engine")
    converter_spec = chosen("converter")
    compiler_component, engine_key = _component_for(
        engine_spec, TeXCompiler, components
    )
    converter_component, converter_key = _component_for(
        converter_spec, converter_from_name, components
    )
    compiler_impl = cast(Compiler, compiler_component)
    converter_impl = cast(Converter, converter_component)
    _component(compiler_impl, "compiler")
    _component(converter_impl, "converter")
    if textext_compatible and compiler_impl.name not in _TEXTEXT_ENGINES:
        raise ConfigurationError(
            f"TexText does not support compiler {compiler_impl.name!r}; "
            "pass textext_compatible=False for custom engines"
        )

    # An item that sets either sizing option replaces the pair, so a batch
    # size_pt does not collide with a per-item scale.
    if entry.scale is None and entry.size_pt is None:
        scale_input, size_pt = defaults.scale, defaults.size_pt
    else:
        scale_input, size_pt = entry.scale, entry.size_pt
    overrides = _executable_overrides(chosen("executable_overrides"))
    compiler_args = normalize_args(chosen("compiler_args"), option="compiler_args")
    converter_args = normalize_args(chosen("converter_args"), option="converter_args")
    timeout = _positive_number(chosen("timeout"), "timeout")
    preamble = _resolve_tex_preamble(preamble_input, extra_packages)
    id_prefix: str | None
    if entry.id_prefix is not None:
        id_prefix = entry.id_prefix
    elif defaults.id_prefix is None or count == 1:
        id_prefix = defaults.id_prefix
    else:
        id_prefix = f"{defaults.id_prefix}-{index}"
    return _Resolved(
        source=entry.source,
        compiler=compiler_impl,
        converter=converter_impl,
        timeout=timeout,
        preamble=preamble,
        preamble_input=preamble_input,
        extra_packages=extra_packages,
        scale=_effective_scale(scale_input, size_pt, preamble),
        size_pt=size_pt,
        baseline=_optional_finite_number(chosen("baseline"), "baseline"),
        id_prefix=id_prefix,
        compiler_args=compiler_args,
        converter_args=converter_args,
        overrides=overrides,
        textext_compatible=textext_compatible,
        textext_preamble_file=textext_preamble_file,
        textext_alignment=textext_alignment,
        color=color,
        compilation=(
            engine_key,
            converter_key,
            timeout,
            preamble,
            compiler_args,
            converter_args,
            tuple(sorted(overrides.items())),
        ),
        cacheable=all(
            isinstance(spec, str) or callable(getattr(component, "identity", None))
            for spec, component in (
                (engine_spec, compiler_impl),
                (converter_spec, converter_impl),
            )
        ),
    )


def _component_for(
    spec: Any,
    factory: Any,
    components: dict[Any, Compiler | Converter],
) -> tuple[Compiler | Converter, Any]:
    """Reuse one component instance per distinct engine or converter spec."""
    key = spec if isinstance(spec, str) else id(spec)
    if key not in components:
        components[key] = factory(spec) if isinstance(spec, str) else spec
    return components[key], key


def _compilation_groups(
    items: tuple[_Resolved, ...], indices: Sequence[int]
) -> tuple[tuple[int, ...], ...]:
    """Group item positions that can share one compiler and converter run."""
    groups: dict[tuple[Any, ...], list[int]] = {}
    for index in indices:
        groups.setdefault(items[index].compilation, []).append(index)
    return tuple(tuple(group) for group in groups.values())


def _group_key(items: tuple[_Resolved, ...]) -> str | None:
    """Key one TeX invocation: its pages share definitions and counters."""
    compiler = items[0].compiler
    search = None
    if type(compiler) is TeXCompiler:
        executable = items[0].overrides.get(compiler.name, compiler.name)
        search = cache.search_state(executable, compiler.name)
        if search is None:
            return None  # What this TeX could find cannot be checked later.
    return _fingerprint(
        {
            "items": [_cache_key(item, cached=True) for item in items],
            "search": search,
            "renderer": _cache_policy.renderer_identity(),
            "libraries": (etree.LXML_VERSION, etree.LIBXML_VERSION),
            "converter_environment": {
                name: os.environ.get(name)
                for name in (
                    "DVISVGM_PDF_PROC",
                    "LIBGS",
                    "FONTCONFIG_PATH",
                    "FONTCONFIG_FILE",
                    "SOURCE_DATE_EPOCH",
                    "FORCE_SOURCE_DATE",
                    "TZ",
                    "LANG",
                    "LC_ALL",
                )
            },
            "mutool": tool_identity("mutool")
            if type(items[0].converter) is DvisvgmConverter
            else None,
        }
    )


def _cache_key(item: _Resolved, *, cached: bool) -> str:
    """Fingerprint every input that determines the fragment."""
    fields: dict[str, Any] = {
        "baseline": item.baseline,
        "compiler_args": list(item.compiler_args),
        "converter": item.converter.name,
        "converter_args": list(item.converter_args),
        "engine": item.compiler.name,
        # Where a tool lives belongs to its identity, not to the output, so
        # overrides enter only the cache key. The id namespace keeps the field,
        # empty, so that ids rendered without overrides are those of 0.4.
        "executable_overrides": dict(item.overrides) if cached else {},
        "id_prefix": item.id_prefix,
        "extra_packages": list(item.extra_packages),
        "preamble": item.preamble_input,
        "scale": item.scale,
        "size_pt": item.size_pt,
        "source": item.source,
        "color": item.color,
        "textext_alignment": item.textext_alignment,
        "textext_compatible": item.textext_compatible,
        "textext_preamble_file": item.textext_preamble_file,
    }
    if cached:
        # A record compiled by one installation must not be served after that
        # installation changes, so the tools identify themselves in the key.
        fields["toolchain"] = [
            _component_identity(component, item.overrides)
            for component in (item.compiler, item.converter)
        ]
    return _fingerprint(fields)


def _component_identity(
    component: Compiler | Converter, overrides: Mapping[str, str]
) -> str:
    """Identify the installed tool behind a component for cache keys.

    A component may report its own identity; built-in components fall back to
    probing the executable, which is why a compiled record is not reused after
    the TeX or converter installation changes.
    """
    declared = getattr(component, "identity", None)
    if callable(declared):
        identity = declared()
        if not isinstance(identity, str) or not identity.strip():
            raise ConfigurationError(
                f"{component.name}.identity() must return a non-empty string"
            )
        return identity
    name = component.name
    return tool_identity(overrides.get(name, name))


def _extra_package_names(value: Sequence[str]) -> tuple[str, ...]:
    """Validate package names without accepting TeX syntax as convenience input."""
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ConfigurationError("extra_packages must be a sequence of package names")
    extra_packages = tuple(value)
    if not all(
        isinstance(name, str) and _PACKAGE_RE.fullmatch(name) for name in extra_packages
    ):
        raise ConfigurationError(
            "extra_packages must contain only letters, digits, dots, underscores, "
            "and hyphens"
        )
    return extra_packages


def _effective_scale(
    scale: float | None, size_pt: float | None, preamble: str
) -> float:
    if scale is not None and size_pt is not None:
        raise ConfigurationError("scale and size_pt are alternatives")
    if size_pt is None:
        return _positive_number(1.0 if scale is None else scale, "scale")
    size = _positive_number(size_pt, "size_pt")
    return size / tex_base_size(preamble)


def _prefix(explicit: str | None, unique: bool, key: str) -> str:
    if unique:
        return f"vx-{uuid.uuid4().hex[:12]}"
    if explicit is None:
        return f"vx{key[:12]}"
    return explicit


def _fingerprint(value: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    )
    return hashlib.blake2s(encoded.encode("utf-8")).hexdigest()


def _positive_number(value: float, option: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(f"{option} must be a positive finite number") from exc
    if not math.isfinite(number) or number <= 0:
        raise ConfigurationError(f"{option} must be a positive finite number")
    return number


def _optional_finite_number(value: float | None, option: str) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(f"{option} must be a finite number") from exc
    if not math.isfinite(number):
        raise ConfigurationError(f"{option} must be a finite number")
    return number


def _executable_overrides(value: Mapping[str, str] | None) -> dict[str, str]:
    if value is None:
        return {}
    try:
        overrides = dict(value)
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(
            "executable_overrides must map component names to executable strings"
        ) from exc
    if not all(
        isinstance(key, str)
        and isinstance(executable, str)
        and executable
        and "\x00" not in executable
        for key, executable in overrides.items()
    ):
        raise ConfigurationError(
            "executable_overrides must map names to non-empty NUL-free strings"
        )
    return overrides


def _component(value: object, kind: str) -> None:
    if not isinstance(getattr(value, "name", None), str) or not callable(
        getattr(value, "compile" if kind == "compiler" else "convert", None)
    ):
        raise ConfigurationError(
            f"{kind} does not implement the VecTeX {kind} protocol"
        )
