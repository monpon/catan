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


def available():
    return [{"key": c.key, "title": c.title, "description": c.description, "conflicts": list(c.conflicts)}
            for c in REGISTRY.values()]
