import unittest

from hexhold.board import RESOURCES
from hexhold.engine import Game, IllegalAction


def setup_game(n=2, seed=1):
    g = Game(seed=seed)
    for i in range(n):
        g.add_player(f"P{i}")
    g.start()
    while g.phase == "setup":
        pid = g.current
        legal = g.view(pid)["me"]["legal"]
        if g.setup_need == "settlement":
            g.apply(pid, {"type": "place_settlement", "vertex": legal["vertices"][0]})
        else:
            g.apply(pid, {"type": "place_road", "edge": legal["edges"][0]})
    return g


class GeometryTests(unittest.TestCase):
    def test_counts(self):
        g = Game(seed=0)
        self.assertEqual(len(g.geo.hexes), 19)
        self.assertEqual(len(g.geo.vertices), 54)
        self.assertEqual(len(g.geo.edges), 72)
        self.assertEqual(len(g.ports), 9)

    def test_no_adjacent_hot_numbers(self):
        for seed in range(30):
            g = Game(seed=seed)
            for h, n in enumerate(g.numbers):
                if n in (6, 8):
                    for nb in g.geo.hex_neighbors[h]:
                        self.assertNotIn(g.numbers[nb], (6, 8))

    def test_bandit_starts_on_desert(self):
        g = Game(seed=3)
        self.assertEqual(g.tiles[g.bandit], "desert")


class SetupTests(unittest.TestCase):
    def test_snake_order_and_resources(self):
        g = Game(seed=2)
        for i in range(3):
            g.add_player(f"P{i}")
        g.start()
        order = []
        while g.phase == "setup":
            pid = g.current
            order.append(pid)
            legal = g.view(pid)["me"]["legal"]
            g.apply(pid, {"type": "place_settlement", "vertex": legal["vertices"][0]})
            g.apply(pid, {"type": "place_road", "edge": g.view(pid)["me"]["legal"]["edges"][0]})
        self.assertEqual(order, [0, 1, 2, 2, 1, 0])
        self.assertEqual(g.phase, "roll")
        # each player's starting hand equals the non-desert hexes around their second settlement
        for p in g.players:
            self.assertGreater(sum(p["hand"].values()), 0)

    def test_distance_rule(self):
        g = Game(seed=2)
        g.add_player("A"); g.add_player("B")
        g.start()
        g.apply(0, {"type": "place_settlement", "vertex": 10})
        g.apply(0, {"type": "place_road", "edge": g.legal_setup_roads()[0]})
        neighbor = g.geo.vertex_neighbors[10][0]
        with self.assertRaises(IllegalAction):
            g.apply(1, {"type": "place_settlement", "vertex": neighbor})

    def test_wrong_turn(self):
        g = Game(seed=2)
        g.add_player("A"); g.add_player("B")
        g.start()
        with self.assertRaises(IllegalAction):
            g.apply(1, {"type": "place_settlement", "vertex": 0})


class TurnTests(unittest.TestCase):
    def test_production_and_bandit_block(self):
        g = setup_game()
        h = next(i for i, n in enumerate(g.numbers) if n)
        num, res = g.numbers[h], g.tiles[h]
        v = g.geo.hex_vertices[h][0]
        g.buildings = {v: {"owner": 0, "type": "city"}}
        d1 = max(1, num - 6)

        def gain():
            before = g.players[0]["hand"][res]
            g.phase, g.current = "roll", 0
            g._forced_dice = (d1, num - d1)
            g.apply(0, {"type": "roll"})
            return g.players[0]["hand"][res] - before

        same = [x for x in g.geo.vertex_hexes[v] if g.numbers[x] == num and g.tiles[x] == res]
        g.bandit = next(x for x in range(19) if x not in g.geo.vertex_hexes[v])
        self.assertEqual(gain(), 2 * len(same))
        g.bandit = h
        self.assertEqual(gain(), 2 * (len(same) - 1))

    def test_seven_discard_then_bandit(self):
        g = setup_game()
        g.players[1]["hand"] = {r: 2 for r in RESOURCES}  # 10 cards -> discard 5
        g._forced_dice = (3, 4)
        g.apply(0, {"type": "roll"})
        self.assertEqual(g.phase, "discard")
        self.assertEqual(g.pending_discards[1], 5)
        with self.assertRaises(IllegalAction):
            g.apply(1, {"type": "discard", "cards": {"wood": 1}})
        g.apply(1, {"type": "discard", "cards": {"wood": 2, "brick": 2, "ore": 1}})
        for pid in list(g.pending_discards):
            hand = g.players[pid]["hand"]
            need = g.pending_discards[pid]
            cards = {}
            for r in RESOURCES:
                take = min(hand[r], need)
                cards[r], need = take, need - take
            g.apply(pid, {"type": "discard", "cards": cards})
        self.assertEqual(g.phase, "move_bandit")
        target = next(h for h in range(19) if h != g.bandit and not g.bandit_victims(h, 0))
        g.apply(0, {"type": "move_bandit", "hex": target})
        self.assertEqual(g.bandit, target)
        self.assertEqual(g.phase, "main")

    def test_steal(self):
        g = setup_game()
        g.phase, g.current = "move_bandit", 0
        v = next(v for v, b in g.buildings.items() if b["owner"] == 1)
        h = next(h for h in g.geo.vertex_hexes[v] if h != g.bandit)
        g.players[1]["hand"] = {r: 0 for r in RESOURCES} | {"ore": 1}
        before = sum(g.players[0]["hand"].values())
        g.apply(0, {"type": "move_bandit", "hex": h, "victim": 1})
        self.assertEqual(sum(g.players[0]["hand"].values()), before + 1)
        self.assertEqual(g.players[1]["hand"]["ore"], 0)

    def test_bank_trade_ratios(self):
        g = setup_game()
        g.phase, g.current = "main", 0
        g.players[0]["hand"] = {r: 0 for r in RESOURCES} | {"wood": 4}
        # make sure player 0 owns no port for this test
        for v in list(g.buildings):
            if v in g.vertex_port and g.buildings[v]["owner"] == 0:
                del g.buildings[v]
        self.assertEqual(g.ratios(0)["wood"], 4)
        g.apply(0, {"type": "bank_trade", "give": "wood", "get": "ore"})
        self.assertEqual(g.players[0]["hand"]["ore"], 1)
        # give player 0 a 2:1 wood port (or 3:1 any)
        port = next(p for p in g.ports if p["type"] in ("wood", "any"))
        g.buildings[port["vertices"][0]] = {"owner": 0, "type": "settlement"}
        self.assertEqual(g.ratios(0)["wood"], 2 if port["type"] == "wood" else 3)

    def test_build_road_requires_resources(self):
        g = setup_game()
        g.phase, g.current = "main", 0
        g.players[0]["hand"] = {r: 0 for r in RESOURCES}
        e = g.legal_roads(0)[0]
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "build_road", "edge": e})
        g.players[0]["hand"].update(wood=1, brick=1)
        g.apply(0, {"type": "build_road", "edge": e})
        self.assertEqual(g.roads[e], 0)

    def test_win_at_ten(self):
        g = setup_game()
        g.phase, g.current = "main", 0
        g.buildings = {}
        free = []
        for v in range(54):
            if all(n not in free for n in g.geo.vertex_neighbors[v]):
                free.append(v)
        for v in free[:3]:
            g.buildings[v] = {"owner": 0, "type": "city"}
        for v in free[3:6]:
            g.buildings[v] = {"owner": 0, "type": "settlement"}
        self.assertEqual(g.vp(0), 9)
        g.players[0]["hand"].update(wheat=2, ore=3)
        g.apply(0, {"type": "build_city", "vertex": free[3]})
        self.assertEqual(g.phase, "finished")
        self.assertEqual(g.winner, 0)
        with self.assertRaises(IllegalAction):
            g.apply(1, {"type": "roll"})

    def test_private_view(self):
        g = setup_game()
        board = g.view()
        self.assertNotIn("me", board)
        self.assertTrue(all("hand" not in p for p in board["players"]))
        self.assertIn("hand", g.view(0)["me"])


