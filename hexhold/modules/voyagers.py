"""Voyagers & Lairs (needs Open Waters): free-sailing vessels, settlers and pirate lairs.

- Vessels (🌲🐑🐑, 3 each) are launched from your coastal towns. Each turn a vessel can sail
  up to 4 sea edges. Sailing past fog reveals it, and no vessel may pass next to the pirate.
- At one of your towns, a vessel takes on cargo, 2 pieces at most:
  - a settler (🌲🧱🐑🌾): unload it on any free shore corner to found a settlement there,
    no road needed. New islands still pay the island bonus.
  - a crew (🐑⛰️): sail next to a pirate lair and storm it. The crews stay at the lair.
    Once enough crews arrive, the lair falls: the biggest contributors take +2 VP, and
    every crew aboard earns its owner a gold pick.
"""
from collections import deque

from ..errors import IllegalAction
from . import Module, register

VESSEL_COST = {"wood": 1, "sheep": 2}
SETTLER_COST = {"wood": 1, "brick": 1, "sheep": 1, "wheat": 1}
CREW_COST = {"sheep": 1, "ore": 1}
MOVES, CAPACITY, VESSEL_LIMIT = 4, 2, 3
LAIR_STRENGTH = {"standard": [2, 3, 3], "large": [2, 3, 3, 4], "xl": [2, 3, 3, 4, 4]}
LAIR_VP = 2


def _pay(game, pid, cost, what):
    hand = game.players[pid]["hand"]
    if not all(hand[r] >= n for r, n in cost.items()):
        raise IllegalAction(f"Not enough cards for {what}")
    for r, n in cost.items():
        hand[r] -= n


