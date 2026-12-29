"""Authoritative game rules. Pure logic, no I/O."""
import random

from . import modules as mods
from .board import RESOURCES, Geometry, generate_ports, generate_tiles

COSTS = {
    "road": {"wood": 1, "brick": 1},
    "settlement": {"wood": 1, "brick": 1, "sheep": 1, "wheat": 1},
    "city": {"wheat": 2, "ore": 3},
    "dev": {"sheep": 1, "wheat": 1, "ore": 1},
}
LIMITS = {"road": 15, "settlement": 5, "city": 4}
# Playable tribes: key -> (name, main color, accent color, tagline). Art lives in static/render.js.
TRIBES = {
    "bloom": ("Bloomhollow", "#d7263d", "#fff1dc", "Mushroom folk of the damp glades"),
    "tide": ("Tidefolk", "#12b3a6", "#f3d991", "Stilt villages over the shallows"),
    "frost": ("Frostpeak", "#eef3f8", "#6cbcf0", "Igloo builders of the high snow"),
    "ember": ("Emberkin", "#3b3540", "#ff7a1a", "Smiths who keep the forges lit"),
    "lumen": ("Lumen", "#8b4dea", "#dcc8ff", "Crystal growers who glow at night"),
    "sky": ("Skyweavers", "#ff5c9d", "#ffd166", "Wandering yurt camps and kites"),
    "sun": ("Sunspire", "#f2b705", "#e9c98a", "Ziggurat raisers of the dunes"),
    "stone": ("Stonehorn", "#51648f", "#e6dfcf", "Horned towers on the crags"),
    "moss": ("Mossguard", "#0e9f6e", "#9a6a3a", "Tree-house wardens of the woods"),
    "cog": ("Cogwrights", "#b8692e", "#5d6873", "Tinkers of gears and steam"),
}
MAX_PLAYERS = 4
DEV_DECK = {"soldier": 14, "road_crew": 2, "windfall": 2, "market": 2, "monument": 5}
PLAYABLE_DEV = ("soldier", "road_crew", "windfall", "market")
MIN_ROAD_AWARD, MIN_ARMY_AWARD = 5, 3

# name -> (type, min, max, default); the host edits these in the lobby
SETTINGS = {
    "win_vp": (int, 5, 15, 10),
    "discard_limit": (int, 5, 12, 7),
    "friendly_bandit": (bool, None, None, False),
    "separate_hot": (bool, None, None, True),
    "modules": (list, None, None, []),
}
DEFAULT_SETTINGS = {k: spec[3] for k, spec in SETTINGS.items()}


class IllegalAction(Exception):
    pass


def longest_trail(geo, roads, buildings, pid):
    """Length of the player's longest simple trail. Opponent buildings cut the road."""
    mine = [e for e, o in roads.items() if o == pid]
    if not mine:
        return 0
    adj = {}
    for e in mine:
        a, b = geo.edges[e]["v"]
        adj.setdefault(a, []).append((e, b))
        adj.setdefault(b, []).append((e, a))

    def blocked(v):
        b = buildings.get(v)
        return b is not None and b["owner"] != pid

    best = 0

    def dfs(v, used):
        nonlocal best
        best = max(best, len(used))
        if used and blocked(v):
            return
        for e, nxt in adj.get(v, ()):
            if e not in used:
                used.add(e)
                dfs(nxt, used)
                used.remove(e)

    for v in adj:
        dfs(v, set())
    return best


