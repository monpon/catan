// Shared SVG board renderer (host board + player clients).
// Low-poly, flat-shaded look: tiles are thick blocks seen from a tilted camera,
// props are faceted shapes lit from the upper left. All art is drawn here in code.

const RESOURCES = ["wood", "brick", "sheep", "wheat", "ore"];
const RES_ICON = { wood: "🌲", brick: "🧱", sheep: "🐑", wheat: "🌾", ore: "⛰️", desert: "🏜️", gold: "✨", paper: "📜", cloth: "🧶", coin: "🪙", any: "?" };
const RES_COLOR = { wood: "#3f9b4a", brick: "#c96f45", sheep: "#8fcf55", wheat: "#e9bb3a", ore: "#8a96a3", desert: "#e3cd8f", paper: "#cdb98f", cloth: "#b07cc6", coin: "#d1a530" };
const TRACK_COLOR = { science: "#3fae5a", trade: "#f2b705", politics: "#3d7bd9" };
const S = 60;          // pixels per hex-size unit
const T = 0.2;         // tile thickness (world units)
const NS = "http://www.w3.org/2000/svg";

const PAL = {  // colours the code still draws with (tiles, sea, sand, docks); everything else is in sprites/
  sea: "#43b8cc", ripple: "#8fe0ea",
  sand: "#f2dc9b",
  top: { wood: "#86c95c", brick: "#e0a066", sheep: "#a9de6c", wheat: "#f2cf5b", ore: "#a5adb6", desert: "#efd9a0", gold: "#c9a25a", fog: "#dfe7ee", lake: "#5ec4dd", oasis: "#efd9a0" },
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

function shadowBlob(g, x, y, rx) {
  el("ellipse", { cx: x, cy: y, rx, ry: rx * 0.38, fill: "rgba(0,0,0,.16)" }, g);
}

// ---------- sprites ----------
// All pictures live as SVG files in static/sprites/ (props, tribes, pieces, icons). The server bundles them into
// /sprites.svg; each file's (0,0) is where the thing stands, drawn at size 100.
const SPRITE_VB = {};
const SPRITES_READY = fetch("/sprites.svg").then(r => r.text()).then(text => {
  const holder = document.createElement("div");
  holder.style.cssText = "position:absolute;width:0;height:0;overflow:hidden";
  holder.innerHTML = text;
  document.body.prepend(holder);
  for (const g of holder.querySelectorAll("g[data-vb]")) SPRITE_VB[g.id.slice(4)] = g.dataset.vb.split(/[ ,]+/).map(Number);
});

// place a sprite: (x, y) = its ground point, size = px for one unit. o.flip mirrors it; o.main/o.accent recolour it.
function sprite(parent, name, x, y, size, o = {}) {
  const k = size / 100;
  const attrs = { href: "#spr-" + name, transform: `translate(${x.toFixed(1)} ${y.toFixed(1)}) scale(${(o.flip ? -k : k).toFixed(4)} ${k.toFixed(4)})` };
  if (o.main || o.accent) attrs.style = `--main:${o.main || "#888"};--accent:${o.accent || "#ccc"}`;
  return el("use", attrs, parent);
}

// standalone markup (HTML): a square <svg> around the sprite (o.frame = [x, y, side] in sprite units to crop)
function spriteSVG(name, size, o = {}) {
  const vb = SPRITE_VB[name];
  if (!vb) return `<svg viewBox="-24 -24 48 48" width="${size}" height="${size}"><text x="0" y="4" font-size="30" font-weight="900" text-anchor="middle" dominant-baseline="middle" fill="#6b5a3a">?</text></svg>`;
  const side = o.frame ? o.frame[2] : Math.max(vb[2], vb[3]);
  const x0 = o.frame ? o.frame[0] : vb[0] + vb[2] / 2 - side / 2, y0 = o.frame ? o.frame[1] : vb[1] + vb[3] / 2 - side / 2;
  const style = o.main || o.accent ? ` style="--main:${o.main || "#888"};--accent:${o.accent || "#ccc"}"` : "";
  return `<svg viewBox="${x0} ${y0} ${side} ${side}" width="${size}" height="${size}"><use href="#spr-${name}"${style}/></svg>`;
}

// a terrain prop entry -> sprite file name (palette/colour variants are separate files)
const propSprite = (kind, extra) => extra ? `${kind}-${extra}` : kind;

// ---------- tile variants ----------
// Each terrain has several looks. A variant gets a seeded random and returns
// { tint, ground: [{ c, pts } | { c, w, line }], props: [[kind, sx, sy, size, flip, extra]] } in screen-aligned tile
// units (sx right, sy down, before the tilt; the top face is a flat-top hex of radius ~0.94).
// Keep props clear of the middle, where the number token sits.
const blob = (cx, cy, rx, ry, r, n = 8) => Array.from({ length: n }, (_, k) => {
  const a = (k / n) * Math.PI * 2, j = 0.82 + r() * 0.32;
  return [cx + Math.cos(a) * rx * j, cy + Math.sin(a) * ry * j];
});
const band = (y0, y1, slope = 0) => [[-1.2, y0 - slope * 1.2], [1.2, y0 + slope * 1.2], [1.2, y1 + slope * 1.2], [-1.2, y1 - slope * 1.2]];
const stripes = (cols, from, to, n, slope) => Array.from({ length: n }, (_, i) => ({ c: cols[i % cols.length], pts: band(from + ((to - from) * i) / n, from + ((to - from) * (i + 1)) / n, slope) }));
const ring = (kind, n, rad, size, start = 0, extra) => Array.from({ length: n }, (_, i) => {
  const a = start + (i / n) * Math.PI * 2;
  return [kind, Math.cos(a) * rad, Math.sin(a) * rad * 0.86, size, i % 2 === 1, extra];
});

const VARIANTS = {
  wood: [
    r => ({ ground: [{ c: "#74bb52", pts: blob(-0.4, -0.3, 0.35, 0.25, r) }, { c: "#74bb52", pts: blob(0.45, 0.35, 0.3, 0.22, r) }],
      props: [["pine", -0.55, -0.42, 1], ["pine", 0, -0.62, 0.9], ["pine", 0.5, -0.45, 1.05], ["pine", -0.72, 0.05, 0.85], ["pine", 0.72, 0.02, 0.9], ["pine", -0.42, 0.5, 0.95], ["pine", 0.45, 0.52, 0.8], ["pine", -0.18, -0.38, 0.6]] }),
    r => ({ tint: 0.04, ground: [{ c: "#9bd46e", pts: blob(0.1, 0.5, 0.35, 0.2, r) }],
      props: [["tree", -0.5, -0.4, 1], ["tree", 0.3, -0.58, 0.95], ["tree", 0.66, -0.1, 0.85], ["tree", -0.7, 0.1, 0.9], ["tree", 0.5, 0.48, 1], ["bush", -0.35, 0.55, 1], ["bush", 0.08, 0.62, 0.8], ["flowers", -0.12, 0.6, 1, false, "yellow"], ["flowers", -0.55, 0.38, 0.9, false, "pink"]] }),
    r => ({ tint: -0.02, ground: [{ c: "#c9b24f", pts: blob(-0.3, 0.45, 0.4, 0.2, r) }, { c: "#d9a24a", pts: blob(0.45, -0.3, 0.3, 0.2, r) }],
      props: [["tree", -0.55, -0.38, 1, false, "autumn"], ["pine", 0.05, -0.62, 0.85, false, "darkpine"], ["tree", 0.52, -0.42, 1, false, "red"], ["tree", -0.72, 0.1, 0.85, false, "red"], ["tree", 0.72, 0.08, 0.9, false, "autumn"], ["pine", -0.4, 0.52, 0.9, false, "darkpine"], ["tree", 0.42, 0.52, 0.95, false, "lime"], ["bush", -0.05, 0.62, 0.8, false, "autumn"]] }),
    r => ({ ground: [{ c: "#c9b07a", pts: blob(-0.35, 0.3, 0.42, 0.32, r, 9) }, { c: "#d8c08a", w: 0.07, line: [[-0.35, 0.3], [0.1, 0.55], [0.6, 0.6]] }],
      props: [["hut", -0.5, 0.18, 1], ["logs", -0.1, 0.55, 0.9], ["stump", -0.65, 0.5, 1], ["stump", 0.3, 0.42, 1], ["stump", -0.2, 0.3, 0.8], ["pine", -0.45, -0.5, 1], ["pine", 0.05, -0.65, 0.9], ["pine", 0.5, -0.42, 1.05], ["pine", 0.75, 0.05, 0.85], ["pine", 0.55, 0.55, 0.8]] }),
  ],
  brick: [
    r => ({ ground: [{ c: "#c98250", pts: blob(-0.45, 0.35, 0.28, 0.18, r) }, { c: "#c98250", pts: blob(0.55, -0.1, 0.22, 0.15, r) }],
      props: [["mound", -0.5, -0.35, 1], ["kiln-smoke", 0.45, -0.42, 1], ["mound", 0.55, 0.38, 0.8], ["bricks", -0.5, 0.42, 1], ["bricks", -0.2, 0.62, 0.8]] }),
    r => ({ tint: -0.03, ground: stripes(["#d99060", "#e6a874", "#cf8456"], -0.9, 0.9, 6, 0.18),
      props: [["mesa", -0.48, -0.32, 1.05], ["mesa", 0.5, 0.42, 0.8], ["boulder", 0.55, -0.45, 1, false, "clay"], ["boulder", -0.62, 0.32, 0.8, false, "clay"], ["boulder", -0.25, 0.6, 0.6, false, "clay"]] }),
    r => ({ ground: [{ c: "#d9a877", pts: [[-0.8, -0.05], [-0.1, -0.05], [-0.1, 0.75], [-0.8, 0.75]] }],
      props: [["kiln-smoke", -0.55, -0.4, 1], ["kiln-smoke", 0.1, -0.62, 0.85], ["hut", 0.55, -0.3, 0.9, false, "cottage"], ["bricks", -0.6, 0.2, 0.9], ["bricks", -0.35, 0.3, 0.9], ["bricks", -0.6, 0.55, 0.9], ["bricks", -0.35, 0.65, 0.9], ["mound", 0.55, 0.45, 0.8]] }),
    r => ({ ground: [{ c: "#b86f42", pts: blob(0.0, -0.35, 0.6, 0.3, r, 9) }, { c: "#a8653c", w: 0.06, line: [[0.2, -0.2], [0.45, 0.25], [0.35, 0.75]] }],
      props: [["quarry", -0.3, -0.42, 1.1], ["cart", 0.42, 0.32, 1, false, "brick"], ["boulder", 0.62, -0.32, 0.9, false, "clay"], ["mound", -0.55, 0.4, 0.8], ["bricks", 0.1, 0.62, 0.8]] }),
  ],
  sheep: [
    r => ({ props: [["tuft", -0.6, -0.1, 1], ["tuft", 0.2, -0.6, 1], ["tuft", 0.62, 0.15, 1], ["tuft", -0.2, 0.62, 1], ["sheep", -0.42, -0.4, 1], ["sheep", 0.45, -0.32, 1, true], ["sheep", 0.5, 0.45, 0.9], ["sheep", -0.5, 0.38, 0.9, true], ["fence", -0.05, -0.62, 0.9, true]] }),
    r => ({ tint: 0.05, ground: [{ c: "#c2ea8a", pts: blob(-0.4, -0.25, 0.32, 0.22, r) }, { c: "#c2ea8a", pts: blob(0.4, 0.4, 0.3, 0.2, r) }],
      props: [["bush", -0.62, 0.05, 1], ["bush", 0.65, -0.05, 0.9], ["flowers", -0.4, -0.3, 1.1, false, "pink"], ["flowers", 0.3, -0.55, 1, false, "yellow"], ["flowers", 0.35, 0.4, 1, false, "white"], ["flowers", -0.25, 0.55, 1, false, "lilac"], ["sheep", -0.5, -0.5, 0.9, true], ["sheep", 0.55, 0.5, 1], ["sheep", -0.55, 0.45, 0.85]] }),
    r => ({ ground: [{ c: "#e8d9a4", w: 0.07, line: [[-0.85, 0.3], [-0.3, 0.45], [0.2, 0.25], [0.5, -0.2]] }],
      props: [["hut", 0.5, -0.32, 0.95, false, "cottage"], ["fence", -0.45, -0.5, 1], ["fence", -0.05, -0.62, 1, true], ["sheep", -0.55, -0.25, 0.95], ["sheep", -0.25, -0.42, 0.9, true], ["sheep", 0.55, 0.5, 1, true], ["sheep", -0.1, 0.62, 0.85], ["tree", 0.75, 0.15, 0.8], ["tuft", -0.65, 0.45, 1]] }),
    r => ({ ground: [{ c: "#96cf5f", pts: blob(-0.45, -0.2, 0.4, 0.3, r) }, { c: "#b8e67c", pts: blob(-0.5, -0.28, 0.25, 0.16, r) }, { c: "#96cf5f", pts: blob(0.45, 0.35, 0.38, 0.28, r) }, { c: "#b8e67c", pts: blob(0.42, 0.28, 0.22, 0.14, r) }],
      props: [["tree", 0.5, -0.45, 0.95], ["tree", -0.6, 0.45, 0.85], ["sheep", -0.45, -0.3, 1], ["sheep", 0.4, 0.3, 1, true], ["sheep", 0.7, 0.02, 0.85], ["sheep", -0.15, -0.6, 0.8, true], ["tuft", 0.1, 0.62, 1]] }),
  ],
  wheat: [
    r => ({ ground: stripes(["#f7dc74", "#e6b93c"], -0.9, 0.9, 8, 0.3),
      props: [["sheaf", -0.6, -0.32, 1], ["sheaf", -0.46, -0.45, 1], ["sheaf", -0.32, -0.58, 1], ["sheaf", 0.62, 0.02, 1], ["sheaf", 0.6, 0.22, 1], ["sheaf", 0.48, 0.4, 1], ["haystack", 0.4, -0.5, 1], ["haystack", -0.5, 0.42, 0.85]] }),
    r => ({ ground: stripes(["#f3d35f", "#d8c35c", "#e6b93c"], -0.1, 0.9, 5, -0.2),
      props: [["windmill", -0.42, -0.25, 1.15], ["haystack", 0.5, -0.42, 0.9], ["sheaf", 0.65, 0.1, 1], ["sheaf", 0.5, 0.3, 1], ["sheaf", -0.6, 0.4, 1], ["sheaf", -0.42, 0.55, 1], ["sheaf", 0.2, 0.62, 0.9]] }),
    r => ({ ground: [...stripes(["#f7dc74", "#e2b23a"], 0.0, 0.9, 4, 0), { c: "#c9b07a", pts: blob(0.45, -0.35, 0.38, 0.28, r) }],
      props: [["hut", 0.45, -0.38, 1.05, false, "barn"], ["haystack", -0.5, -0.4, 0.9], ["haystack", -0.2, -0.55, 0.75], ["fence", 0.62, 0.05, 0.9], ["scarecrow", -0.45, 0.45, 1], ["sheaf", 0.3, 0.55, 1], ["sheaf", 0.5, 0.45, 1]] }),
    r => ({ tint: 0.05, ground: [{ c: "#f3e3a0", pts: blob(0, 0.3, 0.75, 0.45, r, 10) }, ...stripes(["#e6b93c", "#f3d35f"], -0.9, -0.3, 3, 0.15)],
      props: [["haystack", -0.6, 0.15, 1], ["haystack", 0.6, 0.12, 0.95], ["haystack", -0.3, 0.55, 0.9], ["haystack", 0.35, 0.55, 0.85], ["cart", 0.0, 0.7, 0.9, false, "gold"], ["sheaf", -0.5, -0.5, 1], ["sheaf", 0.3, -0.6, 1], ["sheaf", 0.55, -0.45, 1]] }),
  ],
  ore: [
    r => ({ props: [["mountain", -0.42, -0.25, 1.15], ["mountain", 0.38, -0.38, 0.9], ["mountain", 0.6, 0.38, 0.6], ["mountain", -0.6, 0.4, 0.55], ["boulder", 0.05, 0.62, 0.8]] }),
    r => ({ ground: [{ c: "#959ea8", pts: blob(-0.3, -0.2, 0.45, 0.32, r) }, { c: "#8a6a4a", w: 0.05, line: [[-0.45, 0.0], [-0.2, 0.4], [0.3, 0.55], [0.75, 0.45]] }],
      props: [["mountain", 0.45, -0.45, 0.85], ["mine", -0.38, -0.12, 1.1], ["cart", 0.3, 0.52, 1], ["boulder", 0.65, 0.15, 0.9], ["boulder", -0.62, 0.45, 0.8], ["boulder", -0.1, 0.68, 0.6]] }),
    r => ({ tint: -0.04, ground: [{ c: "#8f98a2", pts: blob(0.35, 0.35, 0.4, 0.28, r) }],
      props: [["mountain", -0.45, -0.3, 1], ["mountain", 0.4, -0.45, 0.8], ["crystals", 0.45, 0.35, 1.1], ["crystals", -0.55, 0.4, 0.85], ["crystals", 0.72, -0.05, 0.7], ["boulder", -0.1, 0.62, 0.8]] }),
    r => ({ tint: 0.12, ground: [{ c: "#e9eff4", pts: blob(-0.2, -0.3, 0.6, 0.35, r) }],
      props: [["mountain", -0.1, -0.32, 1.35], ["pine", 0.62, 0.0, 0.8, false, "frost"], ["pine", 0.45, 0.45, 0.85, false, "frost"], ["pine", -0.55, 0.42, 0.8, false, "frost"], ["pine", -0.7, 0.05, 0.75, false, "frost"], ["boulder", 0.1, 0.65, 0.7]] }),
  ],
  desert: [
    r => ({ props: [["dune", -0.4, -0.38, 1.1], ["dune", 0.45, 0.4, 0.9], ["cactus", 0.42, -0.38, 1], ["cactus", -0.5, 0.35, 0.8], ["tumbleweed", -0.1, 0.62, 1]] }),
    r => ({ ground: [{ c: "#cdb178", w: 0.025, line: [[-0.7, 0.3], [-0.4, 0.45], [-0.3, 0.7]] }, { c: "#cdb178", w: 0.025, line: [[0.3, -0.6], [0.5, -0.35], [0.8, -0.3]] }, { c: "#cdb178", w: 0.025, line: [[0.4, 0.5], [0.65, 0.35]] }],
      props: [["mesa", -0.45, -0.3, 1, false, "sandrock"], ["cactus", 0.5, -0.45, 0.9], ["skull", 0.35, 0.45, 1.2], ["cactus", -0.55, 0.45, 0.75], ["boulder", 0.7, 0.1, 0.8, false, "sandstone"]] }),
    r => ({ ground: [{ c: "#e6cc8e", pts: [[-0.7, -0.6], [0.1, -0.6], [0.1, -0.1], [-0.7, -0.1]] }],
      props: [["pillar", -0.6, -0.5, 1], ["pillar-broken", -0.1, -0.55, 1], ["pillar-broken", -0.62, -0.15, 1], ["fallen-column", 0.45, 0.4, 1], ["dune", 0.5, -0.35, 0.9], ["dune", -0.45, 0.5, 0.8], ["cactus", 0.72, 0.05, 0.7]] }),
  ],
  gold: [
    r => ({ props: [["mountain", -0.45, -0.3, 0.8], ["nuggets", 0.4, -0.38, 1.1], ["nuggets", -0.5, 0.38, 1], ["nuggets", 0.52, 0.35, 0.9], ["sparkle", 0.22, -0.68, 1], ["sparkle", -0.7, 0.0, 0.9], ["sparkle", 0.72, 0.02, 1]] }),
    r => ({ ground: [{ c: "#5ec4dd", w: 0.12, line: [[-0.9, -0.2], [-0.4, 0.05], [0.1, 0.55], [0.6, 0.7]] }],
      props: [["mine", 0.4, -0.35, 1], ["stream", -0.45, 0.2, 1], ["cart", 0.6, 0.35, 0.9, false, "gold"], ["nuggets", -0.55, -0.4, 0.9], ["sparkle", -0.3, -0.6, 1], ["sparkle", 0.25, 0.65, 0.9]] }),
  ],
  lake: [r => ({ props: [["reeds", -0.3, -0.55, 1], ["reeds", 0.42, 0.5, 0.9], ["reeds", -0.5, 0.4, 0.8], ["wave", 0.45, -0.3, 1], ["wave", -0.2, -0.15, 1]] })],
  oasis: [r => ({ props: [["pond", -0.05, 0.0, 1.3], ["palm", -0.35, -0.45, 1.1], ["palm", 0.42, -0.45, 1], ["palm", -0.45, 0.5, 0.9], ["dune", 0.45, 0.45, 0.8]] })],
  fog: [r => ({ props: [["cloud", -0.35, -0.35, 1.2], ["cloud", 0.25, -0.4, 1], ["cloud", -0.4, 0.1, 1.1], ["cloud", 0.45, 0.55, 0.8]] })],
};

// pick a variant per hex: seeded by its id, nudged so same-terrain neighbours look different
function pickVariants(hexes) {
  const out = new Map(), done = [];
  for (const h of hexes.slice().sort((a, b) => a.id - b.id)) {
    const n = (VARIANTS[h.resource] || []).length || 1;
    let v = (Math.imul(h.id + 7, 2654435761) >>> 16) % n;
    const taken = new Set(done.filter(o => o.resource === h.resource && Math.hypot(o.x - h.x, o.y - h.y) < 1.9).map(o => out.get(o.id)));
    for (let k = 0; k < n && taken.has(v); k++) v = (v + 1) % n;
    out.set(h.id, v); done.push(h);
  }
  return out;
}

let clipSeq = 0;  // unique ids for per-tile clip paths

// small icon for a resource (ports, hand cards) as HTML
function resIcon(res, size = 34) { return spriteSVG("res-" + res, size, { frame: [-66.7, -66.7, 133.3] }); }

// a tribe's settlement/city as HTML (pickers, player lists)
function tribeIcon(tribe, col, acc, size = 44, type = "settlement") {
  return spriteSVG(`${tribe}-${type}`, size, { frame: type === "city" ? [-30, -48, 60] : [-23.4, -37.5, 46.9] });
}

// ---------- board ----------
// opts: { mode: "vertex"|"edge"|"hex"|null, legal: [ids], onPick(id), tilt, rotate, noGlow }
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
  // when the tiles change (reshuffle, new size, fog revealed...) the old tiles fly to their new spots
  const sig = b.hexes.map(h => `${h.resource}:${h.number}@${h.x},${h.y}`).join("|") + `/${rot}/${tilt}`;
  const morph = !!prev.sig && prev.sig !== sig;
  const oldTiles = svg._tileNodes || [], oldTokens = svg._tokenNodes || [];
  const oldVB = svg.getAttribute("viewBox");
  const newTiles = [], newTokens = [], fadeIns = [];

  svg.innerHTML = "";
  // viewBox from projected extents (ports reach furthest out); extra headroom for props
  const xs = [], ys = [];
  const isSea = h => h.resource === "sea";
  const hasSea = b.hexes.some(isSea);
  // with open sea, frame the land (plus a strip of water) rather than the whole ocean
  for (const h of b.hexes) {
    if (isSea(h)) continue;
    for (const p of corners(h.x, h.y, 1, T)) { xs.push(p[0]); ys.push(p[1]); }
  }
  for (const p of b.ports) { const q = P(p.x, p.y); xs.push(q[0]); ys.push(q[1]); }
  for (const sh of st.ships || []) { const [i, j] = E[sh.edge].v; const q = P((V[i].x + V[j].x) / 2, (V[i].y + V[j].y) / 2); xs.push(q[0]); ys.push(q[1]); }
  let pad = S * (hasSea ? 0.9 : 0.55);
  if (opts.focus && opts.focus.length) {  // zoom to the spots that matter (phones on big maps)
    xs.length = ys.length = 0;
    for (const [x, y] of opts.focus) { const q = P(x, y, T); xs.push(q[0]); ys.push(q[1]); }
    pad = S * 1.3;
  }
  let minx = Math.min(...xs) - pad, maxx = Math.max(...xs) + pad, miny = Math.min(...ys) - pad * 1.4, maxy = Math.max(...ys) + pad;
  if (opts.focus && opts.focus.length) {  // keep a phone-friendly shape and a sensible minimum zoom
    const aspect = opts.aspect || 1.15, minW = S * 7;
    let w = Math.max(maxx - minx, minW), h = maxy - miny;
    if (w / h > aspect) h = w / aspect; else w = h * aspect;
    const cx = (minx + maxx) / 2, cy = (miny + maxy) / 2;
    minx = cx - w / 2; maxx = cx + w / 2; miny = cy - h / 2; maxy = cy + h / 2;
  }
  svg.setAttribute("viewBox", `${minx} ${miny} ${maxx - minx} ${maxy - miny}`);
  if (svg._vbAnim) cancelAnimationFrame(svg._vbAnim);
  let topY = miny - S * 2;  // new tiles drop in from above the view
  if (morph && oldVB) {  // zoom the camera from the old framing to the new one
    const from = oldVB.split(" ").map(Number), to = [minx, miny, maxx - minx, maxy - miny];
    topY = Math.min(topY, from[1] - S * 2);
    if (from.some((v, i) => Math.abs(v - to[i]) > 0.5)) {
      const t0 = performance.now(), dur = 1100;
      const step = now => {
        const k = Math.min(1, (now - t0) / dur), e = k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
        svg.setAttribute("viewBox", from.map((v, i) => v + (to[i] - v) * e).join(" "));
        if (k < 1) svg._vbAnim = requestAnimationFrame(step);
      };
      svg.setAttribute("viewBox", from.join(" "));
      svg._vbAnim = requestAnimationFrame(step);
    }
  }

  // sea + ripples
  el("rect", { x: minx - 1500, y: miny - 1500, width: maxx - minx + 3000, height: maxy - miny + 3000, fill: PAL.sea }, svg);
  const rip = el("g", { class: "ripples" }, svg);
  const rr = rand(7);
  for (let i = 0; i < 26; i++) {
    const x = minx + rr() * (maxx - minx), y = miny + rr() * (maxy - miny), w = 14 + rr() * 26;
    poly(rip, [[x, y], [x + w, y - 3], [x + w * 1.4, y], [x + w * 0.4, y + 3]], PAL.ripple, { opacity: 0.55 });
  }

  // faint lattice on open water so sea edges (ship lanes) are readable
  if (hasSea) {
    const lat = el("g", { class: "lattice" }, svg);
    for (const h of b.hexes) if (isSea(h)) poly(lat, corners(h.x, h.y, 0.96, 0), "rgba(255,255,255,.05)", { stroke: PAL.ripple, "stroke-width": 1.5, "stroke-opacity": 0.4 });
  }

  // sand base under the island (gaps between tiles show sand)
  const base = el("g", {}, svg);
  fadeIns.push(base);
  const landHexes = b.hexes.filter(h => !isSea(h));
  for (const h of landHexes) {
    const top = corners(h.x, h.y, 1.1, 0), bot = corners(h.x, h.y, 1.1, -0.14);
    for (const { i, j, f } of FACES) poly(base, [top[i], top[j], bot[j], bot[i]], shade(PAL.sand, f));
  }
  for (const h of landHexes) poly(base, corners(h.x, h.y, 1.1, 0), PAL.sand);

  // docks to harbors
  const docks = el("g", {}, svg);
  fadeIns.push(docks);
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
  const glowNum = !opts.noGlow && st.rolls !== prev.rolls && total !== 7 ? total : null;
  const tiles = el("g", {}, svg);
  const order = landHexes.slice().sort((p, q) => depth(p.x, p.y) - depth(q.x, q.y));
  const variantOf = pickVariants(landHexes);
  const W = (sx, sy) => [sx * cr + sy * sr, -sx * sr + sy * cr];  // screen-aligned tile offset -> world offset
  for (const h of order) {
    const cls = "tile" + (h.id === st.bandit ? " robbed" : glowNum && h.number === glowNum ? " produce" : "");
    const g = el("g", { class: cls }, tiles);
    const [tcx, tcy] = P(h.x, h.y, T);
    const vs = VARIANTS[h.resource], vi = variantOf.get(h.id) || 0;
    newTiles.push({ node: g, key: h.resource, sub: vi, x: tcx, y: tcy });
    const r = rand(h.id + 1), spec = vs ? vs[vi % vs.length](r) : { props: [] };
    const topColor = shade(PAL.top[h.resource] || PAL.top.desert, spec.tint || 0);
    const top = corners(h.x, h.y, 0.94, T), bot = corners(h.x, h.y, 0.94, 0);
    for (const { i, j, f } of FACES) poly(g, [top[i], top[j], bot[j], bot[i]], shade(topColor, f - 0.06));
    poly(g, top, topColor);
    poly(g, top, "none", { stroke: shade(topColor, 0.25), "stroke-width": 1.5, "stroke-opacity": 0.6 });
    const at = (sx, sy) => { const [wx, wy] = W(sx, sy); return P(h.x + wx, h.y + wy, T); };
    if (spec.ground && spec.ground.length) {  // ground detail, clipped to the tile's top face
      const id = `tclip${++clipSeq}`;
      poly(el("clipPath", { id }, g), corners(h.x, h.y, 0.9, T), "#000");
      const gg = el("g", { "clip-path": `url(#${id})` }, g);
      for (const gr of spec.ground) {
        if (gr.line) el("polyline", { points: pts(gr.line.map(q => at(...q))), fill: "none", stroke: gr.c, "stroke-width": gr.w * S, "stroke-linecap": "round", "stroke-linejoin": "round" }, gg);
        else poly(gg, gr.pts.map(q => at(...q)), gr.c);
      }
    }
    const props = spec.props.map(([kind, sx, sy, sz, flip, extra]) => {
      const jx = (r() - 0.5) * 0.06, jy = (r() - 0.5) * 0.06;
      return { kind, p: at(sx + jx, sy + jy), sz: sz * (0.92 + r() * 0.16), flip, extra };
    }).sort((p, q) => p.p[1] - q.p[1]);
    for (const pr of props) sprite(g, propSprite(pr.kind, pr.extra), pr.p[0], pr.p[1], S * 0.62 * pr.sz, { flip: pr.flip });
  }

  // rivers: a blue band along their edges
  for (const river of st.rivers || []) {
    const g = el("g", { class: "river" }, svg);
    fadeIns.push(g);
    for (const [w, c] of [[0.2, "#2f9cc4"], [0.12, "#6fd0ee"]]) {
      for (const e of river) {
        const [i, j] = E[e].v, p1 = P(V[i].x, V[i].y, T), p2 = P(V[j].x, V[j].y, T);
        el("line", { x1: p1[0], y1: p1[1], x2: p2[0], y2: p2[1], stroke: c, "stroke-width": S * w, "stroke-linecap": "round" }, g);
      }
    }
  }

  // fishing shoals off the coast
  for (const sh of st.shoals || []) {
    const g = el("g", {}, svg), [x, y] = P(sh.x, sh.y, 0);
    fadeIns.push(g);
    for (const vid of sh.vertices) {
      const a = P(V[vid].x, V[vid].y, 0);
      el("line", { x1: a[0], y1: a[1], x2: x, y2: y, stroke: "#bff0fa", "stroke-width": 3, "stroke-dasharray": "4 5", opacity: 0.8 }, g);
    }
    el("circle", { cx: x, cy: y + 3, r: S * 0.27, fill: "#2e8fae" }, g);
    el("circle", { cx: x, cy: y, r: S * 0.27, fill: "#d8f4fb" }, g);
    sprite(g, "fish", x - S * 0.02, y - S * 0.07, S * 0.26);
    const hot = sh.number === 6 || sh.number === 8;
    el("text", { x, y: y + S * 0.14, "font-size": S * 0.16, "font-weight": 900, "text-anchor": "middle", "dominant-baseline": "middle", fill: hot ? "#d63a2f" : "#1f5f73" }, g, sh.number);
  }

  // harbor markers
  for (const p of b.ports) {
    const g = el("g", {}, svg), [x, y] = P(p.x, p.y, 0);
    fadeIns.push(g);
    el("ellipse", { cx: x, cy: y + 6, rx: S * 0.3, ry: S * 0.3 * 0.5, fill: "rgba(0,0,0,.18)" }, g);
    el("circle", { cx: x, cy: y + 3, r: S * 0.28, fill: "#d9c79c" }, g);
    el("circle", { cx: x, cy: y, r: S * 0.28, fill: "#fff8e6" }, g);
    if (SPRITE_VB["res-" + p.type]) sprite(g, "res-" + p.type, x, y - S * 0.07, S * 0.17);
    else el("text", { x, y: y - S * 0.05, "font-size": S * 0.17, "font-weight": 900, "text-anchor": "middle", "dominant-baseline": "middle", fill: "#6b5a3a" }, g, "?");
    el("text", { x, y: y + S * 0.17, "font-size": S * 0.14, "font-weight": 900, "text-anchor": "middle", "dominant-baseline": "middle", fill: "#6b5a3a" }, g, `${p.ratio}:1`);
  }

  // number tokens (own pass so props never cover them)
  for (const h of b.hexes) {
    if (h.resource === "lake" && st.lake_numbers) {  // the lake pays fish on several numbers
      const [x, y] = P(h.x, h.y, T), g = el("g", { class: "token" }, svg);
      newTokens.push({ node: g, key: "lake", x, y });
      el("rect", { x: x - S * 0.42, y: y - S * 0.13 + 3, width: S * 0.84, height: S * 0.26, rx: S * 0.13, fill: "#2e8fae" }, g);
      el("rect", { x: x - S * 0.42, y: y - S * 0.13, width: S * 0.84, height: S * 0.26, rx: S * 0.13, fill: "#d8f4fb" }, g);
      el("text", { x, y, "font-size": S * 0.15, "font-weight": 900, "text-anchor": "middle", "dominant-baseline": "middle", fill: "#1f5f73" }, g, st.lake_numbers.join(" · "));
      continue;
    }
    if (!h.number) continue;
    const [x, y0] = P(h.x, h.y, T), y = y0 + S * 0.03, hot = h.number === 6 || h.number === 8, ink = hot ? "#d63a2f" : "#3d3a36";
    const g = el("g", { class: "token" }, svg);
    newTokens.push({ node: g, key: "n" + h.number, x, y });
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

  // camels walk the caravan trail
  for (const e of st.camels || []) {
    const [ia, ic] = E[e].v;
    const [x, y] = P((V[ia].x + V[ic].x) / 2, (V[ia].y + V[ic].y) / 2, T);
    const key = "c" + e;
    pieces.add(key);
    const g = el("g", { class: !prev.pieces || prev.pieces.has(key) ? "" : "pop" }, svg);
    const pa = P(V[ia].x, V[ia].y), pc = P(V[ic].x, V[ic].y);
    sprite(g, "camel", x, y + S * 0.08, S * 0.55, { flip: (pa[0] - pc[0]) * (pa[1] - pc[1]) > 0 });
  }

  // ships ride the water at the middle of their edge
  const ships = (st.ships || []).slice().sort((p, q) => {
    const my = r => { const [i, j] = E[r.edge].v; return depth(V[i].x + V[j].x, V[i].y + V[j].y); };
    return my(p) - my(q);
  });
  for (const sh of ships) {
    const [ia, ic] = E[sh.edge].v;
    const [x, y] = P((V[ia].x + V[ic].x) / 2, (V[ia].y + V[ic].y) / 2, 0.02);
    const pa = P(V[ia].x, V[ia].y), pc = P(V[ic].x, V[ic].y);
    const key = "s" + sh.edge;
    pieces.add(key);
    const pl = st.players[sh.owner] || {};
    const g = el("g", { class: !prev.pieces || prev.pieces.has(key) ? "" : "pop" }, svg);
    sprite(g, "ship", x, y + S * 0.08, S * 0.62, { main: pl.color, accent: pl.accent, flip: (pa[0] - pc[0]) * (pa[1] - pc[1]) > 0 });
  }

  // merchant tent
  if (st.merchant) {
    const h = b.hexes[st.merchant.hex], [x, y] = P(h.x + 0.42, h.y + 0.1, T);
    sprite(el("g", {}, svg), "merchant", x, y, S, { main: colorOf(st.merchant.owner) });
  }

  // buildings and knights, back to front
  const walls = new Set(st.walls || []);
  const metro = Object.fromEntries((st.metropolis || []).map(m => [m.vertex, m.track]));
  const standing = st.buildings.map(bd => ({ ...bd, kind: "b" })).concat((st.knights || []).map(k => ({ ...k, kind: "k" })));
  standing.sort((p, q) => depth(V[p.vertex].x, V[p.vertex].y) - depth(V[q.vertex].x, V[q.vertex].y));
  for (const bd of standing) {
    const v = V[bd.vertex], [x, y] = P(v.x, v.y, T), pl = st.players[bd.owner] || {};
    const key = bd.kind === "k" ? "k" + bd.vertex + bd.level : "b" + bd.vertex + bd.type;
    pieces.add(key);
    const g = el("g", { class: !prev.pieces || prev.pieces.has(key) ? "" : "pop" }, svg);
    if (bd.kind === "k") { sprite(g, `knight-${bd.level}${bd.active ? "" : "-idle"}`, x, y, S, { main: pl.color, accent: pl.accent }); continue; }
    if (walls.has(bd.vertex)) sprite(g, "wall", x, y, S);
    sprite(g, `${SPRITE_VB[`${pl.tribe}-${bd.type}`] ? pl.tribe : "tide"}-${bd.type}`, x, y, S);
    if (metro[bd.vertex]) sprite(g, "banner", x + S * 0.12, y - S * 0.35, S, { main: TRACK_COLOR[metro[bd.vertex]] });
  }

  // pirate lairs
  for (const lair of st.lairs || []) {
    if (lair.cleared) continue;
    const h = b.hexes[lair.hex], [x, y] = P(h.x, h.y, 0);
    const g = el("g", {}, svg), ly = y + S * 0.15, s = S * 1.1;
    sprite(g, "lair", x, ly, s);
    el("text", { x: x + s * 0.12, y: ly - s * 0.86, "font-size": s * 0.13, "font-weight": 900, "text-anchor": "middle", "dominant-baseline": "middle", fill: "#ffd95a" }, g, lair.strength - lair.crews);
  }
  // vessels: big sailing ships moored at a corner, nudged out onto the water
  for (const vs of st.vessels || []) {
    const v = V[vs.at], seaHexes = b.hexes.filter(h => h.resource === "sea" && Math.hypot(h.x - v.x, h.y - v.y) < 1.1);
    let wx = v.x, wy = v.y;
    if (seaHexes.length) { const cx = seaHexes.reduce((a, h) => a + h.x, 0) / seaHexes.length, cy = seaHexes.reduce((a, h) => a + h.y, 0) / seaHexes.length; wx = v.x + (cx - v.x) * 0.45; wy = v.y + (cy - v.y) * 0.45; }
    const [x, y] = P(wx, wy, 0), pl = st.players[vs.owner] || {};
    const g = el("g", { class: "bandit" }, svg);
    sprite(g, "ship", x, y + S * 0.1, S * 0.85, { main: pl.color, accent: pl.accent });
    vs.cargo.forEach((c, i) => sprite(g, c === "settler" ? "cargo-settler" : "cargo-crew", x - S * 0.14 + i * S * 0.2, y - S * 0.06, S));
  }

  // pieces that hop between hexes animate from where they were (FLIP)
  const hop = (g, from, x, y) => {
    if (!from || (from[0] === x && from[1] === y)) return;
    g.style.transform = `translate(${from[0] - x}px, ${from[1] - y}px)`;
    requestAnimationFrame(() => requestAnimationFrame(() => {
      g.style.transition = "transform .7s cubic-bezier(.34,1.56,.64,1)";
      g.style.transform = "translate(0px, 0px)";
    }));
  };
  // bandit: chunky rogue
  let banditAt = null, pirateAt = null;
  if (st.bandit !== null && st.bandit !== undefined) {
    const bh = b.hexes[st.bandit];
    const bc = P(bh.x, bh.y, T), bx = bc[0] - S * 0.42, by = bc[1] + S * 0.12;
    const bg = el("g", { class: "bandit" }, svg);
    sprite(bg, "bandit", bx, by, S * 1.5);
    hop(bg, prev.bandit, bx, by);
    banditAt = [bx, by];
  }
  // pirate: a dark-sailed ship in the middle of its sea hex
  if (st.pirate !== null && st.pirate !== undefined) {
    const ph = b.hexes[st.pirate];
    const [px, py] = P(ph.x, ph.y, 0);
    const pg = el("g", { class: "bandit" }, svg);
    sprite(pg, "pirate-ship", px, py + S * 0.2, S * 1.05);
    hop(pg, prev.pirate, px, py);
    pirateAt = [px, py];
  }

  svg._prev = { pieces, bandit: banditAt, pirate: pirateAt, rolls: st.rolls, sig };
  svg._tileNodes = newTiles;
  svg._tokenNodes = newTokens;
  if (morph) {
    flyPieces(newTiles, oldTiles, tiles, topY, 0);
    flyPieces(newTokens, oldTokens, tiles, topY, 350, true);  // tokens land after their tiles
    for (const g of fadeIns) g.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 700, delay: 700, fill: "backwards" });
  }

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
        poly(tg, corners(h.x, h.y, 0.85, isSea(h) ? 0 : T), "", { class: "target hex" }).addEventListener("click", pick(id));
      }
    }
  }
}

