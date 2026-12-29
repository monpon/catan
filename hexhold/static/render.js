// Shared SVG board renderer (host board + player clients).
// Low-poly, flat-shaded look: tiles are thick blocks seen from a tilted camera,
// props are faceted shapes lit from the upper left. All art is drawn here in code.

const RESOURCES = ["wood", "brick", "sheep", "wheat", "ore"];
const RES_ICON = { wood: "🌲", brick: "🧱", sheep: "🐑", wheat: "🌾", ore: "⛰️", desert: "🏜️", any: "?" };
const RES_COLOR = { wood: "#3f9b4a", brick: "#c96f45", sheep: "#8fcf55", wheat: "#e9bb3a", ore: "#8a96a3", desert: "#e3cd8f" };
const S = 60;          // pixels per hex-size unit
const T = 0.2;         // tile thickness (world units)
const NS = "http://www.w3.org/2000/svg";

const PAL = {
  sea: "#43b8cc", seaDeep: "#2e97b5", ripple: "#8fe0ea",
  sand: "#f2dc9b",
  top: { wood: "#86c95c", brick: "#e0a066", sheep: "#a9de6c", wheat: "#f2cf5b", ore: "#a5adb6", desert: "#efd9a0" },
  pine: ["#4fae4f", "#2f8340"], trunk: "#8a5a3b",
  mound: ["#d47a4c", "#a9552f"], kiln: ["#d9d2c7", "#b9b0a3", "#978e82"], brick: ["#d1603e", "#b04a2c", "#8e3a22"],
  sheep: ["#ffffff", "#e4e4dc", "#c9c9bf"], sheepHead: "#4a4550",
  tuft: ["#7cc24f", "#5ea33c"],
  sheaf: ["#f7d867", "#d9ac2f"], hay: ["#f8e08a", "#dcb64a"],
  rock: ["#c3cbd3", "#8a96a3"], snow: ["#ffffff", "#dfe8f0"],
  cactus: ["#63b35c", "#438a42"], dune: ["#f5e1aa", "#dcc184"],
  wood: ["#b98352", "#8f5f36"],
};

// ---------- helpers ----------
function el(tag, attrs, parent, text) {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text !== undefined) e.textContent = text;
  if (parent) parent.appendChild(e);
  return e;
}
const pts = list => list.map(p => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
const poly = (g, list, fill, extra = {}) => el("polygon", { points: pts(list), fill, ...extra }, g);
const lerp = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];

function shade(hex, amt) {
  const n = parseInt(hex.slice(1), 16);
  let r = n >> 16, g = (n >> 8) & 255, b = n & 255;
  const t = amt < 0 ? 0 : 255, f = Math.abs(amt);
  r = Math.round(r + (t - r) * f); g = Math.round(g + (t - g) * f); b = Math.round(b + (t - b) * f);
  return "#" + ((1 << 24) | (r << 16) | (g << 8) | b).toString(16).slice(1);
}

// tiny deterministic random per hex so props vary but don't jump between renders
function rand(seed) {
  let s = seed * 9301 + 49297;
  return () => ((s = (s * 9301 + 49297) % 233280) / 233280);
}

// ---------- low-poly props (screen space; x,y = ground point, s = size in px) ----------
function shadowBlob(g, x, y, rx) {
  el("ellipse", { cx: x, cy: y, rx, ry: rx * 0.38, fill: "rgba(0,0,0,.16)" }, g);
}

// isometric box: (x,y) is the ground point under the left/right corners, a = half width, h = height
function box(g, x, y, a, h, [top, left, right]) {
  const k = 0.5;
  const L = [x - a, y - h], R = [x + a, y - h], F = [x, y - h + a * k], B = [x, y - h - a * k];
  poly(g, [L, F, [x, y + a * k], [x - a, y]], left);
  poly(g, [F, R, [x + a, y], [x, y + a * k]], right);
  poly(g, [L, B, R, F], top);
  return { L, R, F, B };
}

