# -*- coding: utf-8 -*-
"""
bag_player.py
-------------
Lecture interactive d'un .bag dans un thread dédié, par-dessus orbbec_core.BagReader (sans pyorbbecsdk).
Aucun appel Tk ici : réutilisable dans toute interface.

  * temps = secondes depuis la 1re trame DEPTH (la base de BagReader, donc celle de l'extraction et de l'export) ;
  * seek instantané : l'index du .bag désigne les chunks à lire, on ne relit jamais depuis le début ;
  * pause = on arrête de tirer des trames (le générateur reste en place : reprise exacte, pas de file périmée) ;
  * trames lues dans l'ordre, aucune perdue ; si le décodage ne suit pas le temps réel, on saute à l'instant attendu.
"""

import queue
import threading
import time
import traceback
from pathlib import Path

from orbbec_core import BagReader

from .frame_decode import KINDS, FrameData, frame_to_data

LAG_RESEEK_S = 0.5      # retard au-delà duquel on saute au lieu de rattraper


class BagPlayer:
    def __init__(self, bag_path, loop: bool = False, autoplay: bool = True):
        self.bag_path = Path(bag_path).resolve()
        self.loop = loop
        self.autoplay = autoplay

        # État public (lecture seule côté interface)
        self.reader: BagReader | None = None
        self.info = None
        self.kinds: list[str] = []
        self.duration_ms = 0.0
        self.period_ms = 33.3
        self.total_frames = 0
        self.playing = False
        self.eof = False
        self.error: str | None = None

        self._cmds: queue.Queue = queue.Queue()
        self._backlog: list = []
        self._lock = threading.Lock()
        self._frame = FrameData()
        self._seq = 0
        self._ready = threading.Event()
        self._stop = False
        self._gen = iter(())
        self._cur_ms = 0.0
        self._wall0: float | None = None
        self._thread = threading.Thread(target=self._run, name="BagPlayer", daemon=True)
        self._thread.start()

    # ------------------------------------------------------------------ API publique
    def play(self): self._cmds.put(("play",))
    def pause(self): self._cmds.put(("pause",))
    def toggle(self): self._cmds.put(("toggle",))
    def seek_ms(self, ms: float): self._cmds.put(("seek", float(ms)))
    def step(self, n: int): self._cmds.put(("step", int(n)))
    def set_loop(self, flag: bool): self._cmds.put(("loop", bool(flag)))

    @property
    def fps(self) -> float:
        return 1000.0 / self.period_ms

    def snapshot(self):
        """(numéro de séquence, FrameData courant). Le numéro change à chaque nouvelle image."""
        with self._lock:
            return self._seq, self._frame

    def wait_ready(self, timeout: float = 60.0) -> bool:
        self._ready.wait(timeout)
        return self._ready.is_set() and self.error is None

    def close(self):
        self._stop = True
        self._thread.join(timeout=3.0)

    # ------------------------------------------------------------------ thread
    def _run(self):
        try:
            self._open()
            self._ready.set()
            while not self._stop:
                cmds = self._next_commands()
                if cmds:
                    self._apply(cmds)
                if self.playing:
                    self._play_tick()
        except Exception as exc:  # noqa: BLE001
            self.error = f"{type(exc).__name__}: {exc}"
            traceback.print_exc()
        finally:
            self._ready.set()

    def _next_commands(self) -> list:
        cmds, self._backlog = self._backlog, []
        try:
            if not cmds:
                cmds.append(self._cmds.get(timeout=0 if self.playing else 0.03))
            while True:
                cmds.append(self._cmds.get_nowait())
        except queue.Empty:
            pass
        return cmds

    def _open(self):
        self.reader = BagReader(self.bag_path)
        self.info = self.reader.info
        streams = self.info.streams
        self.kinds = [k for k in KINDS if k in streams]
        if not self.kinds:
            raise RuntimeError("Aucun flux Color/Depth/IR dans ce .bag")
        ref = "depth" if "depth" in streams else self.kinds[0]
        self.duration_ms = self.info.duration * 1000.0
        self.total_frames = self.reader.frame_count()
        if self.total_frames > 1 and self.duration_ms > 0:
            self.period_ms = self.duration_ms / (self.total_frames - 1)
        else:
            self.period_ms = 1000.0 / (streams[ref].fps or 30.0)
        print(f"[player] {self.info.summary()}")
        self._seek(0.0)
        if self.autoplay:
            self._start_play()

    # ------------------------------------------------------------------ commandes
    def _apply(self, cmds: list):
        p = self.period_ms
        target, want_play = None, None
        for cmd in cmds:
            op = cmd[0]
            if op == "seek":
                target = cmd[1]
            elif op == "step":
                target = (self._cur_ms if target is None else target) + cmd[1] * p
            elif op == "play":
                want_play = True
            elif op == "pause":
                want_play = False
            elif op == "toggle":
                want_play = not (self.playing if want_play is None else want_play)
            elif op == "loop":
                self.loop = cmd[1]
        if target is not None:
            self.playing = False
            self._seek(target / 1000.0)
        if want_play is True:
            self._start_play()
        elif want_play is False:
            self.playing = False

    def _start_play(self):
        if self.playing:
            return
        if self.eof or self._cur_ms >= self.duration_ms - self.period_ms:
            self._seek(0.0)
        self._wall0 = None
        self.playing = True

    # ------------------------------------------------------------------ lecture
    def _open_gen(self, start_s: float):
        self._gen = self.reader.iter_frames(start=max(0.0, start_s), color=True, depth=True,
                                            ir="ir" in self.info.streams)

    def _seek(self, t_s: float):
        """Se place sur la trame la plus proche de t_s ; le générateur reste prêt pour la suivante."""
        p = self.period_ms / 1000.0
        t_s = min(max(0.0, t_s), self.duration_ms / 1000.0)
        self.eof = False
        self._open_gen(t_s - 0.5 * p)
        fr = next(self._gen, None)
        if fr is None:  # au-delà de la dernière trame : on reprend la dernière
            for fr in self.reader.iter_frames(start=max(0.0, self.duration_ms / 1000.0 - 3 * p),
                                              ir="ir" in self.info.streams):
                pass
            self._gen = iter(())
        if fr is not None:
            self._publish(fr)

    def _play_tick(self):
        fr = next(self._gen, None)
        if fr is None:
            self._on_eof()
            return
        now = time.perf_counter()
        if self._wall0 is None:
            self._wall0 = now - fr.t
        delay = self._wall0 + fr.t - now
        if delay < -LAG_RESEEK_S:                       # décodage trop lent : saut à l'instant attendu
            self._open_gen(now - self._wall0)
            return
        if delay > 0:
            self._sleep(delay)
        self._publish(fr)

    def _sleep(self, delay: float):
        """Attend `delay` s, mais se réveille dès qu'une commande arrive (elle est traitée ensuite)."""
        end = time.perf_counter() + delay
        while not self._stop:
            left = end - time.perf_counter()
            if left <= 0:
                return
            try:
                self._backlog.append(self._cmds.get(timeout=min(0.02, left)))
                return
            except queue.Empty:
                pass

    def _on_eof(self):
        if self.loop:
            self._seek(0.0)
            self._wall0 = None
        else:
            self.playing = False
            self.eof = True

    def _publish(self, fr):
        data = frame_to_data(fr)
        self._cur_ms = data.ms
        with self._lock:
            self._frame = data
            self._seq += 1
