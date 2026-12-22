# Importing the modules registers their functions.
from . import (  # noqa: F401
    arrays2,
    complexn,
    datefn,
    financial,
    financial2,
    forecast_ets,
    info,
    lambdas,
    logical,
    lookup,
    mathfn,
    mathx,
    regress,
    stats,
    stats2,
    text,
)
from .registry import REGISTRY, FuncSpec, fn

__all__ = ["REGISTRY", "FuncSpec", "fn"]