function pyramidRoof(g, c, apexH, [lit, dark]) {
  const apex = [(c.L[0] + c.R[0]) / 2, c.B[1] - apexH];
  poly(g, [c.L, c.F, apex], lit);
  poly(g, [c.F, c.R, apex], dark);
  poly(g, [c.L, apex, c.B], shade(lit, 0.12));
}

function pine(g, x, y, s) {
  shadowBlob(g, x + s * 0.05, y, s * 0.24);
  poly(g, [[x - s * 0.05, y], [x + s * 0.05, y], [x + s * 0.05, y - s * 0.14], [x - s * 0.05, y - s * 0.14]], PAL.trunk);
  const tier = (by, w, h) => {
    poly(g, [[x - w / 2, by], [x, by + w * 0.08], [x, by - h]], PAL.pine[0]);
    poly(g, [[x, by + w * 0.08], [x + w / 2, by], [x, by - h]], PAL.pine[1]);
  };
  tier(y - s * 0.1, s * 0.56, s * 0.46);
  tier(y - s * 0.34, s * 0.42, s * 0.4);
}

function mountain(g, x, y, s) {
  shadowBlob(g, x, y, s * 0.5);
  const peak = [x + s * 0.04, y - s * 0.8], Lb = [x - s * 0.48, y], Mb = [x + s * 0.12, y + s * 0.06], Rb = [x + s * 0.48, y];
  poly(g, [Lb, peak, Mb], PAL.rock[0]);
  poly(g, [Mb, peak, Rb], PAL.rock[1]);
  const f = 0.32;
  poly(g, [lerp(peak, Lb, f), peak, lerp(peak, Mb, f * 1.1)], PAL.snow[0]);
  poly(g, [lerp(peak, Mb, f * 1.1), peak, lerp(peak, Rb, f)], PAL.snow[1]);
}

function mound(g, x, y, s) {
  shadowBlob(g, x, y, s * 0.42);
  poly(g, [[x - s * 0.42, y], [x - s * 0.22, y - s * 0.24], [x, y - s * 0.3], [x + s * 0.06, y + s * 0.04]], PAL.mound[0]);
  poly(g, [[x + s * 0.06, y + s * 0.04], [x, y - s * 0.3], [x + s * 0.22, y - s * 0.22], [x + s * 0.42, y]], PAL.mound[1]);
}

function kiln(g, x, y, s) {
  shadowBlob(g, x, y + s * 0.04, s * 0.26);
  const c = box(g, x, y, s * 0.2, s * 0.2, PAL.kiln);
  box(g, x + s * 0.08, c.B[1] + s * 0.06, s * 0.05, s * 0.16, [PAL.kiln[2], "#7a7268", "#625b53"]);
  el("ellipse", { cx: x - s * 0.06, cy: y - s * 0.05, rx: s * 0.05, ry: s * 0.06, fill: "#5b2a1a" }, g); // oven mouth
}

function brickStack(g, x, y, s) {
  box(g, x - s * 0.08, y, s * 0.09, s * 0.07, PAL.brick);
  box(g, x + s * 0.1, y, s * 0.09, s * 0.07, PAL.brick);
  box(g, x + s * 0.01, y - s * 0.07, s * 0.09, s * 0.07, PAL.brick);
}

function sheep(g, x, y, s, flip = false) {
  shadowBlob(g, x, y + s * 0.03, s * 0.2);
  box(g, x, y, s * 0.15, s * 0.14, PAL.sheep);
  const hx = x + (flip ? s * 0.14 : -s * 0.14);
  box(g, hx, y - s * 0.06, s * 0.06, s * 0.1, [PAL.sheepHead, shade(PAL.sheepHead, -0.2), shade(PAL.sheepHead, -0.35)]);
}

function tuft(g, x, y, s) {
  poly(g, [[x - s * 0.08, y], [x - s * 0.03, y - s * 0.12], [x, y]], PAL.tuft[0]);
  poly(g, [[x, y], [x + s * 0.04, y - s * 0.15], [x + s * 0.09, y]], PAL.tuft[1]);
}

