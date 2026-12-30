"""
CLI run() for the relative pose error (RPE) metric.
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

import logging
from typing import TYPE_CHECKING

import evo.cli.common_ape_rpe as common
from evo.core import metrics
from evo.core.sync import SyncMethod
from evo.core.trajectory import Plane, PoseTrajectory3D
from evo.main_rpe import rpe
from evo.tools import file_interface, log
from evo.tools.settings import SETTINGS

if TYPE_CHECKING:
    import argparse

logger = logging.getLogger(__name__)

SEP = "-" * 80


def run(args: argparse.Namespace) -> None:
    log.configure_logging(
        args.verbose, args.silent, args.debug, local_logfile=args.logfile
    )
    if args.debug:
        from pprint import pformat

        parser_str = pformat({arg: getattr(args, arg) for arg in vars(args)})
        logger.debug(f"main_parser config:\n{parser_str}")
    logger.debug(SEP)

    traj_ref, traj_est = common.load_trajectories(args)
    pose_relation = common.get_pose_relation(args)
    delta_unit = common.get_delta_unit(args)
    change_unit = metrics.Unit(args.change_unit) if args.change_unit else None
    plane = Plane(args.project_to_plane) if args.project_to_plane else None

    traj_ref_full = None
    if args.plot_full_ref:
        import copy

        traj_ref_full = copy.deepcopy(traj_ref)

    # Downsample or filtering has to be done before synchronization.
    # Otherwise filtering might mess up the sync.
    common.downsample_or_filter(args, traj_ref, traj_est)

    if isinstance(traj_ref, PoseTrajectory3D) and isinstance(
        traj_est, PoseTrajectory3D
    ):
        logger.debug(SEP)
        traj_ref.reduce_to_time_range(args.t_start, args.t_end)
        sync_method = SyncMethod(args.sync_method)
        logger.debug(
            f"Synchronizing trajectories ({sync_method.value} method)..."
        )
        traj_ref, traj_est = traj_ref.sync_with(
            traj_est,
            sync_method=sync_method,
            max_diff=args.t_max_diff,
            offset_2=args.t_offset,
        )

    result = rpe(
        traj_ref=traj_ref,
        traj_est=traj_est,
        pose_relation=pose_relation,
        delta=args.delta,
        delta_unit=delta_unit,
        all_pairs=args.all_pairs,
        rel_delta_tol=args.delta_tol,
        pairs_from_reference=args.pairs_from_reference,
        align=args.align,
        align_origin=args.align_origin,
        correct_scale=args.correct_scale,
        n_to_align=args.n_to_align,
        project_to_plane=plane,
        change_unit=change_unit,
        inplace=True,
        include_trajectories=bool(
            args.save_results and SETTINGS.save_traj_in_zip
        ),
    )

    if args.rerun:
        common.send_result_to_rerun(
            "evo_rpe",
            result,
            traj_ref,
            traj_est,
            args,
        )

    if args.plot or args.save_plot:
        common.plot_result(
            args,
            result,
            traj_ref,
            traj_est,
            traj_ref_full=traj_ref_full,
        )

    if args.save_results:
        logger.debug(SEP)
        file_interface.save_res_file(
            args.save_results,
            result,
            confirm_overwrite=not args.no_warnings,
            compress=SETTINGS.compress_result_files,
        )
