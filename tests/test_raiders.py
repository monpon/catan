"""Raiders & Guilds: commodities, guilds, metropolis, knights, raids, walls, progress cards."""
import unittest

from hexhold.board import RESOURCES
from hexhold.engine import Game, IllegalAction
from hexhold.modules.raiders import CARD_INFO, PROGRESS, RAID_STEPS


def rg_game(n=3, seed=6, setup=True):
    g = Game(seed=seed, debug=True, settings={"modules": ["raiders"]})
    for i in range(n):
        g.add_player(f"P{i}")
    g.start()
    if setup:
        while g.phase == "setup":
            pid = g.current
            legal = g.view(pid)["me"]["legal"]
            if g.setup_need == "settlement":
                g.apply(pid, {"type": "place_settlement", "vertex": legal["vertices"][0]})
            else:
                g.apply(pid, {"type": "place_road", "edge": legal["edges"][0]})
    return g


def rd(g):
    return g.modules[0]


def give(g, pid, **cards):
    for k, n in cards.items():
        g.players[pid]["hand"][k] += n


def empty(g, pid):
    for k in g.players[pid]["hand"]:
        g.players[pid]["hand"][k] = 0


def to_main(g, pid=0):
    g.phase, g.current = "main", pid


class SetupAndProductionTests(unittest.TestCase):
    def test_second_placement_is_a_city_and_hands_have_commodities(self):
        g = rg_game()
        for p in g.players:
            cities = [b for b in g.buildings.values() if b["owner"] == p["id"] and b["type"] == "city"]
            self.assertEqual(len(cities), 1)
            self.assertIn("paper", p["hand"])
        self.assertEqual(g.deck, [])
        self.assertFalse(g.view()["dev_enabled"])
        with self.assertRaises(IllegalAction):
            to_main(g)
            g.apply(0, {"type": "buy_dev"})

    def test_city_on_forest_makes_paper(self):
        g = rg_game(setup=False)
        h = g.tiles.index("wood")
        v = g.geo.hex_vertices[h][0]
        g.buildings = {v: {"owner": 0, "type": "city"}}
        g.bandit = g.tiles.index("desert")
        empty(g, 0)
        g._produce(g.numbers[h])
        hand = g.players[0]["hand"]
        self.assertGreaterEqual(hand["wood"], 1)
        self.assertGreaterEqual(hand["paper"], 1)

    def test_bandit_waits_for_first_raid(self):
        g = rg_game()
        g._forced_dice = (3, 4)
        g.phase, g.current = "roll", 0
        for p in g.players:
            empty(g, p["id"])
        g.apply(0, {"type": "roll"})
        self.assertEqual(g.phase, "main")
        rd(g).raids = 1
        g.phase = "roll"
        g._forced_dice = (3, 4)
        g.apply(0, {"type": "roll"})
        self.assertEqual(g.phase, "move_bandit")

    def test_walls_raise_hand_limit(self):
        g = rg_game()
        to_main(g)
        city = next(v for v, b in g.buildings.items() if b["owner"] == 0 and b["type"] == "city")
        give(g, 0, brick=2)
        g.apply(0, {"type": "build_wall", "vertex": city})
        self.assertEqual(g.discard_limit(0), 9)
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "build_wall", "vertex": city})

    def test_commodity_bank_trade(self):
        g = rg_game()
        to_main(g)
        empty(g, 0)
        give(g, 0, cloth=4)
        g.apply(0, {"type": "bank_trade", "give": "cloth", "get": "ore"})
        self.assertEqual(g.players[0]["hand"]["ore"], 1)


class GuildTests(unittest.TestCase):
    def test_improve_costs_and_metropolis(self):
        g = rg_game()
        to_main(g)
        empty(g, 0)
        give(g, 0, paper=1 + 2 + 3 + 4)
        for lvl in range(1, 5):
            g.apply(0, {"type": "improve", "track": "science"})
        self.assertEqual(rd(g).levels[0]["science"], 4)
        self.assertEqual(g.players[0]["hand"]["paper"], 0)
        self.assertEqual(rd(g).metropolis["science"]["owner"], 0)
        before = g.vp(0)
        # player 1 reaches 5 first and takes it away
        to_main(g, 1)
        give(g, 1, paper=15)
        for lvl in range(1, 6):
            g.apply(1, {"type": "improve", "track": "science"})
        self.assertEqual(rd(g).metropolis["science"]["owner"], 1)
        self.assertEqual(g.vp(0), before - 2)

    def test_pulley_discount(self):
        g = rg_game()
        to_main(g)
        empty(g, 0)
        rd(g).hands[0] = ["pulley"]
        g.apply(0, {"type": "play_progress", "card": "pulley", "args": []})
        g.apply(0, {"type": "improve", "track": "trade"})  # level 1 for free
        self.assertEqual(rd(g).levels[0]["trade"], 1)

    def test_gate_draws_progress_cards(self):
        g = rg_game()
        rd(g).levels[0]["politics"] = 2
        g.rng.seed(0)
        drew = False
        for _ in range(40):
            g.current, g.phase = 0, "roll"
            g._forced_dice = (2, 3)  # red 3: level 2 qualifies (red <= level + 1)
            g.apply(0, {"type": "roll"})
            if rd(g).event == "politics":
                drew = True
                break
            rd(g).raid_pos = 0
        self.assertTrue(drew)
        self.assertTrue(rd(g).hands[0] or rd(g).vp_cards.get(0))


