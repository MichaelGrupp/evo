"""Compare map and odometry increments for the same tracked body.

Run python contrib/paired_rpe.py map.tum odom.tum > steps.csv
Use synchronized TUM exports with the same sampling schedule. Split at
tracking gaps and odometry resets. Each row spans adjacent timestamps in
the union of both files. Blank fields indicate missing endpoints.

A change in map-to-odom can produce a large relative pose error even
during slow motion. Neither stream is assumed to be ground truth.
"""

import argparse
import csv
import sys
from itertools import pairwise

import numpy as np

from evo.core import lie_algebra as lie
from evo.core.metrics import RPE
from evo.tools.file_interface import read_tum_trajectory_file


def load(path):
    traj = read_tum_trajectory_file(path)
    valid, details = traj.check()
    if not valid or not np.isfinite(traj.timestamps).all():
        raise ValueError(f"Invalid trajectory {path}: {details}")
    if not np.isfinite(traj.positions_xyz).all():
        raise ValueError(f"Non-finite position in {path}")
    return dict(zip(traj.timestamps, traj.poses_se3, strict=True))


def distance(poses, start, end):
    if start in poses and end in poses:
        return np.linalg.norm(poses[end][:3, 3] - poses[start][:3, 3])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("map_poses", type=load)
    parser.add_argument("odom_poses", type=load)
    args = parser.parse_args()
    poses, odom = args.map_poses, args.odom_poses
    writer = csv.writer(sys.stdout)
    writer.writerow(["start", "end", "map_m", "odom_m", "rpe_m", "rpe_deg"])
    for a, b in pairwise(sorted(poses.keys() | odom.keys())):
        dm = distance(poses, a, b)
        do = distance(odom, a, b)
        if dm is None or do is None:
            writer.writerow([a, b, dm, do, None, None])
            continue
        error = RPE.rpe_base(odom[a], odom[b], poses[a], poses[b])
        trans = np.linalg.norm(error[:3, 3])
        angle = lie.so3_log_angle(error[:3, :3], degrees=True)
        writer.writerow([a, b, dm, do, trans, angle])


if __name__ == "__main__":
    main()
