"""Open Waters (sea module): maps, ships, pirate, gold, fog, island bonuses."""
import unittest

from hexhold.board import RESOURCES
from hexhold.engine import Game, IllegalAction, longest_trail
from hexhold.modules.sea import SHIP_COST


def sea_game(n=3, seed=4, sea_map="isles", start=True, **settings):
    g = Game(seed=seed, debug=True, settings={"modules": ["sea"], "sea_map": sea_map, **settings})
    for i in range(n):
        g.add_player(f"P{i}")
    if start:
        g.start()
    return g


def finish_setup(g):
    while g.phase == "setup":
        pid = g.current
        legal = g.view(pid)["me"]["legal"]
        if g.setup_need == "settlement":
            g.apply(pid, {"type": "place_settlement", "vertex": legal["vertices"][0]})
        else:
            g.apply(pid, {"type": "place_road", "edge": legal["edges"][0]})


def to_main(g):
    """Skip setup: straight into player 0's main phase with an empty board."""
    g.phase, g.current = "main", 0


def sea(g):
    return g.modules[0]


def coastal_vertex(g, land=None):
    """A vertex touching land and sea, with a free sea edge."""
    geo = g.geo
    for v in range(len(geo.vertices)):
        hexes = geo.vertex_hexes[v]
        if len(hexes) == 3 and any(g.tiles[h] == "sea" for h in hexes) and any(g.is_land(h) for h in hexes):
            if land is not None and not any(h in land for h in hexes):
                continue
            if sea(g)._sea_edge(next(iter(geo.vertex_edges[v]))) or any(sea(g)._sea_edge(e) for e in geo.vertex_edges[v]):
                if not any(g.pirate in geo.edge_hexes[e] for e in geo.vertex_edges[v]):
                    return v
    raise AssertionError("no coastal vertex")


def sea_edges_at(g, v):
    return [e for e in g.geo.vertex_edges[v] if sea(g)._sea_edge(e)]


class MapTests(unittest.TestCase):
    def test_maps_generate(self):
        for sea_map in ("isles", "archipelago", "fog"):
            for n in (3, 4, 5, 6):
                for seed in range(4):
                    g = sea_game(n, seed, sea_map, start=False)
                    tiles = g.tiles
                    self.assertIn("sea", tiles)
                    self.assertEqual(tiles[g.bandit], "desert")
                    self.assertEqual(tiles[g.pirate], "sea")
                    land = [h for h in range(len(tiles)) if tiles[h] not in ("sea",)]
                    # every numbered hex is land or gold, never desert
                    for h, num in enumerate(g.numbers):
                        if num is not None:
                            self.assertIn(tiles[h], RESOURCES + ["gold"])
                    # the outer ring is always water
                    for h in range(len(tiles)):
                        if len(g.geo.hex_neighbors[h]) < 6:
                            self.assertEqual(tiles[h], "sea")
                    self.assertTrue(land)
                    verts = [v for p in g.ports for v in p["vertices"]]
                    self.assertEqual(len(verts), len(set(verts)))
                    if sea_map == "fog":
                        self.assertTrue(sea(g).hidden)
                        self.assertNotIn("gold", g.view()["board"]["hexes"])

    def test_islands_do_not_touch(self):
        for seed in range(5):
            g = sea_game(4, seed, "archipelago", start=False)
            islands = sea(g)._islands()
            self.assertEqual(len(islands), 5)

    def test_isles_start_on_home_island(self):
        g = sea_game(3, seed=2)
        home = sea(g).start_land
        for v in g.legal_setup_settlements():
            self.assertTrue(any(h in home for h in g.geo.vertex_hexes[v]))
        outer = next(v for v in range(len(g.geo.vertices))
                     if g._vertex_buildable(v) and not any(h in home for h in g.geo.vertex_hexes[v]))
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "place_settlement", "vertex": outer})

    def test_fog_never_leaks(self):
        g = sea_game(3, sea_map="fog")
        txt = repr(g.view(0))
        for h, (tile, num) in sea(g).hidden.items():
            self.assertEqual(g.view(0)["board"]["hexes"][h]["resource"], "fog")
            self.assertIsNone(g.view(0)["board"]["hexes"][h]["number"])
        self.assertNotIn("hidden", txt)

    def test_settings_validated(self):
        with self.assertRaises(IllegalAction):
            Game(settings={"sea_map": "moon"})
        g = sea_game(3, start=False)
        before = list(g.tiles)
        g.configure({"sea_map": "archipelago"})
        self.assertNotEqual(before, g.tiles)


