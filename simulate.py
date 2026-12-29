#!/usr/bin/env python3
"""Bot-only games, many at once: checks that every game finishes and compares difficulty levels.

    python3 simulate.py                         # base game + every expansion, 3-8 players
    python3 simulate.py --modules sea --players 4 --games 20
    python3 simulate.py --levels hard,normal    # seats cycle through these levels
"""
import argparse
import collections
import os
import time
from concurrent.futures import ProcessPoolExecutor

from hexhold.bots import Bot, play_out
from hexhold.engine import Game

COMBOS = {"base": [], "sea": ["sea"], "voyagers": ["sea", "voyagers"], "raiders": ["raiders"],
          "fishers": ["fishers"], "rivers": ["rivers"], "caravans": ["caravans"]}


def one_game(job):
    combo, n, seed, levels = job
    g = Game(seed=seed, settings={"modules": COMBOS[combo]})
    bots = {}
    for i in range(n):
        g.add_player(f"Bot {i + 1}")
        bots[i] = Bot(levels[i % len(levels)], seed=seed * 101 + i)
    g.start()
    t = time.time()
    steps = play_out(g, bots)
    winner = levels[g.winner % len(levels)] if g.phase == "finished" else None
    return combo, n, seed, g.phase, g.rolls, steps, time.time() - t, winner


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modules", default=",".join(COMBOS), help="comma list of: " + ", ".join(COMBOS))
    ap.add_argument("--players", default="3,4,6,8")
    ap.add_argument("--games", type=int, default=3, help="games per module/player-count pair")
    ap.add_argument("--levels", default="easy,normal,hard")
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    args = ap.parse_args()
    levels = args.levels.split(",")
    jobs = [(c, int(n), s * 31 + int(n), levels) for c in args.modules.split(",")
            for n in args.players.split(",") for s in range(args.games)]
    start, wins, stuck = time.time(), collections.Counter(), []
    with ProcessPoolExecutor(args.workers) as pool:
        for combo, n, seed, phase, rolls, steps, secs, winner in pool.map(one_game, jobs):
            print(f"{combo:9} {n} players  seed {seed:3}  {phase:9} {rolls:3} rolls {steps:5} moves  {secs:4.1f}s"
                  + (f"  won by {winner}" if winner else ""), flush=True)
            if winner:
                wins[winner] += 1
            else:
                stuck.append((combo, n, seed, phase))
    print(f"\n{len(jobs)} games in {time.time() - start:.1f}s with {args.workers} workers")
    print("wins by level: " + ", ".join(f"{lv} {wins[lv]}" for lv in levels))
    print("STUCK: " + (", ".join(map(str, stuck)) if stuck else "none"))
    raise SystemExit(1 if stuck else 0)


if __name__ == "__main__":
    main()
