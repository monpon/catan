// Host (shared screen) view: public state only. In the lobby it doubles as the host setup screen.
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function post(url, body = {}) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const j = await r.json();
  if (j.error) alert(j.error);
}

const playerRow = (p, st) => {
  if (st.phase === "lobby") {
    const t = st.tribes.find(t => t.key === p.tribe);
    // bots get a difficulty switch (E/N/H) and a remove button right on their row
    const botCtl = p.bot ? `<span class="botctl">${st.bot_levels.map(l => `<button data-bot="${p.id}" data-level="${l}" class="${l === p.bot ? "on" : ""}" title="${l}">${l[0].toUpperCase()}</button>`).join("")}<button data-unbot="${p.id}" title="Remove bot">✕</button></span>` : "";
    return `<div class="player-row"><span class="who"><span class="emblem">${tribeIcon(p.tribe, p.color, p.accent, 30)}</span>
      <span>${p.bot ? "🤖 " : ""}${esc(p.name)}<div class="stats">${esc(t.name)}</div>${botCtl}</span></span></div>`;
  }
  const building = st.phase === "special_build" && st.builder === p.id ? '<span class="badge">🔨 building</span>' : "";
  const badges = building + (st.longest_road === p.id ? '<span class="badge">🛣️ Longest Road</span>' : "")
    + (st.largest_army === p.id ? '<span class="badge">🛡️ Largest Army</span>' : "");
  return `<div class="player-row ${p.id === st.current ? "turn" : ""}">
    <div class="who"><span class="emblem">${tribeIcon(p.tribe, p.color, p.accent, st.players.length > 6 ? 28 : 38)}</span><div>${p.bot ? `<span title="${p.bot} bot">🤖</span> ` : ""}${esc(p.name)} ${badges}
      <div class="stats">${st.raiders
        ? `🂠 ${p.cards} · 🃏 ${p.progress} · 🛡️ ${p.knights}/${p.knights_total} · 🛣️ ${p.road_length}${p.defender ? ` · 🎖️ ${p.defender}` : ""}<br>${Object.entries(p.levels).map(([t, n]) => `<span class="lvl" style="--tc:${TRACK_COLOR[t]}">${st.raiders.tracks[t].name[0]}${n}</span>`).join(" ")}`
        : `🂠 ${p.cards} · 📜 ${p.dev_cards} · ⚔️ ${p.soldiers} · 🛣️ ${p.road_length}`}${p.islands ? ` · 🏝️ ${p.islands}` : ""}${p.fish_tokens !== undefined ? ` · 🐟 ${p.fish_tokens}` : ""}${st.boot === p.id ? " · 🥾 needs +1" : ""}${p.lairs ? ` · ⚓ ${p.lairs}` : ""}${p.coins !== undefined ? ` · 🪙 ${p.coins}${p.coin_standing > 0 ? " (richest +1)" : p.coin_standing < 0 ? " (poorest −2)" : ""}` : ""}</div></div></div>
    <b>${p.vp} VP</b>
  </div>`;
};

function raidersPanel(st) {
  const r = st.raiders;
  if (!r) return "";
  const track = Array.from({ length: r.steps }, (_, i) => `<span class="step ${i < r.pos ? "past" : ""} ${i === r.pos ? "here" : ""}">${i === r.pos ? "⛵" : ""}</span>`).join("")
    + '<span class="step shore">🏝️</span>';
  const last = r.last ? ` · last raid ${r.last.attack} vs ${r.last.defense}` : "";
  return `<div class="raid"><div class="title">RAIDERS ${r.raids ? `(${r.raids} raid${r.raids > 1 ? "s" : ""} so far)` : "(bandit waits for the first raid)"}</div>
    <div class="raidtrack">${track}</div>
    <div class="stats">⚔️ Raid strength ${r.attack} (cities) vs 🛡️ ${r.defense} (active knights)${last}</div></div>`;
}

function tradeBanner(st) {
  const t = st.trade;
  if (!t) return "";
  const txt = c => Object.entries(c).map(([r, n]) => `${n}${resIcon(r, 22)}`).join(" ");
  const resp = Object.entries(t.responses).map(([id, ok]) => `${esc(st.players[id].name)} ${ok ? "✅" : "❌"}`).join(" · ");
  return `<div class="offer"><b>${esc(st.players[t.from].name)}</b> offers ${txt(t.give)} for ${txt(t.get)}
    <div class="stats">${resp || "waiting for answers…"}</div></div>`;
}