class ShipTests(unittest.TestCase):
    def setUp(self):
        self.g = sea_game(3, seed=4)
        to_main(self.g)
        self.v = coastal_vertex(self.g)
        self.g.buildings[self.v] = {"owner": 0, "type": "settlement"}

    def test_setup_ship_instead_of_road(self):
        g = sea_game(3, seed=4)
        v = next(v for v in g.legal_setup_settlements() if sea(g).setup_ships() or True and
                 any(sea(g)._sea_edge(e) and not sea(g)._near_pirate(e) for e in g.geo.vertex_edges[v]))
        g.apply(0, {"type": "place_settlement", "vertex": v})
        legal = g.view(0)["me"]["legal"]
        self.assertTrue(legal["ships"])
        g.apply(0, {"type": "place_ship", "edge": legal["ships"][0]})
        self.assertEqual(sea(g).ships, {legal["ships"][0]: 0})
        self.assertEqual(g.current, 1)
        self.assertEqual(g.setup_need, "settlement")

    def test_build_ship_costs_and_connects(self):
        g, v = self.g, self.v
        e = sea_edges_at(g, v)[0]
        self.assertIn(e, g.view(0)["me"]["legal"]["ships"])
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "build_ship", "edge": e})  # no cards
        g.players[0]["hand"].update({"wood": 1, "sheep": 1})
        g.apply(0, {"type": "build_ship", "edge": e})
        self.assertEqual(sea(g).ships[e], 0)
        self.assertEqual(sum(g.players[0]["hand"].values()), 0)
        # the line continues from the open end of the ship, never through land-only edges
        legal = sea(g).legal_ships(0)
        for x in legal:
            self.assertTrue(sea(g)._sea_edge(x))
        self.assertNotIn(e, legal)
        self.assertNotIn(e, g.legal_roads(0))

    def test_roads_stay_on_land(self):
        g = self.g
        for e in g.legal_roads(0):
            self.assertTrue(any(g.is_land(h) for h in g.geo.edge_hexes[e]))
        pure_sea = [e for e in sea_edges_at(g, self.v) if not g.road_edge_ok(e)]
        for e in pure_sea:
            self.assertNotIn(e, g.legal_roads(0))

    def test_pirate_blocks_ships(self):
        g, v = self.g, self.v
        e = sea_edges_at(g, v)[0]
        g.pirate = next(h for h in g.geo.edge_hexes[e] if g.tiles[h] == "sea")
        self.assertNotIn(e, sea(g).legal_ships(0))

    def _line(self, n):
        """Build n ships in a line heading away from the settlement (search for a path first)."""
        g, geo = self.g, self.g.geo
        ok = lambda e, used: (sea(g)._sea_edge(e) and not sea(g)._near_pirate(e)
                              and e not in used and not g._edge_taken(e))

        def path(v, used):
            if len(used) == n:
                return used
            for e in geo.vertex_edges[v]:
                nxt = [x for x in geo.edges[e]["v"] if x != v][0]
                if ok(e, used) and nxt != self.v and all(nxt not in geo.edges[u]["v"] for u in used):
                    found = path(nxt, used + [e])
                    if found:
                        return found
            return None
        built = path(self.v, [])
        g.players[0]["hand"].update({"wood": 10, "sheep": 10})
        for e in built:
            g.apply(0, {"type": "build_ship", "edge": e})
        return built

    def test_move_open_end_once_per_turn(self):
        g = self.g
        built = self._line(2)
        # built this turn: can't move yet
        self.assertEqual(sea(g).movable_ships(0), [])
        sea(g).on_next_turn()
        self.assertEqual(sea(g).movable_ships(0), [built[-1]])  # only the far end is open
        moves = g.view(0)["me"]["legal"]["ship_moves"]
        dst = moves[str(built[-1])][0]
        g.apply(0, {"type": "move_ship", "from": built[-1], "to": dst})
        self.assertNotIn(built[-1], sea(g).ships)
        self.assertEqual(sea(g).ships[dst], 0)
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "move_ship", "from": dst, "to": built[-1]})

    def test_road_crew_builds_ships(self):
        g = self.g
        g.free_roads = 2
        e = sea_edges_at(g, self.v)[0]
        g.apply(0, {"type": "build_ship", "edge": e})
        self.assertEqual(g.free_roads, 1)

    def test_settlement_at_end_of_ship_line(self):
        g = self.g
        built = self._line(3)
        far = [v for v in g.geo.edges[built[-1]]["v"] if v not in g.geo.edges[built[-2]]["v"]][0]
        legal = g.legal_settlements(0)
        if g._vertex_buildable(far) and g._vertex_free(far):
            self.assertIn(far, legal)

    def test_pirate_robs_ship_owners(self):
        g = self.g
        built = self._line(1)
        g.players[0]["hand"] = {r: 0 for r in RESOURCES}
        g.players[0]["hand"]["ore"] = 1
        g.current, g.phase = 1, "move_bandit"
        target = next(h for h in g.geo.edge_hexes[built[0]] if g.tiles[h] == "sea" and h != g.pirate)
        legal = g.view(1)["me"]["legal"]
        self.assertIn(target, legal["hexes"])
        self.assertEqual(legal["victims"][str(target)], [0])
        g.apply(1, {"type": "move_bandit", "hex": target})
        self.assertEqual(g.pirate, target)
        self.assertEqual(g.players[1]["hand"]["ore"], 1)
        self.assertIn("moved the pirate", g.log[-2])


