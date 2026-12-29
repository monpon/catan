"""Computer players.

A bot sees what a seated player would: its own hand, card counts and the public board. Each call to
`Bot.next_action` returns one action (or None when it has nothing to do / is waiting). The room applies
it after a short "thinking" pause, so bots play at a human-ish pace.

Levels:
- easy:   picks spots loosely, rarely trades, plays cards only by chance.
- normal: scores spots by production and variety, saves toward a goal, trades with the bank and players.
- hard:   also weighs scarce resources and harbors, plans roads toward the best open spot, guards its hand
          against 7s, chases Largest Army and won't help a player who is about to win.
"""
import json
import random
import traceback
from collections import deque

from .board import RESOURCES
from .engine import COSTS, LIMITS
from .errors import IllegalAction

LEVELS = ("easy", "normal", "hard")
LEVEL_NAMES = {"easy": "Easy", "normal": "Normal", "hard": "Hard"}
NAMES = ["Pip", "Juniper", "Bramble", "Cobalt", "Fennel", "Marlow", "Quill", "Rook", "Tansy", "Wren", "Sorrel", "Moth"]
PIPS = {2: 1, 3: 2, 4: 3, 5: 4, 6: 5, 8: 5, 9: 4, 10: 3, 11: 2, 12: 1}
MAX_ACTIONS = 40      # per turn, so a confused bot always ends its turn
TRADE_WAIT = 7.0      # seconds an offer stays open for humans to answer
SHIP_COST = {"wood": 1, "sheep": 1}
SETTLER_COST = {"wood": 1, "brick": 1, "sheep": 1, "wheat": 1}


def _key(a):
    return json.dumps(a, sort_keys=True)


def _mod(g, key):
    return next((m for m in g.modules if m.key == key), None)


def _memo(fn):
    """Cache a planning helper for one decision (the board can't change while a bot is thinking)."""
    def wrapper(self, g, pid, *args):
        k = (fn.__name__, pid) + args
        if k not in self._cache:
            self._cache[k] = fn(self, g, pid, *args)
        return self._cache[k]
    return wrapper


def _afford(hand, cost):
    return all(hand.get(r, 0) >= n for r, n in cost.items())


