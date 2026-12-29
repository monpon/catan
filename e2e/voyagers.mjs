// Voyagers & Lairs browser run (3 players, Open Waters isles map): enable Voyagers in the lobby
// (it brings Open Waters along), open, launch a vessel, load a settler and a crew, sail next turn.
// Server (fresh): python3 run.py --port 8766 --no-browser --debug --seed 7
import { mkdirSync } from "node:fs";
import { chromium } from "playwright";

const BASE = process.env.BASE || "http://127.0.0.1:8766";
const OUT = new URL("./shots/", import.meta.url).pathname;
mkdirSync(OUT, { recursive: true });
const errors = [];
const sleep = ms => new Promise(r => setTimeout(r, ms));
const benign = t => /status of 400|ERR_NETWORK_IO_SUSPENDED/.test(t);
const browser = await chromium.launch();
const watch = (p, who) => { p.on("pageerror", e => errors.push(`${who}: ${e.message}`)); p.on("console", m => m.type() === "error" && !benign(m.text()) && errors.push(`${who}: ${m.text()}`)); };

const board = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage(); watch(board, "board");
await board.goto(BASE + "/");
const phones = [];
for (const [i, n] of ["Ann", "Bob", "Cy"].entries()) {
  const p = await (await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true })).newPage(); watch(p, n);
  await p.goto(BASE + "/play");
  await p.fill("#name", n);
  await p.locator("#tribepick .tribe").nth([1, 6, 9][i]).click();
  await p.click("#joinbtn"); await sleep(250);
  phones.push(p);
}
const ann = phones[0];
await board.locator("input[data-module=voyagers]").check(); await sleep(500);
const mods = await board.evaluate(() => [...document.querySelectorAll("input[data-module]")].filter(c => c.checked).map(c => c.dataset.module));
console.log("modules on:", mods.join(", "));
if (!mods.includes("sea")) errors.push("Voyagers didn't bring Open Waters along");
await board.screenshot({ path: OUT + "vg-01-lobby.png" });
await board.click("#start"); await sleep(300);
for (let step = 0; step < 80; step++) {
  const phase = await board.locator("#phase").innerText();
  if (phase.includes("to roll")) break;
  const who = phase.split(":")[0];  // "Ann: place a settlement"
  const p = phones[["Ann", "Bob", "Cy"].indexOf(who)];
  if (!p) { await sleep(200); continue; }
  const t = p.locator("svg .target");
  if (await t.count()) await t.first().click({ force: true });
  await sleep(300);
}
await sleep(300);
async function retry(locator, done) {
  for (let i = 0; i < 4; i++) { await locator.first().click(); await sleep(350); if (await done()) return true; }
  return false;
}
const logHas = async t => (await board.locator("#log").innerText()).includes(t);
async function rollAndSettle(p) {
  await p.getByText("🎲 Roll dice").click(); await sleep(350);
  if (await p.getByText(/Tap a land hex/).count()) {
    await p.locator("svg .target").first().click({ force: true }); await sleep(300);
    if (await p.getByText("Steal from:").count()) { await p.locator("#controls button").first().click(); await sleep(300); }
  }
  for (const q of phones) if (await q.getByText(/Discard \d+ cards/).count()) {
    for (let k = 0; k < 80; k++) {
      const go = q.locator("#controls button", { hasText: /^Discard$/ });
      if (await go.isEnabled()) { await go.click(); await sleep(300); break; }
      const plus = q.locator("#controls button:not([disabled])", { hasText: "+" }).first();
      if (!(await plus.count())) break;
      await plus.click(); await sleep(40);
    }
  }
  if (await p.getByText(/Tap a land hex/).count()) {
    await p.locator("svg .target").first().click({ force: true }); await sleep(300);
    if (await p.getByText("Steal from:").count()) { await p.locator("#controls button").first().click(); await sleep(300); }
  }
  for (const q of phones) while (await q.getByText(/Gold! Pick/).count()) {
    await q.locator("#controls button", { hasText: "⛰️" }).first().click(); await sleep(100);
    await q.getByText("Take them").click(); await sleep(300);
  }
}
await rollAndSettle(ann);
await retry(ann.getByText("+5 each (debug)"), async () => true);
if (!(await ann.locator("summary", { hasText: "Voyages" }).count())) {
  console.log("no voyages section; phase:", await board.locator("#phase").innerText());
  console.log((await ann.locator("#controls").innerText()).slice(0, 400));
}
try { await ann.locator("summary", { hasText: "Voyages" }).click({ timeout: 5000 }); } catch (e) {
  await ann.screenshot({ path: OUT + "vg-debug.png", fullPage: true });
  console.log("debug; phase:", await board.locator("#phase").innerText(), "|", (await ann.locator("#controls").innerText()).slice(0, 300));
  throw e;
}
await sleep(200);
await ann.getByText("Launch vessel (🌲🐑🐑)").click(); await sleep(250);
await ann.locator("svg .target").first().click({ force: true }); await sleep(400);
if (!(await logHas("launched a vessel"))) errors.push("no vessel launched");
if (!(await retry(ann.getByText("+🏠 Settler"), () => logHas("took a settler aboard")))) errors.push("settler not loaded");
if (!(await retry(ann.getByText("+⚔️ Crew"), () => logHas("took a crew aboard")))) errors.push("crew not loaded");
await ann.screenshot({ path: OUT + "vg-02-phone-voyages.png", fullPage: true });
await board.screenshot({ path: OUT + "vg-03-board-vessel.png" });
await ann.getByText("End turn").click(); await sleep(300);
for (const p of [phones[1], phones[2]]) { await rollAndSettle(p); await p.getByText("End turn").click(); await sleep(300); }
await rollAndSettle(ann);
if (!(await ann.locator("details[open] summary", { hasText: "Voyages" }).count())) { await ann.locator("summary", { hasText: "Voyages" }).click(); await sleep(200); }
await ann.locator("#controls button", { hasText: /^Sail$/ }).click(); await sleep(300);
await ann.screenshot({ path: OUT + "vg-04-phone-sail.png", fullPage: true });
const targets = ann.locator("svg .target");
await targets.nth((await targets.count()) - 1).click({ force: true }); await sleep(400);
if (!(await logHas("vessel sails on"))) errors.push("vessel didn't sail");
await board.screenshot({ path: OUT + "vg-05-board-sailed.png" });
console.log("phase:", await board.locator("#phase").innerText());
console.log(errors.length ? "ERRORS:\n" + errors.join("\n") : "NO JS ERRORS");
await browser.close();
if (errors.length) process.exit(1);
