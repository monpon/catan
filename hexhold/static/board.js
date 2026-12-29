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
    return `<div class="player-row"><span class="who"><span class="emblem">${tribeIcon(p.tribe, p.color, p.accent, 38)}</span>
      <span>${esc(p.name)}<div class="stats">${esc(t.name)}</div></span></span></div>`;
  }
  const badges = (st.longest_road === p.id ? '<span class="badge">🛣️ Longest Road</span>' : "")
    + (st.largest_army === p.id ? '<span class="badge">🛡️ Largest Army</span>' : "");
  return `<div class="player-row ${p.id === st.current ? "turn" : ""}">
    <div class="who"><span class="emblem">${tribeIcon(p.tribe, p.color, p.accent, 38)}</span><div>${esc(p.name)} ${badges}
      <div class="stats">🂠 ${p.cards} · 📜 ${p.dev_cards} · ⚔️ ${p.soldiers} · 🛣️ ${p.road_length}</div></div></div>
    <b>${p.vp} VP</b>
  </div>`;
};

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
  return '<div class="title" style="margin-top:12px">EXPANSIONS</div>' + list.map(m => `
    <label class="module"><div><div>${esc(m.title)}</div><div class="hint">${esc(m.description)}</div></div>
    <input type="checkbox" data-module="${m.key}" ${st.settings.modules.includes(m.key) ? "checked" : ""}></label>`).join("");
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
      <div class="title">PLAYERS (${st.players.length}/4)</div>
      ${st.players.map(p => playerRow(p, st)).join("") || '<div class="hint">No one yet…</div>'}
    </div>
    <div class="card" style="margin-top:12px">
      <div class="title">GAME SETTINGS</div>
      ${stepper("win_vp", "Points to win", s.win_vp, 5, 15, "Shorter or longer games")}
      ${stepper("discard_limit", "Hand limit on a 7", s.discard_limit, 5, 12, "Over this many cards, discard half")}
      ${toggle("friendly_bandit", "Friendly bandit", s.friendly_bandit, "Can't target players with 2 or fewer VP")}
      ${toggle("separate_hot", "Keep 6s & 8s apart", s.separate_hot, "Red numbers never touch")}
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
  for (const c of $("lobby").querySelectorAll("input[data-toggle]")) {
    c.onchange = () => post("/api/settings", { [c.dataset.toggle]: c.checked });
  }
  for (const c of $("lobby").querySelectorAll("input[data-module]")) {
    c.onchange = () => {
      const on = new Set(st.settings.modules);
      c.checked ? on.add(c.dataset.module) : on.delete(c.dataset.module);
      post("/api/settings", { modules: [...on] });
    };
  }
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
      $("dice").innerHTML = st.dice ? diceSVG(st.dice) : "";
      if (lastRolls !== null && st.dice) { $("dice").classList.remove("roll"); void $("dice").offsetWidth; $("dice").classList.add("roll"); }
      lastRolls = st.rolls;
    }
    $("players").innerHTML = '<div class="title">PLAYERS</div>' + st.players.map(p => playerRow(p, st)).join("")
      + tradeBanner(st) + `<div class="stats" style="margin-top:8px">📜 ${st.deck_left} development cards left</div>`;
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

const es = new EventSource("/api/events");
es.onmessage = e => render(JSON.parse(e.data));