class Bot:
    def __init__(self, level="normal", seed=None):
        self.level = level if level in LEVELS else "normal"
        self.rng = random.Random(seed)
        self.turn_key = None
        self._cache = {}
        self._new_turn()

    def _new_turn(self):
        self.actions, self.banned, self.got = 0, set(), set()
        self.offered, self.offer_at = False, 0.0

    # ---------- driver ----------
    def next_action(self, g, pid, now=0.0):
        key = (g.current, g.rolls, g.setup_pos, g.builder)
        if key != self.turn_key:
            self.turn_key = key
            self._new_turn()
        self._cache = {}
        try:
            for a in self._candidates(g, pid, now):
                if a is None:
                    return None  # deliberately waiting (an open trade offer)
                if _key(a) not in self.banned:
                    return a
        except Exception:  # a planning bug must never freeze the table
            traceback.print_exc()
            for a in self._fallback(g, pid):
                if _key(a) not in self.banned:
                    return a
        return None

    def done(self, a, now=0.0):
        self.actions += 1
        if a["type"] == "offer_trade":
            self.offered, self.offer_at = True, now
        elif a["type"] == "bank_trade":
            self.got.add(a["get"])

    def rejected(self, a):
        self.banned.add(_key(a))

    # ---------- what's on the table ----------
    def _candidates(self, g, pid, now):
        ph = g.phase
        if ph in ("lobby", "finished"):
            return
        if ph == "discard":
            if pid in g.pending_discards:
                yield self._discard(g, pid)
                yield from self._fallback(g, pid)
            return
        if ph == "gold":
            sea = _mod(g, "sea")
            if sea and sea.gold.get(pid):
                yield {"type": "pick_gold", "resources": self._picks(g, pid, sea.gold[pid])}
            return
        if ph == "pick":
            rai = _mod(g, "raiders")
            if rai and rai.picks.get(pid):
                yield {"type": "pick", "resources": self._picks(g, pid, rai.picks[pid])}
            return
        if ph == "camel_vote":
            car = _mod(g, "caravans")
            if pid not in car.bids:
                yield self._camel_bid(g, pid, car)
                yield {"type": "camel_bid", "sheep": 0, "wheat": 0}
            return
        if ph == "camel_place":
            car = _mod(g, "caravans")
            if car.placer == pid:
                yield from self._camel_place(g, pid, car)
            return
        t = g.trade
        if ph == "main" and t and t["from"] != pid:
            if pid not in t["responses"]:
                yield {"type": "respond_trade", "accept": self._likes_trade(g, pid, t)}
                yield {"type": "respond_trade", "accept": False}
            return
        if g.actor() != pid:
            return
        if self.actions >= MAX_ACTIONS:
            yield from self._fallback(g, pid)
            return
        if ph == "setup":
            yield from self._setup(g, pid)
        elif ph == "roll":
            yield from self._roll(g, pid)
        elif ph == "move_bandit":
            yield from self._bandit(g, pid)
        elif ph == "special_build":
            yield from self._builds(g, pid, special=True)
            yield {"type": "end_build"}
        elif ph == "main":
            yield from self._main(g, pid, now)
        yield from self._fallback(g, pid)

    def _fallback(self, g, pid):
        """The plainest legal move for each phase."""
        ph = g.phase
        if ph == "discard" and pid in g.pending_discards:
            hand = dict(g.players[pid]["hand"])
            out = {}
            for _ in range(g.pending_discards[pid]):
                r = max((r for r in hand if hand[r]), key=lambda r: hand[r])
                hand[r] -= 1
                out[r] = out.get(r, 0) + 1
            yield {"type": "discard", "cards": out}
        elif ph == "setup":
            if g.setup_need == "settlement":
                for v in g.legal_setup_settlements():
                    yield {"type": "place_settlement", "vertex": v}
            else:
                for e in g.legal_setup_roads():
                    yield {"type": "place_road", "edge": e}
                sea = _mod(g, "sea")
                for e in sea.setup_ships() if sea else []:
                    yield {"type": "place_ship", "edge": e}
        elif ph == "roll":
            yield {"type": "roll"}
        elif ph == "move_bandit":
            for h in g.legal_bandit_hexes(pid):
                vs = g.bandit_victims(h, pid)
                yield {"type": "move_bandit", "hex": h, **({"victim": vs[0]} if vs else {})}
        elif ph == "special_build":
            yield {"type": "end_build"}
        elif ph == "main":
            if g.trade and g.trade["from"] == pid:
                yield {"type": "cancel_trade"}
            yield {"type": "end_turn"}

    # ---------- valuations ----------
    @_memo
    def _production(self, g, pid):
        prod = {r: 0.0 for r in RESOURCES}
        for v, b in g.buildings.items():
            if b["owner"] != pid:
                continue
            for h in g.geo.vertex_hexes[v]:
                if g.tiles[h] in RESOURCES and g.numbers[h]:
                    prod[g.tiles[h]] += PIPS.get(g.numbers[h], 0) * (2 if b["type"] == "city" else 1)
        return prod

    @_memo
    def _weights(self, g, pid):
        prod = self._production(g, pid)
        board = {r: 0 for r in RESOURCES}
        for h, t in enumerate(g.tiles):
            if t in RESOURCES and g.numbers[h]:
                board[t] += PIPS.get(g.numbers[h], 0)
        avg = sum(board.values()) / 5 or 1
        w = {}
        for r in RESOURCES:
            w[r] = 1.0
            if self.level == "hard":
                w[r] *= (avg / max(1, board[r])) ** 0.5
            if self.level != "easy":
                w[r] *= 1.0 + 3.0 / (3 + prod[r])  # favour what we don't make yet
        return w, prod

    def _vertex_score(self, g, pid, v, w, prod):
        s, kinds = 0.0, set()
        for h in g.geo.vertex_hexes[v]:
            t, n = g.tiles[h], g.numbers[h]
            if t in RESOURCES and n:
                s += PIPS.get(n, 0) * w[t] * (0.6 if h == g.bandit else 1.0)
                kinds.add(t)
            elif t == "gold" and n:
                s += PIPS.get(n, 0) * 1.4
            elif t == "lake":
                s += 1.5
        if self.level != "easy":
            s += 0.8 * len(kinds)
        port = g.vertex_port.get(v)
        if port and self.level == "hard":
            s += 2.0 if port == "any" else 1.0 + 0.4 * prod.get(port, 0)
        elif port and self.level == "normal":
            s += 1.0
        return s

    def _pick_vertex(self, g, pid, spots):
        if not spots:
            return None
        if self.level == "easy" and self.rng.random() < 0.5:
            return self.rng.choice(spots)
        w, prod = self._weights(g, pid)
        noise = {"easy": 3.0, "normal": 0.8, "hard": 0.0}[self.level]
        return max(spots, key=lambda v: self._vertex_score(g, pid, v, w, prod) + self.rng.random() * noise)

    @_memo
    def _goal(self, g, pid):
        """(name, cost) the bot is saving for."""
        hand = g.players[pid]["hand"]
        opts = []
        if g.legal_cities(pid) and g._count(pid, "city") < LIMITS["city"]:
            opts.append(("city", COSTS["city"], 3.0))
        if g._count(pid, "settlement") < LIMITS["settlement"]:
            if self._legal(g, pid, "settlements"):
                opts.append(("settlement", COSTS["settlement"], 3.3))
            else:
                plan = self._expand_plan(g, pid)
                if plan:
                    opts.append(("road", self._edge_cost(g, pid, *plan), 1.6))
        if g.dev_enabled() and g.deck:
            opts.append(("dev", COSTS["dev"], 1.1 if self.level != "hard" else 1.4))
        if not opts:
            return None

        def score(o):
            missing = sum(max(0, n - hand.get(r, 0)) for r, n in o[1].items())
            return o[2] / (1 + missing)
        best = max(opts, key=score)
        return best[0], best[1]

    @_memo
    def _legal(self, g, pid, kind):
        if kind == "settlements":
            return g.legal_settlements(pid)
        if kind == "roads":
            return g.legal_roads(pid)
        sea = _mod(g, "sea")
        return sea.legal_ships(pid) if sea else []

    def _missing(self, g, pid, cost):
        hand = g.players[pid]["hand"]
        return {r: n - hand.get(r, 0) for r, n in cost.items() if hand.get(r, 0) < n}

    def _picks(self, g, pid, n):
        """Free resources (gold, aqueduct): fill the goal first, then what we hold least of."""
        hand = dict(g.players[pid]["hand"])
        goal = self._goal(g, pid)
        out = []
        for _ in range(n):
            miss = {r: k - hand.get(r, 0) for r, k in (goal[1] if goal else {}).items() if hand.get(r, 0) < k}
            miss = {r: k for r, k in miss.items() if r in RESOURCES}
            if self.level == "easy":
                r = self.rng.choice(RESOURCES)
            elif miss:
                r = max(miss, key=miss.get)
            else:
                r = min(RESOURCES, key=lambda x: hand.get(x, 0))
            out.append(r)
            hand[r] = hand.get(r, 0) + 1
        return out

    # ---------- setup ----------
    def _setup(self, g, pid):
        if g.setup_need == "settlement":
            v = self._pick_vertex(g, pid, g.legal_setup_settlements())
            if v is not None:
                yield {"type": "place_settlement", "vertex": v}
            return
        roads = g.legal_setup_roads()
        if roads:
            w, prod = self._weights(g, pid)

            def ahead(e):
                if self.level == "easy":
                    return self.rng.random()
                far = next(x for x in g.geo.edges[e]["v"] if x != g.last_settlement)
                spots = [n for n in g.geo.vertex_neighbors[far]
                         if n != g.last_settlement and g._vertex_free(n) and g._vertex_buildable(n)]
                return max((self._vertex_score(g, pid, n, w, prod) for n in spots), default=0) + self.rng.random() * 0.1
            yield {"type": "place_road", "edge": max(roads, key=ahead)}

    # ---------- rolling ----------
    def _hurts_me(self, g, pid):
        h = g.bandit
        return h is not None and g.numbers[h] and any(
            g.buildings.get(v, {}).get("owner") == pid for v in g.geo.hex_vertices[h])

    def _roll(self, g, pid):
        p = g.players[pid]
        if (g.dev_enabled() and not g.dev_played and p["dev"]["soldier"] and self.level != "easy"
                and self._hurts_me(g, pid)):
            yield {"type": "play_dev", "card": "soldier"}
        rai = _mod(g, "raiders")
        if rai and self.level != "easy" and rai.can_play(pid, "steady_hand"):
            yield {"type": "play_progress", "card": "steady_hand", "args": list(self._best_dice(g, pid))}
        yield {"type": "roll"}

    def _best_dice(self, g, pid):
        w, _ = self._weights(g, pid)
        best, val = 8, -1
        for total in range(2, 13):
            if total == 7:
                continue
            got = 0.0
            for h, n in enumerate(g.numbers):
                if n == total and h != g.bandit and g.tiles[h] in RESOURCES:
                    for v in g.geo.hex_vertices[h]:
                        b = g.buildings.get(v)
                        if b:
                            k = (2 if b["type"] == "city" else 1) * w[g.tiles[h]]
                            got += k if b["owner"] == pid else -0.3 * k
            if got > val:
                best, val = total, got
        yellow = min(6, best - 1)
        return yellow, best - yellow  # low red die: fewer progress cards for others

    # ---------- bandit ----------
    def _bandit(self, g, pid):
        hexes = g.legal_bandit_hexes(pid)
        if not hexes:
            return
        lead = max((g.vp(p["id"]) for p in g.players if p["id"] != pid), default=0)

        def harm(h):
            if self.level == "easy":
                mine = any(g.buildings.get(v, {}).get("owner") == pid for v in g.geo.hex_vertices[h])
                return self.rng.random() - (2 if mine else 0)
            s = 0.0
            pips = PIPS.get(g.numbers[h], 0) if g.numbers[h] else 0
            if g.tiles[h] == "sea":
                return 0.5 * len(g._hex_owners(h) - {pid})
            for v in g.geo.hex_vertices[h]:
                b = g.buildings.get(v)
                if not b:
                    continue
                k = (2 if b["type"] == "city" else 1) * pips
                if b["owner"] == pid:
                    s -= 3 * k
                else:
                    vp = g.vp(b["owner"])
                    s += k * (1 + (0.6 if self.level == "hard" and vp == lead else 0.15) * vp)
            if g.bandit_victims(h, pid):
                s += 2
            return s + self.rng.random() * 0.01
        for h in sorted(hexes, key=harm, reverse=True):
            victims = g.bandit_victims(h, pid)
            if victims:
                v = (self.rng.choice(victims) if self.level == "easy"
                     else max(victims, key=lambda o: (g.vp(o), g._cards(o))))
                yield {"type": "move_bandit", "hex": h, "victim": v}
            else:
                yield {"type": "move_bandit", "hex": h}

    def _discard(self, g, pid):
        n = g.pending_discards[pid]
        hand = dict(g.players[pid]["hand"])
        goal = self._goal(g, pid)
        need = dict(goal[1]) if goal else {}
        w, _ = self._weights(g, pid)
        out = {}
        for _ in range(n):
            have = [r for r in hand if hand[r] > 0]
            if self.level == "easy":
                r = self.rng.choice(have)
            else:
                r = max(have, key=lambda r: (hand[r] - need.get(r, 0), -w.get(r, 1.5), self.rng.random()))
            hand[r] -= 1
            out[r] = out.get(r, 0) + 1
        return {"type": "discard", "cards": out}

    # ---------- trading ----------
    def _likes_trade(self, g, pid, t):
        if not g._has(pid, t["get"]):
            return False
        if self.level == "easy":
            return self.rng.random() < 0.35
        frm = t["from"]
        if g.vp(frm) >= g.win_target(frm) - (3 if self.level == "hard" else 1):
            return False  # don't feed the leader
        hand = g.players[pid]["hand"]
        goal = self._goal(g, pid)
        cost = goal[1] if goal else {}
        w, _ = self._weights(g, pid)
        gain = sum(k * w.get(r, 1.5) * (2.0 if hand.get(r, 0) < cost.get(r, 0) else 1.0) for r, k in t["give"].items())
        loss = sum(k * w.get(r, 1.5) * (2.0 if hand[r] - k < cost.get(r, 0) else 0.8) for r, k in t["get"].items())
        return gain >= loss * (1.0 if self.level == "normal" else 1.15)

    def _surplus(self, g, pid, cost):
        hand = g.players[pid]["hand"]
        return {r: hand[r] - cost.get(r, 0) for r in RESOURCES
                if hand[r] - cost.get(r, 0) > 0 and r not in self.got}

    def _trades(self, g, pid, now):
        hand = g.players[pid]["hand"]
        goal = self._goal(g, pid)
        if not goal:
            return
        cost = goal[1]
        missing = self._missing(g, pid, cost)
        if not missing:
            return
        ratios = g.ratios(pid)
        surplus = self._surplus(g, pid, cost)
        get = max(missing, key=missing.get)
        if get not in g.card_types:
            return
        need = sum(missing.values())
        capacity = sum(n // ratios[r] for r, n in surplus.items())
        if self.level == "easy":
            if g._cards(pid) > g.discard_limit(pid):
                give = max(surplus, key=surplus.get, default=None)
                if give and surplus[give] >= ratios[give]:
                    yield {"type": "bank_trade", "give": give, "get": get}
            return
        if not self.offered and len(g.players) > 1 and surplus and need <= 2:
            give = max(surplus, key=surplus.get)
            if ratios[give] >= 3 or capacity < need:
                yield {"type": "offer_trade", "give": {give: 1}, "get": {get: 1}}
        guard = self.level == "hard" and g._cards(pid) > g.discard_limit(pid)
        if capacity >= need or guard:
            give = max((r for r in surplus if surplus[r] >= ratios[r]),
                       key=lambda r: surplus[r] - ratios[r], default=None)
            if give:
                yield {"type": "bank_trade", "give": give, "get": get}
        fis, riv = _mod(g, "fishers"), _mod(g, "rivers")
        if fis and need == 1 and sum(fis.fish.get(pid, [])) >= 4 and get in RESOURCES:
            yield {"type": "spend_fish", "use": "resource", "resource": get}
        if riv and need <= 2 and riv.coins.get(pid, 0) >= (2 if need == 1 else 4) and get in RESOURCES:
            yield {"type": "coin_trade", "resource": get}

    # ---------- the main turn ----------
    def _main(self, g, pid, now):
        t = g.trade
        if t and t["from"] == pid:
            yes = [o for o, ok in t["responses"].items() if ok]
            if yes:
                yield {"type": "confirm_trade", "with": min(yes, key=lambda o: g.vp(o))}
            elif len(t["responses"]) >= len(g.players) - 1 or now - self.offer_at > TRADE_WAIT:
                yield {"type": "cancel_trade"}
            else:
                yield None
            yield {"type": "cancel_trade"}
            return
        if g.free_roads > 0:
            plan = self._expand_plan(g, pid) or self._any_link(g, pid)
            if plan:
                yield self._edge_action(*plan)
        yield from self._play_dev(g, pid)
        yield from self._module_moves(g, pid)
        yield from self._builds(g, pid)
        yield from self._trades(g, pid, now)
        yield {"type": "end_turn"}

    def _play_dev(self, g, pid):
        if not g.dev_enabled() or g.dev_played:
            return
        if self.level == "easy" and self.rng.random() < 0.6:
            return
        dev = g.players[pid]["dev"]
        if dev["soldier"]:
            mine = g.players[pid]["soldiers"] + 1
            holder = g.largest_army
            army = mine >= 3 and holder != pid and (holder is None or mine > g.players[holder]["soldiers"])
            if self._hurts_me(g, pid) or (self.level == "hard" and army) or self.rng.random() < 0.25:
                yield {"type": "play_dev", "card": "soldier"}
        if dev["road_crew"] and LIMITS["road"] - g._count(pid, "road") >= 2 and self._expand_plan(g, pid):
            yield {"type": "play_dev", "card": "road_crew"}
        goal = self._goal(g, pid)
        miss = self._missing(g, pid, goal[1]) if goal else {}
        miss = {r: n for r, n in miss.items() if r in RESOURCES}
        if dev["windfall"]:
            picks = sorted(miss, key=miss.get, reverse=True)
            if not picks:
                picks = self.rng.sample(RESOURCES, 2)
            elif len(picks) == 1:
                picks = picks * 2 if miss[picks[0]] >= 2 else picks + [self.rng.choice(RESOURCES)]
            yield {"type": "play_dev", "card": "windfall", "resources": picks[:2]}
        if dev["market"] and len(g.players) >= 3 and miss:
            yield {"type": "play_dev", "card": "market", "resource": max(miss, key=miss.get)}

    # ---------- building ----------
    def _edge_cost(self, g, pid, kind, e):
        if kind == "ship":
            return SHIP_COST
        return next((c for c in g._hook("road_cost", pid, e) if c), None) or COSTS["road"]

    @staticmethod
    def _edge_action(kind, e):
        return {"type": "build_ship" if kind == "ship" else "build_road", "edge": e}

    def _any_link(self, g, pid):
        roads = self._legal(g, pid, "roads")
        if roads:
            return "road", self.rng.choice(roads)
        ships = self._legal(g, pid, "ships")
        return ("ship", self.rng.choice(ships)) if ships else None

    @_memo
    def _expand_plan(self, g, pid):
        """First road/ship toward the best open settlement spot within 4 edges: (kind, edge) or None."""
        geo, sea = g.geo, _mod(g, "sea")
        ships = sea.ships if sea else {}
        start = {v for v, b in g.buildings.items() if b["owner"] == pid}
        for e, o in list(g.roads.items()) + list(ships.items()):
            if o == pid:
                for v in geo.edges[e]["v"]:
                    occ = g.occupant(v)
                    if occ is None or occ["owner"] == pid:
                        start.add(v)
        if not start:
            return None
        legal_r = set(self._legal(g, pid, "roads"))
        legal_s = set(self._legal(g, pid, "ships"))
        dist, first, q = {v: 0 for v in start}, {v: None for v in start}, deque(start)
        while q:
            v = q.popleft()
            if dist[v] >= 4:
                continue
            for e in geo.vertex_edges[v]:
                if g._edge_taken(e):
                    continue
                if g.road_edge_ok(e):
                    kind = "road"
                elif sea and sea._sea_edge(e) and not sea._near_pirate(e):
                    kind = "ship"
                else:
                    continue
                n = next(x for x in geo.edges[e]["v"] if x != v)
                if n in dist:
                    continue
                occ = g.occupant(n)
                if occ is not None and occ["owner"] != pid:
                    continue
                dist[n], first[n] = dist[v] + 1, first[v] or (kind, e)
                q.append(n)
        w, prod = self._weights(g, pid)
        best = None
        for v, d in dist.items():
            if not d or first[v] is None or not g._vertex_free(v) or not g._vertex_buildable(v):
                continue
            kind, e = first[v]
            if e not in (legal_r if kind == "road" else legal_s):
                continue
            s = self._vertex_score(g, pid, v, w, prod) - 2.2 * d + (self.rng.random() * 3 if self.level == "easy" else 0)
            if best is None or s > best[0]:
                best = (s, first[v])
        return best[1] if best else None

    def _builds(self, g, pid, special=False):
        hand = g.players[pid]["hand"]
        goal = self._goal(g, pid)
        gname, gcost = goal if goal else (None, {})
        w, prod = self._weights(g, pid)

        def spare(cost, name):
            # spend only if it doesn't eat into what we're saving for
            return name == gname or self.level == "easy" or all(
                hand.get(r, 0) - n >= gcost.get(r, 0) for r, n in cost.items())

        if _afford(hand, COSTS["city"]) and g._count(pid, "city") < LIMITS["city"]:
            cities = g.legal_cities(pid)
            if cities:
                yield {"type": "build_city",
                       "vertex": max(cities, key=lambda v: self._vertex_score(g, pid, v, w, prod))}
        if _afford(hand, COSTS["settlement"]) and g._count(pid, "settlement") < LIMITS["settlement"]:
            v = self._pick_vertex(g, pid, self._legal(g, pid, "settlements"))
            if v is not None:
                yield {"type": "build_settlement", "vertex": v}
        sea, voy, rai = _mod(g, "sea"), _mod(g, "voyagers"), _mod(g, "raiders")
        settlements_left = g._count(pid, "settlement") < LIMITS["settlement"]
        if settlements_left and not self._legal(g, pid, "settlements"):
            plan = self._expand_plan(g, pid)
            if plan and spare(self._edge_cost(g, pid, *plan), "road"):
                cost = self._edge_cost(g, pid, *plan)
                if _afford(hand, cost) and (plan[0] == "ship" or g._count(pid, "road") < LIMITS["road"]):
                    yield self._edge_action(*plan)
            elif not plan and voy and self.level != "easy":
                yield from self._vessel_builds(g, pid, voy, hand)
        # spare wood and brick: stretch the road (Longest Road)
        if (self.level != "easy" and hand["wood"] >= 2 and hand["brick"] >= 2 and gname != "settlement"
                and LIMITS["road"] - g._count(pid, "road") > 2):
            link = self._any_link(g, pid)
            if link and link[0] == "road":
                yield self._edge_action(*link)
        if rai:
            yield from self._raider_builds(g, pid, rai, hand, spare)
        if g.dev_enabled() and g.deck and _afford(hand, COSTS["dev"]) and spare(COSTS["dev"], "dev"):
            if self.level != "easy" or self.rng.random() < 0.5:
                yield {"type": "buy_dev"}

    def _raider_builds(self, g, pid, rai, hand, spare):
        from .modules.raiders import ACTIVATE_COST, KNIGHT_COST, RAID_STEPS, WALL_COST
        has_city = any(b["owner"] == pid and b["type"] == "city" for b in g.buildings.values())
        threat = rai.raid_pos >= RAID_STEPS - 3 and rai.city_strength() > rai.knight_strength()
        if threat and has_city or (self.level == "hard" and rai.knight_strength(pid) == 0 and rai.raid_pos >= 3):
            for v, k in rai.knights.items():
                if k["owner"] == pid and not k["active"] and _afford(hand, ACTIVATE_COST):
                    yield {"type": "activate_knight", "vertex": v}
            spots = rai.knight_spots(pid)
            if spots and _afford(hand, KNIGHT_COST) and spare(KNIGHT_COST, "knight"):
                yield {"type": "build_knight", "vertex": spots[0]}
        if g._cards(pid) >= g.discard_limit(pid) - 1 and _afford(hand, WALL_COST) and self.level != "easy":
            spots = rai.wall_spots(pid)
            if spots and spare(WALL_COST, "wall"):
                yield {"type": "build_wall", "vertex": spots[0]}

    def _vessel_builds(self, g, pid, voy, hand):
        from .modules.voyagers import VESSEL_COST, VESSEL_LIMIT
        mine = [v for v in voy.vessels if v["owner"] == pid]
        harbors = voy.harbors(pid)
        out_settlers = sum(v["cargo"].count("settler") for v in mine)
        if harbors and not mine and len(mine) < VESSEL_LIMIT and _afford(hand, VESSEL_COST):
            yield {"type": "build_vessel", "vertex": harbors[0]}
        for v in mine:
            if (v["at"] in harbors and len(v["cargo"]) < 2 and "settler" not in v["cargo"]
                    and g._count(pid, "settlement") + out_settlers < LIMITS["settlement"] and _afford(hand, SETTLER_COST)):
                yield {"type": "load_vessel", "vessel": v["id"], "cargo": "settler"}

    # ---------- expansion odds and ends ----------
    def _module_moves(self, g, pid):
        rai, fis, voy = _mod(g, "raiders"), _mod(g, "fishers"), _mod(g, "voyagers")
        hand = g.players[pid]["hand"]
        if rai:
            from .modules.raiders import TRACKS
            if rai.free_knight.get(pid) and rai.knight_spots(pid):
                yield {"type": "build_knight", "vertex": rai.knight_spots(pid)[0], "free": True}
            tracks = sorted(TRACKS, key=lambda t: -rai.levels[pid][t])
            for track in tracks:
                cost = rai.improve_cost(pid, track)
                if cost is not None and hand.get(TRACKS[track], 0) >= cost and (self.level != "easy" or self.rng.random() < 0.5):
                    yield {"type": "improve", "track": track}
            if self._hurts_me(g, pid):
                for v in rai.chase_spots(pid):
                    yield {"type": "chase_bandit", "vertex": v}
            if self.level != "easy" or self.rng.random() < 0.3:
                for card in list(rai.hands.get(pid, [])):
                    if card in ("steady_hand", "cartographer") or not rai.can_play(pid, card):
                        continue
                    args = self._progress_args(g, pid, rai, card)
                    if args is not None:
                        yield {"type": "play_progress", "card": card, "args": args}
        if fis:
            if self._hurts_me(g, pid) and sum(fis.fish.get(pid, [])) >= 2 and self.level != "easy":
                yield {"type": "spend_fish", "use": "bandit"}
            if fis.boot == pid:
                targets = fis.boot_targets(pid)
                if targets:
                    yield {"type": "pass_boot", "to": max(targets, key=lambda o: g.vp(o))}
        if voy:
            yield from self._voyages(g, pid, voy)

    def _progress_args(self, g, pid, rai, card):
        goal = self._goal(g, pid)
        miss = self._missing(g, pid, goal[1]) if goal else {}
        args = []
        for spec in rai.card_args(pid, card):
            opts, kind = spec["options"], spec["type"]
            if kind == "player":
                args.append(max(opts, key=lambda o: (g.vp(o), g._cards(o))))
            elif kind == "card":
                want = [r for r in opts if r in miss]
                args.append(max(want, key=miss.get) if want else opts[0])
            elif kind == "hex":
                if card == "abbot":
                    def bad(h):
                        return sum(1 if g.buildings[v]["owner"] != pid else -3
                                   for v in g.geo.hex_vertices[h] if v in g.buildings)
                    args.append(max(opts, key=bad))
                else:
                    args.append(max(opts, key=lambda h: PIPS.get(g.numbers[h], 0) if g.numbers[h] else 0))
            elif kind == "edge":
                theirs = [e for e in opts if g.roads.get(e) != pid]
                if not theirs:
                    return None
                args.append(theirs[0])
            elif kind == "vertex":
                args.append(opts[0])
            else:
                return None
        return args

    def _voyages(self, g, pid, voy):
        w, prod = self._weights(g, pid)
        for v in [x for x in voy.vessels if x["owner"] == pid]:
            if voy.can_found(v):
                yield {"type": "found", "vessel": v["id"]}
            if voy.lair_at(v) and "crew" in v["cargo"]:
                yield {"type": "storm_lair", "vessel": v["id"]}
            if "settler" in v["cargo"] and v["moves"] > 0:
                reach = voy.reach(v)
                spots = [x for x in reach if g._vertex_free(x) and g._vertex_buildable(x)]
                if spots:
                    yield {"type": "sail", "vessel": v["id"],
                           "to": max(spots, key=lambda x: self._vertex_score(g, pid, x, w, prod))}
                elif reach:
                    far = max(len(p) for p in reach.values())
                    yield {"type": "sail", "vessel": v["id"],
                           "to": self.rng.choice([x for x, p in reach.items() if len(p) == far])}

    # ---------- caravans ----------
    def _camel_bid(self, g, pid, car):
        hand = g.players[pid]["hand"]
        if self.level == "easy":
            return {"type": "camel_bid", "sheep": 0, "wheat": 0}
        mine = {v for v, b in g.buildings.items() if b["owner"] == pid}
        near = any(v in mine or any(n in mine for n in g.geo.vertex_neighbors[v]) for v in car.trail_ends())
        want = (1 if near else 0) + (1 if self.level == "hard" and near and pid == car.vote_by else 0)
        r = "sheep" if hand["sheep"] >= hand["wheat"] else "wheat"
        n = min(want, hand[r])
        return {"type": "camel_bid", "sheep": n if r == "sheep" else 0, "wheat": n if r == "wheat" else 0}

    def _camel_place(self, g, pid, car):
        spots = car.camel_spots()
        mine = {v for v, b in g.buildings.items() if b["owner"] == pid}

        def good(e):
            a, b = g.geo.edges[e]["v"]
            return (a in mine) + (b in mine) + 0.5 * (g.roads.get(e) == pid) + self.rng.random() * 0.1
        for e in sorted(spots, key=good, reverse=True):
            yield {"type": "place_camel", "edge": e}


def pending_bot_move(game, bots, now=0.0):
    """The first bot in seat order with something to do: (pid, action) or None."""
    for pid in sorted(bots):
        a = bots[pid].next_action(game, pid, now)
        if a is not None:
            return pid, a
    return None


def play_out(game, bots, max_steps=30000):
    """Tests and simulations: let bots play until none can move. Returns the number of actions taken."""
    now, taken = 0.0, 0
    for _ in range(max_steps):
        mv = pending_bot_move(game, bots, now)
        if mv is None:
            now += TRADE_WAIT + 1  # let open offers time out
            mv = pending_bot_move(game, bots, now)
            if mv is None:
                return taken
        pid, a = mv
        try:
            game.apply(pid, a)
            bots[pid].done(a, now)
            taken += 1
        except IllegalAction:
            bots[pid].rejected(a)
        now += 0.5
    return taken