class GoldAndIslandTests(unittest.TestCase):
    def test_gold_roll_waits_for_picks(self):
        g = sea_game(3, seed=4)
        to_main(g)
        gold = g.tiles.index("gold")
        v = g.geo.hex_vertices[gold][0]
        g.buildings[v] = {"owner": 1, "type": "city"}
        g.phase = "roll"
        g.bandit = g.tiles.index("desert")
        g._forced_dice = (g.numbers[gold] // 2, g.numbers[gold] - g.numbers[gold] // 2)
        g.apply(0, {"type": "roll"})
        self.assertEqual(g.phase, "gold")
        self.assertEqual(g.view(1)["me"]["gold"], 2)
        with self.assertRaises(IllegalAction):
            g.apply(0, {"type": "end_turn"})
        with self.assertRaises(IllegalAction):
            g.apply(1, {"type": "pick_gold", "resources": ["ore"]})
        g.apply(1, {"type": "pick_gold", "resources": ["ore", "wheat"]})
        self.assertEqual(g.phase, "main")
        self.assertEqual(g.players[1]["hand"]["ore"], 1)

    def test_island_bonus(self):
        g = sea_game(3, seed=4)
        finish_setup(g)
        islands = sea(g)._islands()
        home = sea(g).home[0]
        outer = next(i for i in islands if not i & home)
        v = next(v for v in range(len(g.geo.vertices))
                 if any(h in outer for h in g.geo.vertex_hexes[v]) and g._vertex_free(v))
        before = g.vp(0)
        g.buildings[v] = {"owner": 0, "type": "settlement"}
        g._hook("on_settlement", 0, v, "build")
        self.assertEqual(g.vp(0), before + 1 + 2)
        # a second settlement on the same island earns nothing more
        v2 = next(x for x in range(len(g.geo.vertices))
                  if any(h in outer for h in g.geo.vertex_hexes[x]) and g._vertex_free(x))
        g.buildings[v2] = {"owner": 0, "type": "settlement"}
        g._hook("on_settlement", 0, v2, "build")
        self.assertEqual(g.vp(0), before + 2 + 2)

    def test_fog_reveal_rewards(self):
        g = sea_game(3, sea_map="fog")
        to_main(g)
        s = sea(g)
        h = next(iter(s.hidden))
        tile, num = s.hidden[h]
        e = g.geo.hex_edges[h][0]
        hand = sum(g.players[0]["hand"].values())
        s._reveal(e, 0)
        self.assertNotIn(h, s.hidden)
        self.assertEqual(g.tiles[h], tile)
        self.assertEqual(g.view()["board"]["hexes"][h]["resource"], tile)
        if tile in RESOURCES:
            self.assertEqual(sum(g.players[0]["hand"].values()), hand + 1)
        elif tile == "gold":
            self.assertEqual(s.gold[0], 1)


class TrailTests(unittest.TestCase):
    def test_road_to_ship_needs_own_building(self):
        g = Game(seed=1)
        geo = g.geo
        # a path of three edges a-b-c through vertices
        v0 = 0
        e1 = geo.vertex_edges[v0][0]
        v1 = [v for v in geo.edges[e1]["v"] if v != v0][0]
        e2 = next(e for e in geo.vertex_edges[v1] if e != e1)
        roads, ships = {e1: 0}, {e2: 0}
        self.assertEqual(longest_trail(geo, roads, {}, 0, ships), 1)
        self.assertEqual(longest_trail(geo, roads, {v1: {"owner": 0, "type": "settlement"}}, 0, ships), 2)
        self.assertEqual(longest_trail(geo, {e1: 0, e2: 0}, {}, 0), 2)


if __name__ == "__main__":
    unittest.main()
