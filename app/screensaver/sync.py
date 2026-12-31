"""The copy loop.

Every CHECK_INTERVAL seconds it knocks on the share. The first time the share is
seen online, it does one pass: list every photo, then copy small versions of new
and changed ones. After that it leaves the share alone until it has been offline
and comes back, so a machine that powers off when idle can still do so. A share that
is always on is checked again every RESCAN_INTERVAL seconds (a day by default).

A pass stops after PASS_TIME_LIMIT seconds and carries on in the next online
window, so even a very large first copy never keeps the source busy for long.
"""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool

from .config import Config
from .images import make_small_copy
from .library import Library
from .source import Source

log = logging.getLogger(__name__)


class Syncer:
    def __init__(self, config: Config, library: Library, source: Source):
        self.config = config
        self.library = library
        self.source = source
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run_forever(self) -> None:
        done_this_window = False
        last_pass = 0.0
        while not self._stop.is_set():
            online = self.source.is_online()
            self.library.set_state("source_online", "1" if online else "0")
            if not online:
                if done_this_window:
                    log.info("Share went offline; the next time it is online, it will be checked again")
                done_this_window = False
            elif not done_this_window or time.monotonic() - last_pass > self.config.rescan_interval:
                last_pass = time.monotonic()
                try:
                    self.run_pass()
                except Exception as exc:  # keep the loop alive whatever happens
                    log.exception("Pass failed")
                    self.library.set_state("last_pass_result", f"failed: {exc}")
                finally:
                    # One pass per online window, finished or not. Anything left over
                    # (time limit, an error) is picked up the next time the share appears.
                    done_this_window = True
                    self.source.close()
            self._stop.wait(self.config.check_interval)

    def run_pass(self) -> bool:
        """One pass. True when everything is copied, False when stopped early."""
        started = time.monotonic()
        log.info("Share is online, listing photos")
        entries = self.source.list_photos()
        if not entries and self.library.status()["photos_ready"]:
            # An empty listing is far more likely a wrong path or permission than a
            # deleted library. Never wipe the copies because of it.
            raise RuntimeError("the share listed no photos; nothing was removed")
        added, changed, removed = self.library.reconcile(entries)
        log.info("%d photos on the share: %d new, %d changed, %d removed", len(entries), added, changed, removed)

        copied, failed, finished = self._copy_pending(started)
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        result = f"{len(entries)} photos listed, {copied} copied, {failed} failed"
        if not finished:
            result += ", stopped at the time limit; continues next time"
        self.library.set_state("last_pass", stamp)
        self.library.set_state("last_pass_result", result)
        log.info("Pass done: %s", result)
        return finished

    def _copy_pending(self, started: float) -> tuple[int, int, bool]:
        todo = self.library.pending()
        if not todo:
            return 0, 0, True
        log.info("Copying %d photos", len(todo))
        limit = self.config.pass_time_limit
        self._copied = self._failed = 0
        inflight: dict[Future, tuple[int, str, bytes]] = {}
        pool = self._new_pool(self.config.workers)
        try:
            items = iter(todo)
            exhausted = False
            while inflight or not exhausted:
                out_of_time = limit and time.monotonic() - started > limit
                while not exhausted and not out_of_time and not self._stop.is_set() and len(inflight) < self.config.workers * 2:
                    item = next(items, None)
                    if item is None:
                        exhausted = True
                        break
                    pid, path = item
                    try:
                        data = self.source.read(path)
                    except Exception as exc:
                        if not self.source.is_online():
                            log.warning("Share went offline during the copy")
                            exhausted = True
                            break
                        self.library.mark_failed(pid, f"read: {exc}")
                        self._failed += 1
                        continue
                    try:
                        fut = self._submit(pool, pid, data)
                    except BrokenProcessPool:
                        pool = self._recover(pool, inflight, [(pid, path, data)])
                        continue
                    inflight[fut] = (pid, path, data)
                if out_of_time or self._stop.is_set():
                    exhausted = True
                if not inflight:
                    break
                ready, _ = wait(inflight, return_when=FIRST_COMPLETED)
                crashed = []
                for fut in ready:
                    pid, path, data = inflight.pop(fut)
                    try:
                        self._done(pid, path, fut.result())
                    except BrokenProcessPool:
                        crashed.append((pid, path, data))
                    except Exception as exc:
                        self._fail(pid, path, f"convert: {exc}")
                if crashed:
                    pool = self._recover(pool, inflight, crashed)
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
        finished = not self.library.pending()
        return self._copied, self._failed, finished

    # ---- helpers --------------------------------------------------------------

    def _new_pool(self, workers: int) -> ProcessPoolExecutor:
        # Workers are replaced now and then, so memory held by image libraries can't pile up.
        return ProcessPoolExecutor(max_workers=workers, max_tasks_per_child=50)

    def _submit(self, pool: ProcessPoolExecutor, pid: int, data: bytes) -> Future:
        return pool.submit(make_small_copy, data, self.library.file_for(pid), self.config.max_size, self.config.jpeg_quality)

    def _done(self, pid: int, path: str, taken: str | None) -> None:
        self.library.mark_ready(pid, taken)
        self._copied += 1
        if self._copied % 500 == 0:
            log.info("%d copied so far", self._copied)

    def _fail(self, pid: int, path: str, reason: str) -> None:
        log.warning("Could not convert %s: %s", path, reason)
        self.library.mark_failed(pid, reason)
        self._failed += 1

    def _recover(self, pool: ProcessPoolExecutor, inflight: dict, crashed: list) -> ProcessPoolExecutor:
        """A worker died, usually killed for using too much memory on a huge photo.

        Every photo that was in progress is a suspect. Each one is retried on its own,
        so only the photo that really can't be converted is marked failed, and the
        pass carries on with a fresh pool.
        """
        suspects = crashed + list(inflight.values())
        inflight.clear()
        pool.shutdown(wait=False, cancel_futures=True)
        log.warning("A conversion worker crashed; retrying %d photos one at a time", len(suspects))
        for pid, path, data in suspects:
            with self._new_pool(1) as single:
                try:
                    self._done(pid, path, self._submit(single, pid, data).result())
                except BrokenProcessPool:
                    self._fail(pid, path, "convert: the worker crashed, probably out of memory (photo too large?)")
                except Exception as exc:
                    self._fail(pid, path, f"convert: {exc}")
        return self._new_pool(self.config.workers)
