import logging
import sys
from importlib import import_module as _import_module

# https://docs.python.org/3/howto/logging.html#library-config
from logging import NullHandler
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # Repeating the name (e.g. "ape as ape") tells type checkers and
    # linters that evo intentionally re-exports it as part of its public API.
    # pylint: disable=useless-import-alias
    from evo.core.metrics import APE as APE
    from evo.core.metrics import RPE as RPE
    from evo.core.metrics import PoseRelation as PoseRelation
    from evo.core.metrics import StatisticsType as StatisticsType
    from evo.core.result import Result as Result
    from evo.core.sync_method import SyncMethod as SyncMethod
    from evo.core.trajectory import Plane as Plane
    from evo.core.trajectory import PosePath3D as PosePath3D
    from evo.core.trajectory import PoseTrajectory3D as PoseTrajectory3D
    from evo.core.units import Unit as Unit
    from evo.main_ape import ape as ape
    from evo.main_rpe import rpe as rpe
    from evo.tools import file_interface as file_interface
    from evo.tools import pandas_bridge as pandas_bridge
    from evo.tools import plot as plot
    from evo.tools import rerun_bridge as rerun_bridge

if sys.version_info < (3, 11):  # noqa: UP036 - runtime version guard
    raise Exception("evo requires Python 3.11 or higher.")

logging.getLogger(__name__).addHandler(NullHandler())

PACKAGE_BASE_PATH = Path(__file__).absolute().parent

__version__ = "v1.39.0"


class EvoException(Exception):
    pass


# Keep package imports lightweight, including for CLI startup.
_LAZY_EXPORTS: dict[str, tuple[str, str | None]] = {
    "APE": (".core.metrics", "APE"),
    "RPE": (".core.metrics", "RPE"),
    "PoseRelation": (".core.metrics", "PoseRelation"),
    "StatisticsType": (".core.metrics", "StatisticsType"),
    "Result": (".core.result", "Result"),
    "SyncMethod": (".core.sync_method", "SyncMethod"),
    "Plane": (".core.trajectory", "Plane"),
    "PosePath3D": (".core.trajectory", "PosePath3D"),
    "PoseTrajectory3D": (".core.trajectory", "PoseTrajectory3D"),
    "Unit": (".core.units", "Unit"),
    "ape": (".main_ape", "ape"),
    "rpe": (".main_rpe", "rpe"),
}

__all__ = ["EvoException", "PACKAGE_BASE_PATH", *_LAZY_EXPORTS]

# Tool modules are available by explicit import only.
_LAZY_EXPORTS.update(
    {
        "file_interface": (".tools.file_interface", None),
        "pandas_bridge": (".tools.pandas_bridge", None),
        "plot": (".tools.plot", None),
        "rerun_bridge": (".tools.rerun_bridge", None),
    }
)


def __getattr__(name: str) -> object:
    if name not in _LAZY_EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    module_name, attribute = _LAZY_EXPORTS[name]
    module = _import_module(module_name, __name__)
    value = module if attribute is None else getattr(module, attribute)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(globals().keys() | _LAZY_EXPORTS.keys())
