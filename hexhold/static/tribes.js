// Tribe structures + the bandit character, in the same low-poly flat-shaded style.
// Depends on render.js helpers: el, poly, shade, lerp, box, pyramidRoof, shadowBlob.

const TAU = Math.PI * 2;

// ---------- extra low-poly primitives ----------
function ringPts(x, y, rx, n, off) {
  const ry = rx * 0.5;
  return Array.from({ length: n }, (_, i) => {
    const a = off + (i * TAU) / n;
    return [x + rx * Math.cos(a), y + ry * Math.sin(a)];
  });
}
// face lit from the upper left: left-facing sides brighter, right-facing darker
function faceColor(base, a) {
  const c = Math.cos(a);
  return shade(base, c > 0 ? -0.1 - 0.3 * c : 0.1 * -c - 0.03);
}
function prism(g, x, y, rx, h, color, n = 6, off = Math.PI / n, top) {
  const bot = ringPts(x, y, rx, n, off), tp = ringPts(x, y - h, rx, n, off);
  for (let i = 0; i < n; i++) {
    const mid = off + ((i + 0.5) * TAU) / n;
    if (Math.sin(mid) <= 0.01) continue;
    poly(g, [tp[i], tp[(i + 1) % n], bot[(i + 1) % n], bot[i]], faceColor(color, mid));
  }
  poly(g, tp, top || shade(color, 0.14));
  return tp;
}
function cone(g, x, y, rx, h, color, n = 6, off = Math.PI / n, ax = 0) {
  const bot = ringPts(x, y, rx, n, off), apex = [x + ax, y - h];
  const faces = Array.from({ length: n }, (_, i) => ({ i, mid: off + ((i + 0.5) * TAU) / n }))
    .sort((p, q) => Math.sin(p.mid) - Math.sin(q.mid));
  for (const { i, mid } of faces) {
    const c = Math.sin(mid) > 0 ? faceColor(color, mid) : shade(color, 0.12);
    poly(g, [bot[i], bot[(i + 1) % n], apex], c);
  }
}
function dome(g, x, y, rx, h, color, n = 8) {
  const off = Math.PI / n;
  const lv = [[rx, 0], [rx * 0.88, h * 0.42], [rx * 0.58, h * 0.8]];
  const rings = lv.map(([r, dy]) => ringPts(x, y - dy, r, n, off));
  for (let L = 0; L < 2; L++) {
    for (let i = 0; i < n; i++) {
      const mid = off + ((i + 0.5) * TAU) / n;
      if (Math.sin(mid) <= 0.01) continue;
      poly(g, [rings[L + 1][i], rings[L + 1][(i + 1) % n], rings[L][(i + 1) % n], rings[L][i]], faceColor(shade(color, L * 0.06), mid));
    }
  }
  poly(g, rings[2], shade(color, 0.16));
}
const walls3 = c => [shade(c, 0.16), shade(c, -0.1), shade(c, -0.3)];
const roof2 = c => [shade(c, 0.02), shade(c, -0.32)];
// strip across the two visible faces of a box (t0..t1 = fraction of height)
function faceStrip(g, x, y, a, h, t0, t1, color) {
  const k = 0.5;
  const lift = (p, t) => [p[0], p[1] - h * t];
  const Lb = [x - a, y], Fb = [x, y + a * k], Rb = [x + a, y];
  poly(g, [lift(Lb, t0), lift(Fb, t0), lift(Fb, t1), lift(Lb, t1)], shade(color, 0.05));
  poly(g, [lift(Fb, t0), lift(Rb, t0), lift(Rb, t1), lift(Fb, t1)], shade(color, -0.2));
}
function gear(g, x, y, r, color) {
  const pts = [];
  for (let i = 0; i < 16; i++) {
    const a = (i * TAU) / 16, rr = i % 2 ? r : r * 1.35;
    pts.push([x + rr * Math.cos(a), y + rr * Math.sin(a) * 0.85]);
  }
  poly(g, pts, color);
  el("ellipse", { cx: x, cy: y, rx: r * 0.4, ry: r * 0.34, fill: shade(color, -0.35) }, g);
}
function flag(g, x, y, h, color) {
  el("line", { x1: x, y1: y, x2: x, y2: y - h, stroke: "#5a4632", "stroke-width": 2 }, g);
  poly(g, [[x, y - h], [x + h * 0.45, y - h * 0.86], [x, y - h * 0.72]], color);
}

