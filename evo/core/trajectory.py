# -*- coding: UTF8 -*-
"""
some functions for trajectories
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

import logging
import typing
from enum import Enum, unique
from functools import cached_property
from itertools import pairwise

import numpy as np

import evo.core.geometry as geometry
import evo.core.transformations as tr
from evo import EvoException
from evo.core import filters
from evo.core import lie_algebra as lie
from evo.core.pose_cache import PoseCache
from evo.core.sync_method import SyncMethod

logger = logging.getLogger(__name__)


class TrajectoryException(EvoException):
    pass


@unique
class Plane(Enum):
    """
    Planes embedded in R3, e.g. for projection purposes.
    """

    XY = "xy"
    XZ = "xz"
    YZ = "yz"


class PosePath3D(object):
    """
    just a path, no temporal information
    also: base class for real trajectory
    """

    def __init__(
        self,
        positions_xyz: np.ndarray | None = None,
        orientations_quat_wxyz: np.ndarray | None = None,
        poses_se3: typing.Sequence[np.ndarray] | None = None,
        meta: dict | None = None,
        name: str | None = None,
    ):
        """
        :param positions_xyz: nx3 list of x,y,z positions
        :param orientations_quat_wxyz: nx4 list of quaternions (w,x,y,z format)
        :param poses_se3: list of SE(3) poses
        :param meta: optional metadata
        :param name: optional name of the data source, e.g. a file path or a
                     topic. Used as label in logging and other output.
        """
        self._cache = PoseCache(
            positions_xyz=positions_xyz,
            orientations_quat_wxyz=orientations_quat_wxyz,
            poses_se3=poses_se3,
        )
        if self._cache.num_poses == 0:
            raise TrajectoryException("pose data is empty")
        self.meta = {} if meta is None else meta
        self.name = name
        self._projected = False

    def __str__(self) -> str:
        return f"{self.num_poses} poses, {self.path_length:.3f}m path length"

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, PosePath3D):
            return False
        if not self.num_poses == other.num_poses:
            return False
        equal = True
        equal &= all(
            [
                np.allclose(p1, p2)
                for p1, p2 in zip(self.poses_se3, other.poses_se3)
            ]
        )
        # q and -q represent the same rotation, check sign per pose.
        q1, q2 = self.orientations_quat_wxyz, other.orientations_quat_wxyz
        equal &= bool(
            np.all(
                np.all(np.isclose(q1, q2), axis=1)
                | np.all(np.isclose(q1, -q2), axis=1)
            )
        )
        equal &= np.allclose(self.positions_xyz, other.positions_xyz)
        return equal

    def __ne__(self, other: object) -> bool:
        return not self == other

    @property
    def positions_xyz(self) -> np.ndarray:
        return self._cache.positions_xyz

    @property
    def distances(self) -> np.ndarray:
        return self._cache.distances

    @property
    def orientations_quat_wxyz(self) -> np.ndarray:
        return self._cache.orientations_quat_wxyz

    def get_orientations_euler(self, axes="sxyz") -> np.ndarray:
        if self._cache.has_poses_se3():
            return np.array(
                [
                    tr.euler_from_matrix(p, axes=axes)
                    for p in self._cache.poses_se3
                ]
            )
        return np.array(
            [
                tr.euler_from_quaternion(q, axes=axes)
                for q in self._cache.orientations_quat_wxyz
            ]
        )

    @property
    def poses_se3(self) -> typing.Sequence[np.ndarray]:
        return self._cache.poses_se3

    @property
    def num_poses(self) -> int:
        return self._cache.num_poses

    @property
    def path_length(self) -> float:
        """
        calculates the path length (arc-length)
        :return: path length in meters
        """
        return self._cache.path_length

    # self.__dict__ keys of caches of derived values.
    _DERIVED_CACHES: tuple[str, ...] = ()

    def _register_derived(self, name: str) -> None:
        cls = type(self)
        if name not in cls._DERIVED_CACHES:
            cls._DERIVED_CACHES = (*cls._DERIVED_CACHES, name)

    def _drop_derived(self) -> None:
        for name in self._DERIVED_CACHES:
            self.__dict__.pop(name, None)

    def transform(
        self, t: np.ndarray, right_mul: bool = False, propagate: bool = False
    ) -> None:
        """
        apply a left or right multiplicative transformation to the whole path
        :param t: a 4x4 transformation matrix (e.g. SE(3) or Sim(3))
        :param right_mul: whether to apply it right-multiplicative or not
        :param propagate: whether to propagate drift with RHS transformations
        """
        poses = self._cache.poses_se3
        if right_mul and not propagate:
            # Transform each pose individually.
            new_poses = [np.dot(p, t) for p in poses]
        elif right_mul and propagate:
            # Transform each pose and propagate resulting drift to the next.
            ids = np.arange(0, self.num_poses, 1, dtype=int)
            rel_poses = [
                lie.relative_se3(poses[int(i)], poses[int(j)]).dot(t)
                for i, j in zip(ids, ids[1:])
            ]
            new_poses = [poses[0]]
            for i, j in zip(ids[:-1], ids):
                new_poses.append(new_poses[j].dot(rel_poses[i]))
        else:
            new_poses = [np.dot(t, p) for p in poses]
        self._cache.replace_poses_se3(new_poses)
        self._drop_derived()

    def scale(self, s: float) -> None:
        """
        apply a scaling to the whole path
        :param s: scale factor
        """
        self._cache.scale_translations(s)
        self._drop_derived()

    def project(self, plane: Plane) -> None:
        """
        Projects the positions and orientations of the path into a plane.
        :param plane: desired plane into which the poses will be projected
        """
        if self._projected:
            raise TrajectoryException("path was already projected once")
        # The normal dimension and the Euler angle that gives the full
        # [-pi, pi] rotation around it. XZ uses sxzy because sxyz pitch is
        # limited to [-pi/2, pi/2].
        if plane == Plane.XY:
            null_dim, axes, index = 2, "sxyz", 2
        elif plane == Plane.XZ:
            null_dim, axes, index = 1, "sxzy", 2
        elif plane == Plane.YZ:
            null_dim, axes, index = 0, "sxyz", 0
        else:
            raise TrajectoryException(f"unknown projection plane {plane}")

        # Project poses and rotations (forcing to angle around normal).
        rotation_axis = np.zeros(3)
        rotation_axis[null_dim] = 1
        for pose in self._cache.poses_se3:
            pose[null_dim, 3] = 0
            angle = tr.euler_from_matrix(pose[:3, :3], axes)[index]
            pose[:3, :3] = lie.so3_exp(rotation_axis * angle)

        # Poses were mutated in place; cached xyz/quat must be re-derived.
        self._cache.invalidate_xyz_quat()
        self._drop_derived()
        self._projected = True

    def align(
        self,
        traj_ref: "PosePath3D",
        correct_scale: bool = False,
        correct_only_scale: bool = False,
        n: int = -1,
    ) -> geometry.UmeyamaResult:
        """
        align to a reference trajectory using Umeyama alignment
        :param traj_ref: reference trajectory
        :param correct_scale: set to True to adjust also the scale
        :param correct_only_scale: set to True to correct the scale, but not the pose
        :param n: the number of poses to use, counted from the start (default: all)
        :return: the result parameters of the Umeyama algorithm
        """
        with_scale = correct_scale or correct_only_scale
        if correct_only_scale:
            logger.debug("Correcting scale...")
        else:
            logger.debug(
                "Aligning using Umeyama's method..."
                + (" (with scale correction)" if with_scale else "")
            )
        if n == -1:
            r_a, t_a, s = geometry.umeyama_alignment(
                self.positions_xyz.T, traj_ref.positions_xyz.T, with_scale
            )
        else:
            r_a, t_a, s = geometry.umeyama_alignment(
                self.positions_xyz[:n, :].T,
                traj_ref.positions_xyz[:n, :].T,
                with_scale,
            )

        if not correct_only_scale:
            logger.debug(
                f"Rotation of alignment:\n{r_a}\nTranslation of alignment:\n{t_a}"
            )
        logger.debug(f"Scale correction: {s}")

        if correct_only_scale:
            self.scale(s)
        elif correct_scale:
            self.scale(s)
            self.transform(lie.se3(r_a, t_a))
        else:
            self.transform(lie.se3(r_a, t_a))

        return r_a, t_a, s

    def align_origin(self, traj_ref: "PosePath3D") -> np.ndarray:
        """
        align the origin to the origin of a reference trajectory
        :param traj_ref: reference trajectory
        :return: the used transformation
        """
        if self.num_poses == 0 or traj_ref.num_poses == 0:
            raise TrajectoryException("can't align an empty trajectory...")
        traj_origin = self.poses_se3[0]
        traj_ref_origin = traj_ref.poses_se3[0]
        to_ref_origin = np.dot(traj_ref_origin, lie.se3_inverse(traj_origin))
        logger.debug(f"Origin alignment transformation:\n{to_ref_origin}")
        self.transform(to_ref_origin)
        return to_ref_origin

    def reduce_to_ids(self, ids: typing.Sequence[int] | np.ndarray) -> None:
        """
        reduce the elements to the ones specified in ids
        :param ids: list of integer indices
        """
        self._cache.reduce_to_ids(ids)
        self._drop_derived()

    def downsample(self, num_poses: int) -> None:
        """
        Downsample the trajectory to the specified number of poses
        with a simple evenly spaced sampling.
        Does nothing if the trajectory already has less or equal poses.
        :param num_poses: number of poses to keep
        """
        if self.num_poses <= num_poses:
            return
        if num_poses < 1:
            raise TrajectoryException("can't downsample to less than one pose")
        ids = np.linspace(0, self.num_poses - 1, num_poses, dtype=int)
        self.reduce_to_ids(ids)

    def motion_filter(
        self,
        distance_threshold: float,
        angle_threshold: float,
        degrees: bool = False,
    ) -> None:
        """
        Filters the trajectory by its motion if either the accumulated distance
        or rotation angle is exceeded.
        :param distance_threshold: the distance threshold in meters
        :param angle_threshold: the angle threshold in radians
                                (or degrees if degrees=True)
        :param degrees: set to True if angle_threshold is in degrees
        """
        filtered_ids = filters.filter_by_motion(
            self.poses_se3, distance_threshold, angle_threshold, degrees
        )
        self.reduce_to_ids(filtered_ids)

    def _jumps(self, dist: float) -> np.ndarray:
        jumps = np.where(self.distances[1:] - self.distances[:-1] > dist)
        if len(jumps[0]) == 0:
            return np.array([0, self.num_poses])
        return np.concatenate([[0], jumps[0] + 1, [self.num_poses]])

    def split_distance_gaps(
        self, dist: float
    ) -> typing.Sequence["PosePath3D"]:
        """
        Determines translation gaps in the path and splits it into multiple
        paths at the gaps.
        :param dist: distance threshold for gap detection in meters
        """
        if self.num_poses < 2:
            return [self]
        jumps = self._jumps(dist)
        return [
            PosePath3D(
                poses_se3=self.poses_se3[jumps[i] : jumps[i + 1]],
                name=self.name,
            )
            for i in range(len(jumps) - 1)
        ]

    def check(self) -> tuple[bool, dict]:
        """
        checks if the data is valid
        :return: True/False, dictionary with some detailed infos
        """
        if self.num_poses == 0:
            return True, {}
        same_len = (
            self.positions_xyz.shape[0]
            == self.orientations_quat_wxyz.shape[0]
            == len(self.poses_se3)
        )
        se3_valid = all([lie.is_se3(p) for p in self.poses_se3])
        norms = np.linalg.norm(self.orientations_quat_wxyz, axis=1)
        quat_normed = np.allclose(norms, np.ones(norms.shape))
        valid = same_len and se3_valid and quat_normed
        details = {
            "array shapes": (
                "ok" if same_len else "invalid (lists must have same length)"
            ),
            "SE(3) conform": (
                "yes"
                if se3_valid
                else "no (poses are not valid SE(3) matrices)"
            ),
            "quaternions": (
                "ok" if quat_normed else "invalid (must be unit quaternions)"
            ),
        }
        return valid, details

    def get_infos(self) -> dict:
        """
        :return: dictionary with some infos about the path
        """
        return {
            "nr. of poses": self.num_poses,
            "path length (m)": self.path_length,
            "pos_start (m)": self.positions_xyz[0],
            "pos_end (m)": self.positions_xyz[-1],
        }

    def get_statistics(self) -> dict:
        if self.num_poses < 2:
            return {}
        return {}  # no idea yet


class PoseTrajectory3D(PosePath3D, object):
    """
    a PosePath with temporal information
    """

    def __init__(
        self,
        positions_xyz: np.ndarray | None = None,
        orientations_quat_wxyz: np.ndarray | None = None,
        timestamps: np.ndarray | None = None,
        poses_se3: typing.Sequence[np.ndarray] | None = None,
        meta: dict | None = None,
        name: str | None = None,
    ):
        """
        :param timestamps: optional nx1 list of timestamps
        """
        super(PoseTrajectory3D, self).__init__(
            positions_xyz, orientations_quat_wxyz, poses_se3, meta, name
        )
        # this is a bit ugly...
        if timestamps is None:
            raise TrajectoryException("no timestamps provided")
        self.timestamps = np.array(timestamps)

    def __str__(self) -> str:
        s = super(PoseTrajectory3D, self).__str__()
        return (
            s + f", {self.timestamps[-1] - self.timestamps[0]:.3f}s duration"
        )

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, PoseTrajectory3D):
            return False
        if not self.num_poses == other.num_poses:
            return False
        equal = super(PoseTrajectory3D, self).__eq__(other)
        equal &= np.allclose(self.timestamps, other.timestamps)
        return equal

    def __ne__(self, other: object) -> bool:
        return not self == other

    @cached_property
    def speeds(self) -> np.ndarray:
        """
        :return: array with speed of motion between poses
        """
        self._register_derived("speeds")
        if self.num_poses < 2:
            return np.array([])
        return np.array(
            [
                calc_speed(
                    self.positions_xyz[i],
                    self.positions_xyz[i + 1],
                    self.timestamps[i],
                    self.timestamps[i + 1],
                )
                for i in range(len(self.positions_xyz) - 1)
            ]
        )

    def reduce_to_ids(self, ids: typing.Sequence[int] | np.ndarray) -> None:
        super(PoseTrajectory3D, self).reduce_to_ids(ids)
        self.timestamps = self.timestamps[ids]

    def reduce_to_time_range(
        self,
        start_timestamp: float | None = None,
        end_timestamp: float | None = None,
    ):
        """
        Removes elements with timestamps outside of the specified time range.
        :param start_timestamp: any data with lower timestamp is removed
                                if None: current start timestamp
        :param end_timestamp: any data with larger timestamp is removed
                              if None: current end timestamp
        """
        if start_timestamp is None and end_timestamp is None:
            return
        if self.num_poses == 0:
            raise TrajectoryException("trajectory is empty")
        if start_timestamp is None:
            start_timestamp = self.timestamps[0]
        else:
            logger.info(f"Using time range start: {start_timestamp}s")
        if end_timestamp is None:
            end_timestamp = self.timestamps[-1]
        else:
            logger.info(f"Using time range end: {end_timestamp}s")
        if start_timestamp > end_timestamp:
            raise TrajectoryException(
                "start_timestamp is greater than end_timestamp "
                f"({start_timestamp} > {end_timestamp})"
            )
        ids = np.where(
            np.logical_and(
                self.timestamps >= start_timestamp,
                self.timestamps <= end_timestamp,
            )
        )[0]
        self.reduce_to_ids(ids)

    def interpolate(
        self,
        timestamps: np.ndarray,
        extrapolate: bool = False,
    ) -> "PoseTrajectory3D":
        """
        Interpolates the trajectory at the given timestamps using linear
        interpolation for the positions and spherical linear interpolation
        (slerp) for the orientations.

        :param timestamps: timestamps at which to interpolate the poses
        :param extrapolate: if False (default), timestamps outside of the
                            trajectory's time range are clamped to the first
                            or last pose; if True, the first/last segment is
                            used to extrapolate linearly (positions) and via
                            slerp (orientations)
        :return: a new PoseTrajectory3D with the interpolated poses
        """
        timestamps, idx, frac = self._interpolation_weights(
            timestamps, extrapolate
        )

        xyz = self.positions_xyz[idx - 1] + frac[:, None] * (
            self.positions_xyz[idx] - self.positions_xyz[idx - 1]
        )

        quat_wxyz = self.orientations_quat_wxyz
        quats = [
            tr.quaternion_slerp(
                quat_wxyz[idx[i] - 1], quat_wxyz[idx[i]], float(frac[i])
            )
            for i in range(len(timestamps))
        ]
        return PoseTrajectory3D(
            xyz, np.array(quats), timestamps, meta=self.meta, name=self.name
        )

    def _interpolation_weights(
        self, timestamps: np.ndarray, extrapolate: bool
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """
        For each requested timestamp, finds the pair of poses to interpolate
        between and the fraction of the way from the first to the second.
        :return: (timestamps as 1D float array, index of the second pose of
                 each pair, fraction)
        """
        if self.num_poses < 2:
            raise TrajectoryException(
                "can't interpolate a trajectory with less than two poses"
            )
        timestamps = np.asarray(timestamps, dtype=float)
        if timestamps.ndim == 0:
            timestamps = timestamps.reshape(1)

        # Index of the first pose with a timestamp >= the requested one.
        idx = np.searchsorted(self.timestamps, timestamps, side="left")
        idx = np.clip(idx, 1, self.num_poses - 1)

        t_prev = self.timestamps[idx - 1]
        t_next = self.timestamps[idx]
        dt = t_next - t_prev
        frac = (timestamps - t_prev) / np.where(dt > 0.0, dt, 1.0)
        frac = np.where(dt > 0.0, frac, 0.0)
        if not extrapolate:
            frac = np.clip(frac, 0.0, 1.0)
        return timestamps, idx, frac

    def _segment(self, start: int, end: int) -> "PoseTrajectory3D":
        """
        :return: a new trajectory with the poses in [start, end)
        """
        return PoseTrajectory3D(
            timestamps=self.timestamps[start:end],
            poses_se3=self.poses_se3[start:end],
            name=self.name,
        )

    def _split_at(
        self, bounds: np.ndarray
    ) -> typing.Sequence["PoseTrajectory3D"]:
        """
        :param bounds: ascending indices, starting with 0 and ending with
                       num_poses; segment i covers [bounds[i], bounds[i + 1])
        """
        return [
            self._segment(int(start), int(end))
            for start, end in pairwise(bounds)
        ]

    def sync_with(
        self,
        other: "PoseTrajectory3D",
        *,
        sync_method: SyncMethod = SyncMethod.nearest_time,
        max_diff: float = 0.01,
        offset_2: float = 0.0,
    ) -> tuple["PoseTrajectory3D", "PoseTrajectory3D"]:
        """
        Synchronizes this trajectory with another one in time, see
        sync.associate_trajectories().
        Doesn't modify the trajectories, synced copies are returned.

        :param other: the other trajectory to sync with
        :param sync_method: SyncMethod to use for the synchronization
        :param max_diff: max. allowed absolute time difference for associating
        :param offset_2: optional time offset of the other trajectory
        :return: synced copies of (self, other)
        """
        # Imported here because the sync module imports this module.
        from evo.core import sync

        return sync.associate_trajectories(
            self,
            other,
            sync_method=sync_method,
            max_diff=max_diff,
            offset_2=offset_2,
        )

    def split_time_gaps(
        self, dt: float
    ) -> typing.Sequence["PoseTrajectory3D"]:
        """
        Determines time gaps in the trajectory and splits it into multiple
        trajectories at the gaps.
        :param dt: time threshold for gap detection in seconds
        """
        if self.num_poses < 2:
            return [self]
        gaps = np.where(self.timestamps[1:] - self.timestamps[:-1] > dt)[0]
        if len(gaps) == 0:
            return [self]
        gaps = np.concatenate([[0], gaps + 1, [self.num_poses]])
        return self._split_at(gaps)

    def split_distance_gaps(
        self, dist: float
    ) -> typing.Sequence["PoseTrajectory3D"]:
        """
        Determines translation gaps in the path and splits it into multiple
        trajectories at the gaps.
        :param dist: distance threshold for gap detection in meters
        """
        if self.num_poses < 2:
            return [self]
        return self._split_at(self._jumps(dist))

    def split_speed_outliers(
        self, v_max: float
    ) -> typing.Sequence["PoseTrajectory3D"]:
        """
        Splits the trajectory into multiple trajectories at speed outliers.
        Can be used for example to handle jumps due to tracking loss.

        :param v_max: speed threshold for outlier detection in m/s
        """
        if self.num_poses < 2:
            return [self]
        speeds = self.speeds
        outliers = np.where(speeds > v_max)[0]
        if len(outliers) == 0:
            return [self]
        jumps = np.concatenate([[0], outliers + 1, [self.num_poses]])
        return self._split_at(jumps)

    def check(self) -> tuple[bool, dict]:
        if self.num_poses == 0:
            return True, {}
        valid, details = super(PoseTrajectory3D, self).check()
        len_stamps_valid = len(self.timestamps) == len(self.positions_xyz)
        valid &= len_stamps_valid
        details["nr. of stamps"] = "ok" if len_stamps_valid else "wrong"
        stamps_ascending = bool(
            np.all(np.sort(self.timestamps) == self.timestamps)
        )
        stamps_ascending &= np.unique(self.timestamps).size == len(
            self.timestamps
        )
        valid &= stamps_ascending
        if stamps_ascending:
            details["timestamps"] = "ok"
        else:
            details["timestamps"] = "wrong, not ascending or duplicates"
        return valid, details

    def get_infos(self) -> dict:
        """
        :return: dictionary with some infos about the trajectory
        """
        infos = super(PoseTrajectory3D, self).get_infos()
        infos["duration (s)"] = self.timestamps[-1] - self.timestamps[0]
        infos["t_start (s)"] = self.timestamps[0]
        infos["t_end (s)"] = self.timestamps[-1]
        return infos

    def get_statistics(self) -> dict:
        """
        :return: dictionary with some statistics of the trajectory
        """
        if self.num_poses < 2:
            return {}
        stats = super(PoseTrajectory3D, self).get_statistics()
        try:
            speeds = self.speeds
            vmax = speeds.max()
            vmin = speeds.min()
            vmean = speeds.mean()
            delta_ts = self.timestamps[1:] - self.timestamps[:-1]
            stats.update(
                {
                    "v_max (m/s)": vmax,
                    "v_min (m/s)": vmin,
                    "v_avg (m/s)": vmean,
                    "v_max (km/h)": vmax * 3.6,
                    "v_min (km/h)": vmin * 3.6,
                    "v_avg (km/h)": vmean * 3.6,
                    "dt_max (s)": delta_ts.max(),
                    "dt_min (s)": delta_ts.min(),
                    "dt_avg (s)": delta_ts.mean(),
                }
            )
        except TrajectoryException as error:
            logger.warning(f"Failed to compute all trajectory stats: {error}")
        return stats


class StateTrajectory3D(PoseTrajectory3D):
    """
    A PosePath with temporal and velocity information
    """

    def __init__(
        self,
        positions_xyz: np.ndarray | None = None,
        orientations_quat_wxyz: np.ndarray | None = None,
        velocities_xyz: np.ndarray | None = None,
        timestamps: np.ndarray | None = None,
        poses_se3: typing.Sequence[np.ndarray] | None = None,
        meta: dict | None = None,
        name: str | None = None,
    ):
        """
        :param velocities_xyz: nx3 list of x,y,z linear velocities (required)
        :param timestamps: nx1 list of timestamps
        """
        super().__init__(
            positions_xyz,
            orientations_quat_wxyz,
            timestamps,
            poses_se3,
            meta,
            name,
        )

        if velocities_xyz is None:
            raise TrajectoryException("no velocities provided")

        self.velocities_xyz = np.array(velocities_xyz, dtype=float)
        expected_shape = (self.num_poses, 3)
        if self.velocities_xyz.shape != expected_shape:
            raise TrajectoryException(
                f"velocities_xyz must have shape {expected_shape}, "
                f"got {self.velocities_xyz.shape}"
            )

    def __eq__(self, other: object) -> bool:
        # A plain PoseTrajectory3D has no velocities, so it's never equal.
        if not isinstance(other, StateTrajectory3D):
            return False
        if not self.num_poses == other.num_poses:
            return False
        equal = super().__eq__(other)
        equal &= np.allclose(self.velocities_xyz, other.velocities_xyz)
        return bool(equal)

    def __ne__(self, other: object) -> bool:
        return not self == other

    def check(self) -> tuple[bool, dict]:
        """
        checks if the poses, timestamps and velocities are valid,
        i.e. the base checks plus velocities of shape (num_poses, 3)
        :return: True/False, dictionary with some detailed infos
        """
        if self.num_poses == 0:
            return True, {}
        valid, details = super().check()
        expected_shape = (self.num_poses, 3)
        velocities_valid = np.shape(self.velocities_xyz) == expected_shape
        valid &= velocities_valid
        if velocities_valid:
            details["velocities"] = "ok"
        else:
            details["velocities"] = (
                f"wrong shape {np.shape(self.velocities_xyz)}, "
                f"expected {expected_shape}"
            )
        return valid, details

    def transform(
        self, t: np.ndarray, right_mul: bool = False, propagate: bool = False
    ) -> None:
        """
        apply a left or right multiplicative transformation to the whole path
        Velocities are in the world frame, so a left-multiplied transformation
        rotates (and for Sim(3), scales) them. A right-multiplied one changes
        only the body frame and leaves them unchanged.
        :param t: a 4x4 transformation matrix (e.g. SE(3) or Sim(3))
        :param right_mul: whether to apply it right-multiplicative or not
        :param propagate: whether to propagate drift with RHS transformations
        """
        super().transform(t, right_mul, propagate)
        if not right_mul:
            # Row-wise v' = sR @ v, with sR the upper-left 3x3 block of t.
            self.velocities_xyz = self.velocities_xyz @ t[:3, :3].T

    def scale(self, s: float) -> None:
        """
        apply a scaling to the whole path, including the velocities
        :param s: scale factor
        """
        super().scale(s)
        self.velocities_xyz = self.velocities_xyz * s

    def project(self, plane: Plane) -> None:
        """
        Projects the poses and the velocities into a plane.
        :param plane: desired plane into which the poses will be projected
        """
        super().project(plane)
        null_dim = {Plane.XY: 2, Plane.XZ: 1, Plane.YZ: 0}[plane]
        self.velocities_xyz[:, null_dim] = 0

    def interpolate(
        self,
        timestamps: np.ndarray,
        extrapolate: bool = False,
    ) -> "StateTrajectory3D":
        """
        Interpolates the trajectory at the given timestamps, see
        PoseTrajectory3D.interpolate(). Velocities are interpolated linearly.
        :param timestamps: timestamps at which to interpolate
        :param extrapolate: see PoseTrajectory3D.interpolate()
        :return: a new StateTrajectory3D with the interpolated states
        """
        poses = super().interpolate(timestamps, extrapolate)
        _, idx, frac = self._interpolation_weights(timestamps, extrapolate)
        velocities = self.velocities_xyz[idx - 1] + frac[:, None] * (
            self.velocities_xyz[idx] - self.velocities_xyz[idx - 1]
        )
        return StateTrajectory3D(
            poses.positions_xyz,
            poses.orientations_quat_wxyz,
            velocities,
            poses.timestamps,
            meta=self.meta,
            name=self.name,
        )

    def _segment(self, start: int, end: int) -> "StateTrajectory3D":
        """
        :return: a new trajectory with the states in [start, end)
        """
        return StateTrajectory3D(
            velocities_xyz=self.velocities_xyz[start:end],
            timestamps=self.timestamps[start:end],
            poses_se3=self.poses_se3[start:end],
            name=self.name,
        )

    def get_infos(self) -> dict:
        """
        :return: dictionary with some infos about the trajectory
        """
        infos = super().get_infos()
        infos["vel_start (m/s)"] = self.velocities_xyz[0]
        infos["vel_end (m/s)"] = self.velocities_xyz[-1]
        return infos

    def get_statistics(self) -> dict:
        """
        :return: dictionary with some statistics of the trajectory.
                 The "v_*" entries are speeds estimated from the positions,
                 the "vel_norm_*" entries come from the stored velocities.
        """
        if self.num_poses < 2:
            return {}
        stats = super().get_statistics()
        norms = np.linalg.norm(self.velocities_xyz, axis=1)
        stats.update(
            {
                "vel_norm_max (m/s)": float(norms.max()),
                "vel_norm_min (m/s)": float(norms.min()),
                "vel_norm_avg (m/s)": float(norms.mean()),
            }
        )
        return stats

    def reduce_to_ids(self, ids: typing.Sequence[int] | np.ndarray) -> None:
        """
        Reduce the poses, timestamps and velocities to the ones specified in ids
        :param ids: list of integer indices
        """
        super().reduce_to_ids(ids)
        self.velocities_xyz = self.velocities_xyz[ids]


class Trajectory(PoseTrajectory3D):
    pass  # TODO compat


def calc_speed(
    xyz_1: np.ndarray, xyz_2: np.ndarray, t_1: float, t_2: float
) -> float:
    """
    :param xyz_1: position at timestamp 1
    :param xyz_2: position at timestamp 2
    :param t_1: timestamp 1
    :param t_2: timestamp 2
    :return: speed in m/s
    """
    if (t_2 - t_1) <= 0:
        raise TrajectoryException(
            "bad timestamps: " + str(t_1) + " & " + str(t_2)
        )
    return float(np.linalg.norm(xyz_2 - xyz_1) / (t_2 - t_1))


def merge(trajectories: typing.Sequence[PoseTrajectory3D]) -> PoseTrajectory3D:
    """
    Merges multiple trajectories into a single, timestamp-sorted one.
    :param trajectories: list of PoseTrajectory3D objects
    :return: merged StateTrajectory3D if all inputs are StateTrajectory3D,
             otherwise a merged PoseTrajectory3D (without velocities)
    """
    merged_stamps = np.concatenate([t.timestamps for t in trajectories])
    merged_xyz = np.concatenate([t.positions_xyz for t in trajectories])
    merged_quat = np.concatenate(
        [t.orientations_quat_wxyz for t in trajectories]
    )
    order = merged_stamps.argsort()
    merged_stamps = merged_stamps[order]
    merged_xyz = merged_xyz[order]
    merged_quat = merged_quat[order]
    if all(isinstance(t, StateTrajectory3D) for t in trajectories):
        merged_velocities = np.concatenate(
            [t.velocities_xyz for t in trajectories]  # type: ignore[attr-defined]
        )[order]
        return StateTrajectory3D(
            merged_xyz, merged_quat, merged_velocities, merged_stamps
        )
    return PoseTrajectory3D(merged_xyz, merged_quat, merged_stamps)
