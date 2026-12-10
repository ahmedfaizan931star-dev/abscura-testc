#!/usr/bin/env python3

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from PIL import Image

from check import main, pair_metrics


class PairMetricsTests(unittest.TestCase):
    def assert_capture_failure(self, out, message):
        output = io.StringIO()
        with patch.object(sys, "argv", ["check.py", str(out)]), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                main()
        self.assertEqual(raised.exception.code, 1)
        self.assertNotIn("behavior checks passed", output.getvalue())
        report = json.loads((out / "analysis.json").read_text())
        self.assertTrue(any(message in failure for failure in report["failures"]), report)
        return report

    def test_empty_capture_directory_fails_instead_of_reporting_success(self):
        with tempfile.TemporaryDirectory() as directory:
            report = self.assert_capture_failure(Path(directory), "no Obscura screenshots")
            self.assertEqual(report["fixtures"], {})

    def test_mismatched_screenshot_sizes_fail_even_without_fixture_expectations(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            Image.new("RGB", (30, 20), "red").save(out / "focused.obscura.png")
            Image.new("RGB", (31, 20), "red").save(out / "focused.chrome.png")
            report = self.assert_capture_failure(out, "screenshot size mismatch")
            self.assertIn("focused", report["fixtures"])

    def test_unreadable_and_empty_screenshots_fail_with_a_report(self):
        for engine, suffix in [("obscura", "obscura"), ("chromium", "chrome")]:
            for content in [b"", b"not a PNG"]:
                with self.subTest(engine=engine, content=content), tempfile.TemporaryDirectory() as directory:
                    out = Path(directory)
                    for candidate in ("obscura", "chrome"):
                        Image.new("RGB", (20, 20), "red").save(out / f"focused.{candidate}.png")
                    (out / f"focused.{suffix}.png").write_bytes(content)
                    self.assert_capture_failure(out, f"unreadable {engine} screenshot")

    def test_absent_color_check_rejects_an_unexpected_component(self):
        for extra_component in (False, True):
            with self.subTest(extra_component=extra_component), tempfile.TemporaryDirectory() as directory:
                out = Path(directory)
                image = np.full((200, 500, 3), 255, dtype=np.uint8)
                image[90:120, 20:220] = [8, 127, 91]
                image[20:120, 260:460] = [112, 72, 232]
                if extra_component:
                    image[140:170, 20:60] = [232, 89, 12]
                for engine in ("obscura", "chrome"):
                    Image.fromarray(image).save(out / f"sparse-grid-scroll.{engine}.png")
                with patch.object(sys, "argv", ["check.py", str(out)]), \
                        contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    if extra_component:
                        with self.assertRaises(SystemExit) as raised:
                            main()
                        self.assertEqual(raised.exception.code, 1)
                    else:
                        main()
                report = json.loads((out / "analysis.json").read_text())
                for engine in ("obscura", "chromium"):
                    check = report["fixtures"]["sparse-grid-scroll"]["behavior"][engine][-1]
                    self.assertEqual(check["passed"], not extra_component)

    def test_pixel_checks_reject_incorrect_color_and_out_of_bounds_coordinates(self):
        for point, color, expected_pass in [([2, 3], "#ff0000", True),
                                            ([2, 3], "#0000ff", False),
                                            ([20, 3], "#ff0000", False),
                                            ([-1, 3], "#ff0000", False)]:
            with self.subTest(point=point, color=color), tempfile.TemporaryDirectory() as directory:
                out = Path(directory)
                pixels = np.full((10, 10, 3), 255, dtype=np.uint8)
                pixels[3, 2] = [255, 0, 0]
                for engine in ("obscura", "chrome"):
                    Image.fromarray(pixels).save(out / f"pixel-fixture.{engine}.png")
                checks = {"pixel-fixture": [{"name": "exact pixel", "color": color, "pixel": point}]}
                with patch.object(Path, "read_text", return_value=json.dumps(checks)), \
                        patch.object(sys, "argv", ["check.py", str(out)]), \
                        contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    if expected_pass:
                        main()
                    else:
                        with self.assertRaises(SystemExit) as raised:
                            main()
                        self.assertEqual(raised.exception.code, 1)
                report = json.loads((out / "analysis.json").read_text())
                for engine in ("obscura", "chromium"):
                    check = report["fixtures"]["pixel-fixture"]["behavior"][engine][0]
                    self.assertEqual(check["passed"], expected_pass)

    def test_bidirectional_distance_catches_projection_preserving_rearrangement(self):
        diagonal = np.full((160, 160, 3), 255, dtype=np.uint8)
        anti_diagonal = diagonal.copy()
        diagonal[20:50, 20:50] = 0
        diagonal[100:130, 100:130] = 0
        anti_diagonal[20:50, 100:130] = 0
        anti_diagonal[100:130, 20:50] = 0

        metrics = pair_metrics(diagonal, anti_diagonal)

        self.assertAlmostEqual(metrics["edge_row_projection_delta"], 0.0)
        self.assertAlmostEqual(metrics["edge_column_projection_delta"], 0.0)
        self.assertGreater(metrics["edge_bidirectional_mean_distance_px"], 20.0)

    def test_identical_images_have_zero_bidirectional_distance(self):
        image = np.full((80, 80, 3), 255, dtype=np.uint8)
        image[20:60, 25:55] = 0

        metrics = pair_metrics(image, image)

        self.assertEqual(metrics["edge_bidirectional_mean_distance_px"], 0.0)
        self.assertEqual(metrics["edge_bidirectional_p95_distance_px"], 0.0)

    def test_solid_pair_records_no_visual_signal(self):
        image = np.zeros((80, 80, 3), dtype=np.uint8)

        metrics = pair_metrics(image, image)

        self.assertEqual(metrics["ours_luminance_stddev"], 0.0)
        self.assertEqual(metrics["chromium_luminance_stddev"], 0.0)
        self.assertEqual(metrics["ours_structural_edge_pixels"], 0)
        self.assertEqual(metrics["chromium_structural_edge_pixels"], 0)


if __name__ == "__main__":
    unittest.main()
