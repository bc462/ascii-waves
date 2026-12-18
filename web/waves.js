// ASCII waves for the browser: a line-for-line port of waves.py.
// Same FOAM ramp, colours, noise (same seed and PRNG) and seamless loop.
"use strict";

const SECONDS = 30.0;
const SWELL = [3, 0.07];
const FOAM = " .:~+ox0O8@";
const SAND = ".,:;:+x";
const BG = [5, 9, 11];
const EDGE = 0.60;
const BREAK = 0.30;
const TEX = 256;
const params = new URLSearchParams(typeof location === "undefined" ? "" : location.search);
const ZOOM = Math.max(1, parseInt(params.get("zoom") || "2", 10) || 2);
const WAVELENGTH = 0.22;

const DEEP = [24, 62, 68];
const TEAL = [70, 140, 136];
const WHITE = [232, 244, 240];
const SAND_DRY = [104, 70, 46];
const SAND_WET = [52, 36, 28];
const SPECK = [236, 140, 62];

const mod = (a, n) => ((a % n) + n) % n;

// ---------------------------------------------------------------- noise

function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a = (a + 0x6D2B79F5) >>> 0;
    let z = a;
    z = Math.imul(z ^ (z >>> 15), z | 1) >>> 0;
    z = (z ^ ((z + Math.imul(z ^ (z >>> 7), z | 61)) >>> 0)) >>> 0;
    return ((z ^ (z >>> 14)) >>> 0) / 4294967296;
  };
}

function periodicValueNoise(rand, size, cell) {
  const n = Math.floor(size / cell);
  const lat = [];
  for (let j = 0; j < n; j++) {
    const row = [];
    for (let i = 0; i < n; i++) row.push(rand());
    lat.push(row);
  }
  const out = new Float64Array(size * size);
  for (let y = 0; y < size; y++) {
    const gy = Math.floor(y / cell);
    let ty = (y % cell) / cell;
    ty = ty * ty * (3 - 2 * ty);
    const r0 = lat[gy % n], r1 = lat[(gy + 1) % n];
    for (let x = 0; x < size; x++) {
      const gx = Math.floor(x / cell);
      let tx = (x % cell) / cell;
      tx = tx * tx * (3 - 2 * tx);
      const a = r0[gx % n] + (r0[(gx + 1) % n] - r0[gx % n]) * tx;
      const b = r1[gx % n] + (r1[(gx + 1) % n] - r1[gx % n]) * tx;
      out[y * size + x] = a + (b - a) * ty;
    }
  }
  return out;
}

function fbm(rand, size, cells, gain = 0.5) {
  const layers = cells.map((c) => periodicValueNoise(rand, size, c));
  const weights = cells.map((_, i) => Math.pow(gain, i));
  const total = weights.reduce((a, b) => a + b, 0);
  const out = new Float64Array(size * size);
  let lo = Infinity, hi = -Infinity;
  for (let i = 0; i < size * size; i++) {
    let v = 0;
    for (let k = 0; k < layers.length; k++) v += weights[k] * layers[k][i];
    v /= total;
    out[i] = v;
    if (v < lo) lo = v;
    if (v > hi) hi = v;
  }
  for (let i = 0; i < out.length; i++) out[i] = (out[i] - lo) / (hi - lo);
  return out;
}

const rng = mulberry32(7);
const LACE = fbm(rng, TEX, [8, 4], 0.7);
const BLOTCH = fbm(rng, TEX, [32, 16]);
const GRAIN = new Float64Array(TEX * TEX);
for (let i = 0; i < GRAIN.length; i++) GRAIN[i] = rng();

// ---------------------------------------------------------------- geometry

function makeGrid(cols, rows, zoom = ZOOM) {
  const n = cols * rows;
  const grid = {
    cols, rows,
    u: new Float64Array(n), s: new Int32Array(n),
    x: new Int32Array(n), y: new Int32Array(n),
    sandCh: new Array(n), speck: new Uint8Array(n), level: new Float64Array(n),
  };
  const xs = Math.max(cols - 1, 1), ys = Math.max(rows - 1, 1);
  let i = 0;
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++, i++) {
      const xn = c / xs, yn = r / ys;
      grid.u[i] = 0.56 * xn + 0.44 * yn;
      grid.s[i] = Math.floor((xn - yn + 1.0) * 127.5);
      const nx = c * zoom, ny = r * 2 * zoom;
      grid.x[i] = nx;
      grid.y[i] = ny;
      const g = GRAIN[mod(ny, TEX) * TEX + mod(nx, TEX)];
      const b = BLOTCH[mod(ny * 3, TEX) * TEX + mod(nx * 3, TEX)];
      const level = 0.15 + 0.6 * b + 0.25 * g;
      let ch = SAND[Math.min(SAND.length - 1, Math.floor(level * SAND.length))];
      const speck = g > 0.93;
      if (speck) ch = g > 0.985 ? "o" : "*";
      grid.sandCh[i] = ch;
      grid.speck[i] = speck ? 1 : 0;
      grid.level[i] = level;
    }
  }
  return grid;
}

