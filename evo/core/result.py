# -*- coding: UTF8 -*-
"""
container class for results
author: Michael Grupp

This file is part of evo (github.com/MichaelGrupp/evo).

evo is free software: you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

evo is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with evo.  If not, see <http://www.gnu.org/licenses/>.
"""

from __future__ import annotations

import copy
import logging
from itertools import pairwise
from typing import TYPE_CHECKING

import numpy as np

from evo import EvoException

if TYPE_CHECKING:
    from collections.abc import Sequence

    from evo.core.trajectory import PosePath3D

logger = logging.getLogger(__name__)


class ResultException(EvoException):
    pass


class Result:
    def __init__(self):
        self.info = {}
        self.stats = {}
        self.np_arrays = {}
        self.trajectories = {}

    def __str__(self) -> str:
        return self.pretty_str(stats=True)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Result):
            return False
        equal = self.info == other.info
        equal &= self.stats == other.stats
        equal &= self.trajectories == other.trajectories
        for k in self.np_arrays:
            if k not in other.np_arrays:
                equal &= False
                break
            if not equal:
                break
            equal &= all(
                [np.array_equal(self.np_arrays[k], other.np_arrays[k])]
            )
        return equal

    def __ne__(self, other: object) -> bool:
        return not self == other

    def pretty_str(self, title=True, stats=True, info=False) -> str:
        p_str = ""
        if title and "title" in self.info:
            p_str += f"{self.info['title']}\n\n"
        if stats:
            for name, val in sorted(self.stats.items()):
                p_str += f"{name:>10}\t{val:.6f}\n"
        if info:
            for name, val in sorted(self.info.items()):
                p_str += f"{name:>10}\t{val}\n"
        return p_str

    def add_np_array(self, name: str, array: np.ndarray) -> None:
        self.np_arrays[name] = array

    def add_info(self, info_dict: dict) -> None:
        self.info.update(info_dict)

    def add_stats(self, stats_dict: dict) -> None:
        self.stats.update(stats_dict)

    def add_trajectory(self, name: str, traj: PosePath3D) -> None:
        if name in self.trajectories:
            logger.warning(
                "Trajectory '%s' was already added to result, overwriting it.",
                name,
            )
        self.trajectories[name] = traj


def merge_results(results: Sequence[Result]) -> Result:
    if not results or not all(isinstance(r, Result) for r in results):
        raise ValueError("no results to merge")
    if len(results) == 1:
        return results[0]

    # Check if all results share keys for "stats" and "np_arrays" dicts.
    dict_lists = [[r.np_arrays for r in results], [r.stats for r in results]]
    for dicts in dict_lists:
        if not all(a.keys() == b.keys() for a, b in pairwise(dicts)):
            raise ResultException("can't merge results with non-matching keys")

    # Determine merge strategy:
    strategy = "average"
    array_sizes = [
        {key: array.size for key, array in r.np_arrays.items()}
        for r in results
    ]
    if not all(a == b for a, b in pairwise(array_sizes)):
        logger.warning("Appending raw value arrays due to different lengths.")
        strategy = "append"
    else:
        logger.info("Averaging raw values of input results in merged result.")

    merged_result = copy.deepcopy(results[0])
    logger.warning("Using info dict of first result.")

    # Sum up values (or append).
    for result in results[1:]:
        merged_result.stats = {
            key: value + result.stats[key]
            for key, value in merged_result.stats.items()
        }
        for key, array in merged_result.np_arrays.items():
            if strategy == "average":
                merged_result.np_arrays[key] = np.add(
                    array, result.np_arrays[key]
                )
            elif strategy == "append":
                merged_result.np_arrays[key] = np.append(
                    array, result.np_arrays[key]
                )

    # Compute average.
    merged_result.stats = {
        key: summed_value / len(results)
        for key, summed_value in merged_result.stats.items()
    }
    if strategy == "average":
        for key, summed_array in merged_result.np_arrays.items():
            merged_result.np_arrays[key] = np.divide(
                summed_array, len(results)
            )

    return merged_result
