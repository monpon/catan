// Bots: the host adds/removes bots and sets their level in the lobby, one human plays alongside them.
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
const state = async () => (await fetch(BASE + "/api/events").then(async r => {
  const rd = r.body.getReader(); let buf = "";
  while (!buf.includes("\n\n")) buf += new TextDecoder().decode((await rd.read()).value);
  rd.cancel(); return JSON.parse(buf.split("data: ")[1].split("\n\n")[0]);
}));

const board = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage(); watch(board, "board");
await board.goto(BASE + "/"); await sleep(400);
const phone = await (await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })).newPage(); watch(phone, "Ann");
await phone.goto(BASE + "/play");
await phone.fill("#name", "Ann");
await phone.locator("#tribepick .tribe").nth(1).click();
await phone.click("#joinbtn"); await sleep(300);

// host: add easy, normal, hard; bump the easy one to hard; remove the normal one; speed fast
for (const l of ["easy", "normal", "hard"]) { await board.click(`button[data-addbot="${l}"]`); await sleep(250); }
await board.click('button[data-bot="1"][data-level="hard"]'); await sleep(250);
await board.click('button[data-unbot="2"]'); await sleep(250);
await board.click('button[data-choice="bot_speed"][data-val="fast"]'); await sleep(300);
let st = await state();
console.log("lobby:", st.players.map(p => `${p.name}${p.bot ? "(" + p.bot + ")" : ""}`).join(", "), "speed", st.settings.bot_speed);
if (st.players.length !== 3 || st.players[1].bot !== "hard" || st.players[2].bot !== "hard") errors.push("lobby bot controls wrong");
await board.screenshot({ path: OUT + "bots-01-lobby.png" });

await board.click("#start"); await sleep(300);
// Ann places when it's her turn; bots fill in the rest
for (let i = 0; i < 80; i++) {
  st = await state();
  if (st.phase !== "setup") break;
  const t = phone.locator("svg .target").first();
  if (st.current === 0 && await t.count()) { await t.click({ force: true }).catch(() => {}); }
  await sleep(300);
}
st = await state();
console.log("after setup:", st.phase, "buildings", st.buildings.length, "roads", st.roads.length);
if (st.phase === "setup") errors.push("setup never finished");
await board.screenshot({ path: OUT + "bots-02-after-setup.png" });

// Ann plays a few turns: roll and end; bots must take theirs in between
let annTurns = 0;
for (let i = 0; i < 300 && annTurns < 3; i++) {
  st = await state();
  if (st.phase === "finished") break;
  if (st.current === 0 && st.phase === "roll") { await phone.getByText("🎲 Roll dice").click().catch(() => {}); await sleep(400); continue; }
  if (st.pending_discards["0"]) {  // Ann discards whatever she has most of
    await phone.locator("#controls button").filter({ hasText: /Discard/ }).first().click().catch(() => {});
  }
  if (st.current === 0 && st.phase === "move_bandit") {
    const t = phone.locator("svg .target").first(); if (await t.count()) await t.click({ force: true }).catch(() => {});
    const v = phone.locator("#controls button").filter({ hasText: /Steal from/ }).first(); if (await v.count()) await v.click().catch(() => {});
  }
  if (st.trade && st.trade.from !== 0 && !(0 in st.trade.responses)) await phone.getByText(/Decline|No thanks/).first().click().catch(() => {});
  if (st.current === 0 && st.phase === "main" && !st.trade) { await phone.getByText(/End turn/).first().click().catch(() => {}); annTurns++; await sleep(300); continue; }
  if (st.phase === "special_build" && st.builder === 0) await phone.getByText(/Done|Finish|End/).first().click().catch(() => {});
  await sleep(300);
}
st = await state();
console.log("after Ann's turns:", st.phase, "rolls", st.rolls, "turns by Ann", annTurns);
console.log("log tail:", st.log.slice(-6).join(" | "));
if (annTurns < 3 && st.phase !== "finished") errors.push("game did not keep moving with bots");
await board.screenshot({ path: OUT + "bots-03-ingame.png" });
await browser.close();
console.log(errors.length ? "ERRORS:\n" + errors.join("\n") : "NO JS ERRORS");
