"""Open Waters: the sea module.

The island sits in open water. Players sail ships (wood + sheep) along sea edges, settle
far islands for bonus points, strike gold (any resource you like) and, on the fog map,
explore hidden hexes. A pirate ship prowls the water: on a 7 or a Soldier you may move it
instead of the bandit to rob a ship owner, and ships can't be built or moved next to it.
"""
import math
from collections import deque

from ..board import RESOURCES, Geometry, make_port
from ..errors import IllegalAction
from . import Module, register

SHIP_COST = {"wood": 1, "sheep": 1}
SHIP_LIMIT = 15
BASE_MIX = ["wood"] * 4 + ["brick"] * 3 + ["sheep"] * 4 + ["wheat"] * 4 + ["ore"] * 3
TOKEN_SET = [2, 3, 3, 4, 4, 5, 5, 6, 6, 8, 8, 9, 9, 10, 10, 11, 11, 12]
PORT_TYPES = {"standard": ["any"] * 4 + RESOURCES, "large": ["any"] * 5 + RESOURCES + ["sheep"],
              "xl": ["any"] * 6 + RESOURCES + ["sheep", "wheat"]}

# per map and board size: (rows, cols, island sizes, gold hexes); island 0 is the home island
# on the isles and fog maps. Rows run left-right on screen, so they are the long axis.
MAPS = {
    "isles": {"standard": (12, 7, [16, 4, 3, 3], 2), "large": (14, 8, [22, 4, 4, 3, 3], 3),
              "xl": (16, 9, [28, 5, 4, 4, 3, 3], 4)},
    "archipelago": {"standard": (12, 7, [5, 5, 4, 4, 3], 2), "large": (14, 8, [6, 5, 5, 4, 4, 4, 3], 3),
                    "xl": (16, 9, [7, 6, 6, 5, 5, 4, 4, 4], 4)},
    "fog": {"standard": (12, 7, [16], 2), "large": (14, 8, [22], 3), "xl": (16, 9, [28], 4)},
}

