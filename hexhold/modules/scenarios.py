"""Scenario pack: small rule sets that each change one thing about the island.

- Fishing Grounds: the desert becomes a lake, and shoals sit off the coast. Both pay out
  fish tokens, which buy small favors. Whoever holds the old boot needs one more point.
- River Towns: a river crosses the island. Roads over it are bridges (🧱🧱🌲), and building
  on its banks pays coins. The richest player gets +1 VP and the poorest -2 VP.
- Caravan Trail: the desert is an oasis. After every new settlement or city, everyone bids
  sheep and wheat, and the winner extends a camel trail. Towns beside camels are worth
  +1 VP, and roads under camels count double for Longest Road.

The pack plays one scenario at a time, on the classic island.
"""
import math
from collections import deque

from ..board import RESOURCES
from ..errors import IllegalAction
from . import Module, register

SCENARIOS = ("fishers", "rivers", "caravans")
OTHERS = lambda me: tuple(k for k in SCENARIOS + ("sea", "raiders") if k != me)  # noqa: E731


def _edge_mid(geo, e):
    a, b = (geo.vertices[i] for i in geo.edges[e]["v"])
    return (a["x"] + b["x"]) / 2, (a["y"] + b["y"]) / 2


# =====================================================================
@register
class Fishers(Module):
    key = "fishers"
    title = "Fishing Grounds"
    description = ("The desert becomes a lake and shoals ring the coast: they pay fish tokens you spend on favors "
                   "(2 bandit away · 3 steal · 4 resource · 5 road · 7 card). Beware the old boot.")
    conflicts = OTHERS("fishers")
    LAKE_NUMBERS = (2, 3, 11, 12)
    SHOAL_NUMBERS = (4, 5, 6, 8, 9, 10)
    USES = {"bandit": 2, "steal": 3, "resource": 4, "road": 5, "card": 7}

    def __init__(self, game):
        super().__init__(game)
        self.shoals = []
        self._reset_play()

    def _reset_play(self):
        self.fish = {}      # pid -> [token values]
        self.boot = None    # pid holding the old boot
        self.bag, self.spent = [], []

    def setup_board(self):
        g, geo = self.game, self.game.geo
        for h, t in enumerate(g.tiles):
            if t == "desert":
                g.tiles[h] = "lake"
        g.bandit = None  # the bandit waits off the island until the first 7
        port_edges = {p["edge"] for p in g.ports}
        coast = [e for e in geo.coastal_edges() if e not in port_edges]
        n = len(self.SHOAL_NUMBERS)

        def marker(e):
            h = geo.hexes[geo.edge_hexes[e][0]]
            mx, my = _edge_mid(geo, e)
            dx, dy = mx - h["x"], my - h["y"]
            d = math.hypot(dx, dy)
            return mx + dx / d * 0.6, my + dy / d * 0.6

        def clear(e):  # far enough from every harbor marker to stay readable
            x, y = marker(e)
            return all(math.hypot(x - p["x"], y - p["y"]) > 0.85 for p in g.ports)

        picks, used = [], set()
        off = g.rng.randrange(len(coast))
        step = len(coast) / n
        for strict in (True, False):  # spread evenly; slide past clashes; relax if the coast is crowded
            for i in range(n):
                if len(picks) == n:
                    break
                for k in range(len(coast)):
                    e = coast[(off + round(i * step) + k) % len(coast)]
                    if e not in picks and not used & set(geo.edges[e]["v"]) and (clear(e) or not strict):
                        used |= set(geo.edges[e]["v"])
                        picks.append(e)
                        break
            if len(picks) == n:
                break
        nums = list(self.SHOAL_NUMBERS)
        g.rng.shuffle(nums)
        self.shoals = []
        for e, num in zip(picks, nums):
            x, y = marker(e)
            self.shoals.append({"edge": e, "number": num, "vertices": geo.edges[e]["v"], "x": round(x, 3), "y": round(y, 3)})

    def on_start(self):
        self._reset_play()
        g = self.game
        self.fish = {p["id"]: [] for p in g.players}
        self.bag = [1] * 11 + [2] * 10 + [3] * 8 + ["boot"]
        g.rng.shuffle(self.bag)

    def _draw(self, pid):
        g = self.game
        if not self.bag:
            self.bag, self.spent = self.spent, []
            g.rng.shuffle(self.bag)
        if not self.bag:
            return
        tok = self.bag.pop()
        if tok == "boot":
            self.boot = pid
            g._log(f"{g._name(pid)} fished up the old boot!")
        else:
            self.fish[pid].append(tok)

    def after_roll(self, total):
        g, geo = self.game, self.game.geo
        catch = {}
        spots = []
        if total in self.LAKE_NUMBERS:
            spots += [v for h, t in enumerate(g.tiles) if t == "lake" and h != g.bandit for v in geo.hex_vertices[h]]
        spots += [v for s in self.shoals if s["number"] == total for v in s["vertices"]]
        for v in spots:
            b = g.buildings.get(v)
            if b:
                catch[b["owner"]] = catch.get(b["owner"], 0) + (2 if b["type"] == "city" else 1)
        for pid, n in catch.items():
            for _ in range(n):
                self._draw(pid)
            g._log(f"{g._name(pid)} caught {n} fish token{'s' if n > 1 else ''}")

    def on_settlement(self, pid, v, when):
        # a second opening settlement on the lake or a shoal starts you with a catch
        g = self.game
        if when == "second":
            near = any(g.tiles[h] == "lake" for h in g.geo.vertex_hexes[v]) or any(v in s["vertices"] for s in self.shoals)
            if near:
                self._draw(pid)

    def win_extra(self, pid):
        return 1 if self.boot == pid else 0

    def debug_grant(self, pid):
        self.fish[pid] += [3, 2, 2]

    def _pay_fish(self, pid, cost):
        """Spend tokens worth at least `cost`, wasting as little as possible."""
        toks = self.fish[pid]
        best = None
        n = len(toks)
        for mask in range(1, 1 << n) if n <= 14 else ():
            val = sum(toks[i] for i in range(n) if mask >> i & 1)
            if val >= cost and (best is None or (val, bin(mask).count("1")) < best[0]):
                best = ((val, bin(mask).count("1")), mask)
        if best is None:
            if sum(toks) < cost:
                raise IllegalAction(f"You need {cost} fish")
            best = (None, (1 << n) - 1)
        keep = [t for i, t in enumerate(toks) if not best[1] >> i & 1]
        self.spent += [t for i, t in enumerate(toks) if best[1] >> i & 1]
        self.fish[pid] = keep

    def _a_spend_fish(self, pid, a):
        g = self.game
        g._require(pid, "main")
        use = a.get("use")
        if use not in self.USES:
            raise IllegalAction("Unknown fish trade")
        if use == "steal":
            victim = a.get("victim")
            if victim not in [p["id"] for p in g.players if p["id"] != pid and g._cards(p["id"])]:
                raise IllegalAction("Pick someone with cards")
        if use == "resource" and a.get("resource") not in RESOURCES:
            raise IllegalAction("Pick a resource")
        if use == "bandit" and g.bandit is None:
            raise IllegalAction("The bandit is already off the island")
        if use == "card" and (not g.deck or not g.dev_enabled()):
            raise IllegalAction("No development cards left")
        if use == "road" and not g.legal_roads(pid):
            raise IllegalAction("Nowhere to build a road")
        self._pay_fish(pid, self.USES[use])
        name = g._name(pid)
        if use == "bandit":
            g.bandit = None
            g._log(f"{name} paid fish to send the bandit away")
        elif use == "steal":
            pool = [r for r in g.card_types for _ in range(g.players[victim]["hand"][r])]
            r = g.rng.choice(pool)
            g.players[victim]["hand"][r] -= 1
            g.players[pid]["hand"][r] += 1
            g._log(f"{name} paid fish to take a card from {g._name(victim)}")
        elif use == "resource":
            g.players[pid]["hand"][a["resource"]] += 1
            g._log(f"{name} traded fish for {a['resource']}")
        elif use == "road":
            g.free_roads = max(g.free_roads, 1)
            g._log(f"{name} traded fish for a road")
        elif use == "card":
            g.players[pid]["dev_new"][g.deck.pop()] += 1
            g._log(f"{name} traded fish for a development card")

    def _a_pass_boot(self, pid, a):
        g = self.game
        g._require(pid, "main")
        to = a.get("to")
        if self.boot != pid:
            raise IllegalAction("You don't have the boot")
        if to not in self.boot_targets(pid):
            raise IllegalAction("Pass the boot to someone with at least as many points")
        self.boot = to
        g._log(f"{g._name(pid)} slipped the old boot to {g._name(to)}")

    def boot_targets(self, pid):
        g = self.game
        return [p["id"] for p in g.players if p["id"] != pid and g.vp(p["id"]) >= g.vp(pid)]

    def view(self, out, pid):
        if pid is None:
            out["shoals"] = self.shoals
            out["lake_numbers"] = list(self.LAKE_NUMBERS)
            out["boot"] = self.boot
            out["fish_uses"] = self.USES
            for p in out["players"]:
                p["fish_tokens"] = len(self.fish.get(p["id"], []))
            return
        me = out["me"]
        me["fish"] = sorted(self.fish.get(pid, []))
        me["fish_total"] = sum(self.fish.get(pid, []))
        me["boot_targets"] = self.boot_targets(pid) if self.boot == pid else []


