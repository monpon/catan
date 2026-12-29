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
const CARDS = () => (st && st.card_types) || RESOURCES;  // resources + module cards (commodities)
const cardsText = counts => Object.entries(counts).map(([r, n]) => `${n}${RES_ICON[r]}`).join(" ");

let token = sessionStorage.getItem("hexhold-token");
let pickTribe = null, lobbyES = null;
let st = null, es = null;
let buildMode = null;            // "road" | "ship" | "move" | "settlement" | "city" | null
let moveFrom = null;             // ship picked to move
let setupLink = "road";          // setup: place a road or a ship
let goldPicks = [];
let progPick = null;             // { card, spec, args } while making a progress card's choices
let banditHex = null;            // hex chosen, waiting for victim choice
let discard = {};
let tradeGive = "wood", tradeGet = "brick";
let offer = { give: {}, get: {} };
let lastFreeRoads = 0;
let devPick = null;              // { card, picks: [] } while choosing resources for a card
const openSections = new Set(["dev", "prog"]);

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
  es.onmessage = e => { st = JSON.parse(e.data); if (pointerDown) pendingRender = true; else render(); };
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
  const myBuild = st.phase === "special_build" && st.builder === me.id;
  if (!((st.phase === "main" && myTurn) || myBuild)) { buildMode = null; devPick = null; }
  if (!(myTurn && (st.phase === "main" || st.phase === "roll"))) progPick = null;
  if (st.free_roads > 0 && myTurn && st.phase === "main") { if (buildMode !== "ship") buildMode = "road"; }
  else if (lastFreeRoads > 0 && !st.free_roads) buildMode = null;  // Road Crew just finished
  lastFreeRoads = st.free_roads;
  if (st.phase !== "move_bandit") banditHex = null;
  if (!me.must_discard) discard = {};
  if (buildMode !== "move" && buildMode !== "kmove") moveFrom = null;
  if (!me.gold && !me.picks) goldPicks = [];
  if (st.phase !== "setup" || !(L.ships || []).length) setupLink = "road";

  renderMap(me, myTurn, L);

  const mine = st.players[me.id];
  const badges = (st.longest_road === me.id ? " 🛣️" : "") + (st.largest_army === me.id ? " 🛡️" : "");
  $("status").innerHTML = `<span class="emblem">${tribeIcon(mine.tribe, mine.color, mine.accent, 30)}</span>${esc(mine.name)}: ${me.vp_total}/${st.settings.win_vp} VP${badges} · ${esc(phaseText(st))}`;
  $("hint").textContent = st.dice ? `Last roll: ${st.dice[0] + st.dice[1]}` : "";
  $("hand").innerHTML = CARDS().map(r => `<div class="res" style="background:${RES_COLOR[r]};box-shadow:0 4px 0 ${shade(RES_COLOR[r], -0.3)}">${resIcon(r, 30)}<span class="n">${me.hand[r]}</span></div>`).join("");

  C = $("controls");
  C.innerHTML = "";
  renderControls(me, myTurn, L, mine);
}