// ---------- tribe structures (x,y = ground point, k = scale ≈ hex size in px) ----------
const TRIBE_ART = {
  bloom(g, x, y, k, col, acc, city) {
    const mush = (mx, my, sr, sh, cr, ch) => {
      prism(g, mx, my, sr, sh, acc, 6);
      poly(g, [[mx - sr * 0.3, my + sr * 0.25], [mx + sr * 0.1, my + sr * 0.38], [mx + sr * 0.1, my - sh * 0.5], [mx - sr * 0.3, my - sh * 0.55]], "#7a4a2e");
      dome(g, mx, my - sh + ch * 0.1, cr, ch, col, 8);
      for (const [dx, dy, r] of [[-0.45, -0.5, 0.13], [0.35, -0.62, 0.11], [0, -0.85, 0.1], [-0.1, -0.3, 0.09]])
        el("ellipse", { cx: mx + dx * cr, cy: my - sh + dy * ch, rx: r * cr, ry: r * cr * 0.7, fill: "#fff8ec" }, g);
    };
    if (city) { mush(x + k * 0.07, y - k * 0.02, k * 0.08, k * 0.2, k * 0.24, k * 0.17); mush(x - k * 0.13, y + k * 0.07, k * 0.05, k * 0.08, k * 0.13, k * 0.09); }
    else mush(x, y, k * 0.065, k * 0.11, k * 0.19, k * 0.13);
  },
  tide(g, x, y, k, col, acc, city) {
    const hut = (hx, hy, a) => {
      for (const [dx, dy] of [[-0.75, 0], [0.75, 0], [0, 0.4]])
        el("line", { x1: hx + dx * a, y1: hy + dy * a, x2: hx + dx * a, y2: hy + dy * a - a * 0.6, stroke: "#7b5536", "stroke-width": 2.5 }, g);
      const c = box(g, hx, hy - a * 0.55, a, a * 0.85, walls3(col));
      el("rect", { x: hx - a * 0.55, y: hy - a * 0.95, width: a * 0.3, height: a * 0.45, fill: shade(col, -0.5) }, g);
      pyramidRoof(g, c, a * 0.7, roof2(acc));
    };
    if (city) {
      const lx = x + k * 0.09, ly = y - k * 0.02;
      prism(g, lx, ly, k * 0.08, k * 0.1, "#f5f3ee"); prism(g, lx, ly - k * 0.1, k * 0.07, k * 0.1, col);
      prism(g, lx, ly - k * 0.2, k * 0.063, k * 0.09, "#f5f3ee"); prism(g, lx, ly - k * 0.29, k * 0.05, k * 0.05, "#ffd84a", 6);
      el("circle", { cx: lx, cy: ly - k * 0.32, r: k * 0.07, fill: "#fff3a0", opacity: 0.35 }, g);
      cone(g, lx, ly - k * 0.34, k * 0.065, k * 0.08, col);
      hut(x - k * 0.1, y + k * 0.07, k * 0.1);
    } else hut(x, y + k * 0.03, k * 0.13);
  },
  frost(g, x, y, k, col, acc, city) {
    const igloo = (ix, iy, r) => {
      dome(g, ix, iy, r, r * 0.9, col, 8);
      el("path", { d: `M ${ix - r * 0.42} ${iy + r * 0.28} q ${r * 0.2} ${-r * 0.65} ${r * 0.4} 0 z`, fill: "#36536b" }, g);
      el("path", { d: `M ${ix - r * 0.6} ${iy - r * 0.32} q ${r * 0.6} ${r * 0.2} ${r * 1.2} 0`, stroke: acc, "stroke-width": 1.5, fill: "none", opacity: 0.7 }, g);
    };
    if (city) {
      cone(g, x + k * 0.1, y - k * 0.04, k * 0.08, k * 0.48, acc, 4, Math.PI / 4, k * 0.01);
      cone(g, x + k * 0.18, y + k * 0.02, k * 0.05, k * 0.26, shade(acc, 0.3), 4, Math.PI / 4);
      igloo(x - k * 0.06, y + k * 0.06, k * 0.17);
    } else igloo(x, y + k * 0.04, k * 0.17);
  },
  ember(g, x, y, k, col, acc, city) {
    const forge = (fx, fy, a) => {
      const c = box(g, fx, fy, a, a * 0.8, walls3(col));
      poly(g, [lerp([fx - a, fy], [fx, fy + a * 0.5], 0.3).map((v, i) => v - (i ? a * 0.15 : 0)),
        lerp([fx - a, fy], [fx, fy + a * 0.5], 0.75).map((v, i) => v - (i ? a * 0.15 : 0)),
        lerp([fx - a, fy], [fx, fy + a * 0.5], 0.75).map((v, i) => v - (i ? a * 0.5 : 0)),
        lerp([fx - a, fy], [fx, fy + a * 0.5], 0.3).map((v, i) => v - (i ? a * 0.5 : 0))], acc);
      const ch = box(g, fx + a * 0.45, c.B[1] + a * 0.45, a * 0.25, a * 0.6, walls3(shade(col, -0.1)));
      el("ellipse", { cx: ch.L[0] + a * 0.25, cy: ch.B[1] + a * 0.12, rx: a * 0.2, ry: a * 0.1, fill: acc }, g);
      el("circle", { cx: ch.L[0] + a * 0.3, cy: ch.B[1] - a * 0.2, r: a * 0.08, fill: acc, opacity: 0.8 }, g);
    };
    if (city) {
      const vx = x + k * 0.08, vy = y - k * 0.03;
      cone(g, vx, vy, k * 0.19, k * 0.3, col, 7);
      poly(g, [[vx - k * 0.05, vy - k * 0.27], [vx + k * 0.05, vy - k * 0.27], [vx + k * 0.01, vy - k * 0.3]], acc);
      poly(g, [[vx - k * 0.04, vy - k * 0.27], [vx - k * 0.01, vy - k * 0.27], [vx - k * 0.08, vy - k * 0.12]], acc);
      el("ellipse", { cx: vx, cy: vy - k * 0.31, rx: k * 0.07, ry: k * 0.03, fill: acc, opacity: 0.6 }, g);
      forge(x - k * 0.08, y + k * 0.07, k * 0.13);
    } else forge(x, y + k * 0.04, k * 0.15);
  },
  lumen(g, x, y, k, col, acc, city) {
    el("ellipse", { cx: x, cy: y + k * 0.04, rx: k * (city ? 0.26 : 0.18), ry: k * (city ? 0.1 : 0.07), fill: acc, opacity: 0.55 }, g);
    const shard = (sx, sy, r, h, lean) => cone(g, sx, sy, r, h, col, 4, Math.PI / 4 + 0.3, lean);
    if (city) {
      shard(x - k * 0.12, y - k * 0.01, k * 0.05, k * 0.2, -k * 0.04);
      shard(x + k * 0.03, y - k * 0.04, k * 0.09, k * 0.52, 0);
      shard(x + k * 0.15, y + k * 0.02, k * 0.055, k * 0.26, k * 0.04);
      shard(x - k * 0.06, y + k * 0.08, k * 0.05, k * 0.17, -k * 0.02);
      shard(x + k * 0.07, y + k * 0.1, k * 0.045, k * 0.14, k * 0.02);
    } else {
      shard(x - k * 0.07, y + k * 0.01, k * 0.05, k * 0.2, -k * 0.03);
      shard(x + k * 0.05, y - k * 0.01, k * 0.06, k * 0.28, k * 0.01);
      shard(x, y + k * 0.07, k * 0.045, k * 0.15, 0);
    }
  },
  sky(g, x, y, k, col, acc, city) {
    const yurt = (yx, yy, r) => {
      prism(g, yx, yy, r, r * 0.5, col, 8);
      cone(g, yx, yy - r * 0.5, r * 1.12, r * 0.62, acc, 8);
      el("ellipse", { cx: yx - r * 0.1, cy: yy + r * 0.3, rx: r * 0.18, ry: r * 0.22, fill: shade(col, -0.45) }, g);
    };
    if (city) {
      flag(g, x + k * 0.2, y - k * 0.02, k * 0.38, acc);
      yurt(x + k * 0.07, y - k * 0.03, k * 0.17);
      yurt(x - k * 0.13, y + k * 0.07, k * 0.11);
      flag(g, x - k * 0.22, y + k * 0.06, k * 0.28, col);
    } else {
      yurt(x, y + k * 0.03, k * 0.15);
      flag(g, x, y + k * 0.03 - k * 0.24, k * 0.18, col);
    }
  },
  sun(g, x, y, k, col, acc, city) {
    const tiers = city ? [[0.21, 0.06, acc], [0.16, 0.06, col], [0.11, 0.06, acc], [0.07, 0.07, col]] : [[0.17, 0.055, acc], [0.12, 0.055, col], [0.075, 0.06, acc]];
    let cy = y + k * 0.05;
    for (const [a, h, c] of tiers) { box(g, x, cy, k * a, k * h, walls3(c)); cy -= k * h; }
    if (city) {
      const t = box(g, x, cy, k * 0.05, k * 0.06, walls3(shade(col, -0.1)));
      pyramidRoof(g, t, k * 0.06, roof2(acc));
    }
    // stairs down the front
    poly(g, [[x - k * 0.025, y + k * 0.05 + k * 0.08], [x + k * 0.025, y + k * 0.05 + k * 0.08], [x + k * 0.02, cy + k * 0.04], [x - k * 0.02, cy + k * 0.04]], shade(acc, -0.25));
  },
  stone(g, x, y, k, col, acc, city) {
    const tower = (tx, ty, r, h) => {
      prism(g, tx, ty, r, h, col, 6);
      cone(g, tx, ty - h, r * 1.2, r * 1.1, shade(col, -0.25), 6);
      poly(g, [[tx - r * 0.7, ty - h - r * 0.3], [tx - r * 1.8, ty - h - r * 1.6], [tx - r * 1.5, ty - h - r * 0.9], [tx - r * 0.4, ty - h - r * 0.55]], acc);
      poly(g, [[tx + r * 0.7, ty - h - r * 0.3], [tx + r * 1.8, ty - h - r * 1.6], [tx + r * 1.5, ty - h - r * 0.9], [tx + r * 0.4, ty - h - r * 0.55]], shade(acc, -0.15));
      el("rect", { x: tx - r * 0.35, y: ty - h * 0.55, width: r * 0.3, height: r * 0.45, fill: "#2e3550" }, g);
    };
    if (city) {
      const top = prism(g, x - k * 0.02, y + k * 0.06, k * 0.21, k * 0.12, col, 8);
      top.forEach((p, i) => { if (i % 2 === 0 && p[1] > y + k * 0.06 - k * 0.12 - 1) box(g, p[0], p[1], k * 0.025, k * 0.04, walls3(col)); });
      tower(x + k * 0.04, y - k * 0.04, k * 0.065, k * 0.2);
    } else tower(x, y + k * 0.04, k * 0.085, k * 0.17);
  },
  moss(g, x, y, k, col, acc, city) {
    const hut = (hx, hy, r) => {
      prism(g, hx, hy, r, r * 0.75, acc, 7);
      el("ellipse", { cx: hx - r * 0.1, cy: hy + r * 0.12, rx: r * 0.17, ry: r * 0.26, fill: "#4a3320" }, g);
      dome(g, hx, hy - r * 0.7, r * 1.15, r * 0.62, col, 8);
    };
    if (city) {
      const tx = x + k * 0.07, ty = y - k * 0.03;
      prism(g, tx, ty, k * 0.05, k * 0.26, acc, 6);
      box(g, tx, ty - k * 0.16, k * 0.1, k * 0.06, walls3(acc));
      cone(g, tx, ty - k * 0.2, k * 0.22, k * 0.2, col, 7);
      cone(g, tx, ty - k * 0.33, k * 0.16, k * 0.18, shade(col, 0.08), 7);
      hut(x - k * 0.12, y + k * 0.07, k * 0.1);
    } else hut(x, y + k * 0.04, k * 0.14);
  },
  cog(g, x, y, k, col, acc, city) {
    const shop = (sx, sy, a) => {
      const c = box(g, sx, sy, a, a * 0.8, walls3(col));
      gear(g, sx - a * 0.5, sy - a * 0.2, a * 0.28, acc);
      const ch = box(g, sx + a * 0.45, c.B[1] + a * 0.45, a * 0.22, a * 0.7, walls3(acc));
      for (const [dx, dy, r] of [[0.05, -0.2, 0.16], [0.25, -0.5, 0.2], [0.05, -0.8, 0.14]])
        el("circle", { cx: ch.L[0] + a * 0.22 + dx * a, cy: ch.B[1] + dy * a, r: r * a, fill: "#ffffff", opacity: 0.75 }, g);
    };
    if (city) {
      const cx = x + k * 0.08, cy = y - k * 0.03;
      const t = box(g, cx, cy, k * 0.08, k * 0.34, walls3(col));
      pyramidRoof(g, t, k * 0.12, roof2(acc));
      const fx = cx - k * 0.04, fy = cy - k * 0.25;
      el("ellipse", { cx: fx, cy: fy, rx: k * 0.035, ry: k * 0.04, fill: "#fff8e8" }, g);
      el("line", { x1: fx, y1: fy, x2: fx, y2: fy - k * 0.03, stroke: "#333", "stroke-width": 1.5 }, g);
      el("line", { x1: fx, y1: fy, x2: fx + k * 0.02, y2: fy + k * 0.005, stroke: "#333", "stroke-width": 1.5 }, g);
      shop(x - k * 0.08, y + k * 0.07, k * 0.12);
    } else shop(x, y + k * 0.04, k * 0.14);
  },
};