// ---------------------------------------------------------------- frame

function drift(t, swell) {
  const [sets, amp] = swell;
  const p = mod(t / SECONDS * sets, 1.0);
  const rush = 0.34;
  let e, de;
  if (p < rush) {
    const q = p / rush;
    e = 1 - (1 - q) ** 2;
    de = 2 * (1 - q) / rush;
  } else {
    const q = (p - rush) / (1 - rush);
    e = 0.5 * (1 + Math.cos(Math.PI * q));
    de = -0.5 * Math.PI * Math.sin(Math.PI * q) / (1 - rush);
  }
  return [EDGE + amp * (e - 0.5), amp * de * sets / SECONDS];
}

function shoreline(t, edge) {
  const w = 2 * Math.PI * t / SECONDS;
  const line = new Float64Array(256);
  for (let i = 0; i < 256; i++) {
    const s = i / 255;
    line[i] = edge
      + 0.022 * Math.sin(2 * Math.PI * 3 * s + w)
      + 0.013 * Math.sin(2 * Math.PI * 7 * s - 2 * w + 1.3)
      + 0.020 * (BLOTCH[mod(Math.floor(i / 2) * 7, TEX) * TEX + mod(i, TEX)] - 0.5);
  }
  return line;
}

function beach(t, edge, grid, chars, rgb) {
  const high = EDGE + SWELL[1] * 0.5 + 0.02;
  const n = grid.cols * grid.rows;
  for (let i = 0; i < n; i++) {
    const wet = Math.min(1.0, Math.max(0.0, (high - grid.u[i]) / 0.07));
    chars[i] = grid.sandCh[i];
    if (grid.speck[i]) {
      const k = 1.0 - 0.45 * wet;
      rgb[i * 3] = SPECK[0] * k; rgb[i * 3 + 1] = SPECK[1] * k; rgb[i * 3 + 2] = SPECK[2] * k;
    } else {
      const k = 0.35 + 0.8 * grid.level[i];
      for (let c = 0; c < 3; c++) {
        rgb[i * 3 + c] = (SAND_DRY[c] + (SAND_WET[c] - SAND_DRY[c]) * wet) * k;
      }
    }
  }
}

function sea(t, edge, v, foam, swell, grid, chars, rgb) {
  const [sets, amp] = swell;
  const p = mod(t / SECONDS * sets, 1.0);
  const line = shoreline(t, edge);
  const low = EDGE - amp * 0.5;
  let bore = null;
  if (p >= 0.45) {
    const k = (p - 0.45) / 0.55;
    bore = BREAK + (low - 0.015 - BREAK) * Math.pow(k, 0.85);
  }
  const loop = t / SECONDS;
  const flow = Math.floor(loop * TEX * 3);
  const slow = Math.floor(loop * TEX * 1);
  const side = Math.floor(loop * TEX * 1);
  const rushing = v > 0;
  const top = foam.length - 1;
  const n = grid.cols * grid.rows;

  for (let i = 0; i < n; i++) {
    const u = grid.u[i], x = grid.x[i], y = grid.y[i];
    const lace = LACE[mod(y - flow, TEX) * TEX + mod(x - flow + side, TEX)];
    const blot = BLOTCH[mod(y - slow, TEX) * TEX + mod(x - slow, TEX)];
    const d = u - line[grid.s[i]] + 0.06 * (blot - 0.5) + 0.025 * (lace - 0.5);
    if (d > 0.0) {
      if (!rushing && d < 0.03) {
        const g = 1.0 - d / 0.03;
        rgb[i * 3] += 45 * g; rgb[i * 3 + 1] += 50 * g; rgb[i * 3 + 2] += 50 * g;
      }
      continue;
    }
    const grain = GRAIN[mod(y, TEX) * TEX + mod(x, TEX)] - 0.5;
    let nn = 0.5 + 2.0 * (lace - 0.5) + 0.35 * grain;
    nn = nn < 0 ? 0 : nn > 1 ? 1 : nn;
    let energy;
    if (u < BREAK) {
      const ph = (u - BREAK + 0.03 * (blot - 0.5)) / WAVELENGTH - p;
      const crest = (0.5 + 0.5 * Math.cos(2 * Math.PI * ph)) ** 2;
      const steep = u / BREAK;
      energy = (0.1 + 0.6 * steep * steep) * crest * (0.4 + blot);
    } else {
      const dist = -d;
      const zone = Math.min(1.0, (u - BREAK) / 0.10);
      let patch = (blot - 0.35) / 0.35;
      patch = patch < 0 ? 0 : patch > 1 ? 1 : patch;
      energy = 0.75 * patch * zone;
      energy += 1.2 * Math.exp(-dist / (rushing ? 0.12 : 0.07));
      if (bore !== null) {
        const b = bore + 0.04 * (blot - 0.5) - u;
        if (b > -0.02) {
          energy += 1.0 * Math.exp(-Math.abs(b) / 0.03) + 0.35 * Math.exp(-Math.max(b, 0) / 0.12);
        }
      }
    }
    if (energy > 1.3) energy = 1.3;
    let f = energy * 1.1 - 0.8 * (1.0 - nn);
    const base = 0.12 + 0.24 * nn * (0.6 + 0.8 * blot);
    if (f < base) f = base;
    if (f > 1.0) f = 1.0;
    chars[i] = foam[Math.floor(f * top + 0.5)];
    let a, bcol, k;
    if (f < 0.45) { a = DEEP; bcol = TEAL; k = f / 0.45; }
    else { a = TEAL; bcol = WHITE; k = (f - 0.45) / 0.55; }
    for (let c = 0; c < 3; c++) rgb[i * 3 + c] = a[c] + (bcol[c] - a[c]) * k;
  }
}

