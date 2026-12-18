# ascii-waves

An animated ASCII ocean seen from above: waves roll in, break into foam and wash
up a sandy beach, in your terminal (truecolor ANSI) or in a browser.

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
| `--seconds S` | 12 | length of one seamless loop |
| `--sets N` | 3 | waves per loop |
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
identical frames on a canvas sized to the window. Click or press Space to pause.
`?t=2.5&still` freezes a given moment.

```sh
python3 -m http.server -d web 8000   # then open http://localhost:8000
```

It is deployed to GitHub Pages by `.github/workflows/pages.yml` on pushes to `main`.

## How it works

```python
FOAM = " .:~+ox0O8@"

def waves(t, grid):
    t %= SECONDS
    edge, v = drift(t, SWELL)           # waterline: fast rush up, slow backwash
    chars, rgb = beach(t, edge, grid)   # sand texture, wet below the high-water mark
    surf = sea(t, edge, v, FOAM, SWELL, grid, chars, rgb)  # water + foam on top
```

Foam density is a mix of the swash at the waterline, an incoming bore and
drifting foam patches, broken up by periodic value noise and mapped onto the
`FOAM` ramp from deep teal to white. Every moving part (swell phase, noise
drift, shoreline wobble) repeats a whole number of times per loop, so the
animation loops without a seam.

## Development

```sh
python3 -m unittest discover -s tests   # includes a Python/JS parity test if node is installed
pip install -r requirements-dev.txt     # Pillow, only for previews
python3 tools/render.py docs/screenshot.png --size 180x56 --font-size 11 --time 2.5
python3 tools/render.py docs/waves.gif --size 80x26 --font-size 9 --fps 8
```