function renderMap(me, myTurn, L) {
  let opts = {};
  if (myTurn && st.phase === "setup") {
    opts = st.setup_need === "settlement"
      ? { mode: "vertex", legal: L.vertices, onPick: v => act({ type: "place_settlement", vertex: v }) }
      : setupLink === "ship"
        ? { mode: "edge", legal: L.ships, onPick: e => act({ type: "place_ship", edge: e }) }
        : { mode: "edge", legal: L.edges, onPick: e => act({ type: "place_road", edge: e }) };
  } else if (((myTurn && st.phase === "main") || (st.phase === "special_build" && st.builder === me.id)) && buildMode) {
    // stay in road mode while Road Crew still has free roads; otherwise leave build mode
    const done = ok => { if (ok && !st.free_roads) { buildMode = null; render(); } };
    if (buildMode === "road") opts = { mode: "edge", legal: L.roads, onPick: e => act({ type: "build_road", edge: e }).then(done) };
    if (buildMode === "ship") opts = { mode: "edge", legal: L.ships, onPick: e => act({ type: "build_ship", edge: e }).then(done) };
    const kv = (list, type) => ({ mode: "vertex", legal: list || [], onPick: v => act({ type, vertex: v }).then(ok => { if (ok) { buildMode = null; render(); } }) });
    if (buildMode === "knight") opts = { mode: "vertex", legal: L.knights || [], onPick: v => act({ type: "build_knight", vertex: v, free: !!me.free_knight }).then(done) };
    if (buildMode === "promote") opts = kv(L.promote, "promote_knight");
    if (buildMode === "activate") opts = kv(L.activate, "activate_knight");
    if (buildMode === "wall") opts = kv(L.walls, "build_wall");
    if (buildMode === "chase") opts = kv(L.chase, "chase_bandit");
    if (buildMode === "vessel") opts = kv(L.vessel_spots, "build_vessel");
    if (typeof buildMode === "object" && buildMode && buildMode.sail) {
      const vs = (me.vessels || []).find(x => x.id === buildMode.sail);
      opts = { mode: "vertex", legal: vs ? vs.reach : [], onPick: v => act({ type: "sail", vessel: buildMode.sail, to: v }).then(ok => { if (ok) { buildMode = null; render(); } }) };
    }
    if (buildMode === "kmove") {
      const moves = L.knight_moves || {};
      opts = moveFrom === null
        ? { mode: "vertex", legal: Object.keys(moves).map(Number), onPick: v => { moveFrom = v; render(); } }
        : { mode: "vertex", legal: moves[moveFrom] || [], onPick: v => act({ type: "move_knight", from: moveFrom, to: v }).then(ok => { if (ok) { buildMode = null; moveFrom = null; render(); } }) };
    }
    if (buildMode === "move") {
      const moves = L.ship_moves || {};
      opts = moveFrom === null
        ? { mode: "edge", legal: Object.keys(moves).map(Number), onPick: e => { moveFrom = e; render(); } }
        : { mode: "edge", legal: moves[moveFrom] || [], onPick: e => act({ type: "move_ship", from: moveFrom, to: e }).then(ok => { if (ok) { buildMode = null; moveFrom = null; render(); } }) };
    }
    if (buildMode === "settlement") opts = { mode: "vertex", legal: L.settlements, onPick: v => act({ type: "build_settlement", vertex: v }).then(done) };
    if (buildMode === "city") opts = { mode: "vertex", legal: L.cities, onPick: v => act({ type: "build_city", vertex: v }).then(done) };
  } else if (st.phase === "camel_place" && st.camel_placer === me.id) {
    opts = { mode: "edge", legal: L.camels || [], onPick: e => act({ type: "place_camel", edge: e }) };
  } else if (progPick && ["vertex", "edge", "hex"].includes((progPick.spec[progPick.args.length] || {}).type)) {
    const arg = progPick.spec[progPick.args.length];
    opts = { mode: arg.type, legal: arg.options.filter(o => !progPick.args.includes(o) || arg.type !== "hex"), onPick: id => progChoose(id) };
  } else if (myTurn && st.phase === "move_bandit" && banditHex === null) {
    opts = { mode: "hex", legal: L.hexes, onPick: h => {
      const victims = L.victims[h] || [];
      if (victims.length > 1) { banditHex = h; render(); } else act({ type: "move_bandit", hex: h });
    } };
  }
  // the phone only shows the board while you're placing something; the TV shows it the rest of the time
  const svg = $("board"), show = !!opts.mode;
  const wasHidden = svg.style.display === "none";
  svg.style.display = show ? "block" : "none";
  if (!show) { svg.innerHTML = ""; return; }  // drop stale targets (animation memory lives on svg._prev)
  // big sea maps are too small on a phone: zoom to where you can place
  const b = st.board, focus = !b.hexes.some(h => h.resource === "sea") ? null
    : opts.mode === "vertex" ? opts.legal.map(id => [b.vertices[id].x, b.vertices[id].y])
    : opts.mode === "edge" ? opts.legal.map(id => { const [i, j] = b.edges[id].v; return [(b.vertices[i].x + b.vertices[j].x) / 2, (b.vertices[i].y + b.vertices[j].y) / 2]; })
    : null;
  renderBoard(svg, st, { tilt: 0.74, noGlow: true, focus, ...opts });
  if (wasHidden) svg.scrollIntoView({ behavior: "smooth", block: "start" });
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
  if (me.gold) return renderGold(me);
  if (me.picks) return renderGold(me, "pick");
  if (st.phase === "camel_vote") return renderCamelBid(me);
  if (st.phase === "camel_place") { note(st.camel_placer === me.id ? "🐪 You won the vote: tap where the caravan goes next." : phaseText(st)); return; }
  if (st.phase === "special_build") {
    if (st.builder !== me.id) { note(phaseText(st)); renderDevCards(me, false); return; }
    note("🔨 Your between-turn build window: build or buy a card, then pass. (No trading or playing cards.)");
    renderBuildRow(me, L, mine);
    row(btn("Done building ✓", () => act({ type: "end_build" }), { cls: "primary" }));
    renderDevCards(me, false);
    return;
  }

  if (!myTurn) {
    note(`Waiting for ${st.players[st.current].name}…`);
    if (st.trade && st.phase === "main") renderIncomingTrade(me);
    renderDevCards(me, false);
    return;
  }
  switch (st.phase) {
    case "setup":
      note(`Tap a highlighted ${st.setup_need === "settlement" ? "corner" : "edge"} on the board.`);
      if (st.setup_need === "road" && (L.ships || []).length) {
        const pickLink = k => btn(k === "road" ? "🛤️ Road" : "⛵ Ship", () => { setupLink = k; render(); }, { cls: setupLink === k ? "active" : "" });
        row(pickLink("road"), pickLink("ship"));
      }
      return;
    case "roll":
      if (progPick) return renderProgPick();
      row(btn("🎲 Roll dice", () => act({ type: "roll" }), { cls: "primary" }));
      renderDevCards(me, true);
      renderProgress(me);
      return;
    case "discard":
      note("Waiting for other players to discard…");
      return;
    case "move_bandit":
      if (banditHex === null) note(st.pirate !== null && st.pirate !== undefined ? "Tap a land hex for the bandit, or a sea hex for the pirate (robs ships)." : "Tap a hex to move the bandit.");
      else {
        note("Steal from:");
        row(...L.victims[banditHex].map(pid => btn(st.players[pid].name, () => act({ type: "move_bandit", hex: banditHex, victim: pid }))),
            btn("Cancel", () => { banditHex = null; render(); }));
      }
      return;
    case "main":
      return renderMain(me, L, mine);
    case "gold":
      note("Waiting for gold picks…");
      return;
    case "pick":
      note("Waiting for aqueduct picks…");
      return;
  }
}

