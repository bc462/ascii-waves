"""Standard-library tests: python3 -m unittest discover -s tests"""

import json
import os
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import waves  # noqa: E402


class WavesTest(unittest.TestCase):
    def test_frame_shape_and_ramp(self):
        grid = waves.Grid(60, 20)
        chars, rgb = waves.waves(1.0, grid)
        self.assertEqual(len(chars), 60 * 20)
        self.assertEqual(len(rgb), 60 * 20)
        allowed = set(waves.FOAM) | set(waves.SAND) | {"o", "*"}
        self.assertTrue(set(chars) <= allowed)
        self.assertIn("@", chars)             # some full foam
        self.assertIn("*", chars)             # some sand specks

    def test_loop_is_seamless(self):
        grid = waves.Grid(50, 16)
        for t in (0.0, 3.3, 7.9):
            ca, ra = waves.waves(t, grid)
            cb, rb = waves.waves(t + waves.SECONDS, grid)
            self.assertEqual(ca, cb)
            for x, y in zip(ra, rb):
                for p, q in zip(x, y):
                    self.assertAlmostEqual(p, q, places=6)

    def test_tiny_terminal(self):
        for cols, rows in ((1, 1), (2, 1), (1, 3)):
            chars, _ = waves.waves(0.5, waves.Grid(cols, rows))
            self.assertEqual(len(chars), cols * rows)

    def test_headless_cli(self):
        out = subprocess.run(
            [sys.executable, os.path.join(ROOT, "waves.py"), "--frames", "3",
             "--size", "40x10", "--no-color"],
            capture_output=True, text=True, check=True).stdout
        frames = out.strip("\n").split("\n\n")
        self.assertEqual(len(frames), 3)
        for f in frames:
            lines = f.split("\n")
            self.assertEqual(len(lines), 10)
            self.assertTrue(all(len(line) == 40 for line in lines))

    def test_colour_output_has_truecolor(self):
        grid = waves.Grid(30, 8)
        chars, rgb = waves.waves(2.0, grid)
        text = waves.to_ansi(chars, rgb, 30, 8)
        self.assertIn("\x1b[38;2;", text)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_web_port_matches_python(self):
        for t in (0.0, 2.5, 9.1):
            js = json.loads(subprocess.run(
                ["node", os.path.join(ROOT, "tests", "frame.mjs"), "70", "22", str(t)],
                capture_output=True, text=True, check=True).stdout)
            chars, rgb = waves.waves(t, waves.Grid(70, 22))
            self.assertEqual(chars, js["chars"])
            flat = [round(v) for col in rgb for v in col]
            self.assertEqual(flat, js["rgb"])


if __name__ == "__main__":
    unittest.main()
