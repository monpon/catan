// Scenario pack browser run: the same 3 players play the opening of each scenario, using its
// special action once, then the host resets to the lobby for the next one.
// Server (fresh): python3 run.py --port 8766 --no-browser --debug --seed 7
import { mkdirSync } from "node:fs";
import { chromium } from "playwright";

const BASE = process.env.BASE || "http://127.0.0.1:8766";
const OUT = new URL("./shots/", import.meta.url).pathname;
mkdirSync(OUT, { recursive: true });
const errors = [];
const sleep = ms => new Promise(r => setTimeout(r, ms));
const host = (path, body) => fetch(BASE + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
const browser = await chromium.launch();
// a tap on a stale highlight gets a 400 (shown as a toast); that's not a page error
const benign = t => /status of 400|ERR_NETWORK_IO_SUSPENDED/.test(t);
const watch = (p, who) => { p.on("pageerror", e => errors.push(`${who}: ${e.message}`)); p.on("console", m => m.type() === "error" && !benign(m.text()) && errors.push(`${who}: ${m.text()}`)); };

const board = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage(); watch(board, "board");
await board.goto(BASE + "/");
const phones = [];
for (const [i, n] of ["Ann", "Bob", "Cy"].entries()) {
  const p = await (await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true })).newPage(); watch(p, n);
  await p.goto(BASE + "/play");
  await p.fill("#name", n);
  await p.locator("#tribepick .tribe").nth([0, 1, 4][i]).click();
  await p.click("#joinbtn"); await sleep(250);
  phones.push(p);
}
const ann = phones[0];
const logHas = async text => (await board.locator("#log").innerText()).includes(text);
// controls re-render on every state push, so a click can hit a just-replaced button: retry until it lands
async function clickUntil(page, locator, done, tries = 4) {
  for (let i = 0; i < tries; i++) {
    await locator.first().click(); await sleep(350);
    if (await done()) return true;
  }
  return false;
}
const handTotal = async () => (await ann.locator("#hand .n").allInnerTexts()).reduce((a, b) => a + Number(b), 0);

async function opening() {
  await board.click("#start"); await sleep(300);
  for (let step = 0; step < 40; step++) {
    let acted = false;
    for (const p of phones) {
      const t = p.locator("svg .target");
      const n = await t.count();
      if (n) { await t.nth(step % n).click({ force: true }); acted = true; await sleep(200); break; }
    }
    if (!acted) break;
  }
  await sleep(300);
  if (!(await ann.getByText("🎲 Roll dice").count())) {
    console.log("stuck at:", await board.locator("#phase").innerText());
    for (const [i, p] of phones.entries()) console.log(i, (await p.locator("#controls").innerText()).slice(0, 200));
    await board.screenshot({ path: OUT + "sc-stuck.png" });
  }
  await ann.getByText("🎲 Roll dice").click(); await sleep(350);
  if (await ann.getByText(/Tap a hex to move the bandit/).count()) {
    await ann.locator("svg .target").first().click({ force: true }); await sleep(300);
    if (await ann.getByText("Steal from:").count()) { await ann.locator("#controls button").first().click(); await sleep(300); }
  }
  const before = await handTotal();
  if (!(await clickUntil(ann, ann.getByText("+5 each (debug)"), async () => (await handTotal()) > before))) errors.push("debug grant never landed");
}

// --- Fishing Grounds ---
await host("/api/settings", { modules: ["fishers"] }); await sleep(400);
await board.screenshot({ path: OUT + "sc-01-fishers-lobby.png" });
await opening();
const fishBtn = ann.locator("#controls button:not([disabled])", { hasText: "🐟" });
console.log("fish buttons enabled:", await fishBtn.count());
await ann.screenshot({ path: OUT + "sc-02-fishers-phone.png", fullPage: true });
await board.screenshot({ path: OUT + "sc-03-fishers-board.png" });
await host("/api/reset"); await sleep(500);

// --- River Towns ---
await host("/api/settings", { modules: ["rivers"] }); await sleep(400);
await opening();
await ann.locator("summary", { hasText: "Coins" }).click(); await sleep(200);
if (!(await clickUntil(ann, ann.locator("#controls button", { hasText: "2🪙→" }), () => logHas("bought wood with coins")))) errors.push("coin trade not logged");
await ann.screenshot({ path: OUT + "sc-04-rivers-phone.png", fullPage: true });
await board.screenshot({ path: OUT + "sc-05-rivers-board.png" });
await host("/api/reset"); await sleep(500);

// --- Caravan Trail ---
await host("/api/settings", { modules: ["caravans"] }); await sleep(400);
await opening();
// build a road and a settlement to trigger a camel vote
for (let i = 0; i < 2; i++) {
  await ann.locator("#controls button", { hasText: /^Road$/ }).click(); await sleep(200);
  await ann.locator("svg .target").first().click({ force: true }); await sleep(300);
}
const settle = ann.locator("#controls button", { hasText: /^Settlement$/ });
if (await settle.isEnabled()) {
  await settle.click(); await sleep(200);
  await ann.locator("svg .target").first().click({ force: true }); await sleep(400);
  await board.screenshot({ path: OUT + "sc-06-caravan-vote.png" });
  await ann.screenshot({ path: OUT + "sc-07-caravan-bid-phone.png", fullPage: true });
  for (const [i, p] of phones.entries()) {
    if (i === 0) { await p.locator("#controls button", { hasText: "+" }).first().click(); await sleep(150); }
    await p.getByText("Place bid").click(); await sleep(300);
  }
  await ann.locator("svg .target").first().click({ force: true }); await sleep(400);
  if (!(await logHas("leads the caravan on"))) errors.push("camel not placed");
} else errors.push("no settlement spot for the caravan test");
await board.screenshot({ path: OUT + "sc-08-caravan-board.png" });
console.log("phase:", await board.locator("#phase").innerText());
console.log(errors.length ? "ERRORS:\n" + errors.join("\n") : "NO JS ERRORS");
await browser.close();
if (errors.length) process.exit(1);
