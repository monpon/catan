"""5-6 players: large board, between-turn builds, event deck."""
import unittest
from collections import Counter

from hexhold.board import RESOURCES
from hexhold.engine import Game, IllegalAction


def full_game(n, seed=5, **settings):
    g = Game(seed=seed, settings=settings or None)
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


class LargeBoardTests(unittest.TestCase):
    def test_large_board_shape(self):
        g = Game(seed=1, settings={"board_size": "large"})
        self.assertEqual(len(g.geo.hexes), 30)
        c = Counter(g.tiles)
        self.assertEqual((c["desert"], c["wood"], c["brick"], c["ore"]), (2, 6, 5, 5))
        self.assertEqual(sum(n is not None for n in g.numbers), 28)
        self.assertEqual(len(g.ports), 11)
        self.assertEqual(g.tiles[g.bandit], "desert")
        # rows 3-4-5-6-5-4-3
        rows = Counter(h["r"] for h in g.geo.hexes)
        self.assertEqual([rows[r] for r in range(-3, 4)], [3, 4, 5, 6, 5, 4, 3])
        # ports never share a vertex
        verts = [v for p in g.ports for v in p["vertices"]]
        self.assertEqual(len(verts), len(set(verts)))

    def test_auto_grows_with_fifth_player(self):
        g = Game(seed=1)
        for i in range(4):
            g.add_player(f"P{i}")
        self.assertEqual(len(g.geo.hexes), 19)
        g.add_player("P4")
        self.assertEqual(len(g.geo.hexes), 30)
        g.add_player("P5")
        self.assertEqual(len(g.geo.hexes), 30)
        g.add_player("P6")  # the 7th player grows it again
        self.assertEqual(len(g.geo.hexes), 37)
        g.add_player("P7")
        with self.assertRaises(IllegalAction):
            g.add_player("P8")
        g.configure({"board_size": "standard"})
        self.assertEqual(len(g.geo.hexes), 19)
        with self.assertRaises(IllegalAction):
            g.configure({"board_size": "huge"})

    def test_six_player_setup_order(self):
        g = full_game(6)
        self.assertEqual(g.phase, "roll")
        self.assertEqual(sum(1 for b in g.buildings.values()), 12)


class EightPlayerTests(unittest.TestCase):
    def test_xl_board_shape(self):
        g = Game(seed=3, settings={"board_size": "xl"})
        self.assertEqual(len(g.geo.hexes), 37)
        c = Counter(g.tiles)
        self.assertEqual((c["wood"], c["brick"], c["sheep"], c["wheat"], c["ore"], c["desert"]), (7, 6, 8, 8, 6, 2))
        self.assertEqual(sum(n is not None for n in g.numbers), 35)
        self.assertEqual(len(g.ports), 13)
        hot = {h for h, n in enumerate(g.numbers) if n in (6, 8)}
        self.assertFalse(any(set(g.geo.hex_neighbors[h]) & hot for h in hot))

    def test_eight_player_game(self):
        g = full_game(8, build_phase="off")
        self.assertEqual(g.phase, "roll")
        self.assertEqual(len(g.buildings), 16)
        self.assertEqual(len(g.deck), 34)  # bigger development deck
        self.assertTrue(g.build_phase_on())  # always on at 7-8, whatever the setting
        g._forced_dice = (2, 2)
        g.apply(0, {"type": "roll"})
        g.apply(0, {"type": "end_turn"})
        self.assertEqual((g.phase, g.builder), ("special_build", 1))
        for pid in range(1, 8):
            g.apply(pid, {"type": "end_build"})
        self.assertEqual((g.phase, g.current), ("roll", 1))


class BuildPhaseTests(unittest.TestCase):
    def test_window_runs_through_other_players(self):
        g = full_game(5)
        self.assertTrue(g.build_phase_on())
        g._forced_dice = (2, 2)
        g.apply(0, {"type": "roll"})
        g.apply(0, {"type": "end_turn"})
        self.assertEqual((g.phase, g.builder), ("special_build", 1))
        # builder can build, others can't, nobody can roll or trade
        g.players[1]["hand"].update(wood=1, brick=1)
        e = g.legal_roads(1)[0]
        with self.assertRaises(IllegalAction):
            g.apply(2, {"type": "build_road", "edge": g.legal_roads(2)[0]})
        g.apply(1, {"type": "build_road", "edge": e})
        with self.assertRaises(IllegalAction):
            g.apply(1, {"type": "offer_trade", "give": {"ore": 1}, "get": {"wood": 1}})
        self.assertIn("roads", g.view(1)["me"]["legal"])
        for b in (1, 2, 3, 4):
            self.assertEqual(g.builder, b)
            g.apply(b, {"type": "end_build"})
        self.assertEqual((g.phase, g.current, g.builder), ("roll", 1, None))

    def test_card_bought_in_window_is_playable_next_turn(self):
        g = full_game(5)
        g._forced_dice = (2, 2)
        g.apply(0, {"type": "roll"})
        g.apply(0, {"type": "end_turn"})
        g.deck = ["windfall"]
        g.players[1]["hand"].update(sheep=1, wheat=1, ore=1)
        g.apply(1, {"type": "buy_dev"})
        for b in (1, 2, 3, 4):
            g.apply(b, {"type": "end_build"})
        g._forced_dice = (2, 2)
        g.apply(1, {"type": "roll"})
        g.apply(1, {"type": "play_dev", "card": "windfall", "resources": ["ore", "ore"]})

    def test_off_and_forced_on(self):
        g = full_game(5, build_phase="off")
        g._forced_dice = (2, 2)
        g.apply(0, {"type": "roll"})
        g.apply(0, {"type": "end_turn"})
        self.assertEqual((g.phase, g.current), ("roll", 1))
        g2 = full_game(3, build_phase="on")
        g2._forced_dice = (2, 2)
        g2.apply(0, {"type": "roll"})
        g2.apply(0, {"type": "end_turn"})
        self.assertEqual(g2.phase, "special_build")


class EventDeckTests(unittest.TestCase):
    def test_deck_follows_dice_odds_and_reshuffles(self):
        g = full_game(2, dice_mode="cards")
        seen = []
        for _ in range(31):  # 36 cards, reshuffle when < 5 remain
            g.phase, g.current = "roll", 0
            g.players[0]["hand"] = {r: 0 for r in RESOURCES}
            g.players[1]["hand"] = {r: 0 for r in RESOURCES}
            g.apply(0, {"type": "roll"})
            seen.append(sum(g.dice))
            g.phase = "roll"
        c = Counter(seen)
        self.assertLessEqual(c[7], 6)
        self.assertLessEqual(c[2], 1)
        self.assertLessEqual(c[12], 1)
        self.assertEqual(len(g.event_deck), 5)
        g.apply(0, {"type": "roll"})
        g.phase = "roll"
        g.apply(0, {"type": "roll"})
        self.assertEqual(len(g.event_deck), 35)  # reshuffled
        self.assertEqual(g.view()["event_cards_left"], 35)


if __name__ == "__main__":
    unittest.main()
