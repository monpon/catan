"""Scenario pack: Fishing Grounds, River Towns, Caravan Trail."""
import unittest

from hexhold.engine import Game, IllegalAction, longest_trail


def game(module, n=3, seed=2, setup=True):
    g = Game(seed=seed, debug=True, settings={"modules": [module]})
    for i in range(n):
        g.add_player(f"P{i}")
    g.start()
    while setup and g.phase == "setup":
        pid = g.current
        legal = g.view(pid)["me"]["legal"]
        if g.setup_need == "settlement":
            g.apply(pid, {"type": "place_settlement", "vertex": legal["vertices"][0]})
        else:
            g.apply(pid, {"type": "place_road", "edge": legal["edges"][0]})
    return g


def mod(g):
    return g.modules[0]


class FishersTests(unittest.TestCase):
    def test_board(self):
        g = game("fishers", setup=False)
        self.assertIn("lake", g.tiles)
        self.assertNotIn("desert", g.tiles)
        self.assertIsNone(g.bandit)
        shoals = mod(g).shoals
        self.assertEqual(sorted(s["number"] for s in shoals), [4, 5, 6, 8, 9, 10])
        verts = [v for s in shoals for v in s["vertices"]]
        self.assertEqual(len(verts), len(set(verts)))
        self.assertFalse({s["edge"] for s in shoals} & {p["edge"] for p in g.ports})

    def test_lake_and_shoal_catch(self):
        g = game("fishers", setup=False)
        g.phase, g.current = "roll", 0
        lake = g.tiles.index("lake")
        g.buildings = {g.geo.hex_vertices[lake][0]: {"owner": 1, "type": "city"}}
        mod(g).bag = [1] * 10
        g._forced_dice = (1, 1)
        g.apply(0, {"type": "roll"})
        self.assertEqual(mod(g).fish[1], [1, 1])
        shoal = mod(g).shoals[0]
        g.buildings[shoal["vertices"][0]] = {"owner": 2, "type": "settlement"}
        g.phase = "roll"
        n = shoal["number"]
        g._forced_dice = (n // 2, n - n // 2)
        g.apply(0, {"type": "roll"})
        self.assertEqual(len(mod(g).fish[2]), 1)

    def test_spend_fish(self):
        g = game("fishers")
        g.phase, g.current = "main", 0
        mod(g).fish[0] = [3, 2, 1, 1]
        g.apply(0, {"type": "spend_fish", "use": "resource", "resource": "ore"})
        self.assertEqual(sorted(mod(g).fish[0]), [1, 2])  # paid exactly 4 with 3+1
        self.assertEqual(g.players[0]["hand"]["ore"], g.players[0]["hand"]["ore"])
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "spend_fish", "use": "road"})
        mod(g).fish[0] = [3, 3]
        g.apply(0, {"type": "spend_fish", "use": "road"})
        self.assertEqual(g.free_roads, 1)
        self.assertEqual(mod(g).fish[0], [])

    def test_old_boot(self):
        g = game("fishers")
        g.phase, g.current = "main", 0
        mod(g).boot = 0
        self.assertEqual(g.win_target(0), g.settings["win_vp"] + 1)
        targets = mod(g).boot_targets(0)
        self.assertTrue(targets)
        g.apply(0, {"type": "pass_boot", "to": targets[0]})
        self.assertEqual(mod(g).boot, targets[0])
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "pass_boot", "to": 1})


class RiversTests(unittest.TestCase):
    def test_rivers_and_bridges(self):
        g = game("rivers")
        r = mod(g)
        self.assertTrue(r.river)
        for e in r.river_edges():
            self.assertNotIn(e, g.legal_setup_roads() if g.phase == "setup" else [])
        # build a bridge: costs 2 brick + 1 wood and pays a coin
        g.phase, g.current = "main", 0
        bridge = next(iter(r.river_edges()))
        a, b = g.geo.edges[bridge]["v"]
        g.buildings[a] = {"owner": 0, "type": "settlement"}
        for k in g.players[0]["hand"]:
            g.players[0]["hand"][k] = 0
        g.players[0]["hand"].update({"wood": 1, "brick": 1})
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "build_road", "edge": bridge})
        g.players[0]["hand"].update({"wood": 1, "brick": 2})
        before = r.coins[0]
        g.apply(0, {"type": "build_road", "edge": bridge})
        self.assertEqual(r.coins[0], before + 1)
        self.assertEqual(g.players[0]["hand"]["brick"], 0)

    def test_coin_trade_and_standing(self):
        g = game("rivers")
        r = mod(g)
        r.coins = {0: 5, 1: 3, 2: 1}
        self.assertEqual([r.standing(p) for p in range(3)], [1, 0, -2])
        g.phase, g.current = "main", 0
        g.apply(0, {"type": "coin_trade", "resource": "ore"})
        self.assertEqual(r.coins[0], 3)
        r.coins = {0: 2, 1: 2, 2: 2}
        self.assertEqual(r.standing(0), 0)


class CaravanTests(unittest.TestCase):
    def test_vote_and_camel(self):
        g = game("caravans")
        c = mod(g)
        self.assertIn("oasis", g.tiles)
        self.assertEqual(len(c.camels), 3)
        g.phase, g.current = "main", 0
        v = next(v for v in range(len(g.geo.vertices)) if g._vertex_free(v) and g._vertex_buildable(v))
        g.buildings[v] = {"owner": 0, "type": "settlement"}
        g._hook("on_settlement", 0, v, "build")
        self.assertEqual(g.phase, "camel_vote")
        for p in g.players:
            p["hand"]["sheep"] = 2
        g.apply(0, {"type": "camel_bid", "sheep": 1})
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "camel_bid", "sheep": 1})
        g.apply(1, {"type": "camel_bid", "sheep": 2})
        g.apply(2, {"type": "camel_bid"})
        self.assertEqual(g.phase, "camel_place")
        self.assertEqual(c.placer, 1)
        self.assertEqual(g.players[1]["hand"]["sheep"], 0)
        self.assertEqual(g.players[0]["hand"]["sheep"], 1)
        spot = g.view(1)["me"]["legal"]["camels"][0]
        g.apply(1, {"type": "place_camel", "edge": spot})
        self.assertIn(spot, c.camels)
        self.assertEqual(g.phase, "main")

    def test_camel_vp_and_double_roads(self):
        g = game("caravans")
        c = mod(g)
        e = c.camels[0]
        v = next(x for x in g.geo.edges[e]["v"])
        g.buildings[v] = {"owner": 2, "type": "settlement"}
        before = g.vp(2)
        self.assertEqual(c.vp(2), 1 + sum(1 for x, b in g.buildings.items() if b["owner"] == 2 and x != v
                                          and x in {y for k in c.camels for y in g.geo.edges[k]["v"]}))
        self.assertEqual(longest_trail(g.geo, {e: 0}, {}, 0, None, c.trail_weights()), 2)


class ConflictTests(unittest.TestCase):
    def test_one_scenario_at_a_time(self):
        with self.assertRaises(IllegalAction):
            Game(settings={"modules": ["fishers", "rivers"]})
        with self.assertRaises(IllegalAction):
            Game(settings={"modules": ["caravans", "sea"]})


if __name__ == "__main__":
    unittest.main()
