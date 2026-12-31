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
        copied = failed = 0
        inflight: dict[Future, tuple[int, str]] = {}
        with ProcessPoolExecutor(max_workers=self.config.workers) as pool:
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
                        failed += 1
                        continue
                    fut = pool.submit(
                        make_small_copy, data, self.library.file_for(pid),
                        self.config.max_size, self.config.jpeg_quality,
                    )
                    inflight[fut] = (pid, path)
                if out_of_time or self._stop.is_set():
                    exhausted = True
                if not inflight:
                    break
                ready, _ = wait(inflight, return_when=FIRST_COMPLETED)
                for fut in ready:
                    pid, path = inflight.pop(fut)
                    try:
                        self.library.mark_ready(pid, fut.result())
                        copied += 1
                    except Exception as exc:
                        log.warning("Could not convert %s: %s", path, exc)
                        self.library.mark_failed(pid, f"convert: {exc}")
                        failed += 1
                if copied and copied % 500 == 0:
                    log.info("%d copied so far", copied)
        finished = not self.library.pending()
        return copied, failed, finished
