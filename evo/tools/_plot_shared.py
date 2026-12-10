"""
Shared visualization helpers without evo's plotting backend initialization.
"""

from __future__ import annotations

import itertools
from enum import Enum, unique
from typing import TYPE_CHECKING

import matplotlib as mpl
import matplotlib.cm as cm
import numpy as np

from evo.tools.settings import SETTINGS

if TYPE_CHECKING:
    from collections.abc import Callable


@unique
class PlotMode(Enum):
    xy = "xy"
    xz = "xz"
    yx = "yx"
    yz = "yz"
    zx = "zx"
    zy = "zy"
    xyz = "xyz"


def color_cycle() -> list:
    """
    Returns the evo color cycle as a list of RGB tuples,
    based on the seaborn palette configured in SETTINGS.
    """
    import seaborn as sns

    return sns.color_palette(SETTINGS.plot_seaborn_palette)


def get_color_generator(num_trajectories: int) -> Callable[[], tuple]:
    """
    Returns a callable that yields colors for trajectories.
    Uses the configured multi_cmap colormap if set, otherwise falls back
    to the configured palette without applying plotting styles or a backend.
    """
    if SETTINGS.plot_multi_cmap.lower() != "none":
        cmap = getattr(cm, SETTINGS.plot_multi_cmap)
        cmap_colors = iter(cmap(np.linspace(0, 1, num_trajectories)))

        def get_color():
            return tuple(next(cmap_colors))

        return get_color

    if SETTINGS.plot_seaborn_enabled:
        palette = color_cycle()
    else:
        from matplotlib.colors import to_rgb

        palette = [
            to_rgb(color)
            for color in mpl.rcParams["axes.prop_cycle"].by_key()["color"]
        ]
    return itertools.cycle(palette).__next__