// FLIP for a set of pieces: each new piece starts where its best old match was (same terrain / number,
// nearest first) and glides home; unmatched new pieces drop from above, unmatched old ones fly away.
function flyPieces(fresh, old, ghostParent, topY, baseDelay, onTop = false) {
  const used = new Set(), match = new Map();
  const near = (n, o) => Math.hypot(o.x - n.x, o.y - n.y);
  fresh.forEach((n, i) => {  // pieces that didn't change stay put
    const j = old.findIndex((o, j) => !used.has(j) && o.key === n.key && near(n, o) < 1);
    if (j >= 0) { used.add(j); match.set(i, j); }
  });
  for (const sameSub of [true, false]) fresh.forEach((n, i) => {  // same look first, then same terrain
    if (match.has(i)) return;
    let best = -1, bd = Infinity;
    old.forEach((o, j) => { if (!used.has(j) && o.key === n.key && (!sameSub || o.sub === n.sub) && near(n, o) < bd) { bd = near(n, o); best = j; } });
    if (best >= 0) { used.add(best); match.set(i, best); }
  });
  const ease = "cubic-bezier(.45,0,.2,1)";
  fresh.forEach((n, i) => {
    if (match.has(i)) {
      const o = old[match.get(i)], dx = o.x - n.x, dy = o.y - n.y;
      if (Math.abs(dx) + Math.abs(dy) < 1) return;
      n.node.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "translate(0px, 0px)" }],
        { duration: 900, delay: baseDelay + Math.random() * 200, easing: ease, fill: "backwards" });
    } else {
      n.node.animate([{ transform: `translate(0px, ${topY - n.y}px)`, opacity: 0 }, { opacity: 1, offset: 0.3 }, { transform: "translate(0px, 0px)", opacity: 1 }],
        { duration: 900, delay: baseDelay + 350 + Math.random() * 450, easing: "cubic-bezier(.3,.7,.4,1.15)", fill: "backwards" });
    }
  });
  old.forEach((o, j) => {
    if (used.has(j)) return;
    o.node.style.pointerEvents = "none";
    if (onTop) ghostParent.appendChild(o.node); else ghostParent.insertBefore(o.node, ghostParent.firstChild);
    o.node.animate([{ transform: "translate(0px, 0px)", opacity: 1 }, { transform: `translate(0px, ${topY - o.y}px)`, opacity: 0 }],
      { duration: 700, delay: Math.random() * 150, easing: "ease-in", fill: "forwards" }).onfinish = () => o.node.remove();
  });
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
    case "move_bandit": return `${name}: move the ${st.pirate !== null && st.pirate !== undefined ? "bandit or pirate" : "bandit"}`;
    case "camel_vote": return `Caravan vote: ${st.players.filter(p => !(st.camel_vote || { bids_in: [] }).bids_in.includes(p.id)).map(p => p.name).join(", ")} still bidding`;
    case "camel_place": return `${(st.players[st.camel_placer] || {}).name} leads the caravan`;
    case "pick": return `Aqueduct: ${Object.keys(st.picks_pending || {}).map(id => st.players[id].name).join(", ")} choosing`;
    case "gold": return `Gold strike: ${Object.keys(st.gold_pending || {}).map(id => st.players[id].name).join(", ")} choosing`;
    case "main": return `${name}'s turn`;
    case "special_build": return `Between-turn builds: ${(st.players[st.builder] || {}).name}'s window`;
    case "finished": return `${st.players[st.winner].name} wins!`;
  }
  return st.phase;
}

