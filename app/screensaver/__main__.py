"""Entry point: `python -m screensaver`. Starts the copy loop and the web server."""

from __future__ import annotations

import logging
import os
import signal
import sys
import threading

from . import config as config_module
from .library import Library
from .source import Source
from .sync import Syncer
from .web import make_server


def main() -> None:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    # The SMB library logs every packet at INFO; only its warnings are useful here.
    logging.getLogger("smbprotocol").setLevel(logging.WARNING)
    logging.getLogger("spnego").setLevel(logging.WARNING)
    log = logging.getLogger("screensaver")
    config = config_module.load()

    library = Library(config.db_path, config.photos_dir)
    syncer = Syncer(config, library, Source(config))
    server = make_server(config, library)

    def shutdown(*_):
        log.info("Stopping")
        syncer.stop()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    threading.Thread(target=syncer.run_forever, name="sync", daemon=True).start()
    log.info(
        "Serving on port %d, a new photo every %ds, source \\\\%s\\%s",
        config.port, config.photo_seconds, config.smb_host, config.smb_share,
    )
    server.serve_forever()


if __name__ == "__main__":
    main()
