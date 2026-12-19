// ASCII waves for the browser: a line-for-line port of waves.py.
// Same FOAM ramp, colours, noise (same seed and PRNG) and seamless loop.
"use strict";

const SECONDS = 60.0;
const SWELL = [8, 0.075];
const FOAM = " .:~+ox0O8@";
const SAND = ".,:;:+x";
const BG = [5, 9, 11];
const LOW = 0.565;
const BREAK = 0.30;
const TEX = 256;
const TEX2 = 352;
const params = new URLSearchParams(typeof location === "undefined" ? "" : location.search);
const ZOOM = Math.max(1, parseInt(params.get("zoom") || "4", 10) || 4);
const ORIGIN = -1.0;
const MINOR = 10;
const CHOP = [[0.110, 0.10, 24, 0.10], [0.074, -0.16, 30, 0.07], [0.052, 0.30, 36, 0.05]];
const DRY = 10.0;
const LINE_DRY = 12.0;
const KNIT = 0.015;   // blend width where one wave's swash meets the next
const SEED = 11;

const DEEP = [24, 62, 68];
const TEAL = [70, 140, 136];
const WHITE = [232, 244, 240];
const SAND_DRY = [104, 70, 46];
const SAND_WET = [52, 41, 39];
const SPECK = [236, 140, 62];

// Python's a % n: the sign follows n, and a non-negative remainder is untouched
const mod = (a, n) => { const r = a % n; return r !== 0 && (r < 0) !== (n < 0) ? r + n : r; };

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
// a second pair with a different period: their mix repeats only every 2816 texels
const rng2 = mulberry32(13);
const LACE2 = fbm(rng2, TEX2, [8, 4], 0.7);
const BLOTCH2 = fbm(rng2, TEX2, [32, 16]);

function mix(a, b) {
  const v = 0.5 + (a + b - 1.0) * 0.7071;
  return v < 0.0 ? 0.0 : v > 1.0 ? 1.0 : v;
}

