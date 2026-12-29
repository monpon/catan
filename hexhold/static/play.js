// Player client: private hand, legal-move highlights, action buttons.
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const DEV_INFO = {
  soldier: { icon: "⚔️", name: "Soldier", help: "Move the bandit and steal. Counts toward Largest Army." },
  road_crew: { icon: "🛤️", name: "Road Crew", help: "Build 2 roads for free." },
  windfall: { icon: "🎁", name: "Windfall", help: "Take any 2 resources from the bank." },
  market: { icon: "💰", name: "Market Corner", help: "Name a resource; everyone gives you all of theirs." },
  monument: { icon: "🏛️", name: "Monument", help: "1 hidden victory point." },
};
const cardsText = counts => Object.entries(counts).map(([r, n]) => `${n}${RES_ICON[r]}`).join(" ");

let token = sessionStorage.getItem("hexhold-token");
let pickTribe = null, lobbyES = null;
let st = null, es = null;
let buildMode = null;            // "road" | "settlement" | "city" | null
let banditHex = null;            // hex chosen, waiting for victim choice
let discard = {};
let tradeGive = "wood", tradeGet = "brick";
let offer = { give: {}, get: {} };
let lastFreeRoads = 0;
let devPick = null;              // { card, picks: [] } while choosing resources for a card
const openSections = new Set(["dev"]);

function toast(msg) {
  const t = $("toast");
  t.textContent = msg; t.style.display = "block";
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (t.style.display = "none"), 2500);
}

async function act(action) {
  const r = await fetch("/api/action", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token, action }) });
  const j = await r.json();
  if (j.error) toast(j.error);
  return !j.error;
}

// grid of tribe buttons; taken tribes show who has them
function tribePicker(s, selected, myId, onPick) {
  const wrap = document.createElement("div");
  wrap.className = "tribes";
  for (const t of s.tribes) {
    const owner = s.players.find(p => p.tribe === t.key && p.id !== myId);
    const b = document.createElement("button");
    b.className = "tribe" + (t.key === selected ? " chosen" : "");
    b.style.setProperty("--tc", t.color);
    b.disabled = !!owner;
    b.innerHTML = tribeIcon(t.key, t.color, t.accent, 46) + `<span>${esc(owner ? owner.name : t.name)}</span>`;
    b.onclick = () => onPick(t.key);
    wrap.append(b);
  }
  return wrap;
}

function showJoin() {
  $("joinbox").style.display = "block";
  $("game").style.display = "none";
  // watch the lobby (public view) to know which tribes are free
  if (lobbyES) lobbyES.close();
  lobbyES = new EventSource("/api/events");
  lobbyES.onmessage = e => {
    const s = JSON.parse(e.data);
    const free = s.tribes.filter(t => !s.players.some(p => p.tribe === t.key));
    if (!pickTribe || !free.some(t => t.key === pickTribe)) pickTribe = free.length ? free[0].key : null;
    const draw = () => {
      $("tribepick").innerHTML = "";
      $("tribepick").append(tribePicker(s, pickTribe, null, k => { pickTribe = k; draw(); }));
      const t = s.tribes.find(t => t.key === pickTribe);
      $("tribeinfo").textContent = s.phase !== "lobby" ? "A game is already in progress." : t ? `${t.name}: ${t.tagline}` : "All tribes are taken.";
    };
    draw();
  };
  $("joinbtn").onclick = async () => {
    const r = await fetch("/api/join", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: $("name").value, tribe: pickTribe }) });
    const j = await r.json();
    if (j.error) return toast(j.error);
    token = j.token;
    sessionStorage.setItem("hexhold-token", token);
    connect();
  };
}

function connect() {
  if (es) es.close();
  if (lobbyES) { lobbyES.close(); lobbyES = null; }
  $("joinbox").style.display = "none";
  $("game").style.display = "block";
  es = new EventSource(`/api/events?token=${encodeURIComponent(token)}`);
  es.addEventListener("invalid", () => { es.close(); sessionStorage.removeItem("hexhold-token"); token = null; showJoin(); });
  es.onmessage = e => { st = JSON.parse(e.data); render(); };
}

const canAfford = kind => Object.entries(st.costs[kind]).every(([r, n]) => st.me.hand[r] >= n);

