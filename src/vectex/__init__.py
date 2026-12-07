"""Render LaTeX into portable SVG group fragments."""

from importlib.metadata import PackageNotFoundError, version

from vectex._cache_policy import render_cache

from .api import RenderItem, render, render_many
from .compiler import (
    CompilationResult,
    Compiler,
    CompileRequest,
    TeXCompiler,
)
from .converter import (
    ConversionResult,
    Converter,
    ConvertRequest,
    DvisvgmConverter,
)
from .environment import EnvironmentReport, Tool, check_environment
from .exceptions import (
    CacheWarning,
    CompilationError,
    ConfigurationError,
    ConversionError,
    EmptyRenderWarning,
    InvalidSVGError,
    MissingExecutableError,
    UnsafeSVGError,
    UnsupportedBackendError,
    VectexError,
)
from .fragment import VectexFragment
from .normalizer import METADATA_VERSION, TEXTEXT_NS, VECTEX_NS, Normalizer

__all__ = [
    "METADATA_VERSION",
    "TEXTEXT_NS",
    "VECTEX_NS",
    "CacheWarning",
    "CompilationError",
    "CompilationResult",
    "CompileRequest",
    "Compiler",
    "ConfigurationError",
    "ConversionError",
    "ConversionResult",
    "ConvertRequest",
    "Converter",
    "DvisvgmConverter",
    "EmptyRenderWarning",
    "EnvironmentReport",
    "InvalidSVGError",
    "MissingExecutableError",
    "Normalizer",
    "RenderItem",
    "TeXCompiler",
    "Tool",
    "UnsafeSVGError",
    "UnsupportedBackendError",
    "VectexError",
    "VectexFragment",
    "__version__",
    "check_environment",
    "render",
    "render_cache",
    "render_many",
]

try:
    __version__ = version("vectex")
except PackageNotFoundError:  # pragma: no cover - source checkout without install
    __version__ = "0+unknown"