// the raiders' event die face
function eventDieSVG(face, size = 70) {
  const col = face === "ship" ? "#3d3a36" : TRACK_COLOR[face];
  const icon = face === "ship" ? "⛵" : "🏛️";
  return `<svg viewBox="-40 -40 80 86" width="${size}"><rect x="-34" y="-28" width="68" height="68" rx="14" fill="${shade(col, -0.3)}"/>
    <rect x="-34" y="-34" width="68" height="68" rx="14" fill="${col}"/><text x="0" y="4" font-size="34" text-anchor="middle" dominant-baseline="middle">${icon}</text></svg>`;
}

// dice as chunky SVG blocks (with the raiders the second die is red)
function diceSVG(d, redSecond = false) {
  const PIPS = { 1: [[0, 0]], 2: [[-1, -1], [1, 1]], 3: [[-1, -1], [0, 0], [1, 1]], 4: [[-1, -1], [1, -1], [-1, 1], [1, 1]], 5: [[-1, -1], [1, -1], [0, 0], [-1, 1], [1, 1]], 6: [[-1, -1], [1, -1], [-1, 0], [1, 0], [-1, 1], [1, 1]] };
  const one = (v, x, face = "#fffdf6", pip = null) => `<g transform="translate(${x},0)">
    <rect x="-34" y="-28" width="68" height="68" rx="14" fill="${shade(face, -0.22)}"/>
    <rect x="-34" y="-34" width="68" height="68" rx="14" fill="${face}"/>
    ${PIPS[v].map(([px, py]) => `<circle cx="${px * 17}" cy="${py * 17}" r="6.5" fill="${pip || (v === 1 ? "#d63a2f" : "#3d3a36")}"/>`).join("")}</g>`;
  return redSecond
    ? `<svg viewBox="-40 -40 180 86" width="190">${one(d[0], 0, "#ffd95a", "#3d3a36")}${one(d[1], 100, "#d63a2f", "#fffdf6")}</svg>`
    : `<svg viewBox="-40 -40 180 86" width="190">${one(d[0], 0)}${one(d[1], 100)}</svg>`;
}