function drawStructure(g, tribe, type, x, y, k, col, acc) {
  shadowBlob(g, x, y + k * 0.07, k * (type === "city" ? 0.32 : 0.23));
  (TRIBE_ART[tribe] || TRIBE_ART.tide)(g, x, y, k, col, acc, type === "city");
}

// standalone icon (pickers, player lists)
function tribeIcon(tribe, col, acc, size = 44, type = "settlement") {
  const svg = el("svg", { viewBox: "-30 -44 60 60", width: size, height: size });
  drawStructure(svg, tribe, type, 0, 4, type === "city" ? 100 : 128, col, acc);
  return svg.outerHTML;
}

// ---------- the bandit: a chunky low-poly rogue with a loot sack ----------
function drawBandit(g, x, y, k) {
  const cloak = "#3d4060", skin = "#f1c49b", dark = "#262838";
  shadowBlob(g, x, y + k * 0.02, k * 0.17);
  // loot sack behind, to the right
  dome(g, x + k * 0.12, y - k * 0.01, k * 0.08, k * 0.13, "#c9a066", 7);
  box(g, x + k * 0.12, y - k * 0.12, k * 0.025, k * 0.03, walls3("#8a6a3c"));
  // legs
  box(g, x - k * 0.04, y, k * 0.032, k * 0.08, walls3(dark));
  box(g, x + k * 0.04, y + k * 0.01, k * 0.032, k * 0.08, walls3(dark));
  // torso + belt
  box(g, x, y - k * 0.07, k * 0.09, k * 0.14, walls3(cloak));
  faceStrip(g, x, y - k * 0.07, k * 0.09, k * 0.14, 0.18, 0.3, "#6b4a2e");
  // arms
  box(g, x - k * 0.11, y - k * 0.09, k * 0.03, k * 0.1, walls3(cloak));
  box(g, x + k * 0.11, y - k * 0.09, k * 0.03, k * 0.1, walls3(cloak));
  // little dagger in the left hand
  poly(g, [[x - k * 0.12, y - k * 0.09], [x - k * 0.105, y - k * 0.09], [x - k * 0.115, y - k * 0.2]], "#dfe6ee");
  // head, mask, eyes, hood
  const hx = x, hy = y - k * 0.22, ha = k * 0.075, hh = k * 0.1;
  box(g, hx, hy, ha, hh, walls3(skin));
  faceStrip(g, hx, hy, ha, hh, 0.42, 0.72, "#2a2a36");
  for (const ex of [-0.55, 0.45]) {
    const px = hx + ex * ha, py = hy - hh * 0.57 + (ex < 0 ? ha * 0.2 : ha * 0.2);
    el("rect", { x: px - k * 0.012, y: py - k * 0.012, width: k * 0.024, height: k * 0.022, fill: "#ffffff" }, g);
    el("rect", { x: px - k * 0.004, y: py - k * 0.008, width: k * 0.01, height: k * 0.014, fill: "#111" }, g);
  }
  const top = { L: [hx - ha * 1.15, hy - hh], R: [hx + ha * 1.15, hy - hh], F: [hx, hy - hh + ha * 0.6], B: [hx, hy - hh - ha * 0.6] };
  pyramidRoof(g, top, k * 0.045, [cloak, shade(cloak, -0.3)]);
}