function renderDiscard(me) {
  const total = Object.values(discard).reduce((a, b) => a + b, 0);
  note(`Rolled 7. Discard ${me.must_discard} cards (${total} selected).`);
  for (const r of CARDS()) {
    const n = discard[r] || 0;
    row(span(`${RES_ICON[r]} ${r}: ${n}`, "flex:2"),
        btn("−", () => { discard[r] = Math.max(0, n - 1); render(); }, { disabled: n === 0 }),
        btn("+", () => { discard[r] = n + 1; render(); }, { disabled: n >= me.hand[r] || total >= me.must_discard }));
  }
  row(btn("Discard", () => act({ type: "discard", cards: discard }), { cls: "primary", disabled: total !== me.must_discard }));
}

function renderBuildRow(me, L, mine) {
  const mode = (kind, label, legal) => btn(label, () => { buildMode = buildMode === kind ? null : kind; render(); },
    { disabled: !canAfford(kind) || !legal.length || mine.left[kind] === 0, cls: buildMode === kind ? "active" : "" });
  const sea = !!st.costs.ship;
  const hints = {
    move: moveFrom === null ? "Tap the ship to move (an open end of a line)." : "Tap where the ship should sail.",
    kmove: moveFrom === null ? "Tap a ready knight." : "Tap where it rides (a weaker rival knight gets pushed away).",
    knight: "Tap an empty corner on your road for the knight.", promote: "Tap a knight to promote (🐑⛰️).",
    activate: "Tap a resting knight to activate (🌾).", wall: "Tap one of your cities for a wall (🧱🧱).", chase: "Tap a ready knight next to the bandit.",
  };
  hints.vessel = "Tap one of your coastal towns to launch a vessel.";
  const sailing = buildMode && typeof buildMode === "object";
  note(sailing ? "Tap where the vessel should sail (up to its moves left)."
    : buildMode ? hints[buildMode] || `Tap a highlighted spot on the board to build a ${buildMode}.`
    : "Build (🌲🧱 road" + (sea ? " · 🌲🐑 ship" : "") + " · 🌲🧱🐑🌾 settlement · 🌾🌾⛰️⛰️⛰️ city" + (st.dev_enabled ? " · 🐑🌾⛰️ card" : " · 🐑⛰️ knight") + "):");
  if (buildMode) row(btn("✕ Cancel", () => { buildMode = null; render(); }));
  row(mode("road", "Road", L.roads), ...(sea ? [mode("ship", "Ship", L.ships || [])] : []),
      mode("settlement", "Settlement", L.settlements), mode("city", "City", L.cities),
      ...(st.dev_enabled ? [btn(`Card (${st.deck_left})`, () => act({ type: "buy_dev" }), { disabled: !canAfford("dev") || !st.deck_left })] : []));
  if (st.raiders) {
    const kmode = (kind, label, legal, cost) => btn(label, () => { buildMode = buildMode === kind ? null : kind; moveFrom = null; render(); },
      { disabled: !(legal || []).length || (cost && !canAfford(cost)), cls: buildMode === kind ? "active" : "" });
    const freeK = me.free_knight ? ` (free rank ${me.free_knight})` : "";
    row(btn(`🛡️ Knight${freeK}`, () => { buildMode = buildMode === "knight" ? null : "knight"; render(); },
          { disabled: !(L.knights || []).length || (!me.free_knight && !canAfford("knight")), cls: buildMode === "knight" ? "active" : "" }),
        kmode("wall", "🧱 Wall", L.walls, "wall"));
    row(kmode("activate", "🌾 Activate", L.activate, "activate"), kmode("promote", "⬆️ Promote", L.promote, "knight"));
    if (st.phase === "main") row(kmode("kmove", "🐎 Ride", Object.keys(L.knight_moves || {})), kmode("chase", "🏃 Chase bandit", L.chase));
  }
  const moves = L.ship_moves || {};
  if (sea && st.phase === "main") {
    row(btn(st.ship_moved ? "⛵ Ship moved this turn" : "⛵ Move a ship", () => { buildMode = buildMode === "move" ? null : "move"; moveFrom = null; render(); },
      { disabled: !Object.keys(moves).length, cls: buildMode === "move" ? "active" : "" }));
  }
}