# =====================================================================
@register
class Rivers(Module):
    key = "rivers"
    title = "River Towns"
    description = ("Rivers cross the island: roads over them are bridges (🧱🧱🌲). Building on the banks pays coins; "
                   "2 coins buy a resource. Richest +1 VP, poorest −2 VP.")
    conflicts = OTHERS("rivers")
    BRIDGE_COST = {"brick": 2, "wood": 1}
    START_COINS = 3

    def __init__(self, game):
        super().__init__(game)
        self.river = []          # list of rivers, each a list of edges
        self.coins = {}

    def setup_board(self):
        g, geo = self.game, self.game.geo
        land = lambda h: g.tiles[h] != "desert"  # noqa: E731
        inner = {e["id"] for e in geo.edges if len(geo.edge_hexes[e["id"]]) == 2}
        coast_vs = {v for e in geo.coastal_edges() for v in geo.edges[e]["v"]}
        self.river = []
        used_vs = set()
        for _ in range(2):  # two rivers flowing in from the coast
            for _try in range(200):
                start = g.rng.choice(sorted(coast_vs - used_vs))
                path, v, seen = [], start, {start}
                while len(path) < 5:
                    opts = [e for e in geo.vertex_edges[v] if e in inner and e not in path
                            and next(x for x in geo.edges[e]["v"] if x != v) not in seen | used_vs
                            and all(land(h) for h in geo.edge_hexes[e])]
                    if not opts:
                        break
                    e = g.rng.choice(opts)
                    path.append(e)
                    v = next(x for x in geo.edges[e]["v"] if x != v)
                    seen.add(v)
                if len(path) >= 4:
                    self.river.append(path)
                    used_vs |= seen | {n for x in seen for n in geo.vertex_neighbors[x]}
                    break

    def on_start(self):
        self.coins = {p["id"]: self.START_COINS for p in self.game.players}

    def river_edges(self):
        return {e for r in self.river for e in r}

    def river_vertices(self):
        geo = self.game.geo
        return {v for e in self.river_edges() for v in geo.edges[e]["v"]}

    def road_ok(self, e, setup):
        return not (setup and e in self.river_edges())  # no bridges in the opening

    def road_cost(self, pid, e):
        return self.BRIDGE_COST if e in self.river_edges() and not self.game.free_roads else None

    def _pay_coin(self, pid, n, why):
        g = self.game
        self.coins[pid] = self.coins.get(pid, 0) + n
        g._log(f"{g._name(pid)} earns {n} coin{'s' if n > 1 else ''} ({why})")

    def on_edge_built(self, pid, e, kind):
        if kind == "road" and e in self.river_edges() and self.game.phase != "setup":
            self._pay_coin(pid, 1, "bridge")

    def on_settlement(self, pid, v, when):
        if v in self.river_vertices():
            self._pay_coin(pid, 1, "river town")

    def on_city(self, pid, v):
        if v in self.river_vertices():
            self._pay_coin(pid, 1, "river city")

    def debug_grant(self, pid):
        self.coins[pid] = self.coins.get(pid, 0) + 4

    def _a_coin_trade(self, pid, a):
        g = self.game
        g._require(pid, "main")
        res = a.get("resource")
        if res not in RESOURCES:
            raise IllegalAction("Pick a resource")
        if self.coins.get(pid, 0) < 2:
            raise IllegalAction("You need 2 coins")
        self.coins[pid] -= 2
        g.players[pid]["hand"][res] += 1
        g._log(f"{g._name(pid)} bought {res} with coins")

    def standing(self, pid):
        """+1 for the richest, -2 for the poorest (ties share; nothing if everyone is even)."""
        if not self.coins or len(set(self.coins.values())) == 1:
            return 0
        c = self.coins.get(pid, 0)
        return (1 if c == max(self.coins.values()) else 0) - (2 if c == min(self.coins.values()) else 0)

    def vp(self, pid):
        return self.standing(pid)

    def view(self, out, pid):
        if pid is None:
            out["rivers"] = self.river
            out["costs"]["bridge"] = self.BRIDGE_COST
            for p in out["players"]:
                p["coins"] = self.coins.get(p["id"], 0)
                p["coin_standing"] = self.standing(p["id"])