def rect_coords(rows, cols):
    """Axial coordinates filling an offset rectangle (pointy-top, odd rows shifted)."""
    return [(col - (row - (row & 1)) // 2, row) for row in range(rows) for col in range(cols)]


def shuffled_bag(rng, base, n):
    out = []
    while len(out) < n:
        b = base[:]
        rng.shuffle(b)
        out += b
    return out[:n]


@register
class Sea(Module):
    key = "sea"
    title = "Open Waters"
    description = ("Islands in open sea: sail ships (🌲🐑), settle new islands for bonus points, "
                   "strike gold, dodge the pirate. Try 12-13 points to win.")
    settings = {
        "sea_map": (("isles", "archipelago", "fog"), None, None, "isles"),
        "island_bonus": (int, 0, 3, 2),
    }
    settings_ui = [
        ("sea_map", "Sea map", "Isles: home + far isles. Scattered. Fog: explore",
         [("isles", "Isles"), ("archipelago", "Scattered"), ("fog", "Fog")]),
        ("island_bonus", "New-island bonus", "Points for your first settlement on each new island",
         [(0, "0"), (1, "1"), (2, "2"), (3, "3")]),
    ]

    def __init__(self, game):
        super().__init__(game)
        self.hidden = {}        # fog hex -> (tile, number), never sent to clients
        self.start_land = None  # hexes where opening settlements may go (None = anywhere)
        self._reset_play()

    def _reset_play(self):
        self.ships = {}           # edge -> owner
        self.built = set()        # ships built this turn (can't move yet)
        self.moved = False        # one ship move per turn
        self.gold = {}            # pid -> resources still to pick
        self.home = {}            # pid -> set of home-island hexes
        self.claimed = {}         # pid -> list of island hex sets that earned a bonus

    # ---------- map ----------
    def generate_map(self):
        g, rng = self.game, self.game.rng
        kind = g.settings["sea_map"]
        size = g.wanted_board_size()
        rows, cols, sizes, golds = MAPS[kind][size]
        geo = Geometry(rect_coords(rows, cols))
        rowcol = {h["id"]: (h["r"], h["q"] + (h["r"] - (h["r"] & 1)) // 2) for h in geo.hexes}
        interior = {h for h in range(len(geo.hexes)) if len(geo.hex_neighbors[h]) == 6}

        home_rows = rows // 2  # home island left of this row, outer isles / fog right of it
        if kind == "archipelago":
            regions = [lambda h: True] * len(sizes)
        else:
            regions = [lambda h: rowcol[h][0] < home_rows] + [lambda h: rowcol[h][0] > home_rows] * (len(sizes) - 1)
        islands = self._grow(rng, geo, interior, sizes, regions)

        tiles = ["sea"] * len(geo.hexes)
        numbers = [None] * len(geo.hexes)
        land = [h for isl in islands for h in isl]
        desert = rng.choice(sorted(islands[0]))
        outer = [h for isl in islands[1:] for h in isl]
        gold = set(rng.sample(outer, min(golds, len(outer)))) if kind != "fog" else set()

        # fog: the far side of the map is hidden; about half of it is land
        fog = []
        if kind == "fog":
            near = {n for h in islands[0] for n in geo.hex_neighbors[h]} | set(islands[0])
            fog = sorted(h for h in interior if h not in near and rowcol[h][0] > home_rows)
            n_land = len(fog) // 2
            fog_land = set(rng.sample(fog, n_land))
            gold = set(rng.sample(sorted(fog_land), min(golds, n_land)))
            land += sorted(fog_land)

        plain = [h for h in land if h != desert and h not in gold]
        for h, res in zip(plain, shuffled_bag(rng, BASE_MIX, len(plain))):
            tiles[h] = res
        tiles[desert] = "desert"
        for h in gold:
            tiles[h] = "gold"
        self._assign_numbers(rng, geo, tiles, numbers, [h for h in land if h != desert], gold)

        self.hidden = {}
        for h in fog:
            self.hidden[h] = (tiles[h], numbers[h])
            tiles[h], numbers[h] = "fog", None

        self.start_land = set(islands[0]) if kind != "archipelago" else None
        port_islands = [islands[0]] if kind != "archipelago" else islands
        ports = self._ports(rng, geo, tiles, port_islands, PORT_TYPES[size][:])
        return geo, tiles, numbers, ports

    @staticmethod
    def _grow(rng, geo, interior, sizes, regions):
        """Grow non-touching islands of the given sizes inside the interior hexes."""
        for _ in range(500):
            owner, islands, ok = {}, [], True
            for i, (size, region) in enumerate(zip(sizes, regions)):
                def free(h):
                    return (h in interior and h not in owner
                            and all(owner.get(n, i) == i for n in geo.hex_neighbors[h]))
                seeds = [h for h in sorted(interior) if region(h) and free(h)]
                if not seeds:
                    ok = False
                    break
                isl = [rng.choice(seeds)]
                owner[isl[0]] = i
                while len(isl) < size:
                    front = sorted({n for h in isl for n in geo.hex_neighbors[h] if region(n) and free(n)})
                    if not front:
                        break
                    # prefer hexes touching more of the island: compact, chunky shapes
                    weights = [sum(m in owner and owner[m] == i for m in geo.hex_neighbors[n]) ** 3 for n in front]
                    pick = rng.choices(front, weights)[0]
                    owner[pick] = i
                    isl.append(pick)
                if len(isl) < size:
                    ok = False
                    break
                islands.append(isl)
            if ok:
                return islands
        raise RuntimeError("could not lay out the islands")

    def _assign_numbers(self, rng, geo, tiles, numbers, hexes, gold):
        tokens = shuffled_bag(rng, TOKEN_SET, len(hexes))
        best = None
        for _ in range(800):
            rng.shuffle(tokens)
            got = dict(zip(hexes, tokens))
            if any(got[h] in (6, 8) for h in gold):
                continue  # gold is strong enough without a red number
            hot = {h for h, n in got.items() if n in (6, 8)}
            if not self.game.settings["separate_hot"] or all(not (set(geo.hex_neighbors[h]) & hot) for h in hot):
                best = got
                break
            best = best or got
        for h, n in best.items():
            numbers[h] = n

    @staticmethod
    def _ports(rng, geo, tiles, islands, types):
        """Spread harbors over the islands (round-robin), evenly around each island's coast."""
        rng.shuffle(types)
        per = [[] for _ in islands]
        for i, t in enumerate(types):
            per[i % len(islands)].append(t)
        ports = []
        for isl, its in zip(islands, per):
            land = set(isl)
            cx = sum(geo.hexes[h]["x"] for h in isl) / len(isl)
            cy = sum(geo.hexes[h]["y"] for h in isl) / len(isl)
            coast = [e["id"] for e in geo.edges
                     if len(geo.edge_hexes[e["id"]]) == 2
                     and sum(h in land for h in geo.edge_hexes[e["id"]]) == 1
                     and all(h in land or tiles[h] == "sea" for h in geo.edge_hexes[e["id"]])]

            def angle(eid):
                a, b = (geo.vertices[i] for i in geo.edges[eid]["v"])
                return math.atan2((a["y"] + b["y"]) / 2 - cy, (a["x"] + b["x"]) / 2 - cx)
            coast.sort(key=angle)
            off = rng.randrange(len(coast))
            used = set()
            for k, t in enumerate(its):
                eid = coast[(off + round(k * len(coast) / len(its))) % len(coast)]
                if used & set(geo.edges[eid]["v"]):
                    continue
                used |= set(geo.edges[eid]["v"])
                ports.append(make_port(geo, eid, t, land))
        return ports

    def setup_board(self):
        g, geo = self.game, self.game.geo
        near_land = {n for h in range(len(geo.hexes)) if g.is_land(h) or g.tiles[h] == "fog"
                     for n in geo.hex_neighbors[h]}
        water = [h for h, t in enumerate(g.tiles) if t == "sea" and len(geo.hex_neighbors[h]) == 6]
        open_water = [h for h in water if h not in near_land]
        g.pirate = g.rng.choice(open_water or water) if water else None

    def on_start(self):
        self._reset_play()

    # ---------- helpers ----------
    def _islands(self):
        """Connected groups of land hexes (revealed ones only)."""
        g, geo = self.game, self.game.geo
        seen, out = set(), []
        for start in range(len(geo.hexes)):
            if start in seen or not g.is_land(start):
                continue
            comp, q = set(), deque([start])
            seen.add(start)
            while q:
                h = q.popleft()
                comp.add(h)
                for n in geo.hex_neighbors[h]:
                    if n not in seen and g.is_land(n):
                        seen.add(n)
                        q.append(n)
            out.append(comp)
        return out

    def _sea_edge(self, e):
        hexes = self.game.geo.edge_hexes[e]
        return len(hexes) == 2 and any(self.game.tiles[h] == "sea" for h in hexes)

    def _near_pirate(self, e):
        return self.game.pirate is not None and self.game.pirate in self.game.geo.edge_hexes[e]

    def legal_ships(self, pid, exclude=None):
        g, geo = self.game, self.game.geo
        out = []
        for e in geo.edges:
            eid = e["id"]
            if eid == exclude or g._edge_taken(eid) or not self._sea_edge(eid) or self._near_pirate(eid):
                continue
            for v in e["v"]:
                b = g.buildings.get(v)
                if b and b["owner"] == pid:
                    out.append(eid)
                    break
                if b is None and any(self.ships.get(o) == pid and o != exclude for o in geo.vertex_edges[v]):
                    out.append(eid)
                    break
        return out

    def setup_ships(self):
        g = self.game
        if g.last_settlement is None:
            return []
        return [e for e in g.geo.vertex_edges[g.last_settlement]
                if not g._edge_taken(e) and self._sea_edge(e) and not self._near_pirate(e)]

    def movable_ships(self, pid):
        g, geo = self.game, self.game.geo
        out = []
        for e, o in self.ships.items():
            if o != pid or e in self.built or self._near_pirate(e):
                continue
            for v in geo.edges[e]["v"]:
                b = g.buildings.get(v)
                linked = (b is not None and b["owner"] == pid) or any(
                    self.ships.get(x) == pid for x in geo.vertex_edges[v] if x != e)
                if not linked:  # an open end of the chain
                    out.append(e)
                    break
        return out

    def ship_moves(self, pid):
        return {e: [t for t in self.legal_ships(pid, exclude=e)] for e in self.movable_ships(pid)}

    def _reveal(self, e, pid):
        g = self.game
        for h in g.geo.edge_hexes[e]:
            if h not in self.hidden:
                continue
            tile, num = self.hidden.pop(h)
            g.tiles[h], g.numbers[h] = tile, num
            who = g._name(pid)
            if tile in RESOURCES:
                g.players[pid]["hand"][tile] += 1
                g._log(f"{who} explored the fog: {tile} (+1 {tile})")
            elif tile == "gold":
                self.gold[pid] = self.gold.get(pid, 0) + 1
                g._log(f"{who} explored the fog: gold! (pick 1)")
            else:
                g._log(f"{who} explored the fog: open sea")
            g._board_view = g._make_board_view()

    def _place_ship(self, pid, e):
        self.ships[e] = pid
        self.built.add(e)
        self._reveal(e, pid)

    # ---------- hooks ----------
    def vertex_ok(self, v, setup):
        if setup and self.start_land is not None:
            return any(h in self.start_land for h in self.game.geo.vertex_hexes[v])
        return True

    def edge_taken(self, e):
        return e in self.ships

    def alt_link_ok(self, e):
        return self._sea_edge(e) and not self._near_pirate(e)

    def trail_edges(self):
        return self.ships

    def sea_owners(self, h):
        return {self.ships[e] for e in self.game.geo.hex_edges[h] if e in self.ships}

    def on_edge_built(self, pid, e, kind):
        self._reveal(e, pid)

    def on_settlement(self, pid, v, when):
        g = self.game
        touching = [isl for isl in self._islands() if any(h in isl for h in g.geo.vertex_hexes[v])]
        if when != "build":
            for isl in touching:
                self.home.setdefault(pid, set()).update(isl)
            if when == "second":
                n = sum(g.tiles[h] == "gold" for h in g.geo.vertex_hexes[v])
                if n:
                    self.gold[pid] = self.gold.get(pid, 0) + n
            return
        home, claimed = self.home.get(pid, set()), self.claimed.setdefault(pid, [])
        for isl in touching:
            if isl & home or any(isl & c for c in claimed):
                continue
            claimed.append(set(isl))
            bonus = g.settings["island_bonus"]
            g._log(f"{g._name(pid)} settled a new island" + (f" (+{bonus} VP)" if bonus else ""))

    def after_roll(self, total):
        g = self.game
        got = {}
        for h, t in enumerate(g.tiles):
            if t != "gold" or g.numbers[h] != total or h == g.bandit:
                continue
            for v in g.geo.hex_vertices[h]:
                b = g.buildings.get(v)
                if b:
                    got[b["owner"]] = got.get(b["owner"], 0) + (2 if b["type"] == "city" else 1)
        for pid, n in got.items():
            self.gold[pid] = self.gold.get(pid, 0) + n
            g._log(f"{g._name(pid)} struck gold: pick {n}")
        if got:
            g.phase = "gold"

    def on_next_turn(self):
        self.built = set()
        self.moved = False

    def vp(self, pid):
        return self.game.settings["island_bonus"] * len(self.claimed.get(pid, []))

    # ---------- actions ----------
    def _a_build_ship(self, pid, a):
        g = self.game
        g._require_build(pid)
        e = g._int(a, "edge", len(g.geo.edges))
        if e not in self.legal_ships(pid):
            raise IllegalAction("Can't build a ship there")
        if sum(1 for o in self.ships.values() if o == pid) >= SHIP_LIMIT:
            raise IllegalAction("No ships left")
        if g.free_roads > 0:  # Road Crew works for ships too
            g.free_roads -= 1
        else:
            if not all(g.players[pid]["hand"][r] >= n for r, n in SHIP_COST.items()):
                raise IllegalAction("Not enough resources for a ship")
            for r, n in SHIP_COST.items():
                g.players[pid]["hand"][r] -= n
        g._log(f"{g._name(pid)} built a ship")
        self._place_ship(pid, e)
        g._update_longest_road()

    def _a_place_ship(self, pid, a):
        g = self.game
        g._require(pid, "setup")
        if g.setup_need != "road":
            raise IllegalAction("Place a settlement first")
        e = g._int(a, "edge", len(g.geo.edges))
        if e not in self.setup_ships():
            raise IllegalAction("The ship must touch your new settlement, on the water")
        self._place_ship(pid, e)
        g.finish_setup_link()

    def _a_move_ship(self, pid, a):
        g = self.game
        g._require(pid, "main")
        if self.moved:
            raise IllegalAction("You already moved a ship this turn")
        src = g._int(a, "from", len(g.geo.edges))
        dst = g._int(a, "to", len(g.geo.edges))
        if src not in self.movable_ships(pid):
            raise IllegalAction("Only a ship at the open end of a line can move (not one built this turn)")
        if dst not in self.legal_ships(pid, exclude=src):
            raise IllegalAction("Can't move the ship there")
        del self.ships[src]
        self.moved = True
        g._log(f"{g._name(pid)} moved a ship")
        self._place_ship(pid, dst)
        g._update_longest_road()

    def _a_pick_gold(self, pid, a):
        g = self.game
        need = self.gold.get(pid, 0)
        if not need:
            raise IllegalAction("No gold to spend")
        picks = a.get("resources")
        if not isinstance(picks, list) or len(picks) != need or any(r not in RESOURCES for r in picks):
            raise IllegalAction(f"Pick {need} resource(s)")
        for r in picks:
            g.players[pid]["hand"][r] += 1
        del self.gold[pid]
        g._log(f"{g._name(pid)} took " + ", ".join(picks) + " for gold")
        if g.phase == "gold" and not self.gold:
            g.phase = "main"

    # ---------- view ----------
    def view(self, out, pid):
        g = self.game
        if pid is None:
            out["ships"] = [{"edge": e, "owner": o} for e, o in self.ships.items()]
            out["costs"]["ship"] = SHIP_COST
            out["gold_pending"] = {str(k): v for k, v in self.gold.items()}
            out["ship_moved"] = self.moved
            for p in out["players"]:
                p["left"]["ship"] = SHIP_LIMIT - sum(1 for o in self.ships.values() if o == p["id"])
                p["islands"] = len(self.claimed.get(p["id"], []))
            return
        me = out["me"]
        me["gold"] = self.gold.get(pid, 0)
        legal = me["legal"]
        if pid != g.actor():
            return
        if g.phase == "setup" and g.setup_need == "road":
            legal["ships"] = self.setup_ships()
        elif g.phase in ("main", "special_build"):
            legal["ships"] = self.legal_ships(pid)
            if g.phase == "main" and not self.moved:
                legal["ship_moves"] = {str(k): v for k, v in self.ship_moves(pid).items() if v}