function waves(t, grid, chars, rgb) {
  t = mod(t, SECONDS);
  const [edge, v] = drift(t, SWELL);
  beach(t, edge, grid, chars, rgb);
  sea(t, edge, v, FOAM, SWELL, grid, chars, rgb);
}

// ---------------------------------------------------------------- canvas

const canvas = document.getElementById("sea");
const ctx = canvas.getContext("2d");
const FONT_PX = Math.max(4, parseInt(params.get("font") || "8", 10) || 8);
let grid, chars, rgb, cw, ch;
let paused = false, t = 0, last = performance.now();

function resize() {
  const dpr = window.devicePixelRatio || 1;
  const w = window.innerWidth, h = window.innerHeight;
  canvas.width = Math.floor(w * dpr);
  canvas.height = Math.floor(h * dpr);
  canvas.style.width = w + "px";
  canvas.style.height = h + "px";
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.font = FONT_PX + "px Menlo, Consolas, 'DejaVu Sans Mono', monospace";
  ctx.textBaseline = "top";
  cw = ctx.measureText("M").width;
  ch = Math.round(FONT_PX * 1.2);
  const cols = Math.max(1, Math.ceil(w / cw)), rows = Math.max(1, Math.ceil(h / ch));
  grid = makeGrid(cols, rows);
  chars = new Array(cols * rows);
  rgb = new Float64Array(cols * rows * 3);
}

function draw() {
  ctx.fillStyle = `rgb(${BG[0]},${BG[1]},${BG[2]})`;
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  waves(t, grid, chars, rgb);
  let lastKey = -1;
  for (let i = 0; i < chars.length; i++) {
    const c = chars[i];
    if (c === " ") continue;
    const r = Math.min(255, rgb[i * 3]) >> 2, g = Math.min(255, rgb[i * 3 + 1]) >> 2,
      b = Math.min(255, rgb[i * 3 + 2]) >> 2;
    const key = (r << 12) | (g << 6) | b;
    if (key !== lastKey) {
      lastKey = key;
      ctx.fillStyle = `rgb(${r << 2},${g << 2},${b << 2})`;
    }
    ctx.fillText(c, (i % grid.cols) * cw, Math.floor(i / grid.cols) * ch);
  }
}

function frame(now) {
  if (!paused) t += (now - last) / 1000;
  last = now;
  draw();
  requestAnimationFrame(frame);
}

window.addEventListener("resize", resize);
window.addEventListener("keydown", (e) => { if (e.key === " ") { paused = !paused; e.preventDefault(); } });
canvas.addEventListener("click", () => { paused = !paused; });
if (params.has("t")) { t = parseFloat(params.get("t")) || 0; paused = params.has("still"); }
resize();
requestAnimationFrame(frame);