// ---------- small DOM helpers ----------
let C; // controls container being filled
function btn(label, onclick, { disabled = false, cls = "" } = {}) {
  const b = document.createElement("button");
  b.textContent = label; b.disabled = disabled; b.className = cls; b.onclick = onclick;
  return b;
}
function span(text, style = "") { return Object.assign(document.createElement("span"), { textContent: text, style }); }
function row(...kids) {
  const d = document.createElement("div"); d.className = "row"; d.style.marginTop = "8px";
  kids.forEach(k => d.append(k)); C.append(d); return d;
}
function note(text) { const d = document.createElement("div"); d.className = "hint"; d.textContent = text; C.append(d); return d; }
function section(key, title, fill) {
  const det = document.createElement("details");
  det.open = openSections.has(key);
  det.ontoggle = () => (det.open ? openSections.add(key) : openSections.delete(key));
  det.innerHTML = `<summary>${title}</summary>`;
  C.append(det);
  const prev = C; C = det; fill(); C = prev;
}

// ---------- render ----------
function render() {
  const me = st.me, myTurn = st.current === me.id, L = me.legal;
  if (st.phase !== "main" || !myTurn) { buildMode = null; devPick = null; }
  if (st.free_roads > 0 && myTurn && st.phase === "main") buildMode = "road";
  else if (lastFreeRoads > 0 && !st.free_roads) buildMode = null;  // Road Crew just finished
  lastFreeRoads = st.free_roads;
  if (st.phase !== "move_bandit") banditHex = null;
  if (!me.must_discard) discard = {};

  renderMap(me, myTurn, L);

  const mine = st.players[me.id];
  const badges = (st.longest_road === me.id ? " 🛣️" : "") + (st.largest_army === me.id ? " 🛡️" : "");
  $("status").innerHTML = `<span class="emblem">${tribeIcon(mine.tribe, mine.color, mine.accent, 30)}</span>${esc(mine.name)}: ${me.vp_total}/${st.settings.win_vp} VP${badges} · ${esc(phaseText(st))}`;
  $("hint").textContent = st.dice ? `Last roll: ${st.dice[0] + st.dice[1]}` : "";
  $("hand").innerHTML = RESOURCES.map(r => `<div class="res" style="background:${RES_COLOR[r]};box-shadow:0 4px 0 ${shade(RES_COLOR[r], -0.3)}">${resIcon(r, 30)}<span class="n">${me.hand[r]}</span></div>`).join("");

  C = $("controls");
  C.innerHTML = "";
  renderControls(me, myTurn, L, mine);
}

function renderMap(me, myTurn, L) {
  let opts = {};
  if (myTurn && st.phase === "setup") {
    opts = st.setup_need === "settlement"
      ? { mode: "vertex", legal: L.vertices, onPick: v => act({ type: "place_settlement", vertex: v }) }
      : { mode: "edge", legal: L.edges, onPick: e => act({ type: "place_road", edge: e }) };
  } else if (myTurn && st.phase === "main" && buildMode) {
    // stay in road mode while Road Crew still has free roads; otherwise leave build mode
    const done = ok => { if (ok && !st.free_roads) { buildMode = null; render(); } };
    if (buildMode === "road") opts = { mode: "edge", legal: L.roads, onPick: e => act({ type: "build_road", edge: e }).then(done) };
    if (buildMode === "settlement") opts = { mode: "vertex", legal: L.settlements, onPick: v => act({ type: "build_settlement", vertex: v }).then(done) };
    if (buildMode === "city") opts = { mode: "vertex", legal: L.cities, onPick: v => act({ type: "build_city", vertex: v }).then(done) };
  } else if (myTurn && st.phase === "move_bandit" && banditHex === null) {
    opts = { mode: "hex", legal: L.hexes, onPick: h => {
      const victims = L.victims[h] || [];
      if (victims.length > 1) { banditHex = h; render(); } else act({ type: "move_bandit", hex: h });
    } };
  }
  renderBoard($("board"), st, { tilt: 0.74, ...opts });
}

