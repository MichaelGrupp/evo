"""Reference sample coverage in evo_res."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import helpers

from evo.cli import res, res_parser
from evo.core.metrics import PoseRelation
from evo.main_ape import ape
from evo.tools.file_interface import save_res_file


class TestReferenceCoverage(unittest.TestCase):
    def test_equal_counts_with_different_reference_timestamps(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for name, start in (("a", 0), ("b", 2)):
                ref = helpers.fake_trajectory(4, 1, start)
                est = helpers.fake_trajectory(4, 1)
                est.name = name
                result = ape(ref, est, PoseRelation.translation_part)
                path = Path(tmp) / f"{name}.zip"
                save_res_file(path, result)
                paths.append(str(path))

            with patch.object(res.logger, "warning") as warning:
                res.run(res_parser.parser().parse_args(paths))
                warning.assert_called_once()
                self.assertEqual(warning.call_args.args[1], 2)
