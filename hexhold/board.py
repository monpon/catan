"""Board geometry (hexes, vertices, edges, adjacency) and random generation."""
import math

SQ3 = math.sqrt(3)
RESOURCES = ["wood", "brick", "sheep", "wheat", "ore"]
TILES = ["wood"] * 4 + ["brick"] * 3 + ["sheep"] * 4 + ["wheat"] * 4 + ["ore"] * 3 + ["desert"]
TOKENS = [2, 3, 3, 4, 4, 5, 5, 6, 6, 8, 8, 9, 9, 10, 10, 11, 11, 12]
PORT_TYPES = ["any"] * 4 + RESOURCES
HEX_DIRS = [(1, 0), (1, -1), (0, -1), (-1, 0), (-1, 1), (0, 1)]


def axial_coords(radius):
    return [(q, r) for r in range(-radius, radius + 1)
            for q in range(-radius, radius + 1) if abs(q + r) <= radius]


class Geometry:
    """Pointy-top hex grid with unit hex size. Coordinates are in hex-size units."""

    def __init__(self, radius=2):
        self.hexes, self.vertices, self.edges = [], [], []
        self.hex_vertices, self.hex_edges = [], []
        vkey, ekey = {}, {}
        for i, (q, r) in enumerate(axial_coords(radius)):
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

        index = {(h["q"], h["r"]): h["id"] for h in self.hexes}
        self.hex_neighbors = [
            [index[(h["q"] + dq, h["r"] + dr)] for dq, dr in HEX_DIRS if (h["q"] + dq, h["r"] + dr) in index]
            for h in self.hexes
        ]

    def coastal_edges(self):
        """Edges on the island's outline, sorted clockwise by angle."""
        coast = [e for e in self.edges if len(self.edge_hexes[e["id"]]) == 1]

        def angle(e):
            a, b = (self.vertices[i] for i in e["v"])
            return math.atan2((a["y"] + b["y"]) / 2, (a["x"] + b["x"]) / 2)
        return [e["id"] for e in sorted(coast, key=angle)]


def generate_tiles(rng, geo, separate_hot=True):
    """Shuffle tiles and number tokens (optionally until no 6/8 tokens are adjacent)."""
    while True:
        tiles = TILES[:]
        rng.shuffle(tiles)
        tokens = TOKENS[:]
        rng.shuffle(tokens)
        numbers = [None if t == "desert" else tokens.pop() for t in tiles]
        hot = {i for i, n in enumerate(numbers) if n in (6, 8)}
        if not separate_hot or all(not (set(geo.hex_neighbors[i]) & hot) for i in hot):
            return tiles, numbers


def generate_ports(rng, geo):
    coast = geo.coastal_edges()
    n = len(PORT_TYPES)
    picks = [coast[round(i * len(coast) / n)] for i in range(n)]
    types = PORT_TYPES[:]
    rng.shuffle(types)
    ports = []
    for eid, ptype in zip(picks, types):
        a, b = (geo.vertices[i] for i in geo.edges[eid]["v"])
        h = geo.hexes[geo.edge_hexes[eid][0]]
        mx, my = (a["x"] + b["x"]) / 2, (a["y"] + b["y"]) / 2
        dx, dy = mx - h["x"], my - h["y"]
        d = math.hypot(dx, dy)
        ports.append({
            "edge": eid, "type": ptype, "ratio": 3 if ptype == "any" else 2,
            "vertices": geo.edges[eid]["v"],
            "x": round(mx + dx / d * 0.72, 3), "y": round(my + dy / d * 0.72, 3),
        })
    return ports
