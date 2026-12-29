"""Raiders & Guilds: commodities, guild improvements, knights and raids from the sea.

- Cities on forest, pasture and mountain hexes yield the resource plus a commodity:
  paper, cloth or coin.
- Commodities buy guild levels on three tracks: Science (paper), Trade (cloth) and
  Politics (coin).
  - Level 3 unlocks a perk.
  - The first player to reach level 4 gets a metropolis (+2 VP).
  - Reaching level 5 first can take a metropolis from a player still at level 4.
- Knights (🐑⛰️) come in three ranks. An active knight (🌾) defends the island, can move
  along your roads, can push weaker knights away, and can chase the bandit.
- Each roll adds an event die. A ship face brings the raiders one step closer. When they
  land, all active knights stand against the island's cities:
  - Lose, and the weakest defenders each lose a city.
  - Win, and the strongest defender is honored (+1 VP).
  - The bandit only starts moving after the first raid.
- A gate face lets players with that guild draw a progress card, if the red die is low
  enough. Progress cards replace development cards.
- City walls (🧱🧱) raise your hand limit by 2.
"""
from collections import deque

from ..board import RESOURCES
from ..errors import IllegalAction
from . import Module, register

COMMODITY = {"wood": "paper", "sheep": "cloth", "ore": "coin"}
COMMODITIES = ["paper", "cloth", "coin"]
TRACKS = {"science": "paper", "trade": "cloth", "politics": "coin"}
TRACK_INFO = {  # name, level-3 perk
    "science": ("Science", "Aqueduct: a roll that pays you nothing lets you take 1 resource"),
    "trade": ("Trade", "Guild Hall: trade commodities 2:1 with the bank"),
    "politics": ("Politics", "Citadel: promote knights to mighty"),
}
EVENT_FACES = ["ship", "ship", "ship", "science", "trade", "politics"]
KNIGHT_COST = {"sheep": 1, "ore": 1}
ACTIVATE_COST = {"wheat": 1}
WALL_COST = {"brick": 2}
KNIGHT_LIMIT = {1: 2, 2: 2, 3: 2}
WALL_LIMIT = 3
RAID_STEPS = 7
PROGRESS_LIMIT = 4

PROGRESS = {
    "science": {"steady_hand": 2, "pulley": 2, "mason": 1, "irrigation": 2, "deep_shafts": 2,
                "herbalist": 2, "surveyors": 2, "armorer": 2, "printing_press": 1, "cartographer": 2},
    "trade": {"caravan_master": 2, "market_day": 4, "guild_levy": 2, "fleet_charter": 2,
              "harbor_exchange": 2, "merchant": 6},
    "politics": {"abbot": 2, "charter": 1, "turncoat": 2, "envoy": 2, "ambush": 2, "unrest": 2,
                 "informant": 3, "rally": 2, "feast": 2},
}
CARD_INFO = {  # key -> (name, help)
    "steady_hand": ("Steady Hand", "Before rolling: choose both production dice (the event die still rolls)."),
    "pulley": ("Pulley", "Your next guild level costs 1 commodity less."),
    "mason": ("Mason", "Build a city wall for free."),
    "irrigation": ("Irrigation", "Take 2 wheat for each field hex next to your buildings."),
    "deep_shafts": ("Deep Shafts", "Take 2 ore for each mountain hex next to your buildings."),
    "herbalist": ("Herbalist", "Upgrade a settlement to a city for 2 ore + 1 wheat."),
    "surveyors": ("Surveyors", "Build 2 roads for free."),
    "armorer": ("Armorer", "Promote up to 2 of your knights for free."),
    "printing_press": ("Printing Press", "1 victory point (revealed at once)."),
    "cartographer": ("Cartographer", "Swap two number tokens (not 2, 12, 6 or 8)."),
    "caravan_master": ("Caravan Master", "Take 2 random cards from a player with more points than you."),
    "market_day": ("Market Day", "Name a resource: every other player gives you up to 2 of it."),
    "guild_levy": ("Guild Levy", "Name a commodity: every other player gives you 1 of it."),
    "fleet_charter": ("Fleet Charter", "This turn, trade one card type 2:1 with the bank."),
    "harbor_exchange": ("Harbor Exchange", "Each other player swaps you a commodity for one of your resources."),
    "merchant": ("Merchant", "Put the merchant next to your town: 2:1 trades for that hex's resource and 1 VP while it stays."),
    "abbot": ("Abbot", "Move the bandit and take 1 card from each player on that hex."),
    "charter": ("Charter", "1 victory point (revealed at once)."),
    "turncoat": ("Turncoat", "An opponent's weakest knight leaves; you may place one of that rank for free."),
    "envoy": ("Envoy", "Remove an open-ended road. If it's yours, rebuild it for free."),
    "ambush": ("Ambush", "Push away an opponent's knight that touches your road."),
    "unrest": ("Unrest", "Everyone with at least as many points as you discards half their cards."),
    "informant": ("Informant", "Take a random progress card from another player."),
    "rally": ("Rally", "Activate all your knights for free."),
    "feast": ("Feast", "Every player with more points gives you 2 random cards."),
}
INSTANT_VP = ("printing_press", "charter")


