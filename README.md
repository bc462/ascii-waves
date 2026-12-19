# ascii-waves

An animated ASCII ocean seen from above: swells are born far out in deep
water as faint, low ripples and build as they come in, several at once at
different distances, each with its own size, slant and broken, uneven crest.
Near shore they steepen, break into foam and wash up a sandy beach, each
reaching its own distance up the sand, and the sand they leave behind stays
dark and wet for a few seconds before it dries. Runs in your terminal
(truecolor ANSI) or in a browser.

![screenshot](docs/screenshot.png)

Inspiration: the ASCII waves reel by [leo.code.art](https://www.instagram.com/leo.code.art/reel/DhFWFbMz2Wg/).
This is an independent re-creation written from scratch; it follows the
structure shown in that reel's editor pane (`FOAM` ramp, `drift` → `beach` → `sea`).

## Requirements

- Python 3.8+ — standard library only, nothing to install.
- A terminal with 24-bit colour (iTerm2, kitty, WezTerm, Alacritty, Windows
  Terminal, recent GNOME Terminal / VS Code; macOS Terminal.app shows approximate colours).
- macOS or Linux for the live mode (it uses `termios`); headless mode works anywhere.

## Run

```sh
python3 waves.py
```

Options:

| flag | default | meaning |
| --- | --- | --- |
| `--fps N` | 24 | frames per second |
| `--seconds S` | 60 | length of one seamless loop |
| `--sets N` | 8 | breaking waves per loop (default: one every 7.5 s on average); 10 smaller swells come in between |
| `--zoom N` | 4 | scene scale; higher shows more sea and beach, with smaller waves and finer foam |
| `--speed X` | 1.0 | time multiplier |
| `--start S` | 0 | start time |
| `--frames N` | – | headless: print N frames to stdout and exit |
| `--size COLSxROWS` | 120x40 | headless frame size |
| `--no-color` | off | headless: plain text |

## Controls

- `q`, `Esc` or `Ctrl-C` — quit (cursor and screen are restored)
- `Space` — pause / resume
- Resize the terminal at any time; the scene re-fits.

## Web version

`web/` holds a dependency-free port (`index.html` + `waves.js`) that draws the
identical frames on a canvas sized to the window, using 7 px characters so a
wide stretch of coast fits on screen. Click or press Space to pause.
On phones (short side under 600 px) it uses 5 px characters so more of the
scene fits, and in portrait it slides the shoreline seaward so the beach takes
about half the screen instead of a strip down the right edge. It re-fits on
resize and rotation.

<img src="docs/mobile-screenshot.png" alt="phone screenshot" width="260">

URL options: `?t=36.5&still` freezes a given moment, `?font=10` changes the
character size, `?zoom=6` zooms the scene out further (`?zoom=2` is the closer
view from before), `?layout=wide` forces the plain desktop geometry, and
`?layout=tall` turns the scene so the shoreline runs across the screen.

```sh
python3 -m http.server -d web 8000   # then open http://localhost:8000
```

It is deployed to GitHub Pages by `.github/workflows/pages.yml` on pushes to `main`.

## How it works

```python
FOAM = " .:~+ox0O8@"

def waves(t, grid):
    t %= SECONDS
    edge, v = drift(t, SWELL)           # waterline: each wave rushes up, drains back,
                                        # overlapping waves blended smoothly
    chars, rgb = beach(t, edge, grid)   # sand texture, darkened where water just left
    surf = sea(t, edge, v, FOAM, SWELL, grid, chars, rgb)  # swells, chop + foam on top
```

Each loop holds `--sets` waves drawn from a seeded PRNG (the same one in both
versions), so every wave has its own size, arrival time, rush and backwash
speed, approach speed and reach up the beach, and its reach varies along the
shore. Waves overlap: a new one rides up over the last one's backwash, and
big waves come in sets. Where they meet, the two run-up curves are blended
with a smooth maximum (`KNIT` wide) rather than a hard one, so the waterline
turns round without a corner. Each run-up also starts at the speed its bore
arrives with, and the bore's foam keeps going up the sand with it, fading as it
goes, so the foam never stops, disappears and then rushes on. Ten smaller swells per loop come in between them and
die out in the surf without reaching the sand.

Nothing appears out of nowhere. `swells()` follows every swell from its
birth at `ORIGIN`, beyond the top-left edge of the screen, where it has no
height at all. It takes 22-26 s to cross open water, and as it goes it
shoals: its height grows with the square of the distance covered, its crest
gets shorter and steeper on the shoreward face, its slanted crest swings
round to face the beach, and the stretches where it stands up spread along
the crest. Along every crest two sine waves with the swell's own frequencies
and phases decide which stretches stand tall and which fade away, and those
stretches drift as it comes in, so no crest is one even full-width front.
Unbroken swells only raise and brighten the water; close to the break they
grow whitecaps, then tip over stretch by stretch, tallest stretches first and
furthest out, into a bore of foam with a soft leading edge and patchy foam
left behind it. The bore runs in to the low-water mark, then rushes up the
sand and drains back. Underneath it all, three small crossing trains of wind
chop, each in drifting groups, keep open water moving.

Wet sand needs no saved state: for every patch of sand, `beach()` works out
when each recent wave's backwash uncovered it and darkens the sand to a cooler
brown that fades back to dry over `DRY` seconds. The highest reach of each wave
also leaves a darker high-water line that dries over `LINE_DRY` seconds.

Foam density is a mix of the swash at the waterline, the swells' whitecaps
and bores, and drifting foam patches, broken up by periodic value noise and mapped onto the
`FOAM` ramp from deep teal to white.

`--zoom` zooms out about the low-water mark: each step shows more open sea
and dry beach, and the waves, their run-up and the noise all get smaller on
screen. So that a wide, zoomed-out view never shows the noise tiling, every
noise sample blends two textures with different periods (256 and 352 texels,
which only line up every 2816), and the sand grain comes from an integer hash
rather than a texture. Every moving part (swell phase, noise
drift, shoreline wobble, wind chop) repeats a whole number of times per loop,
and every swell's timing is taken modulo the loop length, so the animation
loops without a seam.

## Development

```sh
python3 -m unittest discover -s tests   # includes a Python/JS parity test if node is installed
# the tests also check that swells grow from deep water towards the shore,
# that each one is born with no height and never jumps between frames, and
# that no open-water cell goes from calm to heavy foam from one frame to the next,
# and that where one wave runs up over the last backwash the waterline never
# changes speed suddenly (sampled at 240 fps) and the bore's foam never vanishes
pip install -r requirements-dev.txt     # Pillow, only for previews
python3 tools/render.py docs/screenshot.png --size 180x56 --font-size 11 --time 36.5
python3 tools/render.py docs/waves.gif --size 90x28 --font-size 8 --fps 5 --start 27 --seconds 20
# web screenshot: serve web/ on port 8000 as above, then
chrome --headless=new --window-size=1280,800 --timeout=4000 \
  --screenshot=docs/web-screenshot.png 'http://localhost:8000/?t=36.5&still'
chrome --headless=new --window-size=390,844 --force-device-scale-factor=3 --timeout=4000 \
  --screenshot=docs/mobile-screenshot.png 'http://localhost:8000/?t=36.5&still'
```
