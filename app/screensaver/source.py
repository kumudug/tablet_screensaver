"""Read-only access to the photo share over SMB, from inside the container.

Nothing is mounted on the host and nothing is ever written to the share: files are
only listed and opened for reading.
"""

from __future__ import annotations

import logging
import socket
from collections.abc import Iterator

import smbclient
from smbprotocol.exceptions import SMBException

from .config import Config
from .library import Entry

log = logging.getLogger(__name__)

SKIP_NAMES = {"@eadir", "#recycle", "$recycle.bin", "system volume information", "thumbs.db", ".ds_store"}


class Source:
    def __init__(self, config: Config):
        self.config = config
        self._registered = False

    def is_online(self, timeout: float = 3.0) -> bool:
        """A cheap knock on the SMB port. Does not log in and does not touch the disk."""
        try:
            with socket.create_connection((self.config.smb_host, self.config.smb_port), timeout=timeout):
                return True
        except OSError:
            return False

    def _root(self) -> str:
        c = self.config
        root = rf"\\{c.smb_host}\{c.smb_share}"
        return root + ("\\" + c.smb_path.replace("/", "\\") if c.smb_path else "")

    def _connect(self) -> None:
        if not self._registered:
            c = self.config
            smbclient.register_session(
                c.smb_host, username=c.smb_user, password=c.smb_password, port=c.smb_port,
                connection_timeout=15,
            )
            self._registered = True

    def close(self) -> None:
        """Drop the connection so the share can go idle (and the machine can sleep)."""
        if self._registered:
            try:
                smbclient.reset_connection_cache()
            except Exception:  # pragma: no cover - best effort
                pass
            self._registered = False

    def list_photos(self) -> list[Entry]:
        """Every photo under the folder. Raises if the listing is incomplete."""
        self._connect()
        extensions = {"." + e for e in self.config.extensions}
        excluded = set(self.config.exclude_dirs)
        return list(self._walk(self._root(), "", extensions, excluded))

    def _walk(self, folder: str, rel: str, extensions: set[str], excluded: set[str]) -> Iterator[Entry]:
        for item in smbclient.scandir(folder):
            name = item.name
            lower = name.lower()
            if name.startswith(".") or lower in SKIP_NAMES:
                continue
            rel_path = f"{rel}/{name}" if rel else name
            if item.is_dir():
                if rel_path.lower() in excluded:
                    log.info("Skipping excluded folder %s", rel_path)
                    continue
                yield from self._walk(f"{folder}\\{name}", rel_path, extensions, excluded)
            elif item.is_file() and ("." + lower.rsplit(".", 1)[-1]) in extensions:
                st = item.stat()
                yield Entry(rel_path, st.st_size, st.st_mtime)

    def read(self, rel_path: str) -> bytes:
        self._connect()
        path = self._root() + "\\" + rel_path.replace("/", "\\")
        with smbclient.open_file(path, mode="rb", share_access="rw") as f:
            return f.read()


__all__ = ["Source", "SMBException"]
