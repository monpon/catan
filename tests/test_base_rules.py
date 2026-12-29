"""Dev cards, Longest Road / Largest Army, player trades, module hooks."""
import unittest

from hexhold import modules as mods
from hexhold.board import RESOURCES
from hexhold.engine import Game, IllegalAction, longest_trail
from tests.test_engine import setup_game


def main_phase(g, pid=0):
    g.phase, g.current = "main", pid
    return g


def path_edges(g, n, start=0):
    """A simple path of n edges starting at vertex `start` (its vertices returned too)."""
    def walk(verts, edges):
        if len(edges) == n:
            return edges, verts
        v = verts[-1]
        for e in g.geo.vertex_edges[v]:
            a, b = g.geo.edges[e]["v"]
            nxt = b if a == v else a
            if nxt not in verts:
                found = walk(verts + [nxt], edges + [e])
                if found:
                    return found
        return None
    return walk([start], [])


class DevCardTests(unittest.TestCase):
    def test_buy_and_wait_a_turn(self):
        g = main_phase(setup_game())
        g.deck = ["windfall"]
        g.players[0]["hand"].update(sheep=1, wheat=1, ore=1)
        g.apply(0, {"type": "buy_dev"})
        self.assertEqual(g.players[0]["dev_new"]["windfall"], 1)
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "play_dev", "card": "windfall", "resources": ["ore", "ore"]})
        g.apply(0, {"type": "end_turn"})
        self.assertEqual(g.players[0]["dev"]["windfall"], 1)
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "buy_dev"})  # deck empty

    def test_windfall_and_one_per_turn(self):
        g = main_phase(setup_game())
        g.players[0]["dev"].update(windfall=1, market=1)
        before = g.players[0]["hand"]["ore"]
        g.apply(0, {"type": "play_dev", "card": "windfall", "resources": ["ore", "ore"]})
        self.assertEqual(g.players[0]["hand"]["ore"], before + 2)
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "play_dev", "card": "market", "resource": "ore"})

    def test_market_takes_everything(self):
        g = main_phase(setup_game())
        g.players[0]["dev"]["market"] = 1
        g.players[1]["hand"]["wheat"] = 4
        mine = g.players[0]["hand"]["wheat"]
        g.apply(0, {"type": "play_dev", "card": "market", "resource": "wheat"})
        self.assertEqual(g.players[1]["hand"]["wheat"], 0)
        self.assertEqual(g.players[0]["hand"]["wheat"], mine + 4)

    def test_road_crew_free_roads(self):
        g = main_phase(setup_game())
        g.players[0]["dev"]["road_crew"] = 1
        g.players[0]["hand"] = {r: 0 for r in RESOURCES}
        g.apply(0, {"type": "play_dev", "card": "road_crew"})
        for _ in range(2):
            g.apply(0, {"type": "build_road", "edge": g.legal_roads(0)[0]})
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "build_road", "edge": g.legal_roads(0)[0]})

    def test_soldier_before_roll_returns_to_roll(self):
        g = setup_game()
        g.players[0]["dev"]["soldier"] = 1
        g.apply(0, {"type": "play_dev", "card": "soldier"})
        self.assertEqual(g.phase, "move_bandit")
        target = next(h for h in g.legal_bandit_hexes(0) if not g.bandit_victims(h, 0))
        g.apply(0, {"type": "move_bandit", "hex": target})
        self.assertEqual(g.phase, "roll")

    def test_largest_army(self):
        g = main_phase(setup_game())
        g.players[0]["soldiers"] = 2
        g.players[0]["dev"]["soldier"] = 1
        g.apply(0, {"type": "play_dev", "card": "soldier"})
        self.assertEqual(g.largest_army, 0)
        self.assertEqual(g.vp(0), 4)
        g.players[1]["soldiers"] = 3
        g._update_largest_army(1)  # tie doesn't steal
        self.assertEqual(g.largest_army, 0)
        g.players[1]["soldiers"] = 4
        g._update_largest_army(1)
        self.assertEqual(g.largest_army, 1)

    def test_hidden_monuments_win(self):
        g = main_phase(setup_game())
        g.players[0]["dev"]["monument"] = 5
        self.assertEqual(g.vp(0), 2)  # public
        g.settings["win_vp"] = 7
        g.players[0]["hand"]["wood"] = 4
        g.apply(0, {"type": "bank_trade", "give": "wood", "get": "ore"})
        self.assertEqual(g.winner, 0)


class LongestRoadTests(unittest.TestCase):
    def test_trail_and_cut(self):
        g = setup_game()
        g.roads, g.buildings = {}, {}
        edges, verts = path_edges(g, 6)
        for e in edges:
            g.roads[e] = 0
        self.assertEqual(longest_trail(g.geo, g.roads, g.buildings, 0), 6)
        g._update_longest_road()
        self.assertEqual(g.longest_road, 0)
        # an opponent settlement in the middle cuts it to 3 + 3 -> award lost
        g.buildings[verts[3]] = {"owner": 1, "type": "settlement"}
        g._update_longest_road()
        self.assertEqual(longest_trail(g.geo, g.roads, g.buildings, 0), 3)
        self.assertIsNone(g.longest_road)

    def test_branch_counts_longest_arm(self):
        g = setup_game()
        g.roads, g.buildings = {}, {}
        edges, verts = path_edges(g, 4)
        for e in edges:
            g.roads[e] = 0
        spur = next(e for e in g.geo.vertex_edges[verts[2]] if e not in edges)
        g.roads[spur] = 0
        self.assertEqual(longest_trail(g.geo, g.roads, g.buildings, 0), 4)


