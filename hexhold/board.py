"""Board geometry (hexes, vertices, edges, adjacency) and random generation."""
import math

SQ3 = math.sqrt(3)
RESOURCES = ["wood", "brick", "sheep", "wheat", "ore"]
HEX_DIRS = [(1, 0), (1, -1), (0, -1), (-1, 0), (-1, 1), (0, 1)]

# name -> (land tiles, number tokens, port types)
BOARD_SETS = {
    "standard": (
        ["wood"] * 4 + ["brick"] * 3 + ["sheep"] * 4 + ["wheat"] * 4 + ["ore"] * 3 + ["desert"],
        [2, 3, 3, 4, 4, 5, 5, 6, 6, 8, 8, 9, 9, 10, 10, 11, 11, 12],
        ["any"] * 4 + RESOURCES,
    ),
    "large": (  # 5-6 players: 30 hexes
        ["wood"] * 6 + ["brick"] * 5 + ["sheep"] * 6 + ["wheat"] * 6 + ["ore"] * 5 + ["desert"] * 2,
        [2, 2, 12, 12] + [n for n in (3, 4, 5, 6, 8, 9, 10, 11) for _ in range(3)],
        ["any"] * 5 + RESOURCES + ["sheep"],
    ),
    "xl": (  # 7-8 players: 37 hexes (a radius-3 hexagon)
        ["wood"] * 7 + ["brick"] * 6 + ["sheep"] * 8 + ["wheat"] * 8 + ["ore"] * 6 + ["desert"] * 2,
        # 35 tokens; only six red numbers so 6s and 8s can still be kept apart
        [2, 2, 12, 12, 6, 6, 6, 8, 8, 8] + [n for n in (3, 4, 5, 9, 10, 11) for _ in range(4)] + [4],
        ["any"] * 6 + RESOURCES + ["sheep", "wheat"],
    ),
}
# kept for older imports
TILES, TOKENS, PORT_TYPES = BOARD_SETS["standard"]


def axial_coords(radius):
    return [(q, r) for r in range(-radius, radius + 1)
            for q in range(-radius, radius + 1) if abs(q + r) <= radius]


def large_coords():
    """Rows of 3-4-5-6-5-4-3 hexes (the 5-6 player island)."""
    out = []
    for r in range(-3, 4):
        length = 6 - abs(r)
        qs = int(-(length - 1) / 2 - r / 2 - 0.5)
        out += [(q, r) for q in range(qs, qs + length)]
    return out


BOARD_COORDS = {"standard": lambda: axial_coords(2), "large": large_coords, "xl": lambda: axial_coords(3)}