class KnightTests(unittest.TestCase):
    def setUp(self):
        self.g = rg_game()
        to_main(self.g)
        empty(self.g, 0)

    def test_build_activate_promote(self):
        g = self.g
        spots = rd(g).knight_spots(0)
        self.assertTrue(spots)
        give(g, 0, sheep=3, ore=3, wheat=1)
        g.apply(0, {"type": "build_knight", "vertex": spots[0]})
        k = rd(g).knights[spots[0]]
        self.assertEqual((k["level"], k["active"]), (1, False))
        self.assertEqual(g.occupant(spots[0])["type"], "knight")
        self.assertNotIn(spots[0], g.legal_settlements(0))
        g.apply(0, {"type": "activate_knight", "vertex": spots[0]})
        self.assertTrue(k["active"])
        g.apply(0, {"type": "promote_knight", "vertex": spots[0]})
        self.assertEqual(k["level"], 2)
        with self.assertRaises(IllegalAction):  # once per turn
            g.apply(0, {"type": "promote_knight", "vertex": spots[0]})
        rd(g).on_next_turn()
        with self.assertRaises(IllegalAction):  # mighty needs Politics 3
            g.apply(0, {"type": "promote_knight", "vertex": spots[0]})
        rd(g).levels[0]["politics"] = 3
        g.apply(0, {"type": "promote_knight", "vertex": spots[0]})
        self.assertEqual(k["level"], 3)

    def test_fresh_knight_cannot_act_and_moves_later(self):
        g = self.g
        give(g, 0, sheep=1, ore=1, wheat=1, wood=4, brick=4)
        # extend roads to have somewhere to ride
        for _ in range(2):
            g.apply(0, {"type": "build_road", "edge": g.legal_roads(0)[0]})
        spot = rd(g).knight_spots(0)[0]
        g.apply(0, {"type": "build_knight", "vertex": spot})
        g.apply(0, {"type": "activate_knight", "vertex": spot})
        moves = rd(g).knight_moves(0, spot)
        self.assertTrue(moves)
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "move_knight", "from": spot, "to": moves[0]})
        rd(g).on_next_turn()
        g.apply(0, {"type": "move_knight", "from": spot, "to": moves[0]})
        self.assertIn(moves[0], rd(g).knights)
        self.assertFalse(rd(g).knights[moves[0]]["active"])

    def test_displace_weaker_knight(self):
        g = self.g
        give(g, 0, wood=3, brick=3)
        g.apply(0, {"type": "build_road", "edge": g.legal_roads(0)[0]})
        spots = rd(g).knight_spots(0)
        mine, theirs = spots[0], spots[1]
        rd(g).knights[mine] = {"owner": 0, "level": 2, "active": True, "fresh": False}
        rd(g).knights[theirs] = {"owner": 1, "level": 1, "active": True, "fresh": False}
        if theirs in rd(g).knight_moves(0, mine):
            g.apply(0, {"type": "move_knight", "from": mine, "to": theirs})
            self.assertEqual(rd(g).knights[theirs]["owner"], 0)
            self.assertFalse(any(k["owner"] == 1 and v == theirs for v, k in rd(g).knights.items()))


class RaidTests(unittest.TestCase):
    def test_raid_lost_pillages_weakest(self):
        g = rg_game()
        rd(g).raid_pos = RAID_STEPS - 1
        g.rng.seed(1)
        # force a ship face
        rd(g).before_produce.__func__  # noqa
        import hexhold.modules.raiders as R
        old = R.EVENT_FACES
        R.EVENT_FACES = ["ship"]
        try:
            spot = rd(g).knight_spots(0)[0]
            rd(g).knights[spot] = {"owner": 0, "level": 1, "active": True, "fresh": False}
            cities_before = {p["id"]: sum(1 for b in g.buildings.values() if b["owner"] == p["id"] and b["type"] == "city") for p in g.players}
            g.phase, g.current, g._forced_dice = "roll", 0, (2, 2)
            g.apply(0, {"type": "roll"})
        finally:
            R.EVENT_FACES = old
        last = rd(g).last_raid
        self.assertEqual(last["attack"], 3)
        self.assertEqual(last["defense"], 1)
        self.assertEqual(sorted(last["lost"]), [1, 2])
        self.assertEqual(rd(g).raids, 1)
        self.assertEqual(rd(g).raid_pos, 0)
        self.assertFalse(any(k["active"] for k in rd(g).knights.values()))
        for pid in (1, 2):
            self.assertEqual(sum(1 for b in g.buildings.values() if b["owner"] == pid and b["type"] == "city"), cities_before[pid] - 1)

    def test_raid_won_honors_top_defender(self):
        g = rg_game()
        spots = rd(g).knight_spots(0)
        rd(g).knights[spots[0]] = {"owner": 0, "level": 3, "active": True, "fresh": False}
        rd(g).knights[rd(g).knight_spots(1)[0]] = {"owner": 1, "level": 1, "active": True, "fresh": False}
        before = g.vp(0)
        rd(g)._raid()
        self.assertEqual(rd(g).last_raid["honored"], 0)
        self.assertEqual(g.vp(0), before + 1)