@register
class Voyagers(Module):
    key = "voyagers"
    title = "Voyagers & Lairs"
    description = ("Needs Open Waters. Launch vessels (🌲🐑🐑) that sail 4 edges a turn, carry settlers to found towns on "
                   "far shores, and storm pirate lairs with crews (🐑⛰️) for points and gold.")
    requires = ("sea",)
    conflicts = ("raiders", "fishers", "rivers", "caravans")

    def __init__(self, game):
        super().__init__(game)
        self.lairs = []
        self._reset_play()

    def _reset_play(self):
        self.vessels = []      # {"id", "owner", "at", "cargo": [...], "moves"}
        self.next_id = 1
        self.lair_wins = {}    # pid -> lairs won

    def sea(self):
        return next(m for m in self.game.modules if m.key == "sea")

    # ---------- board ----------
    def setup_board(self):
        g, geo = self.game, self.game.geo
        start = self.sea().start_land or set()
        near_start = {n for h in start for n in geo.hex_neighbors[h]} | set(start)
        cands = [h for h, t in enumerate(g.tiles) if t == "sea" and len(geo.hex_neighbors[h]) == 6
                 and h not in near_start and h != g.pirate
                 and any(g.tiles[n] != "sea" for n in geo.hex_neighbors[h])]  # lairs hug a shore
        if not cands:
            cands = [h for h, t in enumerate(g.tiles) if t == "sea" and len(geo.hex_neighbors[h]) == 6 and h != g.pirate]
        strengths = LAIR_STRENGTH[g.wanted_board_size()]
        picks = []
        g.rng.shuffle(cands)
        for h in cands:  # keep lairs apart
            if all(h not in geo.hex_neighbors[p] and h != p for p in picks):
                picks.append(h)
            if len(picks) == len(strengths):
                break
        self.lairs = [{"hex": h, "strength": s, "crews": {}, "cleared": False} for h, s in zip(picks, strengths)]

    def on_start(self):
        self._reset_play()
        for lair in self.lairs:
            lair["crews"], lair["cleared"] = {}, False

    # ---------- helpers ----------
    def _sail_edge(self, e):
        g, geo = self.game, self.game.geo
        hexes = geo.edge_hexes[e]
        return (len(hexes) == 2 and any(g.tiles[h] == "sea" for h in hexes)
                and not (g.pirate is not None and g.pirate in hexes))

    def _vessel(self, pid, a):
        vid = a.get("vessel")
        v = next((x for x in self.vessels if x["id"] == vid), None)
        if v is None or v["owner"] != pid:
            raise IllegalAction("Pick one of your vessels")
        return v

    def _coastal(self, vtx):
        return any(self.game.tiles[h] == "sea" for h in self.game.geo.vertex_hexes[vtx])

    def harbors(self, pid):
        """Your towns that touch open water: where vessels launch and load."""
        return [v for v, b in self.game.buildings.items() if b["owner"] == pid and self._coastal(v)]

    def reach(self, vessel):
        """{vertex: path of edges} reachable within the vessel's remaining moves."""
        geo = self.game.geo
        start = vessel["at"]
        paths, q = {start: []}, deque([start])
        while q:
            v = q.popleft()
            if len(paths[v]) >= vessel["moves"]:
                continue
            for e in geo.vertex_edges[v]:
                if not self._sail_edge(e):
                    continue
                n = next(x for x in geo.edges[e]["v"] if x != v)
                if n not in paths:
                    paths[n] = paths[v] + [e]
                    q.append(n)
        del paths[start]
        return paths

    def _settlers_out(self, pid):
        return sum(v["cargo"].count("settler") for v in self.vessels if v["owner"] == pid)

    def can_found(self, vessel):
        g, v = self.game, vessel["at"]
        return ("settler" in vessel["cargo"] and g._vertex_free(v) and g._vertex_buildable(v)
                and g._count(vessel["owner"], "settlement") < 5)

    def lair_at(self, vessel):
        hexes = self.game.geo.vertex_hexes[vessel["at"]]
        return next((lair for lair in self.lairs if not lair["cleared"] and lair["hex"] in hexes), None)

    # ---------- hooks ----------
    def sea_owners(self, h):
        return {v["owner"] for v in self.vessels if h in self.game.geo.vertex_hexes[v["at"]]}

    def on_next_turn(self):
        for v in self.vessels:
            v["moves"] = MOVES

    def vp(self, pid):
        return LAIR_VP * self.lair_wins.get(pid, 0)

    # ---------- actions ----------
    def _a_build_vessel(self, pid, a):
        g = self.game
        g._require_build(pid)
        at = g._int(a, "vertex", len(g.geo.vertices))
        if at not in self.harbors(pid):
            raise IllegalAction("Launch vessels from one of your coastal towns")
        if sum(1 for v in self.vessels if v["owner"] == pid) >= VESSEL_LIMIT:
            raise IllegalAction("No vessels left")
        _pay(g, pid, VESSEL_COST, "a vessel")
        self.vessels.append({"id": self.next_id, "owner": pid, "at": at, "cargo": [], "moves": 0})
        self.next_id += 1
        g._log(f"{g._name(pid)} launched a vessel")

    def _a_load_vessel(self, pid, a):
        g = self.game
        g._require_build(pid)
        v = self._vessel(pid, a)
        cargo = a.get("cargo")
        if cargo not in ("settler", "crew"):
            raise IllegalAction("Load a settler or a crew")
        if v["at"] not in self.harbors(pid):
            raise IllegalAction("Vessels load at your own towns")
        if len(v["cargo"]) >= CAPACITY:
            raise IllegalAction("The vessel is full")
        if cargo == "settler" and g._count(pid, "settlement") + self._settlers_out(pid) >= 5:
            raise IllegalAction("No settlements left for a settler")
        _pay(g, pid, SETTLER_COST if cargo == "settler" else CREW_COST, f"a {cargo}")
        v["cargo"].append(cargo)
        g._log(f"{g._name(pid)} took a {cargo} aboard")

    def _a_sail(self, pid, a):
        g = self.game
        g._require(pid, "main")
        v = self._vessel(pid, a)
        to = g._int(a, "to", len(g.geo.vertices))
        paths = self.reach(v)
        if to not in paths:
            raise IllegalAction("The vessel can't reach there this turn")
        v["at"], v["moves"] = to, v["moves"] - len(paths[to])
        for e in paths[to]:
            self.sea()._reveal(e, pid)
        g._log(f"{g._name(pid)}'s vessel sails on")

    def _a_found(self, pid, a):
        g = self.game
        g._require(pid, "main")
        v = self._vessel(pid, a)
        if not self.can_found(v):
            raise IllegalAction("No settler, or the shore here isn't free")
        v["cargo"].remove("settler")
        g.buildings[v["at"]] = {"owner": pid, "type": "settlement"}
        g._log(f"{g._name(pid)}'s settlers found a town")
        g._hook("on_settlement", pid, v["at"], "build")
        g._update_longest_road()

    def _a_storm_lair(self, pid, a):
        g = self.game
        g._require(pid, "main")
        v = self._vessel(pid, a)
        lair = self.lair_at(v)
        crews = v["cargo"].count("crew")
        if lair is None or not crews:
            raise IllegalAction("Bring crews next to a pirate lair")
        v["cargo"] = [c for c in v["cargo"] if c != "crew"]
        lair["crews"][pid] = lair["crews"].get(pid, 0) + crews
        g._log(f"{g._name(pid)} lands {crews} crew at a pirate lair")
        if sum(lair["crews"].values()) >= lair["strength"]:
            lair["cleared"] = True
            top = max(lair["crews"].values())
            for o, n in lair["crews"].items():
                sea = self.sea()
                sea.gold[o] = sea.gold.get(o, 0) + n
                if n == top:
                    self.lair_wins[o] = self.lair_wins.get(o, 0) + 1
                    g._log(f"{g._name(o)} breaks the pirate lair (+{LAIR_VP} VP)")

    # ---------- view ----------
    def view(self, out, pid):
        g = self.game
        if pid is None:
            out["vessels"] = [dict(v) for v in self.vessels]
            out["lairs"] = [{"hex": l["hex"], "strength": l["strength"], "cleared": l["cleared"],
                             "crews": sum(l["crews"].values())} for l in self.lairs]
            out["costs"].update({"vessel": VESSEL_COST, "settler": SETTLER_COST, "crew": CREW_COST})
            for p in out["players"]:
                p["lairs"] = self.lair_wins.get(p["id"], 0)
            return
        me = out["me"]
        mine = [v for v in self.vessels if v["owner"] == pid]
        harbors = set(self.harbors(pid))
        me["vessels"] = [{
            "id": v["id"], "at": v["at"], "cargo": v["cargo"], "moves": v["moves"],
            "at_harbor": v["at"] in harbors,
            "can_found": self.can_found(v),
            "can_storm": bool(self.lair_at(v) and "crew" in v["cargo"]),
            "reach": sorted(self.reach(v)) if g.phase == "main" and pid == g.current else [],
        } for v in mine]
        if pid == g.actor() and g.phase in ("main", "special_build"):
            me["legal"]["vessel_spots"] = sorted(harbors) if len(mine) < VESSEL_LIMIT else []
