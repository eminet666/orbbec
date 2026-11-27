"""État partagé et bus d'événements entre modules (les modules ne se connaissent pas)."""
from collections import defaultdict


class Context:
    """Clés d'état : "bag", "skel", "seq", "txt" (chemins complets).
    Événements : "<clé>_changed" (chemin), "refresh" (relire les dossiers)."""

    def __init__(self, root):
        self.root = root
        self.runner = None          # ScriptRunner, posé par l'application
        self._state: dict[str, str] = {}
        self._subs = defaultdict(list)

    def get(self, key: str) -> str:
        return self._state.get(key, "")

    def set(self, key: str, value: str):
        if self._state.get(key, "") != value:
            self._state[key] = value
            self.emit(f"{key}_changed", value)

    def on(self, event: str, fn):
        self._subs[event].append(fn)

    def emit(self, event: str, *args):
        for fn in list(self._subs[event]):
            fn(*args)