class ProgressCardTests(unittest.TestCase):
    def setUp(self):
        self.g = rg_game()
        to_main(self.g)

    def play(self, card, *args, pid=0):
        rd(self.g).hands[pid] = [card]
        self.g.apply(pid, {"type": "play_progress", "card": card, "args": list(args)})

    def test_deck_sizes(self):
        for track, cards in PROGRESS.items():
            self.assertEqual(sum(cards.values()), 18, track)
            for c in cards:
                self.assertIn(c, CARD_INFO)

    def test_steady_hand_sets_dice(self):
        g = self.g
        g.phase = "roll"
        rd(g).hands[0] = ["steady_hand"]
        g.apply(0, {"type": "play_progress", "card": "steady_hand", "args": [4, 5]})
        self.assertEqual(g.dice, [4, 5])

    def test_market_day_and_guild_levy(self):
        g = self.g
        for p in g.players:
            empty(g, p["id"])
        give(g, 1, wheat=3)
        give(g, 2, wheat=1, coin=2)
        self.play("market_day", "wheat")
        self.assertEqual(g.players[0]["hand"]["wheat"], 3)
        self.play("guild_levy", "coin")
        self.assertEqual(g.players[0]["hand"]["coin"], 1)

    def test_merchant_gives_vp_and_ratio(self):
        g = self.g
        opts = rd(g).card_args(0, "merchant")[0]["options"]
        before = g.vp(0)
        self.play("merchant", opts[0])
        self.assertEqual(g.vp(0), before + 1)
        self.assertEqual(g.ratios(0)[g.tiles[opts[0]]], 2)

    def test_cartographer_swaps(self):
        g = self.g
        opts = rd(g).card_args(0, "cartographer")[0]["options"]
        a, b = opts[0], opts[1]
        na, nb = g.numbers[a], g.numbers[b]
        self.play("cartographer", a, b)
        self.assertEqual((g.numbers[a], g.numbers[b]), (nb, na))
        self.assertEqual(g.view()["board"]["hexes"][a]["number"], nb)

    def test_bad_args_rejected(self):
        g = self.g
        rd(g).hands[0] = ["market_day"]
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "play_progress", "card": "market_day", "args": ["paper"]})
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "play_progress", "card": "market_day", "args": []})

    def test_envoy_removes_open_road(self):
        g = self.g
        opts = rd(g).card_args(0, "envoy")[0]["options"]
        e = next(e for e in opts if g.roads[e] != 0)
        self.play("envoy", e)
        self.assertNotIn(e, g.roads)

    def test_turncoat_and_free_knight(self):
        g = self.g
        v = rd(g).knight_spots(1)[0]
        rd(g).knights[v] = {"owner": 1, "level": 2, "active": False, "fresh": False}
        self.play("turncoat", 1)
        self.assertNotIn(v, rd(g).knights)
        spot = rd(g).knight_spots(0)[0]
        g.apply(0, {"type": "build_knight", "vertex": spot, "free": True})
        self.assertEqual(rd(g).knights[spot]["level"], 2)

    def test_instant_vp_on_draw(self):
        g = self.g
        rd(g).decks["science"].append("printing_press")
        before = g.vp(0)
        rd(g)._draw(0, "science")
        self.assertEqual(g.vp(0), before + 1)
        self.assertNotIn("printing_press", rd(g).hands[0])

    def test_hand_limit(self):
        g = self.g
        rd(g).hands[0] = ["rally"] * 4
        n = len(rd(g).decks["politics"])
        rd(g)._draw(0, "politics")
        self.assertEqual(len(rd(g).hands[0]), 4)
        self.assertEqual(len(rd(g).decks["politics"]), n)

    def test_view_hides_other_hands(self):
        g = self.g
        rd(g).hands[1] = ["rally"]
        v0 = g.view(0)
        self.assertEqual(v0["players"][1]["progress"], 1)
        self.assertNotIn("rally", repr(v0["me"]["progress"]))


class ConflictTests(unittest.TestCase):
    def test_cannot_combine_with_sea(self):
        with self.assertRaises(IllegalAction):
            Game(settings={"modules": ["raiders", "sea"]})


if __name__ == "__main__":
    unittest.main()