function renderGold(me, kind = "gold") {
  const need = kind === "gold" ? me.gold : me.picks;
  const left = need - goldPicks.length;
  note(`${kind === "gold" ? "✨ Gold!" : "🏛️ Aqueduct:"} Pick ${need} resource${need > 1 ? "s" : ""}: ${goldPicks.map(r => RES_ICON[r]).join(" ") || "none yet"}`);
  row(...RESOURCES.map(r => btn(RES_ICON[r], () => { goldPicks.push(r); render(); }, { disabled: left <= 0 })));
  row(btn("Take them", () => act({ type: kind === "gold" ? "pick_gold" : "pick", resources: goldPicks }).then(ok => { if (ok) goldPicks = []; }), { cls: "primary", disabled: left !== 0 }),
      btn("Clear", () => { goldPicks = []; render(); }));
}

function renderMain(me, L, mine) {
  if (st.free_roads > 0) {
    note(`🛤️ Road Crew: tap an edge to place a free ${st.costs.ship ? "road or ship" : "road"} (${st.free_roads} left).`);
    if (st.costs.ship) {
      const pick = k => btn(k === "road" ? "🛤️ Road" : "⛵ Ship", () => { buildMode = k; render(); }, { cls: buildMode === k ? "active" : "" });
      row(pick("road"), pick("ship"));
    }
  } else if (progPick) { renderProgPick(); return; }
  else renderBuildRow(me, L, mine);
  renderDevCards(me, true);
  renderProgress(me);
  renderGuilds(me, L, mine);
  renderFish(me);
  renderVoyages(me, L);
  renderCoins(me, mine);
  section("trade", "🤝 Trade with players", () => renderOffer(me));
  section("bank", "🏦 Trade with the bank", () => {
    const sel = (val, onchange) => {
      const s = document.createElement("select");
      s.innerHTML = CARDS().map(r => `<option value="${r}" ${r === val ? "selected" : ""}>${RES_ICON[r]} ${r}</option>`).join("");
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

// ---------- Voyagers & Lairs ----------
function renderVoyages(me, L) {
  if (!me.vessels) return;
  section("voyages", `⛵ Voyages (${me.vessels.length}/3 vessels)`, () => {
    row(btn("Launch vessel (🌲🐑🐑)", () => { buildMode = buildMode === "vessel" ? null : "vessel"; render(); },
      { disabled: !(L.vessel_spots || []).length || !canAfford("vessel"), cls: buildMode === "vessel" ? "active" : "" }));
    for (const v of me.vessels) {
      const cargo = v.cargo.map(c => (c === "settler" ? "🏠" : "⚔️")).join(" ") || "empty";
      row(span(`⛵ #${v.id}: ${cargo} · ${v.moves} moves`, "flex:2"),
          btn("Sail", () => { buildMode = { sail: v.id }; render(); }, { disabled: !v.reach.length, cls: buildMode && buildMode.sail === v.id ? "active" : "" }));
      const acts = [];
      if (v.at_harbor && v.cargo.length < 2) {
        acts.push(btn("+🏠 Settler", () => act({ type: "load_vessel", vessel: v.id, cargo: "settler" }), { disabled: !canAfford("settler") }));
        acts.push(btn("+⚔️ Crew", () => act({ type: "load_vessel", vessel: v.id, cargo: "crew" }), { disabled: !canAfford("crew") }));
      }
      if (v.can_found) acts.push(btn("Found town", () => act({ type: "found", vessel: v.id }), { cls: "primary" }));
      if (v.can_storm) acts.push(btn("Storm lair", () => act({ type: "storm_lair", vessel: v.id }), { cls: "primary" }));
      if (acts.length) row(...acts);
    }
    note("Settlers found a town on any free shore. Crews storm pirate lairs: the biggest crew wins +2 VP, and every crew pays a gold pick.");
  });
}

// ---------- scenarios ----------
let fishUse = null, camelBid = { sheep: 0, wheat: 0 };
function renderFish(me) {
  if (me.fish === undefined) return;
  section("fish", `🐟 Fish: ${me.fish_total} (${me.fish.join("+") || "no tokens"})`, () => {
    if (fishUse === "steal") {
      note("Take a card from:");
      row(...st.players.filter(p => p.id !== me.id && p.cards).map(p => btn(p.name, () => { fishUse = null; act({ type: "spend_fish", use: "steal", victim: p.id }); })),
          btn("Cancel", () => { fishUse = null; render(); }));
      return;
    }
    if (fishUse === "resource") {
      note("Take from the bank:");
      row(...RESOURCES.map(r => btn(RES_ICON[r], () => { fishUse = null; act({ type: "spend_fish", use: "resource", resource: r }); })),
          btn("Cancel", () => { fishUse = null; render(); }));
      return;
    }
    const U = st.fish_uses, label = { bandit: "Bandit away", steal: "Steal 1", resource: "1 resource", road: "Free road", card: "Dev card" };
    const b = k => btn(`${U[k]}🐟 ${label[k]}`, () => { if (k === "steal" || k === "resource") { fishUse = k; render(); } else act({ type: "spend_fish", use: k }); },
      { disabled: me.fish_total < U[k] || (k === "bandit" && (st.bandit === null || st.bandit === undefined)) || (k === "card" && !st.deck_left) });
    row(b("bandit"), b("steal"), b("resource"));
    row(b("road"), b("card"));
    if (me.boot_targets.length) { note("🥾 You hold the old boot (you need 1 extra point). Pass it on:"); row(...me.boot_targets.map(pid => btn(st.players[pid].name, () => act({ type: "pass_boot", to: pid })))); }
  });
}

function renderCoins(me, mine) {
  if (mine.coins === undefined) return;
  section("coins", `🪙 Coins: ${mine.coins}`, () => {
    note("2 coins buy 1 resource. Richest player +1 VP, poorest −2 VP. Bridges (🧱🧱🌲) and river towns pay coins.");
    row(...RESOURCES.map(r => btn(`2🪙→${RES_ICON[r]}`, () => act({ type: "coin_trade", resource: r }), { disabled: mine.coins < 2 })));
  });
}

function renderCamelBid(me) {
  if (me.camel_bid_done) { note(phaseText(st)); return; }
  note("🐪 Caravan vote! Bid sheep and wheat: highest bid places the next camel (everyone pays their bid; ties go to the builder).");
  for (const r of ["sheep", "wheat"]) {
    const n = camelBid[r];
    row(span(`${RES_ICON[r]} ${n}`, "flex:2"),
        btn("−", () => { camelBid[r] = Math.max(0, n - 1); render(); }, { disabled: n === 0 }),
        btn("+", () => { camelBid[r] = n + 1; render(); }, { disabled: n >= me.hand[r] }));
  }
  row(btn("Place bid", () => act({ type: "camel_bid", ...camelBid }).then(ok => { if (ok) camelBid = { sheep: 0, wheat: 0 }; }), { cls: "primary" }));
}

// ---------- Raiders & Guilds ----------
function renderProgress(me) {
  if (!me.progress || !me.progress.length) return;
  section("prog", `🃏 Progress cards (${me.progress.length}/4)`, () => {
    for (const c of me.progress) {
      const r = row(span(`${c.track === "science" ? "🟢" : c.track === "trade" ? "🟡" : "🔵"} ${c.name}`, "flex:2"));
      r.append(btn("Play", () => {
        if (!c.args.length) act({ type: "play_progress", card: c.key, args: [] });
        else { progPick = { card: c.key, name: c.name, spec: c.args, args: [] }; render(); }
      }, { disabled: !c.playable }));
      note(c.help);
    }
  });
}

function progChoose(val) {
  progPick.args.push(val);
  if (progPick.args.length === progPick.spec.length) {
    const { card, args } = progPick;
    progPick = null;
    act({ type: "play_progress", card, args });
  }
  render();
}

function renderProgPick() {
  const arg = progPick.spec[progPick.args.length];
  note(`${progPick.name}: ${arg.label}`);
  if (arg.type === "die") row(...arg.options.map(n => btn(String(n), () => progChoose(n))));
  else if (arg.type === "card") row(...arg.options.map(r => btn(RES_ICON[r], () => progChoose(r))));
  else if (arg.type === "player") row(...arg.options.map(pid => btn(st.players[pid].name, () => progChoose(pid))));
  else note("Tap a highlighted spot on the board.");
  row(btn("Cancel", () => { progPick = null; render(); }));
}

function renderGuilds(me, L, mine) {
  if (!st.raiders) return;
  section("guilds", "🏛️ Guilds", () => {
    for (const [t, info] of Object.entries(st.raiders.tracks)) {
      const lvl = mine.levels[t], cost = (L.improve || {})[t];
      const can = cost !== null && cost !== undefined && me.hand[info.commodity] >= cost;
      row(span(`${info.name} ${lvl}/5`, `flex:2;color:${TRACK_COLOR[t]};font-weight:900`),
          btn(cost === null || cost === undefined ? (lvl >= 5 ? "Max" : "Need a city") : `Raise: ${cost}${RES_ICON[info.commodity]}`,
              () => act({ type: "improve", track: t }), { disabled: !can }));
      note((lvl >= 3 ? "✅ " : "Level 3: ") + info.perk);
    }
    note("First to level 4 founds a metropolis (+2 VP). Gate rolls draw progress cards when the red die ≤ your level + 1.");
  });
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
  for (const r of CARDS()) row(span(RES_ICON[r], "flex:1;font-size:20px"), stepper("give", r), stepper("get", r));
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

// don't rebuild the controls under a finger: a state push mid-tap would swallow the tap
let pointerDown = false, pendingRender = false;
document.addEventListener("pointerdown", () => { pointerDown = true; }, true);
for (const ev of ["pointerup", "pointercancel"]) {
  document.addEventListener(ev, () => setTimeout(() => {
    pointerDown = false;
    if (pendingRender) { pendingRender = false; render(); }
  }, 0), true);
}

SPRITES_READY.then(() => { if (token) connect(); else showJoin(); });  // wait for the sprite sheet