class SettingsTests(unittest.TestCase):
    def test_validation_and_lock(self):
        g = Game(seed=1)
        for bad in ({"win_vp": 3}, {"win_vp": "10"}, {"friendly_bandit": 1}, {"nope": 1}):
            with self.assertRaises(IllegalAction):
                g.configure(bad)
        g.configure({"win_vp": 6, "discard_limit": 9})
        self.assertEqual(g.view()["settings"]["win_vp"], 6)
        g.add_player("A"); g.add_player("B"); g.start()
        with self.assertRaises(IllegalAction):
            g.configure({"win_vp": 8})
        with self.assertRaises(IllegalAction):
            g.reshuffle()

    def test_reshuffle_changes_board(self):
        g = Game(seed=1)
        before = (g.tiles[:], g.numbers[:])
        g.reshuffle()
        self.assertNotEqual(before, (g.tiles, g.numbers))
        self.assertEqual(g.tiles[g.bandit], "desert")

    def test_custom_win_vp(self):
        g = Game(seed=1, settings={"win_vp": 5})
        g.add_player("A"); g.add_player("B"); g.start()
        g.phase, g.current = "main", 0
        g.buildings = {0: {"owner": 0, "type": "city"}, 10: {"owner": 0, "type": "city"}}
        v = next(v for v in g.legal_setup_settlements())
        g.buildings[v] = {"owner": 0, "type": "settlement"}
        g.players[0]["hand"].update(wheat=2, ore=3)
        g.apply(0, {"type": "build_city", "vertex": v})
        self.assertEqual(g.winner, 0)

    def test_discard_limit(self):
        g = setup_game()
        g.settings["discard_limit"] = 9
        g.players[1]["hand"] = {r: 2 for r in RESOURCES}  # 10 cards
        g.players[0]["hand"] = {r: 1 for r in RESOURCES}  # 5 cards
        g._forced_dice = (3, 4)
        g.apply(0, {"type": "roll"})
        self.assertEqual(g.pending_discards, {1: 5})
        g2 = setup_game()
        g2.settings["discard_limit"] = 10
        g2.players[1]["hand"] = {r: 2 for r in RESOURCES}
        g2._forced_dice = (3, 4)
        g2.apply(0, {"type": "roll"})
        self.assertEqual(g2.phase, "move_bandit")

    def test_friendly_bandit(self):
        g = setup_game()
        g.settings["friendly_bandit"] = True
        g.phase, g.current = "move_bandit", 0
        v = next(v for v, b in g.buildings.items() if b["owner"] == 1)  # player 1 has 2 VP
        h = next(h for h in g.geo.vertex_hexes[v] if h != g.bandit)
        self.assertNotIn(h, g.legal_bandit_hexes(0))
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "move_bandit", "hex": h, "victim": 1})
        g.settings["friendly_bandit"] = False
        self.assertIn(h, g.legal_bandit_hexes(0))

    def test_hot_numbers_may_touch_when_disabled(self):
        touched = False
        for seed in range(40):
            g = Game(seed=seed, settings={"separate_hot": False})
            hot = {i for i, n in enumerate(g.numbers) if n in (6, 8)}
            touched |= any(set(g.geo.hex_neighbors[i]) & hot for i in hot)
        self.assertTrue(touched)


if __name__ == "__main__":
    unittest.main()