# =====================================================================
@register
class Caravans(Module):
    key = "caravans"
    title = "Caravan Trail"
    description = ("The desert is an oasis. Each new settlement or city opens a bidding round (🐑/🌾); the winner "
                   "extends a camel trail. Towns beside camels +1 VP; roads under camels count double.")
    conflicts = OTHERS("caravans")
    CAMELS = 22

    def __init__(self, game):
        super().__init__(game)
        self.starts = []         # first camel edges around the oasis
        self._reset_play()

    def _reset_play(self):
        self.camels = []         # edges
        self.bids = {}           # pid -> {"sheep", "wheat"} during a vote
        self.vote_by = None      # who triggered the vote
        self.placer = None
        self.resume = "main"

    def setup_board(self):
        g, geo = self.game, self.game.geo
        oasis = next((h for h, t in enumerate(g.tiles) if t == "desert"), None)
        if oasis is None:
            self.starts = []
            return
        g.tiles[oasis] = "oasis"
        self.starts = geo.hex_edges[oasis][::2]  # three trails leave the oasis

    def on_start(self):
        self._reset_play()
        self.camels = list(self.starts)

    def trail_ends(self):
        """Vertices where a camel trail can grow: touching exactly one camel edge."""
        geo = self.game.geo
        count = {}
        for e in self.camels:
            for v in geo.edges[e]["v"]:
                count[v] = count.get(v, 0) + 1
        return [v for v, n in count.items() if n == 1]

    def camel_spots(self):
        g, geo = self.game, self.game.geo
        oasis_edges = {e for h, t in enumerate(g.tiles) if t == "oasis" for e in geo.hex_edges[h]}
        out = set()
        for v in self.trail_ends():
            for e in geo.vertex_edges[v]:
                if e not in self.camels and e not in oasis_edges and len(geo.edge_hexes[e]) == 2:
                    out.add(e)
        return sorted(out)

    def _open_vote(self, pid):
        g = self.game
        if len(self.camels) >= self.CAMELS or not self.camel_spots() or g.phase not in ("main", "special_build"):
            return
        self.bids, self.vote_by, self.resume = {}, pid, g.phase
        g.phase = "camel_vote"
        g._log("Caravan vote: bid sheep and wheat")

    def on_settlement(self, pid, v, when):
        if when == "build":
            self._open_vote(pid)

    def on_city(self, pid, v):
        self._open_vote(pid)

    def _a_camel_bid(self, pid, a):
        g = self.game
        if g.phase != "camel_vote":
            raise IllegalAction("No caravan vote right now")
        if pid in self.bids:
            raise IllegalAction("You already bid")
        bid = {}
        for r in ("sheep", "wheat"):
            n = a.get(r, 0)
            if not isinstance(n, int) or isinstance(n, bool) or n < 0 or n > g.players[pid]["hand"][r]:
                raise IllegalAction("Bid only what you have")
            bid[r] = n
        self.bids[pid] = bid
        if len(self.bids) == len(g.players):
            self._settle_vote()

    def _settle_vote(self):
        g = self.game
        n = len(g.players)
        for pid, bid in self.bids.items():
            for r, k in bid.items():
                g.players[pid]["hand"][r] -= k
        total = {pid: sum(b.values()) for pid, b in self.bids.items()}
        top = max(total.values())
        order = [(self.vote_by + i) % n for i in range(n)]  # ties go to the builder, then seat order
        winner = next(pid for pid in order if total[pid] == top)
        g._log(f"{g._name(winner)} wins the caravan vote ({top})")
        self.placer = winner
        g.phase = "camel_place"

    def _a_place_camel(self, pid, a):
        g = self.game
        if g.phase != "camel_place" or pid != self.placer:
            raise IllegalAction("It's not your camel to place")
        e = g._int(a, "edge", len(g.geo.edges))
        if e not in self.camel_spots():
            raise IllegalAction("Camels extend a trail from its end")
        self.camels.append(e)
        g._log(f"{g._name(pid)} leads the caravan on")
        self.placer, self.bids = None, {}
        g.phase = self.resume
        g._update_longest_road()

    def trail_weights(self):
        return {e: 2 for e in self.camels}

    def vp(self, pid):
        g, geo = self.game, self.game.geo
        camel_vs = {v for e in self.camels for v in geo.edges[e]["v"]}
        return sum(1 for v, b in g.buildings.items() if b["owner"] == pid and v in camel_vs)

    def view(self, out, pid):
        g = self.game
        if pid is None:
            out["camels"] = list(self.camels)
            out["camel_vote"] = {"by": self.vote_by, "bids_in": sorted(self.bids)} if g.phase == "camel_vote" else None
            out["camel_placer"] = self.placer
            out["camels_left"] = self.CAMELS - len(self.camels)
            return
        me = out["me"]
        me["camel_bid_done"] = pid in self.bids
        if g.phase == "camel_place" and pid == self.placer:
            me["legal"]["camels"] = self.camel_spots()