function renderControls(me, myTurn, L, mine) {
  if (st.phase === "lobby") {
    const s = st.settings;
    note(`Joined! ${st.players.length} player(s) in the lobby. The host starts the game.`);
    note(`First to ${s.win_vp} VP · discard over ${s.discard_limit} cards on a 7` + (s.friendly_bandit ? " · friendly bandit" : ""));
    const t = st.tribes.find(t => t.key === mine.tribe);
    const h = document.createElement("div"); h.className = "title"; h.style.marginTop = "12px"; h.textContent = "YOUR TRIBE (TAP TO SWITCH)"; C.append(h);
    C.append(tribePicker(st, mine.tribe, me.id, k => act({ type: "choose_tribe", tribe: k })));
    note(`${t.name}: ${t.tagline}`);
    return;
  }
  if (st.phase === "finished") { note(`${st.players[st.winner].name} wins!`); return; }
  if (me.must_discard) return renderDiscard(me);

  if (!myTurn) {
    note(`Waiting for ${st.players[st.current].name}…`);
    if (st.trade && st.phase === "main") renderIncomingTrade(me);
    renderDevCards(me, false);
    return;
  }
  switch (st.phase) {
    case "setup":
      note(`Tap a highlighted ${st.setup_need === "settlement" ? "corner" : "edge"} on the board.`);
      return;
    case "roll":
      row(btn("🎲 Roll dice", () => act({ type: "roll" }), { cls: "primary" }));
      renderDevCards(me, true);
      return;
    case "discard":
      note("Waiting for other players to discard…");
      return;
    case "move_bandit":
      if (banditHex === null) note("Tap a hex to move the bandit.");
      else {
        note("Steal from:");
        row(...L.victims[banditHex].map(pid => btn(st.players[pid].name, () => act({ type: "move_bandit", hex: banditHex, victim: pid }))),
            btn("Cancel", () => { banditHex = null; render(); }));
      }
      return;
    case "main":
      return renderMain(me, L, mine);
  }
}

function renderDiscard(me) {
  const total = Object.values(discard).reduce((a, b) => a + b, 0);
  note(`Rolled 7. Discard ${me.must_discard} cards (${total} selected).`);
  for (const r of RESOURCES) {
    const n = discard[r] || 0;
    row(span(`${RES_ICON[r]} ${r}: ${n}`, "flex:2"),
        btn("−", () => { discard[r] = Math.max(0, n - 1); render(); }, { disabled: n === 0 }),
        btn("+", () => { discard[r] = n + 1; render(); }, { disabled: n >= me.hand[r] || total >= me.must_discard }));
  }
  row(btn("Discard", () => act({ type: "discard", cards: discard }), { cls: "primary", disabled: total !== me.must_discard }));
}

function renderMain(me, L, mine) {
  if (st.free_roads > 0) {
    note(`🛤️ Road Crew: tap an edge to place a free road (${st.free_roads} left).`);
  } else {
    const mode = (kind, label, legal) => btn(label, () => { buildMode = buildMode === kind ? null : kind; render(); },
      { disabled: !canAfford(kind) || !legal.length || mine.left[kind] === 0, cls: buildMode === kind ? "active" : "" });
    note(buildMode ? `Tap a highlighted spot to build a ${buildMode}.` : "Build (🌲🧱 road · 🌲🧱🐑🌾 settlement · 🌾🌾⛰️⛰️⛰️ city · 🐑🌾⛰️ card):");
    row(mode("road", "Road", L.roads), mode("settlement", "Settlement", L.settlements), mode("city", "City", L.cities),
        btn(`Card (${st.deck_left})`, () => act({ type: "buy_dev" }), { disabled: !canAfford("dev") || !st.deck_left }));
  }
  renderDevCards(me, true);
  section("trade", "🤝 Trade with players", () => renderOffer(me));
  section("bank", "🏦 Trade with the bank", () => {
    const sel = (val, onchange) => {
      const s = document.createElement("select");
      s.innerHTML = RESOURCES.map(r => `<option value="${r}" ${r === val ? "selected" : ""}>${RES_ICON[r]} ${r}</option>`).join("");
      s.onchange = () => { onchange(s.value); render(); };
      return s;
    };
    const ratio = me.ratios[tradeGive];
    row(sel(tradeGive, v => (tradeGive = v)), span("→"), sel(tradeGet, v => (tradeGet = v)),
        btn(`Give ${ratio}`, () => act({ type: "bank_trade", give: tradeGive, get: tradeGet }), { disabled: me.hand[tradeGive] < ratio || tradeGive === tradeGet }));
  });
  const extra = [btn("End turn", () => act({ type: "end_turn" }), { cls: "primary" })];
  if (st.debug) extra.unshift(btn("+5 each (debug)", () => act({ type: "debug_grant" })));
  row(...extra);
}