function sheaf(g, x, y, s) {
  poly(g, [[x - s * 0.07, y], [x, y - s * 0.3], [x, y + s * 0.02]], PAL.sheaf[0]);
  poly(g, [[x, y + s * 0.02], [x, y - s * 0.3], [x + s * 0.07, y]], PAL.sheaf[1]);
}

function haystack(g, x, y, s) {
  shadowBlob(g, x, y, s * 0.26);
  poly(g, [[x - s * 0.24, y], [x, y - s * 0.3], [x, y + s * 0.05]], PAL.hay[0]);
  poly(g, [[x, y + s * 0.05], [x, y - s * 0.3], [x + s * 0.24, y]], PAL.hay[1]);
}

function cactus(g, x, y, s) {
  shadowBlob(g, x, y, s * 0.14);
  const col = (cx, by, w, h) => {
    poly(g, [[cx - w, by], [cx, by + w * 0.4], [cx, by - h], [cx - w, by - h + w * 0.4]], PAL.cactus[0]);
    poly(g, [[cx, by + w * 0.4], [cx + w, by], [cx + w, by - h + w * 0.4], [cx, by - h]], PAL.cactus[1]);
  };
  col(x, y, s * 0.06, s * 0.42);
  col(x - s * 0.13, y - s * 0.16, s * 0.04, s * 0.16);
  col(x + s * 0.13, y - s * 0.22, s * 0.04, s * 0.14);
}

function dune(g, x, y, s) {
  poly(g, [[x - s * 0.4, y], [x - s * 0.1, y - s * 0.14], [x + s * 0.05, y + s * 0.03]], PAL.dune[0]);
  poly(g, [[x + s * 0.05, y + s * 0.03], [x - s * 0.1, y - s * 0.14], [x + s * 0.38, y]], PAL.dune[1]);
}

// props per terrain: [kind, dx, dy, size] in tile-local world units
const LAYOUT = {
  wood: [["pine", -0.42, -0.42, 1], ["pine", 0.1, -0.6, 0.85], ["pine", 0.5, -0.32, 1.05], ["pine", -0.6, 0.12, 0.9], ["pine", 0.58, 0.22, 0.8], ["pine", -0.25, 0.5, 0.75], ["pine", 0.3, 0.55, 0.7]],
  ore: [["mountain", -0.3, -0.3, 1.15], ["mountain", 0.38, -0.36, 0.9], ["mountain", 0.55, 0.32, 0.6], ["mountain", -0.55, 0.3, 0.55]],
  brick: [["mound", -0.4, -0.35, 1], ["kiln", 0.38, -0.38, 1], ["mound", 0.5, 0.3, 0.8], ["bricks", -0.5, 0.32, 1]],
  sheep: [["tuft", -0.55, -0.2, 1], ["tuft", 0.2, -0.6, 1], ["tuft", 0.6, 0.1, 1], ["tuft", -0.2, 0.6, 1], ["sheep", -0.38, -0.42, 1], ["sheep", 0.45, -0.3, 1, true], ["sheep", 0.5, 0.42, 0.9], ["sheep", -0.5, 0.35, 0.9, true]],
  wheat: [["sheaf", -0.55, -0.3, 1], ["sheaf", -0.42, -0.46, 1], ["sheaf", -0.28, -0.6, 1], ["sheaf", 0.6, -0.1, 1], ["sheaf", 0.62, 0.12, 1], ["sheaf", 0.5, 0.32, 1], ["haystack", 0.35, -0.5, 1], ["haystack", -0.5, 0.36, 0.85]],
  desert: [["dune", -0.4, -0.35, 1.1], ["dune", 0.45, 0.35, 0.9], ["cactus", 0.42, -0.35, 1], ["cactus", -0.48, 0.3, 0.8]],
};
const PROP = { pine, mountain, mound, kiln, bricks: brickStack, sheep, tuft, sheaf, haystack, cactus, dune };