function modulesSection(st) {
  const list = st.modules_available;
  if (!list.length) return '<div class="hint" style="margin-top:8px">Expansions: none installed yet. They arrive in later phases.</div>';
  return '<div class="title" style="margin-top:12px">EXPANSIONS</div>' + list.map(m => {
    const on = st.settings.modules.includes(m.key);
    // a module's own settings appear under it while it's switched on
    const extra = on ? m.settings.map(x => `<div class="setting sub"><div><div>${esc(x.label)}</div><div class="hint">${esc(x.help)}</div></div>
      <div class="seg">${x.options.map(([v, text]) => `<button data-json='${JSON.stringify({ [x.key]: v })}' class="${v === st.settings[x.key] ? "on" : ""}">${esc(text)}</button>`).join("")}</div></div>`).join("") : "";
    return `<label class="module"><div><div>${esc(m.title)}</div><div class="hint">${esc(m.description)}</div></div>
    <input type="checkbox" data-module="${m.key}" ${on ? "checked" : ""}></label>${extra}`;
  }).join("");
}

function stepper(key, label, value, min, max, help) {
  return `<div class="setting">
    <div><div>${label}</div><div class="hint">${help}</div></div>
    <div class="stepper">
      <button data-key="${key}" data-val="${value - 1}" ${value <= min ? "disabled" : ""}>−</button>
      <b>${value}</b>
      <button data-key="${key}" data-val="${value + 1}" ${value >= max ? "disabled" : ""}>+</button>
    </div></div>`;
}

function choice(key, label, value, options, help) {
  return `<div class="setting"><div><div>${label}</div><div class="hint">${help}</div></div>
    <div class="seg">${options.map(([v, text]) => `<button data-choice="${key}" data-val="${v}" class="${v === value ? "on" : ""}">${text}</button>`).join("")}</div></div>`;
}

function toggle(key, label, value, help) {
  return `<label class="setting">
    <div><div>${label}</div><div class="hint">${help}</div></div>
    <input type="checkbox" data-toggle="${key}" ${value ? "checked" : ""}>
  </label>`;
}

function renderLobby(st) {
  const s = st.settings;
  const minPlayers = st.debug ? 1 : 2;
  $("lobby").innerHTML = `
    <div class="card">
      <div class="title">JOIN ON YOUR PHONE</div>
      <div class="join-url">${esc(st.join_url)}</div>
      <div class="title">PLAYERS (${st.players.length}/8)</div>
      <div class="lobby-players">${st.players.map(p => playerRow(p, st)).join("") || '<div class="hint">No one yet…</div>'}</div>
      <div class="row addbots"><span class="hint">Add a bot:</span>${st.bot_levels.map(l => `<button data-addbot="${l}" ${st.players.length >= 8 ? "disabled" : ""}>🤖 ${l[0].toUpperCase() + l.slice(1)}</button>`).join("")}</div>
      ${st.players.some(p => p.bot) ? choice("bot_speed", "Bot speed", s.bot_speed, [["slow", "Slow"], ["normal", "Normal"], ["fast", "Fast"]], "How long bots think before each move") : ""}
    </div>
    <div class="card" style="margin-top:12px">
      <div class="title">GAME SETTINGS</div>
      ${stepper("win_vp", "Points to win", s.win_vp, 5, 15, "Shorter or longer games")}
      ${stepper("discard_limit", "Hand limit on a 7", s.discard_limit, 5, 12, "Over this many cards, discard half")}
      ${toggle("friendly_bandit", "Friendly bandit", s.friendly_bandit, "Can't target players with 2 or fewer VP")}
      ${toggle("separate_hot", "Keep 6s & 8s apart", s.separate_hot, "Red numbers never touch")}
      ${choice("board_size", "Island size", s.board_size, [["auto", "Auto"], ["standard", "19"], ["large", "30"], ["xl", "37"]], `Auto grows the island: 30 hexes for 5–6, 37 for 7–8 (now: ${{ standard: 19, large: 30, xl: 37 }[st.board_size]} hexes)`)}
      ${choice("build_phase", "Between-turn builds", s.build_phase, [["auto", "Auto"], ["on", "On"], ["off", "Off"]], "After each turn, others may build. Auto = on for 5+; always on for 7–8")}
      ${choice("dice_mode", "Production", s.dice_mode, [["dice", "🎲 Dice"], ["cards", "🃏 Cards"]], "Event cards: a 36-card deck with exact dice odds")}
      ${modulesSection(st)}
      <div class="row" style="margin-top:10px"><button id="reshuffle">🔀 Reshuffle board</button></div>
    </div>
    <div class="row" style="margin-top:12px">
      <button class="primary big" id="start" ${st.players.length < minPlayers ? "disabled" : ""}>
        ${st.players.length < minPlayers ? `Waiting for ${minPlayers - st.players.length} more player(s)` : "Start game ▶"}
      </button>
    </div>`;
  for (const b of $("lobby").querySelectorAll("button[data-key]")) {
    b.onclick = () => post("/api/settings", { [b.dataset.key]: Number(b.dataset.val) });
  }
  for (const b of $("lobby").querySelectorAll("button[data-choice]")) {
    b.onclick = () => post("/api/settings", { [b.dataset.choice]: b.dataset.val });
  }
  for (const b of $("lobby").querySelectorAll("button[data-json]")) {
    b.onclick = () => post("/api/settings", JSON.parse(b.dataset.json));
  }
  for (const c of $("lobby").querySelectorAll("input[data-toggle]")) {
    c.onchange = () => post("/api/settings", { [c.dataset.toggle]: c.checked });
  }
  for (const c of $("lobby").querySelectorAll("input[data-module]")) {
    c.onchange = () => {
      const on = new Set(st.settings.modules), all = st.modules_available;
      const key = c.dataset.module, info = all.find(m => m.key === key);
      if (c.checked) { on.add(key); info.requires.forEach(r => on.add(r)); }  // bring along what it builds on
      else { on.delete(key); all.filter(m => m.requires.includes(key)).forEach(m => on.delete(m.key)); }
      post("/api/settings", { modules: [...on] });
    };
  }
  for (const b of $("lobby").querySelectorAll("button[data-addbot]")) b.onclick = () => post("/api/add_bot", { level: b.dataset.addbot });
  for (const b of $("lobby").querySelectorAll("button[data-bot]")) b.onclick = () => post("/api/bot_level", { id: Number(b.dataset.bot), level: b.dataset.level });
  for (const b of $("lobby").querySelectorAll("button[data-unbot]")) b.onclick = () => post("/api/remove_bot", { id: Number(b.dataset.unbot) });
  $("reshuffle").onclick = () => post("/api/reshuffle");
  $("start").onclick = () => post("/api/start");
}