// per-texel white noise from an integer hash: never repeats
function grainAt(x, y) {
  let h = (Math.imul(x, 374761393) + Math.imul(y, 668265263)) >>> 0;
  h = Math.imul(h ^ (h >>> 13), 1274126177) >>> 0;
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

// ---------------------------------------------------------------- geometry

// tall (opt-in, ?layout=tall): turn the scene for a portrait screen. The beach is downhill
// instead of to the right, so the shoreline runs across the screen (about 30
// degrees off horizontal on a phone) and sea, surf and sand each get a band
// of the height (shifted seaward a little so open sea doesn't fill half the
// screen). The default (wide) layout is the same as waves.py.
// shore: slide the wide layout's shoreline seaward (up and left) by this
// share of the scene, so a narrow portrait screen gets a wider beach.
function makeGrid(cols, rows, zoom = ZOOM, tall = false, shore = 0) {
  const n = cols * rows;
  const grid = {
    cols, rows,
    u: new Float64Array(n), s: new Int32Array(n),
    x: new Int32Array(n), y: new Int32Array(n),
    sandCh: new Array(n), speck: new Uint8Array(n), level: new Float64Array(n),
    grain: new Float64Array(n),
  };
  const scale = zoom / 2;
  const xs = Math.max(cols - 1, 1), ys = Math.max(rows - 1, 1);
  let i = 0;
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++, i++) {
      const xn = tall ? r / ys : c / xs, yn = tall ? c / xs : r / ys;
      const raw = tall ? 0.04 + 0.76 * xn + 0.24 * yn : 0.56 * xn + 0.44 * yn + shore;
      grid.u[i] = LOW + (raw - LOW) * scale;
      grid.s[i] = Math.floor((xn - yn + 1.0) * 127.5);
      const nx = c * zoom, ny = r * 2 * zoom;
      grid.x[i] = nx;
      grid.y[i] = ny;
      const g = grainAt(nx, ny);
      grid.grain[i] = g;
      const b = mix(LACE[mod(ny, TEX) * TEX + mod(nx, TEX)], LACE2[mod(ny, TEX2) * TEX2 + mod(nx, TEX2)]);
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

// ---------------------------------------------------------------- schedule

// a swell's journey in from deep water: how long it takes, the slant of its
// crest, its length, and where along the crest it stands up or fades
function shape(w, rand, f) {
  w.travel = (22.0 + 4.0 * rand()) * f;
  w.ang = 0.24 * (rand() - 0.5);
  w.wl = 0.7 + 0.6 * rand();
  w.c1 = 1.2 + 1.4 * rand();
  w.p1 = 2 * Math.PI * rand();
  w.d1 = 6.0 * (rand() - 0.5);
  w.c2 = 3.0 + 3.0 * rand();
  w.p2 = 2 * Math.PI * rand();
  w.d2 = 8.0 * (rand() - 0.5);
}

function makeSchedule(swell, seconds) {
  const [sets, amp] = swell;
  const f = Math.min(1.0, seconds / 40.0, seconds / sets / 7.5);
  const rand = mulberry32(SEED);
  const gaps = [];
  for (let k = 0; k < sets; k++) gaps.push(0.6 + 0.8 * rand());
  let total = 0;
  for (const g of gaps) total += g;
  const waves = [];
  let acc = 0.0;
  for (let k = 0; k < sets; k++) {
    const w = {};
    w.start = seconds * acc / total;
    acc += gaps[k];
    const env = 1.0 + 0.3 * Math.sin(2 * Math.PI * 2 * w.start / seconds + 0.6);
    w.size = (0.6 + 0.7 * rand()) * env;
    w.rush = (1.6 + 0.9 * rand()) * f;
    w.back = (5.0 + 2.5 * rand()) * f;
    w.appr = (5.0 + 1.5 * rand()) * f;
    const cyc = 0.5 + 1.2 * rand();
    const ph = 2 * Math.PI * rand();
    const shp = 0.15 + 0.2 * rand();
    const bph = 2 * Math.PI * rand();
    const reach = amp * w.size;
    w.peak = new Float64Array(256);
    w.skew = new Float64Array(256);
    for (let i = 0; i < 256; i++) {
      w.peak[i] = reach * (1 + shp * Math.sin(2 * Math.PI * cyc * i / 255 + ph));
      w.skew[i] = 0.025 * Math.sin(2 * Math.PI * 1.3 * i / 255 + bph);
    }
    waves.push(w);
  }
  // a second stream for the swell shapes and the smaller swells, so the
  // breaking waves keep their timing and run-up
  const rand2 = mulberry32(SEED + 1);
  for (const w of waves) shape(w, rand2, f);
  const minor = [];
  for (let k = 0; k < MINOR; k++) {
    const w = {};
    w.start = seconds * (k + 0.8 * rand2()) / MINOR;
    w.size = 0.25 + 0.3 * rand2();
    w.appr = (3.5 + 1.5 * rand2()) * f;
    w.rush = w.back = 0.0;
    w.peak = null;
    const bph = 2 * Math.PI * rand2();
    w.skew = new Float64Array(256);
    for (let i = 0; i < 256; i++) w.skew[i] = 0.025 * Math.sin(2 * Math.PI * 1.3 * i / 255 + bph);
    shape(w, rand2, f);
    minor.push(w);
  }
  const pre = 33.0 * f;
  return { f, pre, seconds, waves, minor, since: (t, w) => mod(t - w.start + pre, seconds) - pre };
}

const SCHEDULE = makeSchedule(SWELL, SECONDS);

// ---------------------------------------------------------------- frame

function wobble(t) {
  const w = 2 * Math.PI * t / SECONDS;
  const out = new Float64Array(256);
  for (let i = 0; i < 256; i++) {
    const s = i / 255;
    out[i] = 0.022 * Math.sin(2 * Math.PI * 3 * s + w)
      + 0.013 * Math.sin(2 * Math.PI * 7 * s - 2 * w + 1.3)
      + 0.020 * (BLOTCH[mod(Math.floor(i / 2) * 7, TEX) * TEX + mod(i, TEX)] - 0.5);
  }
  return out;
}

// how fast a wave's bore is moving when it reaches the low-water mark
function arrive(w) { return (LOW - 0.015 - BREAK) * 0.7 / w.appr; }

// starting slope of the run-up easing for a bin whose reach is p
function slope(w, p) {
  const c = arrive(w) * w.rush / p;
  return c > 3.0 ? 3.0 : c;
}

// run-up easing: leaves the low-water mark at slope c (the bore's own speed)
// and slows to a stop at the top of its reach
function rise(q, c) { return q * (c + q * ((3.0 - 2.0 * c) + q * (c - 2.0))); }

// wave w's run-up height in bin i, dt seconds after it reached the low-water
// mark, and how much it is rushing (1) rather than draining (0); defined a
// little before and after its time on the sand so it blends smoothly with
// the waves around it. null when the wave plays no part.
function runup(w, dt, i) {
  const p = w.peak[i];
  if (dt < 0) {
    const h = arrive(w) * dt;
    return h > -2 * KNIT ? [h, 1.0] : null;
  }
  if (dt < w.rush) return [p * rise(dt / w.rush, slope(w, p)), 1.0];
  const q = (dt - w.rush) / w.back;
  if (q < 1.0) return [0.5 * p * (1 + Math.cos(Math.PI * q)), 1.0 - smooth(q / 0.2)];
  const s = (dt - w.rush - w.back) / (0.25 * w.back);
  return s < 1.0 ? [-2 * KNIT * s * s, 0.0] : null;
}

// waterline per along-shore bin and how much the water there is rushing up;
// overlapping waves blend with a smooth maximum (width KNIT), so a new
// wave's swash meets the last backwash and turns it round without a corner
function drift(t, swell) {
  const sched = SCHEDULE;
  const run = new Float64Array(256);
  const rushing = new Float64Array(256);
  for (const w of sched.waves) {
    const dt = sched.since(t, w);
    if (dt < -2 * KNIT / arrive(w) || dt >= w.rush + 1.25 * w.back) continue;
    for (let i = 0; i < 256; i++) {
      const hr = runup(w, dt, i);
      if (hr === null) continue;
      const h = hr[0], up = hr[1];
      const a = run[i];
      const m = 0.5 + 0.5 * (h - a) / KNIT;
      if (m <= 0.0) continue;
      if (m >= 1.0) { run[i] = h; rushing[i] = up; }
      else {
        run[i] = a + (h - a) * m + KNIT * m * (1 - m);
        rushing[i] += (up - rushing[i]) * m;
      }
    }
  }
  const wob = wobble(t);
  const edge = new Float64Array(256);
  for (let i = 0; i < 256; i++) edge[i] = LOW + run[i] + wob[i];
  return [edge, rushing];
}

function beach(t, edge, grid, chars, rgb) {
  const sched = SCHEDULE;
  const f = sched.f;
  const dry = DRY * f, lineDry = LINE_DRY * f;
  const recent = [];
  for (const w of sched.waves) {
    const back = sched.since(t, w) - w.rush;
    if (back >= 0 && back < w.back + Math.max(dry, lineDry)) recent.push([w, back]);
  }
  const wob = wobble(t);
  const slow = Math.floor(t / SECONDS * TEX);
  const slow2 = Math.floor(t / SECONDS * TEX2);
  const n = grid.cols * grid.rows;
  for (let i = 0; i < n; i++) {
    const s = grid.s[i], x = grid.x[i], y = grid.y[i];
    const blot = mix(BLOTCH[mod(y - slow, TEX) * TEX + mod(x - slow, TEX)],
      BLOTCH2[mod(y - slow2, TEX2) * TEX2 + mod(x - slow2, TEX2)]);
    const h = grid.u[i] + 0.06 * (blot - 0.5) - wob[s] - LOW;
    let wet = Math.min(1.0, Math.max(0.0, (0.03 - h) / 0.06)) * 0.5;
    let mark = 0.0;
    for (const [w, back] of recent) {
      const p = w.peak[s];
      if (h < p) {
        let c = 2 * h / p - 1;
        c = c < -1 ? -1.0 : c;
        const age = back - w.back * Math.acos(c) / Math.PI;
        if (age < dry) {
          const a = age < 0 ? 0.0 : age / dry;
          const k = 1 - a * a * (3 - 2 * a);
          if (k > wet) wet = k;
        }
      }
      const z = (h - p + 0.004) / 0.012;
      if (z * z < 9 && back < lineDry) {
        const k = Math.exp(-z * z) * (1 - back / lineDry) ** 2;
        if (k > mark) mark = k;
      }
    }
    chars[i] = grid.sandCh[i];
    if (grid.speck[i]) {
      const k = (1.0 - 0.6 * wet) * (1.0 - 0.6 * mark);
      rgb[i * 3] = SPECK[0] * k; rgb[i * 3 + 1] = SPECK[1] * k; rgb[i * 3 + 2] = SPECK[2] * k;
    } else {
      const k = (0.35 + 0.8 * grid.level[i]) * (1.0 - 0.6 * mark);
      for (let c = 0; c < 3; c++) {
        rgb[i * 3 + c] = (SAND_DRY[c] + (SAND_WET[c] - SAND_DRY[c]) * wet) * k;
      }
    }
  }
}

function smooth(x) {
  x = x < 0.0 ? 0.0 : x > 1.0 ? 1.0 : x;
  return x * x * (3 - 2 * x);
}

// Every swell on its way in, as per-along-shore-bin arrays: born far out at
// ORIGIN as a low hump, it shoals as it crosses open water (grows, shortens,
// steepens, swings round to face the beach, stands up along more of its
// crest), then tips over near BREAK into a bore of foam. See waves.py.
function swells(t, sched) {
  const out = [];
  for (const w of sched.waves.concat(sched.minor)) {
    const dt = sched.since(t, w);
    if (dt >= (w.peak !== null ? w.rush : 0.0) || dt < -(w.appr + w.travel)) continue;
    let fc, turn, fade, lift = null;
    if (dt >= 0) {                     // the bore runs on up the sand
      const q = dt / w.rush;
      lift = w.peak.map((p) => p * rise(q, slope(w, p)));
      fc = LOW - 0.015;
      turn = 0.0;
      fade = 1.0 - smooth(q);
    } else if (dt < -w.appr) {
      const k = (dt + w.appr + w.travel) / w.travel;
      const p = k * (1.15 - 0.15 * k);
      fc = ORIGIN + (BREAK - ORIGIN) * p;
      turn = 1.0 - p;
      fade = 1.0;
    } else {
      const k = (dt + w.appr) / w.appr;
      fc = BREAK + (LOW - 0.015 - BREAK) * k * (1.3 - 0.3 * k);
      turn = 0.0;
      fade = w.peak !== null ? 1.0 : (1.0 - k) * (1.0 - k);
    }
    let x = (fc - ORIGIN) / (BREAK - ORIGIN);
    x = x > 1.0 ? 1.0 : x;
    const grow = w.size * x * x;
    const whiten = 0.45 * w.size * smooth((x - 0.72) / 0.28);
    const back = w.wl * (0.13 - 0.07 * x);
    const front = w.wl * (0.10 - 0.07 * x);
    const ph1 = w.p1 + w.d1 * x, ph2 = w.p2 + w.d2 * x;
    const pos = new Float64Array(256), height = new Float64Array(256);
    const cap = new Float64Array(256), bore = new Float64Array(256);
    for (let i = 0; i < 256; i++) {
      const si = i / 255;
      const q = 0.5 + 0.32 * Math.sin(2 * Math.PI * w.c1 * si + ph1)
        + 0.22 * Math.sin(2 * Math.PI * w.c2 * si + ph2);
      const st = smooth((q - 0.3) / 0.4);
      // the tallest stretches break first, further out; weak ones later
      const b0 = BREAK - (0.02 + 0.09 * st) * w.size;
      const brk = smooth((fc - b0) / (BREAK + 0.06 - b0));
      const up = (0.05 + 0.95 * st) * (1.0 - brk);
      height[i] = grow * up;
      cap[i] = whiten * up;
      bore[i] = w.size * brk * fade * (0.25 + 0.75 * st);
      pos[i] = fc + w.skew[i] + w.ang * (si - 0.5) * turn + (lift !== null ? lift[i] : 0.0);
    }
    out.push([pos, height, cap, bore, back, front]);
  }
  return out;
}

function sea(t, edge, v, foam, swell, grid, chars, rgb) {
  const sched = SCHEDULE;
  const trains = swells(t, sched);
  const loop = t / SECONDS;
  const flow = Math.floor(loop * TEX * 3);
  const slow = Math.floor(loop * TEX * 1);
  const side = Math.floor(loop * TEX * 1);
  const flow2 = Math.floor(loop * TEX2 * 3);
  const slow2 = Math.floor(loop * TEX2 * 1);
  const side2 = Math.floor(loop * TEX2 * 1);
  const top = foam.length - 1;
  const n = grid.cols * grid.rows;

  for (let i = 0; i < n; i++) {
    const u = grid.u[i], s = grid.s[i], x = grid.x[i], y = grid.y[i];
    const lace = mix(LACE[mod(y - flow, TEX) * TEX + mod(x - flow + side, TEX)],
      LACE2[mod(y - flow2, TEX2) * TEX2 + mod(x - flow2 + side2, TEX2)]);
    const blot = mix(BLOTCH[mod(y - slow, TEX) * TEX + mod(x - slow, TEX)],
      BLOTCH2[mod(y - slow2, TEX2) * TEX2 + mod(x - slow2, TEX2)]);
    const rushing = v[s];
    const d = u - edge[s] + 0.06 * (blot - 0.5) + 0.025 * (lace - 0.5);
    if (d > 0.0) {
      if (rushing < 1.0 && d < 0.03) {
        const g = (1.0 - d / 0.03) * (1.0 - rushing);
        rgb[i * 3] += 45 * g; rgb[i * 3 + 1] += 50 * g; rgb[i * 3 + 2] += 50 * g;
      }
      continue;
    }
    const grain = grid.grain[i] - 0.5;
    let nn = 0.5 + 2.0 * (lace - 0.5) + 0.35 * grain;
    nn = nn < 0 ? 0 : nn > 1 ? 1 : nn;
    const uu = u + 0.03 * (blot - 0.5);
    const si = s / 255;

    // wind chop: small crossing wave trains in drifting groups
    let lift = 0.0;
    let calm = (BREAK + 0.05 - u) / 0.12;
    if (calm > 0.0) {
      calm = calm > 1.0 ? 1.0 : calm;
      for (const [wl, slant, per, amp] of CHOP) {
        const c = 0.5 + 0.5 * Math.cos(2 * Math.PI * ((uu + slant * si) / wl - loop * per));
        const grp = 0.5 + 0.5 * Math.sin(2 * Math.PI * ((uu - slant * si) / (6 * wl)
          + 1.7 * si - loop * Math.floor(per / 12)));
        lift += amp * c * c * grp * calm;
      }
    }

    // surf zone: drifting foam patches, and the swash riding the waterline
    const dist = -d;
    let zone = (u - BREAK) / 0.10;
    zone = zone < 0 ? 0 : zone > 1 ? 1 : zone;
    let patch = (blot - 0.5) / 0.35;
    patch = patch < 0 ? 0 : patch > 1 ? 1 : patch;
    let energy = 0.5 * patch * zone;
    energy += 1.2 * Math.exp(-dist / (0.07 + 0.05 * rushing));

    // the swells: a raised, brighter hump while unbroken, foam once broken
    for (const [pos, height, cap, bore, back, front] of trains) {
      const z = uu - pos[s];
      if (z > 0.3 || z < -0.5) continue;
      let h = height[s];
      if (h > 0.0) {
        const r = z / (z > 0 ? front : back);
        const g = Math.exp(-r * r);
        lift += h * g;
        energy += cap[s] * g * g;
      }
      h = bore[s];
      if (h > 0.0) {
        const b = pos[s] + 0.04 * (blot - 0.5) - u;
        // a bright front with a soft leading edge, and patchy foam left behind it
        if (b >= 0.0) {
          energy += h * (Math.exp(-b / 0.03) + (0.1 + 0.5 * blot) * Math.exp(-b / 0.16));
        } else if (b > -0.06) {
          const r = b / 0.015;
          energy += h * (1.1 + 0.5 * blot) * Math.exp(-r * r);
        }
      }
    }

    if (energy > 1.3) energy = 1.3;
    if (lift > 0.5) lift = 0.5;
    let f = energy * 1.1 - 0.8 * (1.0 - nn);
    const base = 0.08 + 0.14 * nn * (0.6 + 0.8 * blot) + lift * (0.35 + 0.4 * nn);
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

// ---------------------------------------------------------------- layout

// Character size, zoom, orientation and shoreline shift for a w x h
// CSS-pixel window. Phones (short side under 600 px) get smaller characters
// so more of the scene fits; in portrait the shoreline also slides seaward so
// the beach takes a fair share of the narrow screen instead of a strip down
// the right edge. Everything keeps the desktop orientation (diagonal
// shoreline). ?font= and ?zoom= override; ?layout=tall opts into the turned
// portrait layout and ?layout=wide forces the plain desktop geometry.
const PHONE_FONT = 5, PHONE_ZOOM = 4, PHONE_SHORE = 0.10;
function chooseLayout(w, h, q) {
  const small = Math.min(w, h) < 600;
  const num = (k) => { const v = parseInt(q.get(k) || "", 10); return v > 0 ? v : 0; };
  const forced = q.get("layout");
  return {
    font: Math.max(4, num("font") || (small ? PHONE_FONT : 7)),
    zoom: Math.max(1, num("zoom") || (small ? PHONE_ZOOM : 4)),
    tall: forced === "tall",
    shore: small && h > w && !forced ? PHONE_SHORE : 0,
  };
}

// ---------------------------------------------------------------- canvas

const canvas = document.getElementById("sea");
const ctx = canvas.getContext("2d");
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
  const lay = chooseLayout(w, h, params);
  ctx.font = lay.font + "px Menlo, Consolas, 'DejaVu Sans Mono', monospace";
  ctx.textBaseline = "top";
  cw = ctx.measureText("M").width;
  ch = Math.round(lay.font * 1.2);
  const cols = Math.max(1, Math.ceil(w / cw)), rows = Math.max(1, Math.ceil(h / ch));
  grid = makeGrid(cols, rows, lay.zoom, lay.tall, lay.shore);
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
window.addEventListener("orientationchange", resize);
window.addEventListener("keydown", (e) => { if (e.key === " ") { paused = !paused; e.preventDefault(); } });
canvas.addEventListener("click", () => { paused = !paused; });
if (params.has("t")) { t = parseFloat(params.get("t")) || 0; paused = params.has("still"); }
resize();
requestAnimationFrame(frame);
