// Browser end-to-end run: host board + 3 phone players through setup, a turn, a trade.
// Start the server first:  python3 run.py --port 8766 --no-browser --debug --seed 7
// Then:  cd e2e && npm install && npx playwright install chromium && npm test
// Screenshots land in e2e/shots/.
import { mkdirSync } from "node:fs";
import { chromium } from "playwright";

const BASE = process.env.BASE || "http://127.0.0.1:8766";
const OUT = new URL("./shots/", import.meta.url).pathname;
mkdirSync(OUT, { recursive: true });
const errors = [];
const sleep = ms => new Promise(r => setTimeout(r, ms));

const browser = await chromium.launch();
const watch = (page, who) => {
  page.on("pageerror", e => errors.push(`${who} pageerror: ${e.message}`));
  page.on("console", m => { if (m.type() === "error") errors.push(`${who} console: ${m.text()}`); });
};

// host board (big screen)
const hostCtx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const board = await hostCtx.newPage(); watch(board, "board");
await board.goto(BASE + "/");
await sleep(500);
await board.screenshot({ path: OUT + "01-lobby-empty.png" });

// three phones
const names = ["Ann", "Bob", "Cy"];
const phones = [];
for (const n of names) {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  const p = await ctx.newPage(); watch(p, n);
  await p.goto(BASE + "/play");
  await p.fill("#name", n);
  await p.locator("#tribepick .tribe").nth(phones.length * 3 + 1).click();   // tide, lumen, stone
  if (!phones.length) await p.screenshot({ path: OUT + "00-phone-join.png", fullPage: true });
  await p.click("#joinbtn");
  await sleep(200);
  phones.push(p);
}
// Cy switches tribe in the lobby (to the last one, cog)
await phones[2].locator("#controls .tribe").last().click();
await sleep(500);
await phones[0].screenshot({ path: OUT + "02-phone-lobby.png", fullPage: true });

// host tweaks settings
await board.click('button[data-key="win_vp"][data-val="11"]');
await board.click('input[data-toggle="friendly_bandit"]');
await sleep(300);
await board.screenshot({ path: OUT + "03-lobby-ready.png" });
await board.click("#start");
await sleep(400);

// setup: whoever has highlights taps the first one
for (let step = 0; step < 12; step++) {
  let acted = false;
  for (const p of phones) {
    const t = p.locator("svg .target").first();
    if (await t.count()) { await t.click({ force: true }); acted = true; await sleep(250); break; }
  }
  if (!acted) break;
}
await sleep(300);
await board.screenshot({ path: OUT + "04-board-after-setup.png" });
await phones[0].screenshot({ path: OUT + "05-phone-roll.png", fullPage: true });

// Ann: roll, handle a 7 if it happens
await phones[0].getByText("🎲 Roll dice").click();
await sleep(400);
for (const p of phones) {
  if (await p.getByText(/Discard \d+ cards/).count()) {
    const plus = p.locator("button", { hasText: "+" });
    while (!(await p.locator("button", { hasText: /^Discard$/ }).isEnabled())) {
      const n = await plus.count();
      for (let i = 0; i < n; i++) if (await plus.nth(i).isEnabled()) { await plus.nth(i).click(); await sleep(80); break; }
    }
    await p.locator("button", { hasText: /^Discard$/ }).click(); await sleep(200);
  }
}
if (await phones[0].getByText("Tap a hex to move the bandit.").count()) {
  await phones[0].locator("svg .target").first().click({ force: true }); await sleep(300);
  const steal = phones[0].locator("#controls button").first();
  if (await phones[0].getByText("Steal from:").count()) { await steal.click(); await sleep(300); }
}

// Ann's main phase: get resources, build a road, buy a card, propose a trade
await phones[0].getByText("+5 each (debug)").click(); await sleep(300);
await phones[0].getByRole("button", { name: "Road", exact: true }).click(); await sleep(200);
await phones[0].screenshot({ path: OUT + "06-phone-build-road.png", fullPage: true });
await phones[0].locator("svg .target").first().click({ force: true }); await sleep(300);
await phones[0].getByRole("button", { name: /^Card/ }).click(); await sleep(300);

await phones[0].getByText("🤝 Trade with players").click(); await sleep(200);
const tradeBox = phones[0].locator("details").filter({ hasText: "Trade with players" });
const giveWood = tradeBox.locator(".row").filter({ hasText: "🌲" }).last().locator(".mini-stepper").first().locator("button").nth(1);
await giveWood.click(); await sleep(150);
const getOre = tradeBox.locator(".row").filter({ hasText: "⛰️" }).last().locator(".mini-stepper").nth(1).locator("button").nth(1);
await getOre.click(); await sleep(150);
await phones[0].screenshot({ path: OUT + "07-phone-compose-trade.png", fullPage: true });
await phones[0].getByText("Propose to everyone").click(); await sleep(400);

await phones[1].getByText("+5 each (debug)").count(); // Bob is not active; just look at his screen
await phones[1].screenshot({ path: OUT + "08-phone-incoming-trade.png", fullPage: true });
await phones[1].evaluate(() => act({ type: "debug_grant" })); await sleep(300);
const accept = phones[1].getByRole("button", { name: "Accept" });
if (await accept.isEnabled()) { await accept.click(); await sleep(300); }
await phones[2].getByRole("button", { name: "Decline" }).click(); await sleep(300);
await board.screenshot({ path: OUT + "09-board-trade.png" });
await phones[0].screenshot({ path: OUT + "10-phone-trade-answers.png", fullPage: true });
const confirm = phones[0].getByRole("button", { name: "Trade", exact: true });
if (await confirm.count()) { await confirm.click(); await sleep(300); }

await phones[0].getByText("End turn").click(); await sleep(400);
await board.screenshot({ path: OUT + "11-board-next-turn.png" });
await phones[0].screenshot({ path: OUT + "12-phone-after-turn.png", fullPage: true });

const log = await board.locator("#log").innerText();
console.log("BOARD LOG (newest first):\n" + log.split("\n").slice(0, 12).join("\n"));
console.log(errors.length ? "ERRORS:\n" + errors.join("\n") : "NO JS ERRORS");
await browser.close();
if (errors.length || !log.includes("traded with")) process.exit(1);
