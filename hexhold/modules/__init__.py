"""Optional rule modules (expansions). The host toggles them in the lobby.

A module subclasses Module, sets `key`/`title`/`description`, and is registered with
@register. The engine calls the hooks below; a module can also add actions by defining
methods named `_a_<action type>(self, pid, action)`.
"""

REGISTRY = {}


def register(cls):
    REGISTRY[cls.key] = cls
    return cls


class Module:
    key = ""
    title = ""
    description = ""
    conflicts = ()  # keys of modules that can't be enabled together with this one
    requires = ()   # keys of modules this one builds on
    settings = {}   # extra host settings: name -> (type, min, max, default), like engine.SETTINGS
    settings_ui = []  # lobby controls: (name, label, help, [(value, text), ...])
    cards = ()      # extra card types players can hold (e.g. commodities)

    def __init__(self, game):
        self.game = game

    def setup_board(self):
        """Called after the base board is generated (lobby, reshuffle)."""

    def on_start(self):
        """Called when the game leaves the lobby."""

    def vp(self, pid):
        """Extra public victory points."""
        return 0

    def view(self, out, pid):
        """Add module state to a snapshot (pid is None for the shared board)."""

    # --- rule hooks (defaults change nothing) ---
    def vertex_ok(self, v, setup):
        """May a settlement go on vertex v? (setup: during the opening placements)"""
        return True

    def edge_taken(self, e):
        """Is edge e occupied by one of this module's pieces?"""
        return False

    def trail_edges(self):
        """{edge: owner} of extra pieces that count toward Longest Road (e.g. ships)."""
        return {}

    def sea_owners(self, h):
        """Players the pirate can rob on sea hex h."""
        return set()

    def on_settlement(self, pid, v, when):
        """A settlement was placed. when: 'first' / 'second' (setup) or 'build'."""

    def on_edge_built(self, pid, e, kind):
        """A road (or ship) was placed on edge e."""

    def after_roll(self, total):
        """Production for `total` (not 7) is done; the phase is 'main'."""

    def on_next_turn(self):
        """The turn passes to the next player."""

    def vertex_piece(self, v):
        """A module piece standing on vertex v ({"owner", "type", ...}) or None."""
        return None

    def adjust_ratios(self, pid, ratios):
        """Improve a player's bank trade ratios in place."""

    def hand_limit_bonus(self, pid):
        return 0

    def dev_enabled(self):
        return True

    def bandit_active(self):
        """False keeps the bandit parked after a 7 (discards still happen)."""
        return True

    def before_produce(self, dice):
        """The dice are rolled; production hasn't happened yet."""

    def city_yield(self, building, res, got):
        """What a building yields from a `res` hex: return the {card: n} dict (default unchanged)."""
        return got

    def alt_link_ok(self, e):
        """Could an opening link other than a road (e.g. a ship) go on edge e?"""
        return False

    def road_ok(self, e, setup):
        """May a road go on edge e? (setup: an opening road)"""
        return True

    def road_cost(self, pid, e):
        """A special price for a road on edge e (e.g. a bridge), or None for the usual cost."""
        return None

    def trail_weights(self):
        """{edge: weight} for Longest Road (default weight 1)."""
        return {}

    def on_city(self, pid, v):
        """A settlement was upgraded to a city."""

    def win_extra(self, pid):
        """Extra points this player needs to win (e.g. holding the old boot)."""
        return 0

    def debug_grant(self, pid):
        """Debug mode's "+5 each" button: hand out module extras too."""

    def setup_second_type(self):
        """Return "city" to make the second opening placement a city."""
        return None


def available():
    return [{"key": c.key, "title": c.title, "description": c.description, "conflicts": list(c.conflicts),
             "requires": list(c.requires),
             "settings": [{"key": k, "label": lab, "help": hlp, "options": [list(o) for o in opts]}
                          for k, lab, hlp, opts in c.settings_ui]}
            for c in REGISTRY.values()]


from . import raiders, scenarios, sea, voyagers  # noqa: E402,F401  (they register themselves)