class TradeTests(unittest.TestCase):
    def test_offer_accept_confirm(self):
        g = main_phase(setup_game())
        g.players[0]["hand"] = {r: 0 for r in RESOURCES} | {"wood": 2}
        g.players[1]["hand"] = {r: 0 for r in RESOURCES} | {"ore": 1}
        g.apply(0, {"type": "offer_trade", "give": {"wood": 2}, "get": {"ore": 1}})
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "confirm_trade", "with": 1})  # not accepted yet
        g.apply(1, {"type": "respond_trade", "accept": True})
        g.apply(0, {"type": "confirm_trade", "with": 1})
        self.assertEqual(g.players[0]["hand"]["ore"], 1)
        self.assertEqual(g.players[1]["hand"]["wood"], 2)
        self.assertIsNone(g.trade)

    def test_bad_offers(self):
        g = main_phase(setup_game())
        g.players[0]["hand"] = {r: 0 for r in RESOURCES} | {"wood": 1}
        for give, get in (({"wood": 2}, {"ore": 1}), ({"wood": 1}, {}), ({"wood": 1}, {"wood": 1}), ({"wood": -1}, {"ore": 1})):
            with self.assertRaises(IllegalAction):
                g.apply(0, {"type": "offer_trade", "give": give, "get": get})
        with self.assertRaises(IllegalAction):
            g.apply(1, {"type": "offer_trade", "give": {"ore": 1}, "get": {"wood": 1}})  # not their turn

    def test_cant_accept_without_cards_and_turn_end_clears(self):
        g = main_phase(setup_game())
        g.players[0]["hand"]["wood"] = 1
        g.players[1]["hand"]["ore"] = 0
        g.apply(0, {"type": "offer_trade", "give": {"wood": 1}, "get": {"ore": 1}})
        with self.assertRaises(IllegalAction):
            g.apply(1, {"type": "respond_trade", "accept": True})
        g.apply(0, {"type": "end_turn"})
        self.assertIsNone(g.trade)

    def test_private_info(self):
        g = setup_game()
        g.players[0]["dev"]["monument"] = 1
        board = g.view()
        self.assertEqual(board["players"][0]["vp"], 2)
        self.assertEqual(g.view(0)["me"]["vp_total"], 3)
        self.assertNotIn("dev", board["players"][0])


class ModuleHookTests(unittest.TestCase):
    def setUp(self):
        @mods.register
        class Bonus(mods.Module):
            key, title = "test_bonus", "Test bonus"
            conflicts = ("test_other",)

            def vp(self, pid):
                return 1

            def _a_shout(self, pid, a):
                self.game._log("shout")

        @mods.register
        class Other(mods.Module):
            key, title = "test_other", "Other"

    def tearDown(self):
        mods.REGISTRY.pop("test_bonus", None)
        mods.REGISTRY.pop("test_other", None)

    def test_hooks(self):
        g = Game(seed=1)
        g.configure({"modules": ["test_bonus"]})
        g.add_player("A"); g.add_player("B")
        self.assertEqual(g.vp(0), 1)
        g.start()
        g.apply(0, {"type": "shout"})
        self.assertIn("shout", g.log)
        with self.assertRaises(IllegalAction):
            Game(settings={"modules": ["test_bonus", "test_other"]})
        with self.assertRaises(IllegalAction):
            Game(settings={"modules": ["nope"]})


if __name__ == "__main__":
    unittest.main()


class TribeTests(unittest.TestCase):
    def test_auto_assign_unique_and_switch(self):
        from hexhold.engine import TRIBES
        g = Game(seed=1)
        a = g.add_player("A")
        b = g.add_player("B", "lumen")
        self.assertEqual(g.players[a]["tribe"], next(iter(TRIBES)))
        self.assertEqual(g.players[b]["color"], TRIBES["lumen"][1])
        with self.assertRaises(IllegalAction):
            g.add_player("C", "lumen")  # taken
        with self.assertRaises(IllegalAction):
            g.add_player("C", "nope")
        with self.assertRaises(IllegalAction):
            g.apply(a, {"type": "choose_tribe", "tribe": "lumen"})
        g.apply(a, {"type": "choose_tribe", "tribe": "cog"})
        self.assertEqual(g.players[a]["accent"], TRIBES["cog"][2])
        g.apply(b, {"type": "choose_tribe", "tribe": "lumen"})  # re-picking your own is fine
        g.start()
        with self.assertRaises(IllegalAction):
            g.apply(a, {"type": "choose_tribe", "tribe": "moss"})
        v = g.view()
        self.assertEqual(len(v["tribes"]), 10)
        self.assertEqual(v["players"][0]["tribe"], "cog")

    def test_ten_distinct_colors(self):
        from hexhold.engine import TRIBES
        self.assertEqual(len(TRIBES), 10)
        self.assertEqual(len({c for _, c, _, _ in TRIBES.values()}), 10)

    def test_reset_keeps_tribes(self):
        from hexhold.server import GameRoom
        room = GameRoom(seed=1)
        room.join("A", "frost")
        room.join("B", "sun")
        room.reset()
        self.assertEqual([p["tribe"] for p in room.game.players], ["frost", "sun"])