// small icon for a resource (ports, hand cards)
function drawIcon(g, res, x, y, s) {
  if (res === "wood") pine(g, x, y + s * 0.45, s * 1.25);
  else if (res === "brick") brickStack(g, x, y + s * 0.22, s * 2.7);
  else if (res === "sheep") sheep(g, x + s * 0.05, y + s * 0.22, s * 2.5);
  else if (res === "wheat") { sheaf(g, x - s * 0.2, y + s * 0.3, s * 1.8); sheaf(g, x, y + s * 0.36, s * 2.1); sheaf(g, x + s * 0.2, y + s * 0.3, s * 1.8); }
  else if (res === "ore") mountain(g, x, y + s * 0.42, s * 1.05);
  else el("text", { x, y: y + s * 0.08, "font-size": s * 0.9, "font-weight": 900, "text-anchor": "middle", "dominant-baseline": "middle", fill: "#6b5a3a" }, g, "?");
}

// standalone SVG markup for a resource icon (used in HTML)
function resIcon(res, size = 34) {
  const svg = el("svg", { viewBox: "-24 -24 48 48", width: size, height: size });
  drawIcon(svg, res, 0, 0, 36);
  return svg.outerHTML;
}

// ---------- board ----------
// opts: { mode: "vertex"|"edge"|"hex"|null, legal: [ids], onPick(id), tilt }
function renderBoard(svg, st, opts = {}) {
  const tilt = opts.tilt || 0.66;
  const b = st.board, V = b.vertices, E = b.edges;
  // rotate the world (90° turns pointy-top tiles flat-top: no road runs straight up the screen)
  const rot = ((opts.rotate ?? 90) * Math.PI) / 180, cr = Math.cos(rot), sr = Math.sin(rot);
  const R = (x, y) => [x * cr - y * sr, x * sr + y * cr];
  const depth = (x, y) => x * sr + y * cr;           // screen-depth of a world point
  const P = (x, y, z = 0) => { const [rx, ry] = R(x, y); return [rx * S, (ry * tilt - z) * S]; };
  // side faces of a hex prism that face the camera, with shading by direction
  const FACES = [0, 1, 2, 3, 4, 5].map(k => {
    const a = (Math.PI / 180) * 60 * k + rot;        // outward normal of edge k -> k+1, after rotation
    return { i: k, j: (k + 1) % 6, vis: Math.sin(a) > 0.05, f: -0.18 - 0.22 * Math.max(0, Math.cos(a)) + 0.08 * Math.max(0, -Math.cos(a)) };
  }).filter(f => f.vis);
  const corners = (cx, cy, r, z) => [0, 1, 2, 3, 4, 5].map(k => {
    const a = (Math.PI / 180) * (60 * k - 30);
    return P(cx + r * Math.cos(a), cy + r * Math.sin(a), z);
  });
  const colorOf = id => (st.players[id] || {}).color || "#000";
  const prev = svg._prev || { pieces: null, bandit: null, rolls: st.rolls };

  svg.innerHTML = "";
  // viewBox from projected extents (ports reach furthest out); extra headroom for props
  const xs = [], ys = [];
  for (const v of V) { const p = P(v.x, v.y, T); xs.push(p[0]); ys.push(p[1]); }
  for (const p of b.ports) { const q = P(p.x, p.y); xs.push(q[0]); ys.push(q[1]); }
  const pad = S * 0.55;
  const minx = Math.min(...xs) - pad, maxx = Math.max(...xs) + pad, miny = Math.min(...ys) - pad * 1.4, maxy = Math.max(...ys) + pad;
  svg.setAttribute("viewBox", `${minx} ${miny} ${maxx - minx} ${maxy - miny}`);

  // sea + ripples
  el("rect", { x: minx - 500, y: miny - 500, width: maxx - minx + 1000, height: maxy - miny + 1000, fill: PAL.sea }, svg);
  const rip = el("g", { class: "ripples" }, svg);
  const rr = rand(7);
  for (let i = 0; i < 26; i++) {
    const x = minx + rr() * (maxx - minx), y = miny + rr() * (maxy - miny), w = 14 + rr() * 26;
    poly(rip, [[x, y], [x + w, y - 3], [x + w * 1.4, y], [x + w * 0.4, y + 3]], PAL.ripple, { opacity: 0.55 });
  }

  // sand base under the island (gaps between tiles show sand)
  const base = el("g", {}, svg);
  for (const h of b.hexes) {
    const top = corners(h.x, h.y, 1.1, 0), bot = corners(h.x, h.y, 1.1, -0.14);
    for (const { i, j, f } of FACES) poly(base, [top[i], top[j], bot[j], bot[i]], shade(PAL.sand, f));
  }
  for (const h of b.hexes) poly(base, corners(h.x, h.y, 1.1, 0), PAL.sand);

  // docks to harbors
  const docks = el("g", {}, svg);
  for (const p of b.ports) {
    for (const vid of p.vertices) {
      const a = P(V[vid].x, V[vid].y, 0), c = P(p.x, p.y, 0);
      const m = lerp(a, c, 0.15), n = lerp(a, c, 0.78);
      el("line", { x1: m[0], y1: m[1] + 4, x2: n[0], y2: n[1] + 4, stroke: PAL.wood[1], "stroke-width": 7, "stroke-linecap": "round" }, docks);
      el("line", { x1: m[0], y1: m[1], x2: n[0], y2: n[1], stroke: PAL.wood[0], "stroke-width": 7, "stroke-linecap": "round" }, docks);
    }
  }

  // tiles back to front
  // after a fresh roll, tiles with that number glow
  const total = st.dice ? st.dice[0] + st.dice[1] : 0;
  const glowNum = st.rolls !== prev.rolls && total !== 7 ? total : null;
  const tiles = el("g", {}, svg);
  const order = b.hexes.slice().sort((p, q) => depth(p.x, p.y) - depth(q.x, q.y));
  for (const h of order) {
    const cls = "tile" + (h.id === st.bandit ? " robbed" : glowNum && h.number === glowNum ? " produce" : "");
    const g = el("g", { class: cls }, tiles);
    const topColor = PAL.top[h.resource] || PAL.top.desert;
    const top = corners(h.x, h.y, 0.94, T), bot = corners(h.x, h.y, 0.94, 0);
    for (const { i, j, f } of FACES) poly(g, [top[i], top[j], bot[j], bot[i]], shade(topColor, f - 0.06));
    poly(g, top, topColor);
    poly(g, top, "none", { stroke: shade(topColor, 0.25), "stroke-width": 1.5, "stroke-opacity": 0.6 });
    const r = rand(h.id + 1);
    const props = (LAYOUT[h.resource] || []).map(([kind, dx, dy, sz, flip]) => {
      const jx = (r() - 0.5) * 0.08, jy = (r() - 0.5) * 0.08;
      return { kind, p: P(h.x + dx + jx, h.y + dy + jy, T), sz: sz * (0.9 + r() * 0.2), flip };
    }).sort((p, q) => p.p[1] - q.p[1]);
    for (const pr of props) PROP[pr.kind](g, pr.p[0], pr.p[1], S * 0.62 * pr.sz, pr.flip);
  }

  // harbor markers
  for (const p of b.ports) {
    const g = el("g", {}, svg), [x, y] = P(p.x, p.y, 0);
    el("ellipse", { cx: x, cy: y + 6, rx: S * 0.3, ry: S * 0.3 * 0.5, fill: "rgba(0,0,0,.18)" }, g);
    el("circle", { cx: x, cy: y + 3, r: S * 0.28, fill: "#d9c79c" }, g);
    el("circle", { cx: x, cy: y, r: S * 0.28, fill: "#fff8e6" }, g);
    drawIcon(g, p.type, x, y - S * 0.07, S * 0.17);
    el("text", { x, y: y + S * 0.17, "font-size": S * 0.14, "font-weight": 900, "text-anchor": "middle", "dominant-baseline": "middle", fill: "#6b5a3a" }, g, `${p.ratio}:1`);
  }

  // number tokens (own pass so props never cover them)
  for (const h of b.hexes) {
    if (!h.number) continue;
    const [x, y0] = P(h.x, h.y, T), y = y0 + S * 0.03, hot = h.number === 6 || h.number === 8, ink = hot ? "#d63a2f" : "#3d3a36";
    const g = el("g", { class: "token" }, svg);
    el("ellipse", { cx: x, cy: y + S * 0.12, rx: S * 0.26, ry: S * 0.1, fill: "rgba(0,0,0,.18)" }, g);
    el("circle", { cx: x, cy: y + 3, r: S * 0.26, fill: "#d8c9a4" }, g);
    el("circle", { cx: x, cy: y, r: S * 0.26, fill: "#fffaf0" }, g);
    el("text", { x, y: y - S * 0.03, "font-size": S * 0.27, "font-weight": 900, "text-anchor": "middle", "dominant-baseline": "middle", fill: ink }, g, h.number);
    const pips = 6 - Math.abs(7 - h.number);
    for (let i = 0; i < pips; i++) el("circle", { cx: x + (i - (pips - 1) / 2) * S * 0.06, cy: y + S * 0.15, r: S * 0.022, fill: ink }, g);
  }

  // roads: flat planks lying on the tiles (built in world space, then projected)
  const pieces = new Set();
  const roads = st.roads.slice().sort((p, q) => {
    const my = r => { const [i, j] = E[r.edge].v; return depth(V[i].x + V[j].x, V[i].y + V[j].y); };
    return my(p) - my(q);
  });
  for (const r of roads) {
    const [ia, ic] = E[r.edge].v;
    const A = [V[ia].x, V[ia].y], B = [V[ic].x, V[ic].y];
    const a = lerp(A, B, 0.14), c = lerp(A, B, 0.86);
    let nx = -(c[1] - a[1]), ny = c[0] - a[0];
    const len = Math.hypot(nx, ny); nx = nx / len * 0.075; ny = ny / len * 0.075;
    if (depth(nx, ny) < 0) { nx = -nx; ny = -ny; }  // n points toward the camera
    const zt = T + 0.05, col = colorOf(r.owner);
    const q = (p, sgn, z) => P(p[0] + nx * sgn, p[1] + ny * sgn, z);
    const key = "r" + r.edge;
    pieces.add(key);
    const g = el("g", { class: !prev.pieces || prev.pieces.has(key) ? "" : "pop" }, svg);
    const mid = P((a[0] + c[0]) / 2, (a[1] + c[1]) / 2, T);
    shadowBlob(g, mid[0], mid[1] + S * 0.04, S * 0.32);
    // front long side, then the end cap nearer the camera, then the top
    poly(g, [q(a, 1, zt), q(c, 1, zt), q(c, 1, T), q(a, 1, T)], shade(col, -0.4));
    const near = depth(...a) > depth(...c) ? a : c;
    poly(g, [q(near, -1, zt), q(near, 1, zt), q(near, 1, T), q(near, -1, T)], shade(col, -0.25));
    poly(g, [q(a, -1, zt), q(c, -1, zt), q(c, 1, zt), q(a, 1, zt)], col);
    const acc = (st.players[r.owner] || {}).accent || shade(col, 0.25);
    poly(g, [q(a, -0.25, zt), q(c, -0.25, zt), q(c, 0.25, zt), q(a, 0.25, zt)], acc);
  }

  // buildings, back to front
  const blds = st.buildings.slice().sort((p, q) => depth(V[p.vertex].x, V[p.vertex].y) - depth(V[q.vertex].x, V[q.vertex].y));
  for (const bd of blds) {
    const v = V[bd.vertex], [x, y] = P(v.x, v.y, T), pl = st.players[bd.owner] || {};
    const key = "b" + bd.vertex + bd.type;
    pieces.add(key);
    const g = el("g", { class: !prev.pieces || prev.pieces.has(key) ? "" : "pop" }, svg);
    drawStructure(g, pl.tribe, bd.type, x, y, S, pl.color || "#888", pl.accent || "#ccc");
  }

  // bandit: chunky rogue, hops between tiles
  const bh = b.hexes[st.bandit];
  const bc = P(bh.x, bh.y, T), bx = bc[0] - S * 0.42, by = bc[1] + S * 0.12;
  const bg = el("g", { class: "bandit" }, svg);
  drawBandit(bg, bx, by, S * 1.5);
  if (prev.bandit && (prev.bandit[0] !== bx || prev.bandit[1] !== by)) {
    bg.style.transform = `translate(${prev.bandit[0] - bx}px, ${prev.bandit[1] - by}px)`;
    requestAnimationFrame(() => requestAnimationFrame(() => {
      bg.style.transition = "transform .7s cubic-bezier(.34,1.56,.64,1)";
      bg.style.transform = "translate(0px, 0px)";
    }));
  }

  svg._prev = { pieces, bandit: [bx, by], rolls: st.rolls };

  // interactive targets
  const legal = new Set(opts.legal || []);
  if (opts.mode && legal.size) {
    const tg = el("g", { class: "targets" }, svg);
    const pick = id => e => { e.stopPropagation(); opts.onPick && opts.onPick(id); };
    if (opts.mode === "vertex") {
      for (const id of legal) {
        const [x, y] = P(V[id].x, V[id].y, T);
        el("circle", { cx: x, cy: y, r: S * 0.22, fill: "transparent" }, tg).addEventListener("click", pick(id));
        el("circle", { cx: x, cy: y, r: S * 0.12, class: "target" }, tg).addEventListener("click", pick(id));
      }
    } else if (opts.mode === "edge") {
      for (const id of legal) {
        const [a, c] = E[id].v;
        const p1 = P(V[a].x, V[a].y, T), p2 = P(V[c].x, V[c].y, T);
        const m = lerp(p1, p2, 0.18), n = lerp(p1, p2, 0.82);
        el("line", { x1: m[0], y1: m[1], x2: n[0], y2: n[1], stroke: "transparent", "stroke-width": S * 0.3 }, tg).addEventListener("click", pick(id));
        el("line", { x1: m[0], y1: m[1], x2: n[0], y2: n[1], class: "target edge" }, tg).addEventListener("click", pick(id));
      }
    } else if (opts.mode === "hex") {
      for (const id of legal) {
        const h = b.hexes[id];
        poly(tg, corners(h.x, h.y, 0.85, T), "", { class: "target hex" }).addEventListener("click", pick(id));
      }
    }
  }
}

