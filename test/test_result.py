#!/usr/bin/env python
"""
unit test for lie_algebra module - mainly test mathematical correctness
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

import unittest

import numpy as np

from evo.core import metrics, result
from evo.core.trajectory import PosePath3D
from evo.core.units import Unit


class TestMetricResult(unittest.TestCase):
    def test_unit_change_preserves_earlier_result(self):
        ref = PosePath3D(poses_se3=[np.eye(4)])
        pose = np.eye(4)
        pose[0, 3] = 1.5
        metric = metrics.APE()
        metric.process_data((ref, PosePath3D(poses_se3=[pose])))
        meters = metric.get_result()

        metric.change_unit(Unit.centimeters)

        np.testing.assert_allclose(metric.error, [150.0])
        np.testing.assert_allclose(meters.np_arrays["error_array"], [1.5])
        self.assertEqual(meters.stats["mean"], 1.5)
        self.assertEqual(meters.info["label"], "APE (m)")


class TestMergeResult(unittest.TestCase):
    def test_merge_strategy_average(self):
        r1 = result.Result()
        r1.add_np_array("test", np.array([1.0, 2.0, 3.0]))
        r1.add_stats({"bla": 1.0, "blub": 2.0})
        r2 = result.Result()
        r2.add_np_array("test", np.array([1.0, 0.0, 0.0]))
        r2.add_stats({"bla": 0.0, "blub": 1.0})
        r3 = result.Result()
        r3.add_np_array("test", np.array([1.0, 1.0, 0.0]))
        r3.add_stats({"bla": 2.0, "blub": 0.0})
        merged = result.merge_results([r1, r2, r3])
        self.assertTrue(
            np.array_equal(merged.np_arrays["test"], np.array([1.0, 1.0, 1.0]))
        )
        self.assertEqual(merged.stats, {"bla": 1.0, "blub": 1.0})

    def test_merge_strategy_append(self):
        r1 = result.Result()
        r1.add_np_array("test", np.array([1.0, 2.0, 3.0]))
        r1.add_stats({"bla": 1.0, "blub": 2.0})
        r2 = result.Result()
        r2.add_np_array("test", np.array([0.0]))
        r2.add_stats({"bla": 0.0, "blub": 1.0})
        r3 = result.Result()
        r3.add_np_array("test", np.array([1.0]))
        r3.add_stats({"bla": 2.0, "blub": 0.0})
        merged = result.merge_results([r1, r2, r3])
        self.assertTrue(
            np.array_equal(
                merged.np_arrays["test"], np.array([1.0, 2.0, 3.0, 0.0, 1.0])
            )
        )
        self.assertEqual(merged.stats, {"bla": 1.0, "blub": 1.0})

    def test_non_matching_np_arrays_keys(self):
        r1 = result.Result()
        r1.add_np_array("test", np.array([]))
        r1.add_np_array("test_2", np.array([]))
        r2 = result.Result()
        r2.add_np_array("test", np.array([]))
        with self.assertRaises(result.ResultException):
            result.merge_results([r1, r2])

    def test_non_matching_stats_keys(self):
        r1 = result.Result()
        r1.add_stats({"bla": 1.0, "blub": 2.0})
        r2 = result.Result()
        r2.add_stats({"foo": 1.0, "bar": 2.0})
        with self.assertRaises(result.ResultException):
            result.merge_results([r1, r2])

    def test_merge_strategy_average_with_different_key_order(self):
        """Average matching arrays regardless of dictionary insertion order."""
        r1 = result.Result()
        r1.add_np_array("error_array", np.array([1.0, 2.0, 3.0]))
        r1.add_np_array("alignment_transformation_sim3", np.eye(4))
        r2 = result.Result()
        r2.add_np_array("alignment_transformation_sim3", np.eye(4))
        r2.add_np_array("error_array", np.array([3.0, 4.0, 5.0]))

        merged = result.merge_results([r1, r2])

        np.testing.assert_array_equal(
            merged.np_arrays["error_array"], np.array([2.0, 3.0, 4.0])
        )
        np.testing.assert_array_equal(
            merged.np_arrays["alignment_transformation_sim3"], np.eye(4)
        )

    def test_merge_strategy_append_with_different_key_order(self):
        """Append different-sized arrays regardless of key insertion order."""
        r1 = result.Result()
        r1.add_np_array("first", np.array([1.0, 2.0]))
        r1.add_np_array("second", np.array([3.0, 4.0, 5.0]))
        r2 = result.Result()
        r2.add_np_array("second", np.array([6.0, 7.0]))
        r2.add_np_array("first", np.array([8.0, 9.0, 10.0]))

        merged = result.merge_results([r1, r2])

        np.testing.assert_array_equal(
            merged.np_arrays["first"], np.array([1.0, 2.0, 8.0, 9.0, 10.0])
        )
        np.testing.assert_array_equal(
            merged.np_arrays["second"], np.array([3.0, 4.0, 5.0, 6.0, 7.0])
        )