class Game:
    def __init__(self, seed=None, debug=False, settings=None):
        self.rng = random.Random(seed)
        self.debug = debug
        self.settings = dict(DEFAULT_SETTINGS)
        self.settings.update(self._validate_settings(settings or {}))
        self.modules = [mods.REGISTRY[k](self) for k in self.settings["modules"]]
        self.geo = Geometry()
        self._generate_board()
        self.players = []
        self.buildings = {}  # vertex -> {"owner", "type"}
        self.roads = {}  # edge -> owner
        self.phase = "lobby"
        self.current = 0
        self.setup_order = []
        self.setup_pos = 0
        self.setup_need = "settlement"
        self.last_settlement = None
        self.dice = None
        self.rolls = 0
        self.pending_discards = {}
        self.bandit_return = "main"
        self.deck = []
        self.dev_played = False
        self.free_roads = 0
        self.trade = None
        self.longest_road = None
        self.largest_army = None
        self.winner = None
        self.log = []
        self._forced_dice = None  # tests can set (d1, d2)

    def _generate_board(self):
        self.tiles, self.numbers = generate_tiles(self.rng, self.geo, self.settings["separate_hot"])
        self.ports = generate_ports(self.rng, self.geo)
        self.bandit = self.tiles.index("desert")
        for m in self.modules:
            m.setup_board()
        self.vertex_port = {v: p["type"] for p in self.ports for v in p["vertices"]}
        self._board_view = self._make_board_view()

    # ---------- host settings (lobby only) ----------
    @staticmethod
    def _validate_settings(changes):
        if not isinstance(changes, dict):
            raise IllegalAction("Bad settings")
        out = {}
        for k, v in changes.items():
            if k not in SETTINGS:
                raise IllegalAction(f"Unknown setting {k}")
            typ, lo, hi, _ = SETTINGS[k]
            if typ is bool:
                if not isinstance(v, bool):
                    raise IllegalAction(f"{k} must be true/false")
            elif typ is list:
                if not isinstance(v, list) or any(m not in mods.REGISTRY for m in v):
                    raise IllegalAction("Unknown module")
                v = list(dict.fromkeys(v))
                for m in v:
                    clash = set(mods.REGISTRY[m].conflicts) & set(v)
                    if clash:
                        raise IllegalAction(f"{mods.REGISTRY[m].title} can't be combined with "
                                            + ", ".join(mods.REGISTRY[c].title for c in clash))
            elif not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
                raise IllegalAction(f"{k} must be {lo}-{hi}")
            out[k] = v
        return out

    def configure(self, changes):
        if self.phase != "lobby":
            raise IllegalAction("Settings are locked once the game starts")
        changes = self._validate_settings(changes)
        regen = any(k in changes and changes[k] != self.settings[k] for k in ("separate_hot", "modules"))
        self.settings.update(changes)
        if regen:
            self.modules = [mods.REGISTRY[k](self) for k in self.settings["modules"]]
            self._generate_board()

    def reshuffle(self):
        if self.phase != "lobby":
            raise IllegalAction("The board is locked once the game starts")
        self._generate_board()

    # ---------- lobby ----------
    def _tribe_taken(self, tribe, except_pid=None):
        return any(p["tribe"] == tribe and p["id"] != except_pid for p in self.players)

    def add_player(self, name, tribe=None):
        if self.phase != "lobby":
            raise IllegalAction("Game already started")
        if len(self.players) >= MAX_PLAYERS:
            raise IllegalAction("Game is full")
        name = (str(name).strip() or f"Player {len(self.players) + 1}")[:16]
        if tribe is None:
            tribe = next(t for t in TRIBES if not self._tribe_taken(t))
        elif tribe not in TRIBES:
            raise IllegalAction("Unknown tribe")
        elif self._tribe_taken(tribe):
            raise IllegalAction(f"{TRIBES[tribe][0]} is already taken")
        pid = len(self.players)
        self.players.append({
            "id": pid, "name": name, "tribe": tribe, "color": TRIBES[tribe][1], "accent": TRIBES[tribe][2],
            "hand": {r: 0 for r in RESOURCES},
            "dev": {c: 0 for c in DEV_DECK},       # playable now
            "dev_new": {c: 0 for c in DEV_DECK},   # bought this turn
            "soldiers": 0,
        })
        self._log(f"{name} joined")
        return pid

    def start(self):
        if self.phase != "lobby":
            raise IllegalAction("Game already started")
        if len(self.players) < (1 if self.debug else 2):
            raise IllegalAction("Need at least 2 players")
        n = len(self.players)
        self.setup_order = list(range(n)) + list(reversed(range(n)))
        self.setup_pos = 0
        self.current = 0
        self.phase = "setup"
        self.setup_need = "settlement"
        self.deck = [c for c, k in DEV_DECK.items() for _ in range(k)]
        self.rng.shuffle(self.deck)
        for m in self.modules:
            m.on_start()
        self._log("Game started: place your first settlements")

    # ---------- helpers ----------
    def _log(self, msg):
        self.log.append(msg)
        self.log = self.log[-50:]

    def _name(self, pid):
        return self.players[pid]["name"]

    def _cards(self, pid):
        return sum(self.players[pid]["hand"].values())

    def vp(self, pid, private=False):
        pts = sum(1 if b["type"] == "settlement" else 2
                  for b in self.buildings.values() if b["owner"] == pid)
        pts += 2 * (self.longest_road == pid) + 2 * (self.largest_army == pid)
        pts += sum(m.vp(pid) for m in self.modules)
        if private:
            p = self.players[pid]
            pts += p["dev"]["monument"] + p["dev_new"]["monument"]
        return pts

    def _count(self, pid, kind):
        if kind == "road":
            return sum(1 for o in self.roads.values() if o == pid)
        return sum(1 for b in self.buildings.values() if b["owner"] == pid and b["type"] == kind)

    def _can_afford(self, pid, kind):
        hand = self.players[pid]["hand"]
        return all(hand[r] >= n for r, n in COSTS[kind].items())

    def _pay(self, pid, kind):
        if not self._can_afford(pid, kind):
            raise IllegalAction(f"Not enough resources for a {kind}")
        if kind in LIMITS and self._count(pid, kind) >= LIMITS[kind]:
            raise IllegalAction(f"No {kind}s left")
        for r, n in COSTS[kind].items():
            self.players[pid]["hand"][r] -= n

    def _vertex_free(self, v):
        return v not in self.buildings and all(
            n not in self.buildings for n in self.geo.vertex_neighbors[v])

    def _int(self, action, key, upper):
        val = action.get(key)
        if not isinstance(val, int) or isinstance(val, bool) or not 0 <= val < upper:
            raise IllegalAction(f"Invalid {key}")
        return val

    def _res_counts(self, val, what="cards"):
        """Validate a {resource: count} dict."""
        if not isinstance(val, dict) or set(val) - set(RESOURCES):
            raise IllegalAction(f"Bad {what}")
        for n in val.values():
            if not isinstance(n, int) or isinstance(n, bool) or n < 0:
                raise IllegalAction(f"Bad {what}")
        return {r: n for r, n in val.items() if n}

    def _has(self, pid, counts):
        hand = self.players[pid]["hand"]
        return all(hand[r] >= n for r, n in counts.items())

    def ratios(self, pid):
        out = {r: 4 for r in RESOURCES}
        for v, b in self.buildings.items():
            if b["owner"] != pid or v not in self.vertex_port:
                continue
            ptype = self.vertex_port[v]
            for r in RESOURCES:
                if ptype == "any":
                    out[r] = min(out[r], 3)
                elif ptype == r:
                    out[r] = 2
        return out

    # ---------- awards ----------
    def road_lengths(self):
        return [longest_trail(self.geo, self.roads, self.buildings, p["id"]) for p in self.players]

    def _update_longest_road(self):
        lengths = self.road_lengths()
        holder = self.longest_road
        best = max(lengths, default=0)
        if holder is not None and lengths[holder] >= MIN_ROAD_AWARD and lengths[holder] == best:
            return  # holder keeps it (ties don't steal)
        leaders = [i for i, n in enumerate(lengths) if n == best and n >= MIN_ROAD_AWARD]
        new = leaders[0] if len(leaders) == 1 else None
        if new != holder:
            self.longest_road = new
            if new is not None:
                self._log(f"{self._name(new)} takes Longest Road ({best})")
            else:
                self._log("Longest Road is unclaimed")

    def _update_largest_army(self, pid):
        n = self.players[pid]["soldiers"]
        holder = self.largest_army
        if n >= MIN_ARMY_AWARD and holder != pid and (holder is None or n > self.players[holder]["soldiers"]):
            self.largest_army = pid
            self._log(f"{self._name(pid)} takes Largest Army ({n})")

    # ---------- legality ----------
    def legal_setup_settlements(self):
        return [v["id"] for v in self.geo.vertices if self._vertex_free(v["id"])]

    def legal_setup_roads(self):
        if self.last_settlement is None:
            return []
        return [e for e in self.geo.vertex_edges[self.last_settlement] if e not in self.roads]

    def legal_settlements(self, pid):
        return [v["id"] for v in self.geo.vertices
                if self._vertex_free(v["id"])
                and any(self.roads.get(e) == pid for e in self.geo.vertex_edges[v["id"]])]

    def legal_roads(self, pid):
        out = []
        for e in self.geo.edges:
            if e["id"] in self.roads:
                continue
            for v in e["v"]:
                b = self.buildings.get(v)
                if b and b["owner"] == pid:
                    out.append(e["id"])
                    break
                if b is None and any(self.roads.get(o) == pid for o in self.geo.vertex_edges[v]):
                    out.append(e["id"])
                    break
        return out

    def legal_cities(self, pid):
        return [v for v, b in self.buildings.items() if b["owner"] == pid and b["type"] == "settlement"]

    def _hex_owners(self, hex_id):
        return {self.buildings[v]["owner"] for v in self.geo.hex_vertices[hex_id] if v in self.buildings}

    def bandit_victims(self, hex_id, pid):
        return sorted(o for o in self._hex_owners(hex_id) if o != pid and self._cards(o) > 0)

    def legal_bandit_hexes(self, pid):
        hexes = [h for h in range(len(self.geo.hexes)) if h != self.bandit]
        if self.settings["friendly_bandit"]:
            # can't target hexes touching another player with 2 or fewer VP (unless nothing else is left)
            safe = [h for h in hexes if all(o == pid or self.vp(o) > 2 for o in self._hex_owners(h))]
            hexes = safe or hexes
        return hexes

    def can_play_dev(self, pid):
        return (pid == self.current and self.phase in ("roll", "main") and not self.dev_played)

    # ---------- actions ----------
    def apply(self, pid, action):
        if not isinstance(action, dict):
            raise IllegalAction("Bad action")
        name = "_a_" + str(action.get("type"))
        handler = getattr(self, name, None)
        if handler is None:
            handler = next((getattr(m, name) for m in self.modules if hasattr(m, name)), None)
        if handler is None:
            raise IllegalAction("Unknown action")
        if self.phase == "finished":
            raise IllegalAction("Game is over")
        if not 0 <= pid < len(self.players):
            raise IllegalAction("Unknown player")
        handler(pid, action)
        if self.phase not in ("lobby", "setup", "finished"):
            self._check_win(self.current)  # you can only win on your own turn

    def _require(self, pid, phase):
        if self.phase != phase:
            raise IllegalAction("Not allowed right now")
        if pid != self.current:
            raise IllegalAction("Not your turn")

    def _a_place_settlement(self, pid, a):
        self._require(pid, "setup")
        if self.setup_need != "settlement":
            raise IllegalAction("Place a road first")
        v = self._int(a, "vertex", len(self.geo.vertices))
        if not self._vertex_free(v):
            raise IllegalAction("Too close to another settlement")
        self.buildings[v] = {"owner": pid, "type": "settlement"}
        self.last_settlement = v
        if self.setup_pos >= len(self.players):  # second settlement gives starting resources
            for h in self.geo.vertex_hexes[v]:
                if self.tiles[h] in RESOURCES:
                    self.players[pid]["hand"][self.tiles[h]] += 1
        self.setup_need = "road"
        self._log(f"{self._name(pid)} placed a settlement")

    def _a_place_road(self, pid, a):
        self._require(pid, "setup")
        if self.setup_need != "road":
            raise IllegalAction("Place a settlement first")
        e = self._int(a, "edge", len(self.geo.edges))
        if e not in self.legal_setup_roads():
            raise IllegalAction("Road must touch your new settlement")
        self.roads[e] = pid
        self.setup_pos += 1
        if self.setup_pos >= len(self.setup_order):
            self.phase, self.current = "roll", 0
            self._log(f"Setup done. {self._name(0)} rolls first")
        else:
            self.current = self.setup_order[self.setup_pos]
            self.setup_need = "settlement"
            self.last_settlement = None

    def _a_roll(self, pid, a):
        self._require(pid, "roll")
        d = self._forced_dice or (self.rng.randint(1, 6), self.rng.randint(1, 6))
        self._forced_dice = None
        self.dice = list(d)
        self.rolls += 1
        total = sum(d)
        self._log(f"{self._name(pid)} rolled {total}")
        if total == 7:
            self.pending_discards = {p["id"]: self._cards(p["id"]) // 2
                                     for p in self.players if self._cards(p["id"]) > self.settings["discard_limit"]}
            self.bandit_return = "main"
            self.phase = "discard" if self.pending_discards else "move_bandit"
            return
        self._produce(total)
        self.phase = "main"

    def _produce(self, total):
        gains = {}
        for h, num in enumerate(self.numbers):
            if num != total or h == self.bandit or self.tiles[h] not in RESOURCES:
                continue
            res = self.tiles[h]
            for v in self.geo.hex_vertices[h]:
                b = self.buildings.get(v)
                if b:
                    n = 2 if b["type"] == "city" else 1
                    self.players[b["owner"]]["hand"][res] += n
                    g = gains.setdefault(b["owner"], {})
                    g[res] = g.get(res, 0) + n
        for owner, g in gains.items():
            self._log(f"{self._name(owner)} got " + ", ".join(f"{n} {r}" for r, n in g.items()))

    def _a_discard(self, pid, a):
        if self.phase != "discard" or pid not in self.pending_discards:
            raise IllegalAction("You don't need to discard")
        cards = self._res_counts(a.get("cards"), "discard")
        if not self._has(pid, cards):
            raise IllegalAction("You don't have those cards")
        if sum(cards.values()) != self.pending_discards[pid]:
            raise IllegalAction(f"Discard exactly {self.pending_discards[pid]} cards")
        for r, n in cards.items():
            self.players[pid]["hand"][r] -= n
        del self.pending_discards[pid]
        self._log(f"{self._name(pid)} discarded {sum(cards.values())}")
        if not self.pending_discards:
            self.phase = "move_bandit"

    def _a_move_bandit(self, pid, a):
        self._require(pid, "move_bandit")
        h = self._int(a, "hex", len(self.geo.hexes))
        if h == self.bandit:
            raise IllegalAction("The bandit must move to a new hex")
        if h not in self.legal_bandit_hexes(pid):
            raise IllegalAction("Friendly bandit: that hex touches a player with 2 or fewer VP")
        victims = self.bandit_victims(h, pid)
        victim = a.get("victim")
        if victims:
            if victim is None and len(victims) == 1:
                victim = victims[0]
            if victim not in victims:
                raise IllegalAction("Choose a player to steal from")
        self.bandit = h
        self._log(f"{self._name(pid)} moved the bandit")
        if victims:
            hand = self.players[victim]["hand"]
            pool = [r for r in RESOURCES for _ in range(hand[r])]
            res = self.rng.choice(pool)
            hand[res] -= 1
            self.players[pid]["hand"][res] += 1
            self._log(f"{self._name(pid)} stole a card from {self._name(victim)}")
        self.phase = self.bandit_return

    def _a_build_road(self, pid, a):
        self._require(pid, "main")
        e = self._int(a, "edge", len(self.geo.edges))
        if e not in self.legal_roads(pid):
            raise IllegalAction("Can't build a road there")
        if self.free_roads > 0:
            if self._count(pid, "road") >= LIMITS["road"]:
                raise IllegalAction("No roads left")
            self.free_roads -= 1
        else:
            self._pay(pid, "road")
        self.roads[e] = pid
        self._log(f"{self._name(pid)} built a road")
        self._update_longest_road()

    def _a_build_settlement(self, pid, a):
        self._require(pid, "main")
        v = self._int(a, "vertex", len(self.geo.vertices))
        if v not in self.legal_settlements(pid):
            raise IllegalAction("Can't build a settlement there")
        self._pay(pid, "settlement")
        self.buildings[v] = {"owner": pid, "type": "settlement"}
        self._log(f"{self._name(pid)} built a settlement")
        self._update_longest_road()  # may cut someone's road

    def _a_build_city(self, pid, a):
        self._require(pid, "main")
        v = self._int(a, "vertex", len(self.geo.vertices))
        if v not in self.legal_cities(pid):
            raise IllegalAction("Upgrade one of your settlements")
        self._pay(pid, "city")
        self.buildings[v] = {"owner": pid, "type": "city"}
        self._log(f"{self._name(pid)} built a city")

    def _a_bank_trade(self, pid, a):
        self._require(pid, "main")
        give, get = a.get("give"), a.get("get")
        if give not in RESOURCES or get not in RESOURCES or give == get:
            raise IllegalAction("Pick two different resources")
        ratio = self.ratios(pid)[give]
        hand = self.players[pid]["hand"]
        if hand[give] < ratio:
            raise IllegalAction(f"Need {ratio} {give}")
        hand[give] -= ratio
        hand[get] += 1
        self._log(f"{self._name(pid)} traded {ratio} {give} for 1 {get}")

    # --- development cards ---
    def _a_buy_dev(self, pid, a):
        self._require(pid, "main")
        if not self.deck:
            raise IllegalAction("No development cards left")
        self._pay(pid, "dev")
        card = self.deck.pop()
        self.players[pid]["dev_new"][card] += 1
        self._log(f"{self._name(pid)} bought a development card")

    def _a_play_dev(self, pid, a):
        card = a.get("card")
        if card not in PLAYABLE_DEV:
            raise IllegalAction("That card can't be played")
        if pid != self.current or self.phase not in ("roll", "main"):
            raise IllegalAction("Play cards on your own turn")
        if self.dev_played:
            raise IllegalAction("Only one development card per turn")
        if card != "soldier" and self.phase != "main":
            raise IllegalAction("Roll first, then play that card")
        p = self.players[pid]
        if p["dev"][card] < 1:
            raise IllegalAction("You don't have that card (cards bought this turn must wait)")
        if card == "windfall":
            picks = a.get("resources")
            if not isinstance(picks, list) or len(picks) != 2 or any(r not in RESOURCES for r in picks):
                raise IllegalAction("Pick two resources")
        if card == "market" and a.get("resource") not in RESOURCES:
            raise IllegalAction("Pick a resource")

        p["dev"][card] -= 1
        self.dev_played = True
        name = self._name(pid)
        if card == "soldier":
            p["soldiers"] += 1
            self._log(f"{name} played a Soldier")
            self._update_largest_army(pid)
            self.bandit_return = self.phase
            self.phase = "move_bandit"
        elif card == "road_crew":
            self.free_roads = min(2, LIMITS["road"] - self._count(pid, "road"))
            self._log(f"{name} played Road Crew")
        elif card == "windfall":
            for r in picks:
                p["hand"][r] += 1
            self._log(f"{name} played Windfall: {picks[0]} + {picks[1]}")
        elif card == "market":
            res = a["resource"]
            taken = 0
            for other in self.players:
                if other["id"] != pid:
                    taken += other["hand"][res]
                    other["hand"][res] = 0
            p["hand"][res] += taken
            self._log(f"{name} played Market Corner and took {taken} {res}")

    # --- trading between players (only with the active player) ---
    def _a_offer_trade(self, pid, a):
        self._require(pid, "main")
        give = self._res_counts(a.get("give"), "offer")
        get = self._res_counts(a.get("get"), "offer")
        if not give or not get:
            raise IllegalAction("Offer at least one card and ask for at least one")
        if set(give) & set(get):
            raise IllegalAction("Don't offer and ask for the same resource")
        if not self._has(pid, give):
            raise IllegalAction("You don't have those cards")
        self.trade = {"from": pid, "give": give, "get": get, "responses": {}}
        self._log(f"{self._name(pid)} offers a trade")

    def _a_respond_trade(self, pid, a):
        t = self.trade
        if not t or self.phase != "main":
            raise IllegalAction("No open trade")
        if pid == t["from"]:
            raise IllegalAction("That's your own offer")
        accept = bool(a.get("accept"))
        if accept and not self._has(pid, t["get"]):
            raise IllegalAction("You don't have what they're asking for")
        t["responses"][pid] = accept

    def _a_confirm_trade(self, pid, a):
        t = self.trade
        if not t or pid != t["from"]:
            raise IllegalAction("No offer of yours to confirm")
        other = a.get("with")
        if t["responses"].get(other) is not True:
            raise IllegalAction("That player hasn't accepted")
        if not self._has(pid, t["give"]) or not self._has(other, t["get"]):
            raise IllegalAction("Someone no longer has the cards")
        for r, n in t["give"].items():
            self.players[pid]["hand"][r] -= n
            self.players[other]["hand"][r] += n
        for r, n in t["get"].items():
            self.players[other]["hand"][r] -= n
            self.players[pid]["hand"][r] += n
        self.trade = None
        self._log(f"{self._name(pid)} traded with {self._name(other)}")

    def _a_cancel_trade(self, pid, a):
        if not self.trade or pid != self.trade["from"]:
            raise IllegalAction("No offer of yours to cancel")
        self.trade = None

    def _a_end_turn(self, pid, a):
        self._require(pid, "main")
        p = self.players[pid]
        for c, n in p["dev_new"].items():
            p["dev"][c] += n
            p["dev_new"][c] = 0
        self.dev_played = False
        self.free_roads = 0
        self.trade = None
        self.current = (self.current + 1) % len(self.players)
        self.phase = "roll"

    def _a_choose_tribe(self, pid, a):
        if self.phase != "lobby":
            raise IllegalAction("Tribes are locked once the game starts")
        tribe = a.get("tribe")
        if tribe not in TRIBES:
            raise IllegalAction("Unknown tribe")
        if self._tribe_taken(tribe, except_pid=pid):
            raise IllegalAction(f"{TRIBES[tribe][0]} is already taken")
        p = self.players[pid]
        p["tribe"], p["color"], p["accent"] = tribe, TRIBES[tribe][1], TRIBES[tribe][2]
        self._log(f"{p['name']} joins the {TRIBES[tribe][0]}")

    def _a_debug_grant(self, pid, a):
        if not self.debug:
            raise IllegalAction("Debug mode is off")
        for r in RESOURCES:
            self.players[pid]["hand"][r] += 5

    def _check_win(self, pid):
        if self.vp(pid, private=True) >= self.settings["win_vp"]:
            self.phase, self.winner = "finished", pid
            self._log(f"{self._name(pid)} wins!")

    # ---------- views ----------
    def _make_board_view(self):
        g = self.geo
        return {
            "hexes": [dict(h, resource=self.tiles[i], number=self.numbers[i]) for i, h in enumerate(g.hexes)],
            "vertices": g.vertices,
            "edges": g.edges,
            "ports": self.ports,
        }

    def view(self, pid=None):
        lengths = self.road_lengths()
        finished = self.phase == "finished"
        out = {
            "phase": self.phase, "current": self.current, "setup_need": self.setup_need,
            "dice": self.dice, "rolls": self.rolls, "bandit": self.bandit, "winner": self.winner,
            "debug": self.debug, "settings": self.settings, "log": self.log[-15:], "costs": COSTS,
            "modules_available": mods.available(),
            "tribes": [{"key": k, "name": n, "color": c, "accent": a, "tagline": t} for k, (n, c, a, t) in TRIBES.items()],
            "board": self._board_view,
            "buildings": [{"vertex": v, **b} for v, b in self.buildings.items()],
            "roads": [{"edge": e, "owner": o} for e, o in self.roads.items()],
            "pending_discards": {str(k): v for k, v in self.pending_discards.items()},
            "deck_left": len(self.deck), "free_roads": self.free_roads,
            "longest_road": self.longest_road, "largest_army": self.largest_army,
            "trade": None if not self.trade else {
                **self.trade, "responses": {str(k): v for k, v in self.trade["responses"].items()}},
            "players": [{
                "id": p["id"], "name": p["name"], "color": p["color"],
                "tribe": p["tribe"], "accent": p["accent"],
                "cards": self._cards(p["id"]),
                "dev_cards": sum(p["dev"].values()) + sum(p["dev_new"].values()),
                "soldiers": p["soldiers"], "road_length": lengths[p["id"]],
                # everyone sees hidden points once the game is over
                "vp": self.vp(p["id"], private=finished),
                "left": {k: LIMITS[k] - self._count(p["id"], k) for k in LIMITS},
            } for p in self.players],
        }
        for m in self.modules:
            m.view(out, None)
        if pid is not None and 0 <= pid < len(self.players):
            p = self.players[pid]
            legal = {}
            if pid == self.current:
                if self.phase == "setup":
                    if self.setup_need == "settlement":
                        legal["vertices"] = self.legal_setup_settlements()
                    else:
                        legal["edges"] = self.legal_setup_roads()
                elif self.phase == "main":
                    legal = {"roads": self.legal_roads(pid), "settlements": self.legal_settlements(pid),
                             "cities": self.legal_cities(pid)}
                elif self.phase == "move_bandit":
                    hexes = self.legal_bandit_hexes(pid)
                    legal = {"hexes": hexes,
                             "victims": {str(h): self.bandit_victims(h, pid) for h in hexes}}
            out["me"] = {"id": pid, "hand": dict(p["hand"]),
                         "dev": dict(p["dev"]), "dev_new": dict(p["dev_new"]),
                         "can_play_dev": self.can_play_dev(pid),
                         "vp_total": self.vp(pid, private=True),
                         "ratios": self.ratios(pid), "legal": legal,
                         "must_discard": self.pending_discards.get(pid, 0)}
            for m in self.modules:
                m.view(out, pid)
        return out