function phaseText(st) {
  const cur = st.players[st.current];
  const name = cur ? cur.name : "";
  switch (st.phase) {
    case "lobby": return "Waiting for players…";
    case "setup": return `${name}: place a ${st.setup_need}`;
    case "roll": return `${name} to roll`;
    case "discard": {
      const who = Object.entries(st.pending_discards).map(([id, n]) => `${st.players[id].name} (${n})`);
      return `Rolled 7: discarding: ${who.join(", ")}`;
    }
    case "move_bandit": return `${name}: move the bandit`;
    case "main": return `${name}'s turn`;
    case "finished": return `${st.players[st.winner].name} wins!`;
  }
  return st.phase;
}

// dice as chunky SVG blocks
function diceSVG(d) {
  const PIPS = { 1: [[0, 0]], 2: [[-1, -1], [1, 1]], 3: [[-1, -1], [0, 0], [1, 1]], 4: [[-1, -1], [1, -1], [-1, 1], [1, 1]], 5: [[-1, -1], [1, -1], [0, 0], [-1, 1], [1, 1]], 6: [[-1, -1], [1, -1], [-1, 0], [1, 0], [-1, 1], [1, 1]] };
  const one = (v, x) => `<g transform="translate(${x},0)">
    <rect x="-34" y="-28" width="68" height="68" rx="14" fill="#c9c0b0"/>
    <rect x="-34" y="-34" width="68" height="68" rx="14" fill="#fffdf6"/>
    ${PIPS[v].map(([px, py]) => `<circle cx="${px * 17}" cy="${py * 17}" r="6.5" fill="${v === 1 ? "#d63a2f" : "#3d3a36"}"/>`).join("")}</g>`;
  return `<svg viewBox="-40 -40 180 86" width="190">${one(d[0], 0)}${one(d[1], 100)}</svg>`;
}
