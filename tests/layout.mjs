// Print web/waves.js layout choices and band sizes as JSON: node tests/layout.mjs
import { readFileSync } from "node:fs";
const src = readFileSync(new URL("../web/waves.js", import.meta.url), "utf8");
const core = src.split("// ---------------------------------------------------------------- canvas")[0];
const run = new Function(core + `
  const pick = (w, h, q) => chooseLayout(w, h, new URLSearchParams(q));
  // share of cells that are open sea, surf zone and above the low-water mark,
  // and whether the whole top row is sea and the whole bottom row is beach
  const bands = (cols, rows, zoom, tall, shore = 0) => {
    const g = makeGrid(cols, rows, zoom, tall, shore);
    const n = cols * rows;
    let sea = 0, sand = 0;
    for (let i = 0; i < n; i++) { if (g.u[i] < BREAK) sea++; else if (g.u[i] > LOW) sand++; }
    let topSea = true, bottomSand = true;
    for (let c = 0; c < cols; c++) {
      if (g.u[c] >= BREAK) topSea = false;
      if (g.u[n - cols + c] <= LOW) bottomSand = false;
    }
    return { sea: sea / n, surf: (n - sea - sand) / n, sand: sand / n, topSea, bottomSand };
  };
  return {
    phone: pick(390, 844, ""), phoneLandscape: pick(844, 390, ""), desktop: pick(1280, 800, ""),
    overrides: pick(390, 844, "font=8&zoom=5&layout=wide"), forcedTall: pick(1280, 800, "layout=tall"),
    junk: pick(390, 844, "font=abc&zoom=-2"),
    // grids of a 390x844 phone: now (5 px font) and before (7 px, plain wide)
    phoneBands: bands(130, 141, 4, false, chooseLayout(390, 844, new URLSearchParams("")).shore),
    oldPhoneBands: bands(93, 106, 4, false), tallBands: bands(130, 141, 4, true),
  };`);
process.stdout.write(JSON.stringify(run()));
