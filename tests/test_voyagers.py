"""Voyagers & Lairs: vessels, settlers, crews and pirate lairs (on top of Open Waters)."""
import unittest

from hexhold.engine import Game, IllegalAction


def vg_game(n=3, seed=4, sea_map="isles"):
    g = Game(seed=seed, debug=True, settings={"modules": ["voyagers", "sea"], "sea_map": sea_map})
    for i in range(n):
        g.add_player(f"P{i}")
    g.start()
    while g.phase == "setup":
        pid = g.current
        legal = g.view(pid)["me"]["legal"]
        if g.setup_need == "settlement":
            coastal = [v for v in legal["vertices"] if any(g.tiles[h] == "sea" for h in g.geo.vertex_hexes[v])]
            g.apply(pid, {"type": "place_settlement", "vertex": (coastal or legal["vertices"])[0]})
        else:
            g.apply(pid, {"type": "place_road", "edge": legal["edges"][0]})
    g.phase, g.current = "main", 0
    return g


def vg(g):
    return next(m for m in g.modules if m.key == "voyagers")


def rich(g, pid=0):
    for k in g.players[pid]["hand"]:
        g.players[pid]["hand"][k] = 10


class VoyagerTests(unittest.TestCase):
    def test_requires_sea(self):
        with self.assertRaises(IllegalAction):
            Game(settings={"modules": ["voyagers"]})
        g = Game(settings={"modules": ["voyagers", "sea"]})
        self.assertEqual([m.key for m in g.modules], ["sea", "voyagers"])
        self.assertTrue(vg(g).lairs)
        for lair in vg(g).lairs:
            self.assertEqual(g.tiles[lair["hex"]], "sea")

    def test_launch_load_sail(self):
        g = vg_game()
        v = vg(g)
        rich(g)
        harbor = v.harbors(0)[0]
        g.apply(0, {"type": "build_vessel", "vertex": harbor})
        ship = v.vessels[0]
        self.assertEqual(ship["moves"], 0)  # launched this turn: sails next turn
        g.apply(0, {"type": "load_vessel", "vessel": ship["id"], "cargo": "settler"})
        g.apply(0, {"type": "load_vessel", "vessel": ship["id"], "cargo": "crew"})
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "load_vessel", "vessel": ship["id"], "cargo": "crew"})  # full
        v.on_next_turn()
        reach = v.reach(ship)
        self.assertTrue(reach)
        self.assertTrue(all(len(p) <= 4 for p in reach.values()))
        far = max(reach, key=lambda x: len(reach[x]))
        g.apply(0, {"type": "sail", "vessel": ship["id"], "to": far})
        self.assertEqual(ship["at"], far)
        self.assertEqual(ship["moves"], 4 - len(reach[far]))
        with self.assertRaises(IllegalAction):
            g.apply(1, {"type": "sail", "vessel": ship["id"], "to": harbor})

    def test_found_town_on_far_shore(self):
        g = vg_game()
        v = vg(g)
        rich(g)
        g.apply(0, {"type": "build_vessel", "vertex": v.harbors(0)[0]})
        ship = v.vessels[0]
        ship["cargo"] = ["settler"]
        home = g.modules[0].home[0]
        target = next(x for x in range(len(g.geo.vertices)) if g._vertex_free(x) and g._vertex_buildable(x)
                      and v._coastal(x) and not any(h in home for h in g.geo.vertex_hexes[x]))
        ship["at"] = target
        before = g.vp(0)
        g.apply(0, {"type": "found", "vessel": ship["id"]})
        self.assertEqual(g.buildings[target], {"owner": 0, "type": "settlement"})
        self.assertEqual(ship["cargo"], [])
        self.assertEqual(g.vp(0), before + 1 + g.settings["island_bonus"])

    def test_storm_lair(self):
        g = vg_game()
        v = vg(g)
        rich(g)
        rich(g, 1)
        lair = v.lairs[0]
        spot = g.geo.hex_vertices[lair["hex"]][0]
        g.apply(0, {"type": "build_vessel", "vertex": v.harbors(0)[0]})
        a = v.vessels[0]
        a["at"], a["cargo"] = spot, ["crew"] * min(2, lair["strength"] - 1)
        g.apply(0, {"type": "storm_lair", "vessel": a["id"]})
        self.assertFalse(lair["cleared"])
        g.current = 1
        g.apply(1, {"type": "build_vessel", "vertex": v.harbors(1)[0]})
        b = v.vessels[1]
        b["at"], b["cargo"] = spot, ["crew", "crew"]
        g.apply(1, {"type": "storm_lair", "vessel": b["id"]})
        self.assertTrue(lair["cleared"])
        sea = g.modules[0]
        self.assertEqual(sea.gold.get(1), 2)
        winner = max(lair["crews"], key=lambda p: lair["crews"][p])
        self.assertEqual(v.vp(winner), 2)

    def test_pirate_blocks_and_robs_vessels(self):
        g = vg_game()
        v = vg(g)
        rich(g)
        g.apply(0, {"type": "build_vessel", "vertex": v.harbors(0)[0]})
        ship = v.vessels[0]
        sea_hex = next(h for h in g.geo.vertex_hexes[ship["at"]] if g.tiles[h] == "sea")
        self.assertIn(0, g._hex_owners(sea_hex))
        g.pirate = sea_hex
        v.on_next_turn()
        for path in v.reach(ship).values():
            for e in path:
                self.assertNotIn(sea_hex, g.geo.edge_hexes[e])


if __name__ == "__main__":
    unittest.main()
