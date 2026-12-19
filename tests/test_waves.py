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
        for t in (0.0, 3.3, 7.9, 31.4, 59.95):
            ca, ra = waves.waves(t, grid)
            cb, rb = waves.waves(t + waves.SECONDS, grid)
            self.assertEqual(ca, cb)
            for x, y in zip(ra, rb):
                for p, q in zip(x, y):
                    self.assertAlmostEqual(p, q, places=6)

    def test_calm_defaults(self):
        # a wave every 7.5 s on average over a 60 s loop, zoomed-out scene
        self.assertEqual(waves.SECONDS, 60.0)
        self.assertEqual(waves.SECONDS / waves.SWELL[0], 7.5)
        self.assertEqual(waves.ZOOM, 4)
        sched = waves.schedule(waves.SWELL)
        starts = [w.start for w in sched.waves]
        gaps = [b - a for a, b in zip(starts, starts[1:] + [starts[0] + waves.SECONDS])]
        self.assertGreater(min(gaps), 4.0)        # never frantic
        self.assertTrue(all(w.rush < w.back for w in sched.waves))   # slow backwash

    def test_waves_vary(self):
        sched = waves.schedule(waves.SWELL)
        starts = [w.start for w in sched.waves]
        gaps = [b - a for a, b in zip(starts, starts[1:] + [starts[0] + waves.SECONDS])]
        reach = [max(w.peak) for w in sched.waves]
        self.assertGreater(max(gaps) - min(gaps), 2.0)          # uneven timing
        self.assertGreater(max(reach) / min(reach), 1.6)        # big and small waves
        for attr in ("rush", "back", "appr"):
            vals = [getattr(w, attr) for w in sched.waves]
            self.assertGreater(max(vals) - min(vals), 0.3, attr)
        # each wave reaches further up the beach at some points than others
        for w in sched.waves:
            self.assertGreater(max(w.peak) / min(w.peak), 1.2)

    def test_schedule_is_deterministic(self):
        a = waves.Schedule(waves.SWELL, waves.SECONDS)
        b = waves.Schedule(waves.SWELL, waves.SECONDS)
        self.assertEqual([(w.start, w.size, w.peak) for w in a.waves],
                         [(w.start, w.size, w.peak) for w in b.waves])

    def test_wet_sand_dries(self):
        # the biggest wave: sand it uncovered is darker than dry sand, and
        # dries back to the dry colour a while after it has gone
        sched = waves.schedule(waves.SWELL)
        w = max(sched.waves, key=lambda w: max(w.peak))
        grid = waves.Grid(120, 40)
        peak = w.start + w.rush
        _, wet = waves.beach(peak + 3.0, None, grid)      # backwash under way
        later = peak + w.back + waves.DRY + 0.5
        _, dried = waves.beach(later, None, grid)
        saved = sched.waves
        try:                                              # a beach no wave has touched
            sched.waves = []
            _, dry = waves.beach(peak + 3.0, None, grid)
            sched.waves = [o for o in saved if o is not w]
            _, without_w = waves.beach(later, None, grid)
        finally:
            sched.waves = saved
        lum = lambda c: sum(c)
        edge, _ = waves.drift(peak + 3.0, waves.SWELL)
        darker = 0
        for i, (u, s, _x, _y) in enumerate(grid.cells):
            if edge[s] + 0.01 < u < waves.LOW + w.peak[s] - 0.02:   # uncovered sand
                self.assertLessEqual(lum(wet[i]), lum(dry[i]) + 1e-9)
                darker += lum(wet[i]) < 0.85 * lum(dry[i])
        self.assertGreater(darker, 20)
        # once it has dried, this wave has left no trace on the sand
        self.assertEqual(dried, without_w)

    def test_swells_build_towards_shore(self):
        # how much each open-water cell brightens and darkens over the loop,
        # averaged in bands from the deep-water corner to the break: swells
        # are faint far out and grow as they come in
        grid = waves.Grid(100, 32)
        hi = [0.0] * len(grid.cells)
        lo = [1e9] * len(grid.cells)
        for k in range(60):
            _, rgb = waves.waves(k * waves.SECONDS / 60, grid)
            for i, c in enumerate(rgb):
                v = sum(c)
                hi[i] = max(hi[i], v)
                lo[i] = min(lo[i], v)
        edge = waves.BREAK - 0.02
        deep = min(u for (u, _, _, _) in grid.cells)
        bands = [[] for _ in range(8)]
        for i, (u, _, _, _) in enumerate(grid.cells):
            if u < edge:
                bands[min(7, int((u - deep) / (edge - deep) * 8))].append(hi[i] - lo[i])
        amp = [sum(b) / len(b) for b in bands]
        for a, b in zip(amp, amp[1:]):
            self.assertGreater(b, 0.95 * a, amp)          # monotonic, give or take
        self.assertGreater(amp[-1], 1.8 * amp[0], amp)

    def test_swells_fade_in(self):
        # every swell is born with no height far out to sea, and from frame
        # to frame (24 fps) no part of it grows or turns to foam suddenly
        sched = waves.schedule(waves.SWELL)
        everyone = sched.waves + sched.minor
        self.assertGreaterEqual(len(everyone), 15)
        for w in everyone:
            life = w.travel + w.appr
            prev = None
            for k in range(0, int(life * 24) + 1, 3):
                t = w.start - life + 1e-6 + k / 24
                # breaking waves' bores carry on up the sand during the rush
                alive = [o for o in everyone
                         if -(o.appr + o.travel) <= sched.since(t, o)
                         < (o.rush if o.peak is not None else 0)]
                pos, height, cap, bore, _, _ = waves.swells(t, sched)[alive.index(w)]
                if k == 0:
                    self.assertLess(max(height) + max(bore), 1e-6)
                    self.assertLess(min(pos), waves.ORIGIN + 0.1)
                if prev:
                    step = max(max(abs(a - b) for a, b in zip(height, prev[0])),
                                   max(abs(a - b) for a, b in zip(bore, prev[1])))
                    self.assertLess(step, 0.1)            # over 3 frames
                prev = (height, bore)

    def test_no_sudden_foam_offshore(self):
        # away from the shore, no cell goes from calm water to heavy foam
        # between one frame and the next
        grid = waves.Grid(100, 32)
        calm, heavy = set(waves.FOAM[:4]), set(waves.FOAM[8:])
        far = [i for i, (u, _, _, _) in enumerate(grid.cells) if u < waves.BREAK]
        for start in range(0, 60, 4):
            prev, _ = waves.waves(start, grid)
            for k in range(1, 4):
                cur, _ = waves.waves(start + k / 24, grid)
                jumps = [i for i in far if prev[i] in calm and cur[i] in heavy]
                self.assertEqual(jumps, [], (start, k))
                prev = cur

    def test_runup_hand_off_is_smooth(self):
        # where the next wave runs up over the last one's backwash, the
        # waterline turns round smoothly: sampled at 240 fps over the whole
        # loop it never changes speed suddenly (a hard max of the two run-up
        # curves, or a run-up that starts at full speed, shows up as a spike)
        fps = 240
        bins = (0, 40, 96, 128, 170, 255)
        runs = [waves.drift(k / fps, waves.SWELL)[0] for k in range(int(waves.SECONDS * fps) + 3)]
        worst = 0.0
        for b in bins:
            x = [e[b] for e in runs]
            v = [(q - p) * fps for p, q in zip(x, x[1:])]
            worst = max(worst, max(abs(q - p) * fps for p, q in zip(v, v[1:])))
        self.assertLess(worst, 1.0)

    def test_bore_runs_on_up_the_sand(self):
        # the breaking foam does not vanish when its wave reaches the
        # low-water mark: it carries on up the sand and fades out, so the
        # total foam of all bores never drops between frames at 240 fps
        sched = waves.schedule(waves.SWELL)
        fps = 240
        for w in sched.waves:
            prev = None
            for k in range(-fps // 2, fps // 2):
                t = w.start + k / fps
                total = sum(sum(bore) for _, _, _, bore, _, _ in waves.swells(t, sched))
                if prev is not None:
                    self.assertLess(abs(total - prev), 2.0, (w.start, k))
                prev = total

    def test_no_foam_pops_at_hand_off(self):
        # around each wave's arrival at the shore, few near-shore water cells
        # jump five or more steps up or down the foam ramp between 24 fps frames
        grid = waves.Grid(120, 40)
        lvl = {c: i for i, c in enumerate(waves.FOAM)}
        near = [i for i, (u, _, _, _) in enumerate(grid.cells)
                if waves.LOW - 0.08 < u < waves.LOW + 0.2]
        worst = 0
        for w in waves.schedule(waves.SWELL).waves:
            prev, _ = waves.waves(w.start - 0.5, grid)
            for k in range(1, 25):
                cur, _ = waves.waves(w.start - 0.5 + k / 24, grid)
                big = sum(1 for i in near if prev[i] in lvl and cur[i] in lvl
                          and abs(lvl[prev[i]] - lvl[cur[i]]) >= 5)
                worst = max(worst, big)
                prev = cur
        self.assertLess(worst, 20)

    def test_crests_are_broken(self):
        # no swell is one even full-width front: along every crest some
        # stretches stand much taller (or foam much more) than others
        sched = waves.schedule(waves.SWELL)
        for t in (5.0, 20.0, 36.5, 50.0):
            trains = waves.swells(t, sched)
            self.assertGreaterEqual(len(trains), 4)       # several swells at once
            for pos, height, cap, bore, _, _ in trains:
                for field in (height, bore):
                    if max(field) > 0.05:
                        self.assertLess(min(field), 0.5 * max(field))

    def test_zoom_scales_the_scene(self):
        near, far = waves.Grid(10, 4, 2), waves.Grid(10, 4, 4)
        for (u1, s1, x1, y1), (u2, s2, x2, y2) in zip(near.cells, far.cells):
            self.assertEqual(s1, s2)                  # same stretch of shore
            self.assertEqual((x2, y2), (x1 * 2, y1 * 2))
            # twice as far from the low-water mark: more sea and beach in view
            self.assertAlmostEqual(u2 - waves.LOW, 2 * (u1 - waves.LOW))
        us = [u for (u, _, _, _) in far.cells]
        self.assertLess(min(us), -0.5)
        self.assertGreater(max(us), 1.4)

    def test_wide_view_does_not_tile(self):
        # each noise texture repeats every 256 or 352 texels, which at zoom 4
        # is 64 or 88 columns; the mixed fields and the grain must not
        def lace(x, y):
            return waves._mix(waves.LACE[(y % 256) * 256 + x % 256],
                              waves.LACE2[(y % 352) * 352 + x % 352])

        def blot(x, y):
            return waves._mix(waves.BLOTCH[(y % 256) * 256 + x % 256],
                              waves.BLOTCH2[(y % 352) * 352 + x % 352])

        pts = [(x * 7, y * 5) for x in range(40) for y in range(40)]
        for field in (lace, blot, waves._grain):
            for dx, dy in ((256, 0), (352, 0), (0, 256), (0, 352), (512, 512)):
                diff = sum(abs(field(x, y) - field(x + dx, y + dy)) for x, y in pts)
                self.assertGreater(diff / len(pts), 0.05, (field, dx, dy))
        for x, y in pts:                              # the mix's true period
            self.assertEqual(lace(x, y), lace(x + 2816, y + 2816))
        # a 400-column frame: columns 64 or 88 apart match no more often than
        # columns a few cells further apart (the old single texture: 2.7x)
        grid = waves.Grid(400, 30)
        chars, _ = waves.waves(36.5, grid)

        def same(shift):
            return sum(chars[r * 400 + c] == chars[r * 400 + c + shift]
                       for r in range(30) for c in range(400 - shift)) / (30 * (400 - shift))
        for shift in (64, 88):
            baseline = (same(shift - 3) + same(shift + 3)) / 2
            self.assertLess(same(shift) / baseline, 1.5, shift)

    def test_tiny_terminal(self):
        for cols, rows in ((1, 1), (2, 1), (1, 3)):
            chars, _ = waves.waves(0.5, waves.Grid(cols, rows))
            self.assertEqual(len(chars), cols * rows)

    def test_headless_cli(self):
        out = subprocess.run(
            [sys.executable, os.path.join(ROOT, "waves.py"), "--frames", "3",
             "--size", "40x10", "--zoom", "3", "--no-color"],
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
        for t, zoom in ((0.0, 4), (2.5, 4), (9.1, 4), (21.7, 1), (14.2, 3), (36.0, 4),
                        (44.4, 2), (59.9, 4), (36.5, 6),
                        # mid hand-off: a bore running up over the last backwash
                        (0.4, 4), (30.9, 4), (52.8, 4), (53.2, 4)):
            js = json.loads(subprocess.run(
                ["node", os.path.join(ROOT, "tests", "frame.mjs"), "70", "22", str(t), str(zoom)],
                capture_output=True, text=True, check=True).stdout)
            chars, rgb = waves.waves(t, waves.Grid(70, 22, zoom))
            self.assertEqual(chars, js["chars"])
            flat = [round(v) for col in rgb for v in col]
            self.assertEqual(flat, js["rgb"])

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_web_layout(self):
        out = json.loads(subprocess.run(
            ["node", os.path.join(ROOT, "tests", "layout.mjs")],
            capture_output=True, text=True, check=True).stdout)
        self.assertEqual(out["desktop"], {"font": 7, "zoom": 4, "tall": False, "shore": 0})
        # phones keep the desktop orientation with smaller characters; portrait
        # slides the shoreline seaward so the beach gets a bigger share
        self.assertEqual(out["phone"], {"font": 5, "zoom": 4, "tall": False, "shore": 0.1})
        self.assertEqual(out["phoneLandscape"], {"font": 5, "zoom": 4, "tall": False, "shore": 0})
        self.assertEqual(out["overrides"], {"font": 8, "zoom": 5, "tall": False, "shore": 0})
        self.assertEqual(out["forcedTall"], {"font": 7, "zoom": 4, "tall": True, "shore": 0})
        self.assertEqual(out["junk"], out["phone"])
        now, old = out["phoneBands"], out["oldPhoneBands"]
        self.assertGreater(now["sand"], old["sand"] + 0.1)
        self.assertLess(now["sea"], old["sea"])
        for band in ("sea", "surf", "sand"):
            self.assertGreater(now[band], 0.15, band)
        self.assertLess(now["sand"], 0.6)
        # still the diagonal shoreline: not sea along the whole top and sand
        # along the whole bottom like the opt-in tall layout
        self.assertFalse(now["topSea"] and now["bottomSand"])
        self.assertTrue(out["tallBands"]["topSea"] and out["tallBands"]["bottomSand"])


if __name__ == "__main__":
    unittest.main()
