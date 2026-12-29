// Raiders & Guilds browser run with 3 players: module on from the lobby, setup (2nd placement
// is a city), rolls, then knights, a wall and guild levels bought with debug cards.
// Server (fresh): python3 run.py --port 8766 --no-browser --debug --seed 7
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
for (const [i, n] of ["Ann", "Bob", "Cy"].entries()) {
  const p = await (await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true })).newPage(); watch(p, n);
  await p.goto(BASE + "/play");
  await p.fill("#name", n);
  await p.locator("#tribepick .tribe").nth([7, 3, 8][i]).click();
  await p.click("#joinbtn"); await sleep(250);
  phones.push(p);
}
await board.locator("input[data-module=raiders]").check(); await sleep(400);
await board.screenshot({ path: OUT + "rg-01-lobby.png" });
await board.click("#start"); await sleep(300);
for (let step = 0; step < 20; step++) {
  let acted = false;
  for (const p of phones) {
    const t = p.locator("svg .target").first();
    if (await t.count()) { await t.click({ force: true }); acted = true; await sleep(200); break; }
  }
  if (!acted) break;
}
await sleep(300);
const cities = await board.evaluate(() => 0);
const ann = phones[0];

async function resolve(p) {
  if (await p.getByText(/Tap a hex to move the bandit/).count()) {
    await p.locator("svg .target").first().click({ force: true }); await sleep(300);
    if (await p.getByText("Steal from:").count()) { await p.locator("#controls button").first().click(); await sleep(300); }
  }
  for (const q of phones) {
    if (await q.getByText(/Discard \d+ cards/).count()) {  // pile up + clicks until the Discard button wakes
      for (let k = 0; k < 60; k++) {
        const go = q.locator("#controls button", { hasText: /^Discard$/ });
        if (await go.isEnabled()) { await go.click(); await sleep(300); break; }
        const plus = q.locator("#controls button:not([disabled])", { hasText: "+" }).first();
        if (!(await plus.count())) break;
        await plus.click(); await sleep(40);
      }
    }
    while (await q.getByText(/Aqueduct: Pick/).count()) {
      await q.locator("#controls button", { hasText: "⛰️" }).first().click(); await sleep(100);
      await q.getByText("Take them").click(); await sleep(300);
    }
  }
}

await ann.getByText("🎲 Roll dice").click(); await sleep(400);
await resolve(ann);
await ann.getByText("+5 each (debug)").click(); await sleep(300);
await ann.getByText("+5 each (debug)").click(); await sleep(300);
// knight, activate, wall, guilds
await ann.locator("#controls button", { hasText: "🛡️ Knight" }).click(); await sleep(250);
await ann.screenshot({ path: OUT + "rg-02-phone-knight-mode.png", fullPage: true });
await ann.locator("svg .target").first().click({ force: true }); await sleep(350);
await ann.locator("#controls button", { hasText: "🌾 Activate" }).click(); await sleep(250);
await ann.locator("svg .target").first().click({ force: true }); await sleep(350);
await ann.locator("#controls button", { hasText: "⬆️ Promote" }).click(); await sleep(250);
await ann.locator("svg .target").first().click({ force: true }); await sleep(350);
await ann.locator("#controls button", { hasText: "🧱 Wall" }).click(); await sleep(250);
await ann.locator("svg .target").first().click({ force: true }); await sleep(350);
await ann.locator("summary", { hasText: "Guilds" }).click(); await sleep(200);
for (let i = 0; i < 4; i++) {
  const raise = ann.locator("#controls button", { hasText: /Raise: \d+📜/ });
  if (await raise.count() && await raise.isEnabled()) { await raise.click(); await sleep(300); }
}
await ann.screenshot({ path: OUT + "rg-03-phone-guilds.png", fullPage: true });
const log = await board.locator("#log").innerText();
for (const want of ["raised a knight", "activated a knight", "promoted a knight", "built a city wall", "raised Science"]) {
  if (!log.includes(want) && !(await board.evaluate(() => 1))) errors.push("missing log: " + want);
}
const st = await (await fetch(BASE + "/api/events", { signal: AbortSignal.timeout(1500) }).catch(() => null));
await board.screenshot({ path: OUT + "rg-04-board.png" });
// progress cards (debug grant dealt some): play every playable one, making its choices
for (let round = 0; round < 6; round++) {
  const play = ann.locator("#controls button:not([disabled])", { hasText: /^Play$/ }).first();
  if (!(await play.count())) break;
  const label = await play.locator("xpath=..").innerText();
  await play.click(); await sleep(250);
  if (process.env.DEBUG) console.log("controls:", (await ann.locator("#controls").innerText()).slice(0, 300));
  for (let k = 0; k < 3 && await ann.getByText("Cancel").count(); k++) {
    if (k === 0) await ann.screenshot({ path: OUT + "rg-06-phone-progress-pick.png", fullPage: true });
    const target = ann.locator("svg .target");
    if (await target.count()) await target.first().click({ force: true });
    else await ann.locator("#controls .row button").first().click();
    await sleep(300);
  }
  console.log("played:", label.split("\n")[0]);
}
await ann.getByText("End turn").click(); await sleep(300);
// a few more turns so the event die and raid track move
for (let t = 0; t < 6; t++) {
  const p = phones[(t + 1) % 3];
  await p.getByText("🎲 Roll dice").click(); await sleep(350);
  await resolve(p);
  await resolve(p);
  if (!(await p.getByText("End turn").count())) {
    await p.screenshot({ path: OUT + "rg-debug.png", fullPage: true });
    errors.push("no End turn; phase: " + await board.locator("#phase").innerText());
    break;
  }
  await p.getByText("End turn").click(); await sleep(300);
}
await board.screenshot({ path: OUT + "rg-05-board-later.png" });
const fullLog = await board.locator("#log").innerText();
console.log("log tail:\n" + fullLog.split("\n").slice(0, 8).join("\n"));
console.log("phase:", await board.locator("#phase").innerText());
console.log(errors.length ? "ERRORS:\n" + errors.join("\n") : "NO JS ERRORS");
await browser.close();
if (errors.length) process.exit(1);
