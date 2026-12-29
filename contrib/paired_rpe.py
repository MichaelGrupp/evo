"""Compare map and odometry steps for the same tracked body.

    evo_rpe tum odom.tum map.tum -r trans_part --save_results trans.zip
    evo_rpe tum odom.tum map.tum -r angle_deg --save_results rot.zip
    python contrib/paired_rpe.py trans.zip rot.zip > steps.csv

Use the same inputs and options for both runs. Split at tracking gaps
and resets before running evo_rpe. Each row spans one associated frame
pair, with timestamps from the estimate (map). Neither stream is assumed
to be ground truth.
"""

import argparse
import csv
import sys

import numpy as np

from evo.core.metrics import RPE, PoseRelation
from evo.tools.file_interface import load_res_file


def load(path, relation):
    result = load_res_file(path)
    titles = tuple(str(RPE(relation, all_pairs=p)) for p in (False, True))
    if not result.info["title"].startswith(titles):
        raise ValueError(f"Expected one-frame {relation.value} RPE in {path}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("translation")
    parser.add_argument("rotation")
    args = parser.parse_args()
    try:
        trans = load(args.translation, PoseRelation.translation_part)
        rot = load(args.rotation, PoseRelation.rotation_angle_deg)
    except ValueError as exc:
        parser.error(str(exc))

    for key in ("ref_name", "est_name"):
        if trans.info[key] != rot.info[key]:
            parser.error(f"Results differ in {key}")
    a, b = trans.np_arrays, rot.np_arrays
    for key in (
        "timestamps",
        "seconds_from_start",
        "distances",
        "distances_from_start",
    ):
        if key not in a or key not in b or not np.array_equal(a[key], b[key]):
            parser.error(f"Missing or mismatched {key}")

    end = a["timestamps"]
    errors = a["error_array"], b["error_array"]
    if not end.size or any(x.shape != end.shape for x in errors):
        parser.error("Expected one error per timestamp")
    start = np.r_[end[0] - a["seconds_from_start"][0], end[:-1]]
    map_m = np.diff(a["distances"], prepend=0)
    odom_m = np.diff(a["distances_from_start"], prepend=0)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["start", "end", "map_m", "odom_m", "rpe_m", "rpe_deg"])
    writer.writerows(zip(start, end, map_m, odom_m, *errors, strict=True))


if __name__ == "__main__":
    main()
