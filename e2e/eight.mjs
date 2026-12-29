// 8-player browser run: XL island (37 hexes), setup for everyone, a turn, the between-turn build window.
// Server: python3 run.py --port 8766 --no-browser --debug --seed 7
import { mkdirSync } from "node:fs";
import { chromium } from "playwright";

const BASE = process.env.BASE || "http://127.0.0.1:8766";
const OUT = new URL("./shots/", import.meta.url).pathname;
mkdirSync(OUT, { recursive: true });
const errors = [];
const sleep = ms => new Promise(r => setTimeout(r, ms));
const browser = await chromium.launch();
const watch = (p, who) => { p.on("pageerror", e => errors.push(`${who}: ${e.message}`)); p.on("console", m => m.type() === "error" && errors.push(`${who}: ${m.text()}`)); };

const board = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage(); watch(board, "board");
await board.goto(BASE + "/");
const phones = [];
for (const [i, n] of ["Ann", "Bob", "Cy", "Dee", "Eve", "Fox", "Gil", "Hal"].entries()) {
  const p = await (await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true })).newPage(); watch(p, n);
  await p.goto(BASE + "/play");
  await p.fill("#name", n);
  await p.locator("#tribepick .tribe").nth([0, 1, 3, 4, 5, 6, 7, 9][i]).click();
  await p.click("#joinbtn"); await sleep(250);
  phones.push(p);
}
await sleep(400);
await board.screenshot({ path: OUT + "eight-01-lobby.png" });
await board.click("#start"); await sleep(300);
for (let step = 0; step < 60; step++) {
  let acted = false;
  for (const p of phones) {
    const t = p.locator("svg .target").first();
    if (await t.count()) { await t.click({ force: true }); acted = true; await sleep(200); break; }
  }
  if (!acted) break;
}
await sleep(300);
await phones[0].getByText("🎲 Roll dice").click(); await sleep(300);
// if a 7 came up, resolve it simply
for (const p of phones) if (await p.getByText(/Discard \d+ cards/).count()) errors.push("unexpected discard in fresh game");
if (await phones[0].getByText("Tap a hex to move the bandit.").count()) {
  await phones[0].locator("svg .target").first().click({ force: true }); await sleep(300);
  if (await phones[0].getByText("Steal from:").count()) { await phones[0].locator("#controls button").first().click(); await sleep(300); }
}
await phones[0].getByText("End turn").click(); await sleep(400);
await board.screenshot({ path: OUT + "eight-02-build-window.png" });
await phones[1].screenshot({ path: OUT + "eight-03-phone-build-window.png", fullPage: true });
for (const i of [1, 2, 3, 4, 5, 6, 7]) { await phones[i].getByText("Done building ✓").click(); await sleep(250); }
const phase = await board.locator("#phase").innerText();
console.log("phase after windows:", phase);
if (!phase.includes("Bob to roll")) errors.push("expected Bob to roll, got: " + phase);
console.log(errors.length ? "ERRORS:\n" + errors.join("\n") : "NO JS ERRORS");
await browser.close();
if (errors.length) process.exit(1);