class Geometry:
    """Pointy-top hex grid with unit hex size, built from a list of axial (q, r) coordinates."""

    def __init__(self, coords=None):
        if coords is None or isinstance(coords, int):
            coords = axial_coords(2 if coords is None else coords)
        self.hexes, self.vertices, self.edges = [], [], []
        self.hex_vertices, self.hex_edges = [], []
        vkey, ekey = {}, {}
        for i, (q, r) in enumerate(coords):
            cx, cy = SQ3 * (q + r / 2), 1.5 * r
            self.hexes.append({"id": i, "q": q, "r": r, "x": round(cx, 4), "y": round(cy, 4)})
            vids = []
            for k in range(6):
                ang = math.radians(60 * k - 30)
                key = (round(cx + math.cos(ang), 3), round(cy + math.sin(ang), 3))
                if key not in vkey:
                    vkey[key] = len(self.vertices)
                    self.vertices.append({"id": vkey[key], "x": key[0], "y": key[1]})
                vids.append(vkey[key])
            eids = []
            for k in range(6):
                a, b = sorted((vids[k], vids[(k + 1) % 6]))
                if (a, b) not in ekey:
                    ekey[(a, b)] = len(self.edges)
                    self.edges.append({"id": ekey[(a, b)], "v": [a, b]})
                eids.append(ekey[(a, b)])
            self.hex_vertices.append(vids)
            self.hex_edges.append(eids)

        nv = len(self.vertices)
        self.vertex_hexes = [[] for _ in range(nv)]
        self.vertex_edges = [[] for _ in range(nv)]
        self.vertex_neighbors = [[] for _ in range(nv)]
        self.edge_hexes = [[] for _ in self.edges]
        for h, vids in enumerate(self.hex_vertices):
            for v in vids:
                self.vertex_hexes[v].append(h)
            for e in self.hex_edges[h]:
                self.edge_hexes[e].append(h)
        for e in self.edges:
            a, b = e["v"]
            self.vertex_edges[a].append(e["id"])
            self.vertex_edges[b].append(e["id"])
            self.vertex_neighbors[a].append(b)
            self.vertex_neighbors[b].append(a)

        self.index = {(h["q"], h["r"]): h["id"] for h in self.hexes}
        self.hex_neighbors = [
            [self.index[(h["q"] + dq, h["r"] + dr)] for dq, dr in HEX_DIRS if (h["q"] + dq, h["r"] + dr) in self.index]
            for h in self.hexes
        ]

    def coastal_edges(self, land=None):
        """Edges with exactly one land hex (land=None: every hex is land), sorted clockwise by angle."""
        land = set(range(len(self.hexes))) if land is None else set(land)
        coast = [e for e in self.edges if sum(h in land for h in self.edge_hexes[e["id"]]) == 1]

        def angle(e):
            a, b = (self.vertices[i] for i in e["v"])
            return math.atan2((a["y"] + b["y"]) / 2, (a["x"] + b["x"]) / 2)
        return [e["id"] for e in sorted(coast, key=angle)]


def generate_tiles(rng, geo, separate_hot=True, tiles=None, tokens=None, hexes=None):
    """Shuffle tiles over `hexes` (default: all) and give non-desert tiles number tokens.
    Returns full-length lists (None where a hex isn't covered)."""
    tiles_src = BOARD_SETS["standard"][0] if tiles is None else tiles
    tokens_src = BOARD_SETS["standard"][1] if tokens is None else tokens
    hexes = list(range(len(geo.hexes))) if hexes is None else list(hexes)
    for _ in range(2000):
        t = tiles_src[:]
        rng.shuffle(t)
        k = tokens_src[:]
        rng.shuffle(k)
        out_t, out_n = [None] * len(geo.hexes), [None] * len(geo.hexes)
        for h, tile in zip(hexes, t):
            out_t[h] = tile
            out_n[h] = k.pop() if tile not in ("desert",) and k else None
        hot = {i for i, n in enumerate(out_n) if n in (6, 8)}
        if not separate_hot or all(not (set(geo.hex_neighbors[i]) & hot) for i in hot):
            return out_t, out_n
    return out_t, out_n


def make_port(geo, eid, ptype, land=None):
    a, b = (geo.vertices[i] for i in geo.edges[eid]["v"])
    owners = geo.edge_hexes[eid] if land is None else [h for h in geo.edge_hexes[eid] if h in land]
    h = geo.hexes[owners[0]]
    mx, my = (a["x"] + b["x"]) / 2, (a["y"] + b["y"]) / 2
    dx, dy = mx - h["x"], my - h["y"]
    d = math.hypot(dx, dy)
    return {
        "edge": eid, "type": ptype, "ratio": 3 if ptype == "any" else 2,
        "vertices": geo.edges[eid]["v"],
        "x": round(mx + dx / d * 0.72, 3), "y": round(my + dy / d * 0.72, 3),
    }


def generate_ports(rng, geo, types=None, land=None, coast=None):
    types = (BOARD_SETS["standard"][2] if types is None else types)[:]
    coast = geo.coastal_edges(land) if coast is None else coast
    n = len(types)
    picks = [coast[round(i * len(coast) / n) % len(coast)] for i in range(n)]
    rng.shuffle(types)
    return [make_port(geo, eid, t, set(land) if land is not None else None) for eid, t in zip(picks, types)]