def _pay(game, pid, cost, what):
    hand = game.players[pid]["hand"]
    if not all(hand[r] >= n for r, n in cost.items()):
        raise IllegalAction(f"Not enough cards for {what}")
    for r, n in cost.items():
        hand[r] -= n


@register
class Raiders(Module):
    key = "raiders"
    title = "Raiders & Guilds"
    description = ("Commodities, guild levels and metropolises, knights, raids from the sea, city walls, "
                   "progress cards instead of development cards. Try 13 points to win.")
    conflicts = ("sea",)
    cards = tuple(COMMODITIES)

    def __init__(self, game):
        super().__init__(game)
        self._reset_play()

    def _reset_play(self):
        self.knights = {}       # vertex -> {"owner", "level", "active", "fresh"}
        self.promoted = set()   # knights promoted this turn
        self.levels = {}        # pid -> {track: level}
        self.metropolis = {}    # track -> {"owner", "vertex"}
        self.walls = set()      # city vertices with walls
        self.raid_pos = 0
        self.raids = 0
        self.last_raid = None
        self.defenders = {}     # pid -> honor points
        self.vp_cards = {}      # pid -> revealed progress VP
        self.decks = {}
        self.hands = {}         # pid -> [progress card keys]
        self.merchant = None    # {"owner", "hex"}
        self.event = None
        self.pulley, self.fleet = set(), {}
        self.free_knight = {}   # pid -> rank they may place for free
        self.picks = {}         # pid -> resources to choose (Aqueduct)

    # ---------- setup ----------
    def on_start(self):
        self._reset_play()
        g = self.game
        for p in g.players:
            self.levels[p["id"]] = {t: 0 for t in TRACKS}
            self.hands[p["id"]] = []
        for track, cards in PROGRESS.items():
            deck = [c for c, n in cards.items() for _ in range(n)]
            g.rng.shuffle(deck)
            self.decks[track] = deck

    def setup_second_type(self):
        return "city"

    def debug_grant(self, pid):
        for track in TRACKS:
            self._draw(pid, track)

    # ---------- hooks ----------
    def dev_enabled(self):
        return False

    def bandit_active(self):
        return self.raids > 0

    def vertex_piece(self, v):
        k = self.knights.get(v)
        return {"owner": k["owner"], "type": "knight"} if k else None

    def hand_limit_bonus(self, pid):
        return 2 * sum(1 for v in self.walls if self.game.buildings[v]["owner"] == pid)

    def city_yield(self, building, res, got):
        if building["type"] == "city" and res in COMMODITY:
            return {res: 1, COMMODITY[res]: 1}
        return got

    def adjust_ratios(self, pid, out):
        if self.levels.get(pid, {}).get("trade", 0) >= 3:
            for c in COMMODITIES:
                out[c] = min(out[c], 2)
        if self.merchant and self.merchant["owner"] == pid:
            res = self.game.tiles[self.merchant["hex"]]
            if res in out:
                out[res] = min(out[res], 2)
        if pid in self.fleet:
            out[self.fleet[pid]] = min(out[self.fleet[pid]], 2)

    def vp(self, pid):
        return (2 * sum(1 for m in self.metropolis.values() if m["owner"] == pid)
                + self.defenders.get(pid, 0) + self.vp_cards.get(pid, 0)
                + (1 if self.merchant and self.merchant["owner"] == pid else 0))

    def on_next_turn(self):
        for k in self.knights.values():
            k["fresh"] = False
        self.promoted = set()
        self.fleet = {}

    # ---------- dice ----------
    def before_produce(self, dice):
        g = self.game
        self.event = g.rng.choice(EVENT_FACES)
        if self.event == "ship":
            self.raid_pos += 1
            if self.raid_pos >= RAID_STEPS:
                self._raid()
            else:
                g._log(f"The raiders sail closer ({self.raid_pos}/{RAID_STEPS})")
            return
        track, red = self.event, dice[1]
        n = len(g.players)
        for i in range(n):
            pid = (g.current + i) % n
            lvl = self.levels[pid][track]
            if lvl >= 1 and red <= lvl + 1:
                self._draw(pid, track)

    def _draw(self, pid, track):
        g = self.game
        deck = self.decks[track]
        if not deck:
            return
        if len(self.hands[pid]) >= PROGRESS_LIMIT:
            g._log(f"{g._name(pid)}'s progress hand is full")
            return
        card = deck.pop()
        if card in INSTANT_VP:
            self.vp_cards[pid] = self.vp_cards.get(pid, 0) + 1
            g._log(f"{g._name(pid)} drew {CARD_INFO[card][0]} (+1 VP)")
            return
        self.hands[pid].append(card)
        g._log(f"{g._name(pid)} drew a {TRACK_INFO[track][0]} card")

    def after_roll(self, total):
        g = self.game
        for p in g.players:
            pid = p["id"]
            if self.levels[pid]["science"] >= 3 and not g.last_gains.get(pid):
                self.picks[pid] = self.picks.get(pid, 0) + 1
        if self.picks:
            g.phase = "pick"

    def city_strength(self):
        return sum(1 for b in self.game.buildings.values() if b["type"] == "city")

    def knight_strength(self, pid=None):
        return sum(k["level"] for k in self.knights.values() if k["active"] and (pid is None or k["owner"] == pid))

    def _raid(self):
        g = self.game
        attack, defense = self.city_strength(), self.knight_strength()
        g._log(f"Raiders land! Raid {attack} vs knights {defense}")
        metro_vs = {m["vertex"] for m in self.metropolis.values()}
        result = {"attack": attack, "defense": defense, "lost": [], "honored": None}
        if attack > defense:
            exposed = [p["id"] for p in g.players
                       if any(b["owner"] == p["id"] and b["type"] == "city" and v not in metro_vs
                              for v, b in g.buildings.items())]
            if exposed:
                low = min(self.knight_strength(pid) for pid in exposed)
                for pid in exposed:
                    if self.knight_strength(pid) != low:
                        continue
                    cities = sorted(v for v, b in g.buildings.items()
                                    if b["owner"] == pid and b["type"] == "city" and v not in metro_vs)
                    v = next((c for c in cities if c not in self.walls), cities[0])
                    g.buildings[v] = {"owner": pid, "type": "settlement"}
                    self.walls.discard(v)
                    result["lost"].append(pid)
                    g._log(f"{g._name(pid)} loses a city to the raiders")
        else:
            contrib = {p["id"]: self.knight_strength(p["id"]) for p in g.players}
            best = max(contrib.values(), default=0)
            leaders = [pid for pid, c in contrib.items() if c == best and c > 0]
            if len(leaders) == 1:
                pid = leaders[0]
                self.defenders[pid] = self.defenders.get(pid, 0) + 1
                result["honored"] = pid
                g._log(f"{g._name(pid)} is honored as defender (+1 VP)")
            for pid in leaders if len(leaders) > 1 else []:
                track = g.rng.choice([t for t in TRACKS if self.decks[t]] or list(TRACKS))
                self._draw(pid, track)
        for k in self.knights.values():
            k["active"] = False
        self.raid_pos = 0
        self.raids += 1
        self.last_raid = result

    # ---------- legality helpers ----------
    def _own_road_at(self, pid, v):
        return any(self.game.roads.get(e) == pid for e in self.game.geo.vertex_edges[v])

    def knight_spots(self, pid):
        g = self.game
        return [v for v in range(len(g.geo.vertices))
                if g.occupant(v) is None and self._own_road_at(pid, v) and g._vertex_buildable(v)]

    def _rank_count(self, pid, level):
        return sum(1 for k in self.knights.values() if k["owner"] == pid and k["level"] == level)

    def can_promote(self, pid, v):
        k = self.knights.get(v)
        if not k or k["owner"] != pid or k["level"] >= 3 or v in self.promoted:
            return False
        if k["level"] == 2 and self.levels[pid]["politics"] < 3:
            return False
        return self._rank_count(pid, k["level"] + 1) < KNIGHT_LIMIT[k["level"] + 1]

    def _reach(self, pid, start):
        """Empty or knight-held vertices reachable from `start` along the player's own roads."""
        g, geo = self.game, self.game.geo
        seen, q, out = {start}, deque([start]), []
        while q:
            v = q.popleft()
            for e in geo.vertex_edges[v]:
                if g.roads.get(e) != pid:
                    continue
                n = next(x for x in geo.edges[e]["v"] if x != v)
                if n in seen:
                    continue
                seen.add(n)
                occ = g.occupant(n)
                if occ is None:
                    out.append(n)
                    q.append(n)
                elif occ["type"] == "knight":
                    out.append(n)  # maybe displace; can't pass through
                elif occ["owner"] == pid:
                    q.append(n)    # through your own town
        return out

    def knight_moves(self, pid, v):
        k = self.knights[v]
        out = []
        for n in self._reach(pid, v):
            other = self.knights.get(n)
            if other is None or (other["owner"] != pid and other["level"] < k["level"]):
                out.append(n)
        return out

    def _ready(self, pid, v):
        k = self.knights.get(v)
        return k is not None and k["owner"] == pid and k["active"] and not k["fresh"]

    def chase_spots(self, pid):
        g = self.game
        if not self.raids or g.bandit is None:
            return []
        return [v for v in g.geo.hex_vertices[g.bandit] if self._ready(pid, v)]

    def wall_spots(self, pid):
        g = self.game
        if sum(1 for v in self.walls if g.buildings[v]["owner"] == pid) >= WALL_LIMIT:
            return []
        return [v for v, b in g.buildings.items() if b["owner"] == pid and b["type"] == "city" and v not in self.walls]

    def improve_cost(self, pid, track):
        g = self.game
        lvl = self.levels[pid][track]
        if lvl >= 5 or not any(b["owner"] == pid and b["type"] == "city" for b in g.buildings.values()):
            return None
        if lvl + 1 >= 4:
            mine = self.metropolis.get(track, {}).get("owner") == pid
            free_city = any(b["owner"] == pid and b["type"] == "city" and v not in self._metro_vertices()
                            for v, b in g.buildings.items())
            if not mine and not free_city:
                return None  # nowhere to put a metropolis
        return max(0, lvl + 1 - (1 if pid in self.pulley else 0))

    def _metro_vertices(self):
        return {m["vertex"] for m in self.metropolis.values()}

    def _displace(self, v):
        """Push the knight on v away along its owner's roads, or off the board."""
        g = self.game
        k = self.knights.pop(v)
        spots = [n for n in self._reach(k["owner"], v) if g.occupant(n) is None]
        if spots:
            self.knights[spots[0]] = k
            g._log(f"{g._name(k['owner'])}'s knight is pushed back")
        else:
            g._log(f"{g._name(k['owner'])}'s knight is driven off")

    # ---------- actions ----------
    def _a_build_knight(self, pid, a):
        g = self.game
        g._require_build(pid)
        v = g._int(a, "vertex", len(g.geo.vertices))
        if v not in self.knight_spots(pid):
            raise IllegalAction("A knight needs an empty corner on your road")
        level = 1
        if a.get("free") and pid in self.free_knight:
            level = self.free_knight[pid]
            while level > 1 and self._rank_count(pid, level) >= KNIGHT_LIMIT[level]:
                level -= 1
            if self._rank_count(pid, level) >= KNIGHT_LIMIT[level]:
                raise IllegalAction("No knights of that rank left")
            del self.free_knight[pid]
        else:
            if self._rank_count(pid, 1) >= KNIGHT_LIMIT[1]:
                raise IllegalAction("No basic knights left (promote one first)")
            _pay(g, pid, KNIGHT_COST, "a knight")
        self.knights[v] = {"owner": pid, "level": level, "active": False, "fresh": False}
        g._log(f"{g._name(pid)} raised a knight")
        g._update_longest_road()

    def _a_promote_knight(self, pid, a):
        g = self.game
        g._require_build(pid)
        v = g._int(a, "vertex", len(g.geo.vertices))
        if not self.can_promote(pid, v):
            raise IllegalAction("That knight can't be promoted now")
        _pay(g, pid, KNIGHT_COST, "a promotion")
        self._promote(v)

    def _promote(self, v):
        k = self.knights[v]
        k["level"] += 1
        self.promoted.add(v)
        self.game._log(f"{self.game._name(k['owner'])} promoted a knight to {['', 'basic', 'strong', 'mighty'][k['level']]}")

    def _a_activate_knight(self, pid, a):
        g = self.game
        g._require_build(pid)
        v = g._int(a, "vertex", len(g.geo.vertices))
        k = self.knights.get(v)
        if not k or k["owner"] != pid or k["active"]:
            raise IllegalAction("Pick one of your resting knights")
        _pay(g, pid, ACTIVATE_COST, "activation")
        k["active"], k["fresh"] = True, True
        g._log(f"{g._name(pid)} activated a knight")

    def _a_move_knight(self, pid, a):
        g = self.game
        g._require(pid, "main")
        src = g._int(a, "from", len(g.geo.vertices))
        dst = g._int(a, "to", len(g.geo.vertices))
        if not self._ready(pid, src):
            raise IllegalAction("That knight isn't ready (activate it first, then wait a turn)")
        if dst not in self.knight_moves(pid, src):
            raise IllegalAction("The knight can't reach that corner")
        k = self.knights.pop(src)
        if dst in self.knights:
            self._displace(dst)
        self.knights[dst] = k
        k["active"] = False
        g._log(f"{g._name(pid)}'s knight rode out")
        g._update_longest_road()

    def _a_chase_bandit(self, pid, a):
        g = self.game
        g._require(pid, "main")
        v = g._int(a, "vertex", len(g.geo.vertices))
        if v not in self.chase_spots(pid):
            raise IllegalAction("Only a ready knight next to the bandit can chase it")
        self.knights[v]["active"] = False
        g.bandit_return = "main"
        g.phase = "move_bandit"
        g._log(f"{g._name(pid)}'s knight chases the bandit")

    def _a_build_wall(self, pid, a):
        g = self.game
        g._require_build(pid)
        v = g._int(a, "vertex", len(g.geo.vertices))
        if v not in self.wall_spots(pid):
            raise IllegalAction("Walls go around your own cities (3 at most)")
        _pay(g, pid, WALL_COST, "a wall")
        self.walls.add(v)
        g._log(f"{g._name(pid)} built a city wall")

    def _a_improve(self, pid, a):
        g = self.game
        g._require(pid, "main")
        track = a.get("track")
        if track not in TRACKS:
            raise IllegalAction("Unknown guild")
        cost = self.improve_cost(pid, track)
        if cost is None:
            raise IllegalAction("You can't raise that guild now (you need a city)")
        _pay(g, pid, {TRACKS[track]: cost} if cost else {}, "that guild level")
        self.pulley.discard(pid)
        lvl = self.levels[pid][track] = self.levels[pid][track] + 1
        g._log(f"{g._name(pid)} raised {TRACK_INFO[track][0]} to level {lvl}")
        if lvl >= 4:
            holder = self.metropolis.get(track)
            if holder is None or (holder["owner"] != pid and lvl == 5 and self.levels[holder["owner"]][track] < 5):
                spot = next(v for v, b in sorted(g.buildings.items())
                            if b["owner"] == pid and b["type"] == "city" and v not in self._metro_vertices())
                self.metropolis[track] = {"owner": pid, "vertex": spot}
                g._log(f"{g._name(pid)} founds the {TRACK_INFO[track][0]} metropolis")

    def _a_pick(self, pid, a):
        g = self.game
        need = self.picks.get(pid, 0)
        picks = a.get("resources")
        if not need:
            raise IllegalAction("Nothing to pick")
        if not isinstance(picks, list) or len(picks) != need or any(r not in RESOURCES for r in picks):
            raise IllegalAction(f"Pick {need} resource(s)")
        for r in picks:
            g.players[pid]["hand"][r] += 1
        del self.picks[pid]
        g._log(f"{g._name(pid)}'s aqueduct brings {', '.join(picks)}")
        if g.phase == "pick" and not self.picks:
            g.phase = "main"

    # ---------- progress cards ----------
    def card_args(self, pid, card):
        """The choices a card needs: [{"type", "options"}] (empty = no choice)."""
        g = self.game
        others = [p["id"] for p in g.players if p["id"] != pid]
        myvp = g.vp(pid)
        my_hexes = {h for v, b in g.buildings.items() if b["owner"] == pid for h in g.geo.vertex_hexes[v]}
        if card == "steady_hand":
            return [{"type": "die", "label": "Yellow die", "options": list(range(1, 7))},
                    {"type": "die", "label": "Red die", "options": list(range(1, 7))}]
        if card == "mason":
            return [{"type": "vertex", "label": "City to wall", "options": self.wall_spots(pid)}]
        if card == "herbalist":
            return [{"type": "vertex", "label": "Settlement to upgrade", "options": g.legal_cities(pid)}]
        if card == "cartographer":
            ok = [h for h, n in enumerate(g.numbers) if n is not None and n not in (2, 12, 6, 8)]
            return [{"type": "hex", "label": "First token", "options": ok},
                    {"type": "hex", "label": "Second token", "options": ok}]
        if card == "caravan_master":
            return [{"type": "player", "label": "Take from", "options": [o for o in others if g.vp(o) > myvp and g._cards(o)]}]
        if card in ("market_day",):
            return [{"type": "card", "label": "Resource", "options": list(RESOURCES)}]
        if card == "guild_levy":
            return [{"type": "card", "label": "Commodity", "options": list(COMMODITIES)}]
        if card == "fleet_charter":
            return [{"type": "card", "label": "Trade 2:1", "options": list(g.card_types)}]
        if card == "merchant":
            return [{"type": "hex", "label": "Merchant's hex", "options": sorted(h for h in my_hexes if g.tiles[h] in RESOURCES)}]
        if card == "abbot":
            return [{"type": "hex", "label": "Bandit to", "options": [h for h in range(len(g.tiles)) if h != g.bandit and g.is_land(h)]}]
        if card == "turncoat":
            return [{"type": "player", "label": "Whose knight", "options": [o for o in others if any(k["owner"] == o for k in self.knights.values())]}]
        if card == "envoy":
            return [{"type": "edge", "label": "Road to remove", "options": self.open_roads()}]
        if card == "ambush":
            return [{"type": "vertex", "label": "Knight to push", "options": [v for v, k in self.knights.items()
                                                                              if k["owner"] != pid and self._own_road_at(pid, v)]}]
        if card == "informant":
            return [{"type": "player", "label": "Spy on", "options": [o for o in others if self.hands[o]]}]
        return []

    def open_roads(self):
        g, geo = self.game, self.game.geo
        out = []
        for e, o in g.roads.items():
            for v in geo.edges[e]["v"]:
                b = g.buildings.get(v)
                if (b is None or b["owner"] != o) and not any(g.roads.get(x) == o for x in geo.vertex_edges[v] if x != e):
                    out.append(e)
                    break
        return sorted(out)

    def can_play(self, pid, card):
        g = self.game
        if pid != g.current or card not in self.hands.get(pid, []):
            return False
        if card == "steady_hand":
            return g.phase == "roll"
        if g.phase != "main":
            return False
        return all(arg["options"] for arg in self.card_args(pid, card))

    def _a_play_progress(self, pid, a):
        g = self.game
        card = a.get("card")
        if card not in CARD_INFO or card in INSTANT_VP:
            raise IllegalAction("Unknown card")
        if not self.can_play(pid, card):
            raise IllegalAction("You can't play that card now")
        spec = self.card_args(pid, card)
        args = a.get("args") or []
        if not isinstance(args, list) or len(args) != len(spec):
            raise IllegalAction("Make every choice for that card")
        for val, s in zip(args, spec):
            if val not in s["options"]:
                raise IllegalAction(f"Bad choice: {s['label']}")
        if card == "cartographer" and args[0] == args[1]:
            raise IllegalAction("Pick two different tokens")
        self.hands[pid].remove(card)
        name, me, hand = g._name(pid), g.players[pid], g.players[pid]["hand"]
        g._log(f"{name} played {CARD_INFO[card][0]}")
        others = [p["id"] for p in g.players if p["id"] != pid]

        def take(src, kinds, n):
            got = 0
            for _ in range(n):
                pool = [r for r in kinds for _ in range(g.players[src]["hand"][r])]
                if not pool:
                    break
                r = g.rng.choice(pool)
                g.players[src]["hand"][r] -= 1
                hand[r] += 1
                got += 1
            return got

        if card == "steady_hand":
            g._forced_dice = (args[0], args[1])
            g._a_roll(pid, {})
        elif card == "pulley":
            self.pulley.add(pid)
        elif card == "mason":
            self.walls.add(args[0])
        elif card in ("irrigation", "deep_shafts"):
            res = "wheat" if card == "irrigation" else "ore"
            hexes = {h for v, b in g.buildings.items() if b["owner"] == pid
                     for h in g.geo.vertex_hexes[v] if g.tiles[h] == res}
            hand[res] += 2 * len(hexes)
            g._log(f"{name} takes {2 * len(hexes)} {res}")
        elif card == "herbalist":
            _pay(g, pid, {"ore": 2, "wheat": 1}, "the Herbalist")
            g.buildings[args[0]] = {"owner": pid, "type": "city"}
        elif card == "surveyors":
            g.free_roads = min(2, 15 - g._count(pid, "road"))
        elif card == "armorer":
            for _ in range(2):
                v = next((v for v in sorted(self.knights, key=lambda v: -self.knights[v]["level"])
                          if self.can_promote(pid, v)), None)
                if v is not None:
                    self._promote(v)
        elif card == "cartographer":
            h1, h2 = args
            g.numbers[h1], g.numbers[h2] = g.numbers[h2], g.numbers[h1]
            g._board_view = g._make_board_view()
        elif card == "caravan_master":
            take(args[0], g.card_types, 2)
        elif card in ("market_day", "guild_levy"):
            n = 2 if card == "market_day" else 1
            total = sum(take(o, [args[0]], n) for o in others)
            g._log(f"{name} collects {total} {args[0]}")
        elif card == "fleet_charter":
            self.fleet[pid] = args[0]
        elif card == "harbor_exchange":
            for o in others:
                if not any(g.players[o]["hand"][c] for c in COMMODITIES):
                    continue
                if not any(hand[r] for r in RESOURCES):
                    break
                take(o, COMMODITIES, 1)
                pool = [r for r in RESOURCES for _ in range(hand[r])]
                r = g.rng.choice(pool)
                hand[r] -= 1
                g.players[o]["hand"][r] += 1
        elif card == "merchant":
            self.merchant = {"owner": pid, "hex": args[0]}
        elif card == "abbot":
            g.bandit = args[0]
            for o in sorted(g._hex_owners(args[0]) - {pid}):
                take(o, g.card_types, 1)
        elif card == "turncoat":
            theirs = sorted((k["level"], v) for v, k in self.knights.items() if k["owner"] == args[0])
            level, v = theirs[0]
            del self.knights[v]
            self.free_knight[pid] = level
            g._log(f"{g._name(args[0])}'s knight deserts; {name} may raise one for free")
        elif card == "envoy":
            owner = g.roads.pop(args[0])
            if owner == pid:
                g.free_roads = 1
            g._update_longest_road()
        elif card == "ambush":
            self._displace(args[0])
            g._update_longest_road()
        elif card == "unrest":
            myvp = g.vp(pid)
            for o in others:
                if g.vp(o) >= myvp:
                    pool = [r for r in g.card_types for _ in range(g.players[o]["hand"][r])]
                    for r in g.rng.sample(pool, len(pool) // 2):
                        g.players[o]["hand"][r] -= 1
        elif card == "informant":
            stolen = g.rng.choice(self.hands[args[0]])
            self.hands[args[0]].remove(stolen)
            self.hands[pid].append(stolen)
        elif card == "rally":
            for k in self.knights.values():
                if k["owner"] == pid and not k["active"]:
                    k["active"], k["fresh"] = True, True
        elif card == "feast":
            myvp = g.vp(pid)
            for o in others:
                if g.vp(o) > myvp:
                    take(o, g.card_types, 2)

    # ---------- view ----------
    def view(self, out, pid):
        g = self.game
        if pid is None:
            out["raiders"] = {
                "pos": self.raid_pos, "steps": RAID_STEPS, "raids": self.raids, "event": self.event,
                "attack": self.city_strength(), "defense": self.knight_strength(), "last": self.last_raid,
                "decks": {t: len(d) for t, d in self.decks.items()},
                "tracks": {t: {"name": n, "perk": p, "commodity": TRACKS[t]} for t, (n, p) in TRACK_INFO.items()},
            }
            out["knights"] = [{"vertex": v, **k} for v, k in self.knights.items()]
            out["walls"] = sorted(self.walls)
            out["metropolis"] = [{"track": t, **m} for t, m in self.metropolis.items()]
            out["merchant"] = self.merchant
            out["picks_pending"] = {str(k): v for k, v in self.picks.items()}
            out["costs"].update({"knight": KNIGHT_COST, "activate": ACTIVATE_COST, "wall": WALL_COST})
            for p in out["players"]:
                i = p["id"]
                p["levels"] = self.levels.get(i, {t: 0 for t in TRACKS})
                p["knights"] = self.knight_strength(i)
                p["knights_total"] = sum(k["level"] for k in self.knights.values() if k["owner"] == i)
                p["progress"] = len(self.hands.get(i, []))
                p["defender"] = self.defenders.get(i, 0)
            return
        me, g = out["me"], self.game
        me["progress"] = [{"key": c, "name": CARD_INFO[c][0], "help": CARD_INFO[c][1],
                           "track": next(t for t, cs in PROGRESS.items() if c in cs),
                           "playable": self.can_play(pid, c),
                           "args": self.card_args(pid, c) if self.can_play(pid, c) else []}
                          for c in self.hands.get(pid, [])]
        me["picks"] = self.picks.get(pid, 0)
        me["free_knight"] = self.free_knight.get(pid, 0)
        if pid == g.actor() and g.phase in ("main", "special_build"):
            legal = me["legal"]
            legal["knights"] = self.knight_spots(pid)
            legal["promote"] = [v for v in self.knights if self.can_promote(pid, v)]
            legal["activate"] = [v for v, k in self.knights.items() if k["owner"] == pid and not k["active"]]
            legal["walls"] = self.wall_spots(pid)
            if g.phase == "main":
                legal["improve"] = {t: self.improve_cost(pid, t) for t in TRACKS}
                legal["knight_moves"] = {str(v): self.knight_moves(pid, v)
                                         for v in self.knights if self._ready(pid, v) and self.knight_moves(pid, v)}
                legal["chase"] = self.chase_spots(pid)
