import unittest

from hexhold.bots import Bot, pending_bot_move, play_out
from hexhold.engine import Game, IllegalAction
from hexhold.server import GameRoom


def bot_game(n=4, modules=(), seed=3, levels=("easy", "normal", "hard")):
    g = Game(seed=seed, settings={"modules": list(modules)})
    bots = {}
    for i in range(n):
        g.add_player(f"b{i}")
        bots[i] = Bot(levels[i % len(levels)], seed=i)
    g.start()
    return g, bots


class BotGameTests(unittest.TestCase):
    def finishes(self, modules, n=4, seeds=(1, 2)):
        for seed in seeds:
            g, bots = bot_game(n, modules, seed)
            play_out(g, bots)
            self.assertEqual(g.phase, "finished", f"{modules} seed {seed} stuck in {g.phase}")
            self.assertGreaterEqual(g.vp(g.winner, private=True), g.win_target(g.winner))

    def test_base_game(self):
        self.finishes([], n=3)
        self.finishes([], n=6)

    def test_eight_players(self):
        self.finishes([], n=8, seeds=(1,))

    def test_sea(self):
        self.finishes(["sea"])

    def test_voyagers(self):
        self.finishes(["sea", "voyagers"])

    def test_raiders(self):
        self.finishes(["raiders"])

    def test_scenarios(self):
        for m in ("fishers", "rivers", "caravans"):
            self.finishes([m], seeds=(1,))

    def test_hard_beats_easy(self):
        wins = {"easy": 0, "hard": 0}
        for seed in range(6):
            g, bots = bot_game(2, seed=seed, levels=("easy", "hard"))
            play_out(g, bots)
            wins[["easy", "hard"][g.winner]] += 1
        self.assertGreater(wins["hard"], wins["easy"])


class BotBehaviourTests(unittest.TestCase):
    def test_waits_when_not_its_turn(self):
        g, bots = bot_game(3)
        self.assertIsNone(bots[1].next_action(g, 1))
        self.assertEqual(bots[0].next_action(g, 0)["type"], "place_settlement")

    def test_discards_exactly_half(self):
        g, bots = bot_game(2)
        play_out_setup(g, bots)
        g.players[1]["hand"] = {"wood": 4, "brick": 3, "sheep": 2, "wheat": 1, "ore": 0}
        g._forced_dice = (3, 4)
        g.apply(0, {"type": "roll"})
        a = bots[1].next_action(g, 1)
        self.assertEqual(a["type"], "discard")
        self.assertEqual(sum(a["cards"].values()), 5)
        g.apply(1, a)

    def test_answers_trade_offers(self):
        g, bots = bot_game(2)
        play_out_setup(g, bots)
        g.apply(0, {"type": "roll"}) if g.phase == "roll" else None
        while g.phase != "main":  # resolve any 7 from the roll
            pid, a = pending_bot_move(g, bots)
            g.apply(pid, a)
        g.players[0]["hand"]["ore"] = 1
        g.trade = {"from": 0, "give": {"ore": 1}, "get": {"wood": 1}, "responses": {}}
        g.players[1]["hand"]["wood"] = 3
        a = bots[1].next_action(g, 1)
        self.assertEqual(a["type"], "respond_trade")

    def test_illegal_choice_is_not_repeated(self):
        g, bots = bot_game(2)
        first = bots[0].next_action(g, 0)
        bots[0].rejected(first)
        self.assertNotEqual(bots[0].next_action(g, 0), first)


def play_out_setup(g, bots):
    while g.phase == "setup":
        pid, a = pending_bot_move(g, bots)
        g.apply(pid, a)
        bots[pid].done(a)


class RoomBotTests(unittest.TestCase):
    def test_add_remove_and_level(self):
        room = GameRoom(seed=1)
        token, _ = room.join("Ann", "frost")
        b1 = room.add_bot("easy")
        b2 = room.add_bot("hard")
        self.assertEqual((b1, b2), (1, 2))
        snap = room.snapshot(token)
        self.assertEqual([p.get("bot") for p in snap["players"]], [None, "easy", "hard"])
        room.set_bot_level(2, "normal")
        room.remove_bot(1)  # later seats move up
        self.assertEqual([p["name"] for p in room.game.players][0], "Ann")
        self.assertEqual(list(room.bots), [1])
        self.assertEqual(room.bots[1].level, "normal")
        self.assertEqual(room.tokens[token], 0)
        with self.assertRaises(IllegalAction):
            room.remove_bot(0)  # humans can't be removed
        with self.assertRaises(IllegalAction):
            room.add_bot("impossible")

    def test_bots_survive_reset(self):
        room = GameRoom(seed=1)
        room.join("Ann", "frost")
        room.add_bot("hard")
        room.reset()
        self.assertEqual(room.bots[1].level, "hard")
        self.assertEqual(len(room.game.players), 2)


if __name__ == "__main__":
    unittest.main()
