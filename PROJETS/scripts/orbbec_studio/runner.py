"""Exécution non bloquante des scripts Python externes (un seul à la fois)."""
import os
import queue
import signal
import subprocess
import sys
import threading
from datetime import datetime
from tkinter import messagebox

from .paths import SCRIPT_DIR

MAX_LINES = 400      # dernières lignes de sortie transmises à on_done


def _make_env(extra: dict | None = None) -> dict:
    """Environnement lu AU LANCEMENT (un os.environ modifié par un onglet est pris en compte),
    en UTF-8 (sinon cp1252 sous Windows : accents cassés), plus les surcharges `extra`."""
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    env.update({k: str(v) for k, v in (extra or {}).items()})
    return env


class ScriptRunner:
    def __init__(self, ctx, log, set_status):
        """log(texte, tag) ; set_status(texte, couleur, stop_actif)."""
        self.ctx, self.log, self.set_status = ctx, log, set_status
        self.proc: subprocess.Popen | None = None
        self.name = ""
        self._on_success = None
        self._on_done = None
        self._lines: list[str] = []
        self._queue: queue.Queue = queue.Queue()
        self.detached: list[subprocess.Popen] = []     # fenêtres séparées (lecteur...)
        ctx.root.after(60, self._poll)

    @property
    def busy(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def launch(self, script: str, args: list[str], on_success=None, on_done=None, env: dict | None = None):
        """on_success() : code 0 seulement. on_done(rc, lignes) : toujours, code 0 ou non
        (lignes = dernières lignes de sortie). env : variables d'environnement en plus."""
        if self.busy:
            messagebox.showwarning("Processus déjà en cours",
                                   f"{self.name} tourne encore.\nUtilisez « Arrêt d'urgence » d'abord.")
            return
        path = os.path.join(SCRIPT_DIR, script)
        if not os.path.isfile(path):
            messagebox.showerror("Script manquant", f"Fichier introuvable :\n{path}")
            return
        cmd = [sys.executable, "-u", path] + args
        self.name, self._on_success, self._on_done = script, on_success, on_done
        self._lines = []
        self.set_status(f"⚙ Exécution : {script}", "#38bdf8", True)
        self.log(f"\n[{datetime.now():%H:%M:%S}] $ {' '.join(cmd)}\n", "cmd")
        threading.Thread(target=self._worker, args=(cmd, _make_env(env)), daemon=True).start()

    def _worker(self, cmd, env):
        try:
            flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform.startswith("win") else 0
            self.proc = subprocess.Popen(cmd, cwd=SCRIPT_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         text=True, encoding="utf-8", errors="replace", bufsize=1,
                                         creationflags=flags, env=env)
            for line in self.proc.stdout:
                self._queue.put(("line", line))
            self._queue.put(("done", self.proc.wait()))
        except Exception as exc:
            self._queue.put(("error", str(exc)))

    def spawn(self, script: str, args: list[str], on_exit=None, env: dict | None = None):
        """Lance un script dans sa propre fenêtre, sans bloquer le runner principal.
        Sortie reprise dans la console ; on_exit(code) appelé à la fermeture."""
        path = os.path.join(SCRIPT_DIR, script)
        if not os.path.isfile(path):
            messagebox.showerror("Script manquant", f"Fichier introuvable :\n{path}")
            return None
        cmd = [sys.executable, "-u", path] + args
        self.log(f"\n[{datetime.now():%H:%M:%S}] $ {' '.join(cmd)}\n", "cmd")
        proc = subprocess.Popen(cmd, cwd=SCRIPT_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", bufsize=1, env=_make_env(env))
        self.detached.append(proc)

        def pump():
            for line in proc.stdout:
                self._queue.put(("dline", line))
            self._queue.put(("dexit", (proc, proc.wait(), script, on_exit)))
        threading.Thread(target=pump, daemon=True).start()
        return proc

    def close(self):
        for p in self.detached:
            if p.poll() is None:
                p.terminate()

    def stop(self):
        if not self.busy:
            return
        self.log(f"\n[ARRÊT D'URGENCE] Interruption de {self.name}...\n", "err")
        try:
            if sys.platform.startswith("win"):
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
        except Exception:
            self.proc.kill()

    def _poll(self):
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "line":
                    self._lines.append(payload.rstrip("\n"))
                    del self._lines[:-MAX_LINES]
                    self.log(payload, self._tag(payload))
                elif kind == "dline":
                    self.log(payload, self._tag(payload))
                elif kind == "dexit":
                    proc, rc, script, cb = payload
                    if proc in self.detached:
                        self.detached.remove(proc)
                    self.log(f"[FIN] {script} fermé (code {rc})\n", "ok" if rc == 0 else "err")
                    if callable(cb):
                        cb(rc)
                elif kind == "error":
                    self.log(f"[ERREUR LANCEMENT] {payload}\n", "err")
                    self._finish(-1)
                else:
                    self._finish(int(payload))
        except queue.Empty:
            pass
        self.ctx.root.after(60, self._poll)

    @staticmethod
    def _tag(line: str):
        low = line.lower()
        if "erreur" in low or "error" in low or "traceback" in low:
            return "err"
        if "warning" in low or "avertissement" in low:
            return "warn"
        if "terminé" in low or "sauvegardé" in low or "export" in low:
            return "ok"
        return None

    def _finish(self, rc: int):
        self.proc = None
        cb, self._on_success = self._on_success, None
        done, self._on_done = self._on_done, None
        lines = self._lines
        if rc == 0:
            self.set_status("● Prêt (dernière tâche OK)", "#34d399", False)
            self.log(f"[TERMINÉ] {self.name} (code 0)\n", "ok")
            self.ctx.emit("refresh")
            if callable(cb):
                cb()
        else:
            self.set_status(f"● Interrompu / Erreur (code {rc})", "#f87171", False)
            self.log(f"[FIN] {self.name} terminé avec code {rc}\n", "err")
            self.ctx.emit("refresh")
        if callable(done):
            done(rc, lines)
