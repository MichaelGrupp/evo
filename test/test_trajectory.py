#!/usr/bin/env python
"""
unit test for trajectory module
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
import copy

import numpy as np

import helpers
from evo.core import sync
from evo.core import trajectory
from evo.core import transformations as tr
from evo.core import lie_algebra as lie
from evo.core.trajectory import PosePath3D, PoseTrajectory3D
from evo.core.geometry import GeometryException
from evo.core.pose_cache import PoseCacheException


class TestPosePath3D(unittest.TestCase):
    def test_init_wrong_args(self):
        path = helpers.fake_path(10)
        # no args
        with self.assertRaises(PoseCacheException):
            trajectory.PosePath3D()
        # only quaternion
        with self.assertRaises(PoseCacheException):
            trajectory.PosePath3D(
                orientations_quat_wxyz=path.orientations_quat_wxyz
            )
        # only xyz
        with self.assertRaises(PoseCacheException):
            trajectory.PosePath3D(positions_xyz=path.positions_xyz)

    def test_init_correct(self):
        # only poses_se3
        path = helpers.fake_path(10)
        try:
            trajectory.PosePath3D(poses_se3=path.poses_se3)
        except trajectory.TrajectoryException:
            self.fail("unexpected init failure with only poses_se3")
        # xyz + quaternion
        try:
            trajectory.PosePath3D(
                path.positions_xyz, path.orientations_quat_wxyz
            )
        except trajectory.TrajectoryException:
            self.fail("unexpected init failure with xyz + quaternion")
        # all
        try:
            trajectory.PosePath3D(
                path.positions_xyz, path.orientations_quat_wxyz, path.poses_se3
            )
        except trajectory.TrajectoryException:
            self.fail(
                "unexpected init failure with xyz + quaternion + poses_se3"
            )

    def test_equals(self):
        path_1 = helpers.fake_path(10)
        path_1_copy = copy.deepcopy(path_1)
        path_2 = helpers.fake_path(15)
        self.assertTrue(path_1 == path_1_copy)
        self.assertFalse(path_1 == path_2)
        self.assertTrue(path_1 != path_2)
        self.assertFalse(path_1 != path_1_copy)

    def test_equals_equivalent_quaternion(self):
        """
        Checks that paths with equivalent quaternions (q = -q)
        are treated as equal.
        """
        path_1 = helpers.fake_path(10)
        path_2 = PosePath3D(
            path_1.positions_xyz, path_1.orientations_quat_wxyz * -1
        )
        self.assertFalse(
            np.allclose(
                path_1.orientations_quat_wxyz, path_2.orientations_quat_wxyz
            )
        )
        self.assertEqual(path_1, path_2)

    def test_equals_equivalent_quaternion_mixed_signs(self):
        """
        Checks that paths are equal when only some of the quaternions
        are flipped (q = -q per pose).
        """
        path_1 = helpers.fake_path(10)
        signs = np.ones((path_1.num_poses, 1))
        signs[::2] = -1
        path_2 = PosePath3D(
            path_1.positions_xyz, path_1.orientations_quat_wxyz * signs
        )
        self.assertEqual(path_1, path_2)

    def test_not_equals_different_quaternion(self):
        path_1 = helpers.fake_path(10)
        quats = path_1.orientations_quat_wxyz.copy()
        quats[3] = tr.quaternion_multiply(
            quats[3], tr.quaternion_about_axis(0.1, [0, 0, 1])
        )
        path_2 = PosePath3D(path_1.positions_xyz, quats)
        self.assertNotEqual(path_1, path_2)

    def test_reduce_to_ids(self):
        path = helpers.fake_path(10)
        path_reduced = copy.deepcopy(path)
        path_reduced.reduce_to_ids([0, 2])
        self.assertEqual(path_reduced.num_poses, 2)
        # direct connection from 0 to 2 in initial should be reduced path length
        len_initial_segment = np.linalg.norm(
            path.positions_xyz[2] - path.positions_xyz[0]
        )
        len_reduced = path_reduced.path_length
        self.assertAlmostEqual(len_initial_segment, len_reduced)

    def test_downsample(self):
        path = helpers.fake_path(100)
        path_downsampled = copy.deepcopy(path)
        path_downsampled.downsample(10)
        self.assertEqual(path_downsampled.num_poses, 10)
        self.assertTrue(
            np.equal(
                path.positions_xyz[0], path_downsampled.positions_xyz[0]
            ).all()
        )
        self.assertTrue(
            np.equal(
                path.positions_xyz[-1], path_downsampled.positions_xyz[-1]
            ).all()
        )

        # Downsampling to 1 should reduce to the start pose.
        path_downsampled.downsample(1)
        self.assertEqual(path_downsampled.num_poses, 1)
        self.assertTrue(
            np.equal(
                path.positions_xyz[0], path_downsampled.positions_xyz[0]
            ).all()
        )

    def test_transform(self):
        path = helpers.fake_path(10)
        path_transformed = copy.deepcopy(path)
        t = lie.random_se3()
        path_transformed.transform(t)
        # traj_transformed.transform(lie.se3_inverse(t))
        self.assertAlmostEqual(path_transformed.path_length, path.path_length)

    def test_transform_sim3(self):
        path = helpers.fake_path(10)
        path_transformed = copy.deepcopy(path)
        t = lie.sim3(r=lie.random_so3(), t=np.ones(3), s=1.234)
        path_transformed.transform(t)
        self.assertAlmostEqual(
            path_transformed.path_length, path.path_length * 1.234
        )

    def test_scale(self):
        path = helpers.fake_path(10)
        path_scaled = copy.deepcopy(path)
        s = 5.234
        path_scaled.scale(s)
        len_initial = path.path_length
        len_scaled = path_scaled.path_length
        self.assertAlmostEqual(len_initial * s, len_scaled)

    def test_check(self):
        self.assertTrue(helpers.fake_path(10).check()[0])
        path_wrong = helpers.fake_path(10)
        path_wrong._cache.orientations_quat_wxyz[1][1] = 666
        self.assertFalse(path_wrong.check()[0])

    def test_get_infos(self):
        helpers.fake_path(10).get_infos()

    def test_get_statistics(self):
        helpers.fake_path(10).get_statistics()

    def test_distances(self):
        path = helpers.fake_path(10)
        self.assertEqual(path.distances[0], 0.0)
        self.assertEqual(path.distances.size, path.num_poses)
        self.assertAlmostEqual(path.distances[-1], path.path_length)

    def test_projection(self):
        """
        Checks that projection into a plane modifies the poses correctly.
        """
        for plane, null_dim in zip(trajectory.Plane, [2, 1, 0], strict=True):
            path = helpers.fake_path(length=1)
            axis = np.zeros(3)
            axis[null_dim] = 1
            angle = path.get_orientations_euler("sxyz")[0][null_dim]
            x_axis = path.poses_se3[0][:3, 0].copy()

            path.project(plane)
            # Position value has to be zero outside of the plane.
            self.assertEqual(path.poses_se3[0][null_dim][3], 0)
            self.assertEqual(path.positions_xyz[0][null_dim], 0)
            if plane == trajectory.Plane.XZ:
                # The x-axis has to point along the original x-axis
                # projected into the plane.
                x_axis[null_dim] = 0
                self.assertTrue(
                    np.allclose(
                        path.poses_se3[0][:3, 0],
                        x_axis / np.linalg.norm(x_axis),
                    )
                )
            else:
                # Rotation has to be angle around the nulled dimension's axis.
                self.assertTrue(
                    np.allclose(
                        lie.so3_log(lie.so3_from_se3(path.poses_se3[0])),
                        angle * axis,
                    )
                )
            # Quaternion has to be zero around the plane's basis vectors.
            quat_wxyz = path.orientations_quat_wxyz[0]
            if plane == trajectory.Plane.XY:
                self.assertAlmostEqual(quat_wxyz[1], 0)  # x
                self.assertAlmostEqual(quat_wxyz[2], 0)  # y
            elif plane == trajectory.Plane.XZ:
                self.assertAlmostEqual(quat_wxyz[1], 0)  # x
                self.assertAlmostEqual(quat_wxyz[3], 0)  # z
            elif plane == trajectory.Plane.YZ:
                self.assertAlmostEqual(quat_wxyz[2], 0)  # y
                self.assertAlmostEqual(quat_wxyz[3], 0)  # z

    def test_projection_full_angle_range(self):
        """
        Checks that rotations around the plane normal are preserved over the
        full range of [-180, 180] degrees.
        """
        angles_deg = (-180, -179, -120, -90, 0, 90, 120, 179, 180)
        for plane, null_dim in zip(trajectory.Plane, [2, 1, 0], strict=True):
            axis = np.zeros(3)
            axis[null_dim] = 1
            rotations = [
                lie.so3_exp(np.deg2rad(angle) * axis) for angle in angles_deg
            ]
            path = PosePath3D(poses_se3=[lie.se3(r) for r in rotations])
            path.project(plane)
            for angle, pose, rotation in zip(
                angles_deg, path.poses_se3, rotations, strict=True
            ):
                with self.subTest(plane=plane, angle_deg=angle):
                    self.assertTrue(np.allclose(pose[:3, :3], rotation))

    def test_projection_xz_mixed_rotation(self):
        """
        Checks XZ projection of rotations that are not purely around Y.
        The projected rotation is the one around Y that points the x-axis
        in the same direction as the original x-axis, viewed in XZ.
        """

        def rot(axis: str, angle_deg: float) -> np.ndarray:
            vector = {"x": [1, 0, 0], "y": [0, 1, 0], "z": [0, 0, 1]}[axis]
            return lie.so3_exp(np.deg2rad(angle_deg) * np.array(vector))

        # Rotation around Y, followed by a local rotation around Z.
        # The Z rotation tilts the x-axis out of XZ, so the Y angle is kept,
        # unless it exceeds 90 degrees and turns the x-axis around.
        cases = [
            # (Y, Z) in degrees, expected Y angle after projection.
            ((120, 60), 120),
            ((30, 120), -150),  # Turned around: 30 + 180.
        ]
        for (y, z), expected_y in cases:
            with self.subTest(y=y, z=z):
                rotation = rot("y", y) @ rot("z", z)
                path = PosePath3D(poses_se3=[lie.se3(rotation)])
                path.project(trajectory.Plane.XZ)
                self.assertTrue(
                    np.allclose(
                        path.poses_se3[0][:3, :3], rot("y", expected_y)
                    )
                )

    def test_split_distance_gaps(self):
        """
        Checks if the path can be split correctly at a distance threshold.
        """
        path = PosePath3D(
            poses_se3=[
                lie.se3(r=np.eye(3), t=np.array([0, 0, 0])),
                lie.se3(r=np.eye(3), t=np.array([0, 0, 1])),
                lie.se3(r=np.eye(3), t=np.array([0, 0, 2])),
                lie.se3(r=np.eye(3), t=np.array([0, 0, 4])),
                lie.se3(r=np.eye(3), t=np.array([0, 0, 7])),
                lie.se3(r=np.eye(3), t=np.array([0, 0, 8])),
            ]
        )
        splits = path.split_distance_gaps(1.5)
        self.assertEqual(len(splits), 3)
        self.assertEqual(splits[0].num_poses, 3)
        self.assertEqual(splits[0].path_length, 2.0)
        self.assertEqual(splits[1].num_poses, 1)
        self.assertEqual(splits[1].path_length, 0.0)
        self.assertEqual(splits[2].num_poses, 2)
        self.assertEqual(splits[2].path_length, 1.0)
        splits = path.split_distance_gaps(999.0)
        self.assertEqual(len(splits), 1)
        self.assertEqual(splits[0].num_poses, path.num_poses)


class TestPoseTrajectory3D(unittest.TestCase):
    def test_equals(self):
        traj_1 = helpers.fake_trajectory(10, 1)
        traj_1_copy = copy.deepcopy(traj_1)
        traj_2 = helpers.fake_trajectory(15, 1)
        self.assertTrue(traj_1 == traj_1_copy)
        self.assertFalse(traj_1 == traj_2)
        self.assertTrue(traj_1 != traj_2)
        self.assertFalse(traj_1 != traj_1_copy)

    def test_reduce_to_ids(self):
        traj = helpers.fake_trajectory(10, 1)
        traj.reduce_to_ids([0, 2])
        self.assertEqual(traj.num_poses, 2)
        self.assertEqual(len(traj.timestamps), 2)

    def test_reduce_to_time_range(self):
        """
        Checks if a valid time-range reduces the trajectory correctly.
        """
        traj = helpers.fake_trajectory(10, 1)
        start = 1.2
        end = 7.8
        traj.reduce_to_time_range(start, end)
        self.assertEqual(traj.num_poses, 6)
        self.assertEqual(len(traj.timestamps), 6)
        self.assertGreaterEqual(traj.timestamps[0], start)
        self.assertLessEqual(traj.timestamps[-1], end)

    def test_reduce_to_time_range_with_optional_bounds(self):
        cases = (
            (0.0, None, [0.0, 1.0]),
            (None, 0.0, [-1.0, 0.0]),
            (None, None, [-1.0, 0.0, 1.0]),
        )
        for start, end, expected_timestamps in cases:
            with self.subTest(start=start, end=end):
                traj = helpers.fake_trajectory(3, 1.0, start_time=-1.0)
                traj.reduce_to_time_range(start, end)
                self.assertEqual(traj.num_poses, len(expected_timestamps))
                np.testing.assert_array_equal(
                    traj.timestamps, expected_timestamps
                )

    def test_reduce_empty_trajectory_without_time_bounds(self):
        traj = helpers.fake_trajectory(1, 1.0)
        traj.reduce_to_ids([])
        traj.reduce_to_time_range()
        self.assertEqual(traj.num_poses, 0)

    def test_reduce_to_empty_time_range(self):
        """
        A time-range that doesn't intersect should produce an empty trajectory.
        """
        traj = helpers.fake_trajectory(10, 1)
        start = 42
        end = 666
        traj.reduce_to_time_range(start, end)
        self.assertEqual(traj.num_poses, 0)
        self.assertEqual(len(traj.timestamps), 0)

    def test_check(self):
        self.assertTrue(helpers.fake_trajectory(10, 1).check()[0])
        wrong_traj = helpers.fake_trajectory(10, 1)
        wrong_traj.timestamps[0] = 666
        self.assertFalse(wrong_traj.check()[0])

    def test_get_infos(self):
        helpers.fake_trajectory(10, 1).get_infos()

    def test_get_statistics(self):
        helpers.fake_trajectory(10, 1).get_statistics()

    def test_split_time_gaps(self):
        """
        Checks if the trajectory can be split correctly with a time threshold.
        """
        traj = helpers.fake_trajectory(5, 1.0)
        traj.timestamps[2:5] += 10.0
        traj.timestamps[4] += 10.0
        splits = traj.split_time_gaps(5.0)
        self.assertEqual(len(splits), 3)
        self.assertEqual(splits[0].num_poses, 2)
        self.assertEqual(splits[1].num_poses, 2)
        self.assertEqual(splits[2].num_poses, 1)

    def test_split_speed_outliers(self):
        """
        Checks if the trajectory can be split correctly with a speed threshold.
        """
        traj = PoseTrajectory3D(
            timestamps=np.array([0, 1, 2]),
            poses_se3=[
                lie.se3(r=np.eye(3), t=np.array([0, 0, 0])),
                lie.se3(r=np.eye(3), t=np.array([0, 0, 1])),
                lie.se3(r=np.eye(3), t=np.array([0, 0, 4])),
            ],
        )
        splits = traj.split_speed_outliers(2.0)
        self.assertEqual(len(splits), 2)
        self.assertEqual(splits[0].num_poses, 2)
        self.assertEqual(splits[1].num_poses, 1)

    def _linear_trajectory(self, length=5):
        """
        Helper: a straight-line trajectory with constant identity
        orientation and unit timestamps, used for interpolation tests.
        """
        timestamps = np.arange(length, dtype=float)
        xyz = np.stack(
            [np.zeros(length), np.zeros(length), timestamps], axis=1
        )
        quat_wxyz = np.tile(np.array([1.0, 0.0, 0.0, 0.0]), (length, 1))
        return PoseTrajectory3D(xyz, quat_wxyz, timestamps)

    def test_name_is_preserved(self):
        """
        Checks that trajectories derived from a named one inherit its name.
        """
        traj = self._linear_trajectory(5)
        self.assertIsNone(traj.name)
        traj.name = "test"
        self.assertEqual(traj.interpolate(np.array([0.5])).name, "test")
        self.assertTrue(
            all(s.name == "test" for s in traj.split_time_gaps(0.5))
        )
        self.assertEqual(copy.deepcopy(traj).name, "test")

    def test_interpolate_midpoints(self):
        traj = self._linear_trajectory(5)
        stamps = np.array([0.5, 1.5, 2.5, 3.5])
        interp = traj.interpolate(stamps)
        self.assertEqual(interp.num_poses, 4)
        self.assertTrue(np.allclose(interp.timestamps, stamps))
        # Linear interpolation of z positions.
        self.assertTrue(np.allclose(interp.positions_xyz[:, 2], stamps))

    def test_interpolate_exact_timestamps(self):
        traj = self._linear_trajectory(5)
        stamps = np.array([0.0, 2.0, 4.0])
        interp = traj.interpolate(stamps)
        self.assertTrue(
            np.allclose(interp.positions_xyz, traj.positions_xyz[[0, 2, 4]])
        )
        self.assertTrue(
            np.allclose(
                interp.orientations_quat_wxyz,
                traj.orientations_quat_wxyz[[0, 2, 4]],
            )
        )

    def test_interpolate_clamps_out_of_range(self):
        traj = self._linear_trajectory(5)
        interp = traj.interpolate(np.array([-1.0, 5.0]))
        # Without extrapolation, out-of-range stamps clamp to first/last pose.
        self.assertTrue(
            np.allclose(interp.positions_xyz, traj.positions_xyz[[0, 4]])
        )

    def test_interpolate_extrapolates(self):
        traj = self._linear_trajectory(5)
        interp = traj.interpolate(np.array([5.0]), extrapolate=True)
        # Extrapolated z position follows the line: z = timestamp.
        self.assertAlmostEqual(interp.positions_xyz[0, 2], 5.0)

    def test_interpolate_preserves_unit_quaternions(self):
        timestamps = np.arange(5, dtype=float)
        quat_wxyz = np.array(
            [
                tr.quaternion_from_euler(0.0, 0.0, i * np.pi / 8.0)
                for i in range(5)
            ]
        )
        traj = PoseTrajectory3D(np.zeros((5, 3)), quat_wxyz, timestamps)
        interp = traj.interpolate(np.array([0.5, 2.5]))
        for q in interp.orientations_quat_wxyz:
            self.assertAlmostEqual(np.linalg.norm(q), 1.0, places=9)

    def test_sync_with_interpolation(self):
        """
        Checks the sync.SyncMethod.interpolation option of sync_with().
        """
        sparse = self._linear_trajectory(5)
        stamps = np.arange(0.0, 4.5, 0.5)
        dense = PoseTrajectory3D(
            np.stack(
                [np.zeros(len(stamps)), np.zeros(len(stamps)), stamps], axis=1
            ),
            np.tile(np.array([1.0, 0.0, 0.0, 0.0]), (len(stamps), 1)),
            stamps,
        )
        synced_sparse, synced_dense = sparse.sync_with(
            dense, sync_method=sync.SyncMethod.interpolation
        )
        # The denser trajectory is resampled at the timestamps of the sparser
        # one, which is kept as it is.
        self.assertEqual(synced_sparse.num_poses, sparse.num_poses)
        self.assertEqual(synced_dense.num_poses, sparse.num_poses)
        self.assertTrue(
            np.allclose(synced_dense.timestamps, sparse.timestamps)
        )
        self.assertTrue(
            np.allclose(synced_dense.positions_xyz, sparse.positions_xyz)
        )

    def test_interpolate_single_pose_raises(self):
        traj = self._linear_trajectory(5)
        traj.reduce_to_ids([0])
        with self.assertRaises(trajectory.TrajectoryException):
            traj.interpolate(np.array([0.5]))


class TestTrajectoryAlignment(unittest.TestCase):
    def test_se3_alignment(self):
        traj = helpers.fake_trajectory(1000, 1)
        traj_transformed = copy.deepcopy(traj)
        traj_transformed.transform(lie.random_se3())
        self.assertNotEqual(traj, traj_transformed)
        traj_transformed.align(traj)
        self.assertEqual(traj_transformed, traj)

    def test_sim3_alignment(self):
        traj = helpers.fake_trajectory(1000, 1)
        traj_transformed = copy.deepcopy(traj)
        traj_transformed.transform(lie.random_se3())
        traj_transformed.scale(1.234)
        self.assertNotEqual(traj, traj_transformed)
        traj_transformed.align(traj, correct_scale=True)
        self.assertEqual(traj_transformed, traj)

    def test_scale_correction(self):
        traj = helpers.fake_trajectory(1000, 1)
        traj_transformed = copy.deepcopy(traj)
        traj_transformed.scale(1.234)
        self.assertNotEqual(traj, traj_transformed)
        traj_transformed.align(traj, correct_only_scale=True)
        self.assertEqual(traj_transformed, traj)

    def test_origin_alignment(self):
        traj_1 = helpers.fake_trajectory(1000, 1)
        traj_2 = helpers.fake_trajectory(1000, 1)
        self.assertFalse(np.allclose(traj_1.poses_se3[0], traj_2.poses_se3[0]))
        traj_2.align_origin(traj_1)
        self.assertTrue(np.allclose(traj_1.poses_se3[0], traj_2.poses_se3[0]))

    def test_alignment_degenerate_case(self):
        length = 100
        poses = [lie.random_se3()] * length
        traj_1 = PoseTrajectory3D(
            poses_se3=poses, timestamps=helpers.fake_timestamps(length, 1, 0.0)
        )
        traj_2 = copy.deepcopy(traj_1)
        traj_2.transform(lie.random_se3())
        traj_2.scale(1.234)
        self.assertNotEqual(traj_1, traj_2)

        with self.assertRaises(GeometryException):
            traj_1.align(traj_2)

        with self.assertRaises(GeometryException):
            traj_1.align(traj_2, correct_scale=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
