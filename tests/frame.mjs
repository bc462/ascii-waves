// Print one frame of web/waves.js as plain text: node tests/frame.mjs COLS ROWS T
import { readFileSync } from "node:fs";
const src = readFileSync(new URL("../web/waves.js", import.meta.url), "utf8");
const core = src.split("// ---------------------------------------------------------------- canvas")[0];
const [cols, rows, t] = process.argv.slice(2).map(Number);
const run = new Function("cols", "rows", "t", core + `
  const grid = makeGrid(cols, rows);
  const chars = new Array(cols * rows), rgb = new Float64Array(cols * rows * 3);
  waves(t, grid, chars, rgb);
  return { chars, rgb: Array.from(rgb, (v) => Math.round(v)) };`);
process.stdout.write(JSON.stringify(run(cols, rows, t)));