let lastRolls = null;

function render(st) {
  renderBoard($("board"), st);
  const lobby = st.phase === "lobby";
  $("phase").textContent = lobby ? "Host setup" : `${phaseText(st)} · first to ${st.settings.win_vp}`;
  $("lobby").style.display = lobby ? "block" : "none";
  $("ingame").style.display = lobby ? "none" : "block";
  if (lobby) renderLobby(st);
  else {
    if (st.rolls !== lastRolls) {
      $("dice").innerHTML = st.dice ? diceSVG(st.dice, !!st.raiders) + (st.raiders && st.raiders.event ? eventDieSVG(st.raiders.event, 64) : "") + (st.event_cards_left !== null ? `<div class="stats" style="text-align:center">🃏 ${st.event_cards_left} event cards left</div>` : "") : "";
      if (lastRolls !== null && st.dice) { $("dice").classList.remove("roll"); void $("dice").offsetWidth; $("dice").classList.add("roll"); }
      lastRolls = st.rolls;
    }
    $("players").classList.toggle("compact", st.players.length > 6);  // 7-8 players: tighter rows
    $("players").innerHTML = raidersPanel(st) + '<div class="title">PLAYERS</div>' + st.players.map(p => playerRow(p, st)).join("")
      + tradeBanner(st) + (st.dev_enabled ? `<div class="stats" style="margin-top:8px">📜 ${st.deck_left} development cards left</div>` : "");
    $("log").innerHTML = st.log.slice().reverse().map(l => `<div>${esc(l)}</div>`).join("");
    $("joinhint").innerHTML = `Join: <b>${esc(st.join_url)}</b>`;
  }

  const ov = $("overlay");
  if (st.phase === "finished") {
    const w = st.players[st.winner];
    ov.style.display = "flex";
    ov.innerHTML = `<div class="card"><div class="title big-title" style="color:${w.color};text-shadow:0 1px 2px #000">${esc(w.name)} wins!</div>
      <p><button class="primary" id="again">Back to setup (same players)</button></p></div>`;
    $("again").onclick = () => post("/api/reset");
  } else {
    ov.style.display = "none";
  }
}

SPRITES_READY.then(() => {  // draw only once the sprite sheet is in
  const es = new EventSource("/api/events");
  es.onmessage = e => render(JSON.parse(e.data));
});
