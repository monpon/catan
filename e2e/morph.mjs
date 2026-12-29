// Tile animation: reshuffle + island size changes in the lobby; mid-animation screenshots.
// Server: python3 run.py --port 8766 --no-browser --debug --seed 7
import { mkdirSync } from "node:fs";
import { chromium } from "playwright";

const BASE = process.env.BASE || "http://127.0.0.1:8766";
const OUT = new URL("./shots/", import.meta.url).pathname;
mkdirSync(OUT, { recursive: true });
const errors = [];
const sleep = ms => new Promise(r => setTimeout(r, ms));
const browser = await chromium.launch();
const board = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
board.on("pageerror", e => errors.push(e.message));
board.on("console", m => m.type() === "error" && errors.push(m.text()));
await board.goto(BASE + "/"); await sleep(600);
const vb = () => board.locator("#board").getAttribute("viewBox");
const step = async (name, click) => {
  const before = await vb();
  await click();
  await sleep(450);
  const mid = await vb(), anims = await board.evaluate(() => document.getAnimations().length);
  await board.screenshot({ path: OUT + `morph-${name}-mid.png` });
  await sleep(1800);
  const after = await vb(), left = await board.evaluate(() => document.getAnimations().filter(a => a.playState === "running" && !(a instanceof CSSAnimation)).length);
  await board.screenshot({ path: OUT + `morph-${name}-end.png` });
  console.log(name, { anims, left, before, mid, after });
  if (!anims) errors.push(`${name}: no animations`);
  if (left) errors.push(`${name}: animations still running`);
};
const size = v => () => board.click(`button[data-choice="board_size"][data-val="${v}"]`);
await step("reshuffle", () => board.click("#reshuffle"));
await step("to30", size("large"));
await step("to37", size("xl"));
await step("to19", size("standard"));
const tiles = await board.locator("#board .tile").count();
console.log("tiles at end", tiles);
if (tiles !== 19) errors.push(`expected 19 tiles, got ${tiles}`);
await browser.close();
console.log(errors.length ? "ERRORS:\n" + errors.join("\n") : "NO JS ERRORS");