function renderDevCards(me, canPlayNow) {
  const owned = Object.keys(DEV_INFO).filter(c => me.dev[c] || me.dev_new[c]);
  if (!owned.length) return;
  section("dev", "📜 Development cards", () => {
    if (devPick) return renderDevPick();
    for (const c of owned) {
      const info = DEV_INFO[c];
      const playable = canPlayNow && me.can_play_dev && me.dev[c] > 0 && c !== "monument" && (c === "soldier" || st.phase === "main");
      const label = `${info.icon} ${info.name} ×${me.dev[c] + me.dev_new[c]}` + (me.dev_new[c] ? ` (${me.dev_new[c]} new)` : "");
      const r = row(span(label, "flex:2"));
      if (c !== "monument") {
        r.append(btn("Play", () => {
          if (c === "windfall" || c === "market") { devPick = { card: c, picks: [] }; render(); }
          else act({ type: "play_dev", card: c });
        }, { disabled: !playable }));
      }
      note(info.help);
    }
    if (canPlayNow && !me.can_play_dev) note("You've already played a card this turn.");
  });
}

function renderDevPick() {
  const { card, picks } = devPick;
  const need = card === "windfall" ? 2 : 1;
  note(card === "windfall" ? `Windfall: pick 2 resources (${picks.map(r => RES_ICON[r]).join(" ") || "none yet"})` : "Market Corner: pick a resource to take from everyone");
  row(...RESOURCES.map(r => btn(RES_ICON[r], () => {
    picks.push(r);
    if (picks.length === need) {
      const action = card === "windfall" ? { type: "play_dev", card, resources: picks } : { type: "play_dev", card, resource: r };
      devPick = null;
      act(action);
    } else render();
  })));
  row(btn("Cancel", () => { devPick = null; render(); }));
}

function renderOffer(me) {
  const t = st.trade;
  if (t) {
    note(`Your offer: give ${cardsText(t.give)} for ${cardsText(t.get)}`);
    for (const p of st.players.filter(p => p.id !== me.id)) {
      const resp = t.responses[p.id];
      const r = row(span(`${p.name}: ${resp === true ? "✅ accepts" : resp === false ? "❌ declines" : "…thinking"}`, "flex:2"));
      if (resp === true) r.append(btn("Trade", () => act({ type: "confirm_trade", with: p.id }), { cls: "primary" }));
    }
    row(btn("Cancel offer", () => act({ type: "cancel_trade" })));
    return;
  }
  const stepper = (side, r) => {
    const n = offer[side][r] || 0;
    const max = side === "give" ? me.hand[r] : 19;
    const d = document.createElement("span"); d.className = "mini-stepper";
    d.append(btn("−", () => { offer[side][r] = Math.max(0, n - 1); render(); }, { disabled: n === 0 }),
             span(String(n), "min-width:18px;text-align:center;font-weight:700"),
             btn("+", () => { offer[side][r] = n + 1; render(); }, { disabled: n >= max }));
    return d;
  };
  row(span("", "flex:1"), span("You give", "flex:2;text-align:center"), span("You get", "flex:2;text-align:center"));
  for (const r of RESOURCES) row(span(RES_ICON[r], "flex:1;font-size:20px"), stepper("give", r), stepper("get", r));
  const clean = o => Object.fromEntries(Object.entries(o).filter(([, n]) => n > 0));
  const give = clean(offer.give), get = clean(offer.get);
  const ok = Object.keys(give).length && Object.keys(get).length && !Object.keys(give).some(r => get[r]);
  row(btn("Propose to everyone", async () => { if (await act({ type: "offer_trade", give, get })) offer = { give: {}, get: {} }; }, { cls: "primary", disabled: !ok }),
      btn("Clear", () => { offer = { give: {}, get: {} }; render(); }));
}

function renderIncomingTrade(me) {
  const t = st.trade, from = st.players[t.from];
  const box = document.createElement("div"); box.className = "offer"; C.append(box);
  const prev = C; C = box;
  note(`${from.name} offers ${cardsText(t.give)} and wants ${cardsText(t.get)}`);
  const resp = t.responses[me.id];
  const canPay = Object.entries(t.get).every(([r, n]) => me.hand[r] >= n);
  row(btn(resp === true ? "✅ Accepted" : "Accept", () => act({ type: "respond_trade", accept: true }), { cls: "primary", disabled: !canPay }),
      btn(resp === false ? "❌ Declined" : "Decline", () => act({ type: "respond_trade", accept: false })));
  if (!canPay) note("You don't have the cards they want.");
  C = prev;
}

if (token) connect(); else showJoin();
