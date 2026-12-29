// Open Waters browser run: the sea module with 3 players. Lobby settings, setup with a ship,
// a roll, building and moving ships, plus lobby shots of the other two maps.
// Server (fresh): python3 run.py --port 8766 --no-browser --debug --seed 7
import { mkdirSync } from "node:fs";
import { chromium } from "playwright";

const BASE = process.env.BASE || "http://127.0.0.1:8766";
const OUT = new URL("./shots/", import.meta.url).pathname;
mkdirSync(OUT, { recursive: true });
const errors = [];
const sleep = ms => new Promise(r => setTimeout(r, ms));
const settings = body => fetch(BASE + "/api/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
const browser = await chromium.launch();
const watch = (p, who) => { p.on("pageerror", e => errors.push(`${who}: ${e.message}`)); p.on("console", m => m.type() === "error" && errors.push(`${who}: ${m.text()}`)); };

const board = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage(); watch(board, "board");
await board.goto(BASE + "/");
const phones = [];
for (const [i, n] of ["Ann", "Bob", "Cy"].entries()) {
  const p = await (await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true })).newPage(); watch(p, n);
  await p.goto(BASE + "/play");
  await p.fill("#name", n);
  await p.locator("#tribepick .tribe").nth([1, 2, 6][i]).click();
  await p.click("#joinbtn"); await sleep(250);
  phones.push(p);
}
// switch the module on from the lobby UI, then pick maps with its own buttons
await board.locator("input[data-module=sea]").check(); await sleep(400);
for (const [map, label] of [["fog", "Fog"], ["archipelago", "Scattered"]]) {
  await board.locator(`button[data-json='{"sea_map":"${map}"}']`).click(); await sleep(400);
  await board.screenshot({ path: OUT + `sea-00-lobby-${map}.png` });
}
await board.locator(`button[data-json='{"sea_map":"isles"}']`).click(); await sleep(400);
await settings({ win_vp: 13 }); await sleep(300);
await board.screenshot({ path: OUT + "sea-01-lobby-isles.png" });
await board.click("#start"); await sleep(300);

// setup: Ann's first link is a ship when she can, everyone else takes the first highlight
let shipped = false;
for (let step = 0; step < 20; step++) {
  let acted = false;
  for (const [i, p] of phones.entries()) {
    const t = p.locator("svg .target").first();
    if (!(await t.count())) continue;
    if (i === 0 && !shipped && await p.getByText("⛵ Ship").count()) {
      await p.getByText("⛵ Ship").click(); await sleep(200);
      await p.screenshot({ path: OUT + "sea-02-phone-setup-ship.png", fullPage: true });
      shipped = true;
    }
    await p.locator("svg .target").first().click({ force: true }); acted = true; await sleep(200); break;
  }
  if (!acted) break;
}
if (!shipped) errors.push("never offered a setup ship");
await sleep(300);
const ann = phones[0];
await ann.getByText("🎲 Roll dice").click(); await sleep(300);
if (await ann.getByText(/Tap a land hex/).count()) {
  await ann.locator("svg .target").first().click({ force: true }); await sleep(300);
  if (await ann.getByText("Steal from:").count()) { await ann.locator("#controls button").first().click(); await sleep(300); }
}
for (const p of phones) {  // gold strikes: take ore
  while (await p.getByText(/Gold! Pick/).count()) {
    await p.locator("#controls button", { hasText: "⛰️" }).first().click(); await sleep(100);
    if (await p.getByText("Take them").isEnabled()) { await p.getByText("Take them").click(); await sleep(300); }
  }
}
for (const p of phones) for (const b of await p.locator("text=Discard").all()) errors.push("unexpected discard");
await ann.getByText("+5 each (debug)").click(); await sleep(300);
for (let i = 0; i < 2; i++) {
  await ann.locator("#controls button", { hasText: /^Ship$/ }).click(); await sleep(250);
  await ann.locator("svg .target").first().click({ force: true }); await sleep(350);
}
await ann.locator("#controls button", { hasText: /^Ship$/ }).click(); await sleep(250);
await ann.screenshot({ path: OUT + "sea-03-phone-ship-mode.png", fullPage: true });
await ann.getByText("✕ Cancel").click(); await sleep(200);
const ships = await board.evaluate(() => document.querySelectorAll("#board g").length);
await board.screenshot({ path: OUT + "sea-04-board-ships.png" });
await ann.getByText("End turn").click(); await sleep(300);
// Bob's turn, then Cy's, then back to Ann who can now move a ship
for (const p of [phones[1], phones[2]]) {
  await p.getByText("🎲 Roll dice").click(); await sleep(300);
  if (await p.getByText(/Tap a land hex/).count()) {
    await p.locator("svg .target").first().click({ force: true }); await sleep(300);
    if (await p.getByText("Steal from:").count()) { await p.locator("#controls button").first().click(); await sleep(300); }
  }
  for (const q of phones) while (await q.getByText(/Gold! Pick/).count()) {
    await q.locator("#controls button", { hasText: "⛰️" }).first().click(); await sleep(100);
    if (await q.getByText("Take them").isEnabled()) { await q.getByText("Take them").click(); await sleep(300); }
  }
  await p.getByText("End turn").click(); await sleep(300);
}
await ann.getByText("🎲 Roll dice").click(); await sleep(300);
if (await ann.getByText(/Tap a land hex/).count()) {
  await ann.locator("svg .target").first().click({ force: true }); await sleep(300);
  if (await ann.getByText("Steal from:").count()) { await ann.locator("#controls button").first().click(); await sleep(300); }
}
for (const q of phones) while (await q.getByText(/Gold! Pick/).count()) {
  await q.locator("#controls button", { hasText: "⛰️" }).first().click(); await sleep(100);
  if (await q.getByText("Take them").isEnabled()) { await q.getByText("Take them").click(); await sleep(300); }
}
const move = ann.getByText("⛵ Move a ship");
if (await move.isEnabled()) {
  await move.click(); await sleep(250);
  await ann.locator("svg .target").first().click({ force: true }); await sleep(250);
  await ann.screenshot({ path: OUT + "sea-05-phone-move-target.png", fullPage: true });
  await ann.locator("svg .target").first().click({ force: true }); await sleep(400);
  const log = await board.locator("#log").innerText();
  if (!log.includes("Ann moved a ship")) errors.push("ship move not logged");
} else errors.push("no ship could move");
await board.screenshot({ path: OUT + "sea-06-board-after-move.png" });
console.log("phase:", await board.locator("#phase").innerText());
console.log(errors.length ? "ERRORS:\n" + errors.join("\n") : "NO JS ERRORS");
await browser.close();
if (errors.length) process.exit(1);
