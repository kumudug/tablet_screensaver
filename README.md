# Tablet Screensaver

**Turn a wall-mounted tablet into a photo frame that works through your entire photo library: every photo exactly once, in random order, before any photo repeats.**

Most photo frames and kiosk screensavers shuffle at random, so the same few hundred favourites keep coming back while the rest of the library is never seen. Tablet Screensaver keeps a server-side deck instead. Each photo is dealt once per round, the round survives restarts of the tablet and the server, and a fresh shuffle starts only when the whole library has been shown.

It is built for libraries that live on a machine that is **not always on**, such as a NAS or desktop that wakes up for backups and powers down when idle. While the source is online, the service quietly copies small, display-ready versions of your photos; after that the slideshow runs from its own copies, indefinitely.

<p align="center"><em>One small container &middot; read-only access to your photos &middot; no cloud, no accounts, no tracking</em></p>

---

## Features

- **Every photo before any repeat.** A persistent shuffled deck, stored in SQLite, deals each photo once per round. New photos join the current round at a random position.
- **Works with sources that sleep.** The service checks every few minutes whether the share is reachable, does one copy pass per online window, then leaves it alone so the machine can power down on schedule.
- **Read-only by design.** Photos are read over SMB from inside the container with a dedicated read-only account. Nothing is mounted on the host and nothing is ever written to the source.
- **Small, display-ready copies.** Originals are resized to the tablet's resolution (1920 px by default), rotated according to EXIF, and converted from HEIC/HEIF, PNG and WebP to progressive JPEG. A 20,000-photo library fits in roughly 8 GB.
- **A screensaver that looks finished.** Smooth cross-fades, a blurred backdrop behind portrait shots instead of black bars, and a caption with the event and the date each photo was taken, formatted in the tablet's own locale.
- **Captions from your folders.** Most libraries are organised by event, so the caption is taken from the folder name, tidied for display: `2015/27-04_April-11_April_2015_Coast Trip/2015-04-06/` becomes *Coast Trip*. Sort numbers, dates and storage folders such as `picasa`, `fav` or `2015-04-06` are skipped automatically.
- **Resilient.** Copies are written atomically, large first copies resume where they stopped, an empty or unreadable share never wipes the library, and the page keeps showing the current photo if the server is briefly unreachable.
- **Hardened container.** Runs as an unprivileged user on a read-only root filesystem with all Linux capabilities dropped. Three pinned dependencies, no database server, no build step.

## How it works

```mermaid
flowchart LR
    subgraph Source["Photo source (sleeps when idle)"]
        S[(SMB share<br/>original photos)]
    end
    subgraph Server["Always-on server"]
        direction TB
        Sync["Copy loop<br/>knock → list → resize"]
        DB[("SQLite<br/>index + deck")]
        Copies[("Small copies<br/>~400 KB each")]
        Web["Web server<br/>page · /api/next"]
        Sync --> DB
        Sync --> Copies
        DB --> Web
        Copies --> Web
    end
    T["Tablet<br/>kiosk browser screensaver"]
    S -- "read-only SMB,<br/>once per online window" --> Sync
    Web -- "HTTP, every 30 s" --> T
```

1. **Knock.** Every `CHECK_INTERVAL` seconds the service opens a TCP connection to the share's port. This does not log in and does not touch the source's disk, so it never keeps a sleeping machine awake.
2. **List and reconcile.** The first time the share is seen online, the service lists every photo and compares the list with its index. New and changed photos are queued; photos that have disappeared are removed along with their copies.
3. **Copy.** Queued photos are read over SMB and converted in parallel worker processes. A pass stops after `PASS_TIME_LIMIT`, and whatever is left continues during the next online window.
4. **Step back.** The SMB session is closed and the share is left alone until it has gone offline and come back, so idle-shutdown schedules on the source keep working. A share that is always on is re-checked once a day.
5. **Deal.** The tablet's screensaver loads a single page. Every 30 seconds it asks `/api/next` for the next card from the deck, preloads it, and cross-fades to it.

## Quick start

**You need:** an always-on server with Docker, a machine sharing your photos over SMB, and a tablet running a kiosk browser that can use a web page as its screensaver, such as [Fully Kiosk Browser](https://www.fully-kiosk.com/).

```sh
git clone https://github.com/kumudug/tablet_screensaver.git
cd tablet_screensaver
cp .env.example .env                   # set SMB_HOST, SMB_SHARE, SMB_PATH, SMB_USER, SMB_PASSWORD
cp compose.example.yaml compose.yaml   # set the address to bind to
mkdir -p data && sudo chown 10001 data
docker compose up -d --build
```

Then open `http://<server>:8099/` in a browser. The first copy starts as soon as the share is reachable; follow it with `docker compose logs -f` or `http://<server>:8099/api/status`.

The full walkthrough is in [`docs/`](docs):

| Step | Guide |
|---|---|
| 1 | [Create a read-only account on the photo share](docs/1-read-only-share-user.md) |
| 2 | [Network and firewall](docs/2-network.md) |
| 3 | [Install and verify](docs/3-install.md) |
| 4 | [Set up the tablet's screensaver](docs/4-tablet.md) |

## Configuration

All settings are environment variables, documented in [`.env.example`](.env.example).

| Variable | Default | Purpose |
|---|---|---|
| `SMB_HOST` | *(required)* | Host name or IP address of the photo source |
| `SMB_SHARE` | *(required)* | Share name |
| `SMB_PATH` | *(empty)* | Folder inside the share; empty for the whole share |
| `SMB_USER` | *(required)* | Read-only account |
| `SMB_PASSWORD` / `SMB_PASSWORD_FILE` | *(required)* | Its password, directly or from a file (Docker secrets) |
| `EXCLUDE_DIRS` | *(none)* | Folders to skip, relative to `SMB_PATH`, comma separated |
| `EXTENSIONS` | `jpg,jpeg,png,heic,heif,webp` | File types to include. Videos are never included |
| `CHECK_INTERVAL` | `600` | Seconds between online checks |
| `RESCAN_INTERVAL` | `86400` | Seconds between passes when the share never goes offline |
| `PASS_TIME_LIMIT` | `5400` | Longest copy pass, in seconds; `0` for no limit |
| `WORKERS` | `4` | Photos converted in parallel |
| `MAX_SIZE` | `1920` | Longest side of the copies, in pixels |
| `JPEG_QUALITY` | `85` | Quality of the copies |
| `PHOTO_SECONDS` | `30` | Time each photo is shown |
| `SHOW_DATE` | `true` | Show the date taken |
| `SHOW_FOLDER` | `true` | Show the event, taken from the photo's folder name |
| `FOLDER_SKIP` | *(none)* | More folder names to skip when picking the caption, such as a phone model, comma separated |

## API

| Endpoint | Returns |
|---|---|
| `GET /` | The slideshow page |
| `GET /api/next` | The next photo from the deck, marked as shown: `{"url": "/photos/42.jpg?v=1", "taken": "2019-07-14", "folder": "Coast Trip"}` |
| `GET /api/status` | Library counts, round progress, the last copy pass, and whether the source is online |
| `GET /photos/<id>.jpg` | A small copy |
| `GET /healthz` | `ok`, for container health checks |

`/api/status` is handy for monitoring. For example, a Home Assistant REST sensor can alert you when `photos_failed` rises or `last_pass` grows old.

## Design decisions

- **The deck lives on the server, not in the tablet.** Kiosk playlists shuffle at random and forget their place on restart. Keeping the deck on the server turns "every photo once" into a guarantee rather than a hope, and lets several screens share one deck.
- **Copies, not a live view of the share.** Serving local copies makes the slideshow independent of the source's power schedule, and the tablet downloads about 400 KB per photo instead of 5–10 MB originals.
- **SMB from inside the container.** A userspace SMB client avoids mounting the share on the host, which would need root privileges, extra packages, and stale-mount handling for a source that disappears every day.
- **A knock, not a poll.** The online check is a plain TCP connection to port 445. It never authenticates or lists folders, which matters for sources that power down when their disk is idle.
- **Standard library first.** The web server is Python's own `http.server`; the only dependencies are an SMB client and Pillow. There is little to update and little to break.

## Development

```sh
python -m venv .venv && . .venv/bin/activate
pip install -r app/requirements.txt
python -m unittest discover -s tests -v
```

The tests cover the deck's once-per-round guarantee, folder captions, index reconciliation, EXIF orientation and dates, HEIC and transparency handling, a full copy pass against a fake share, and the HTTP API. CI runs them and builds the image on every push.

To run the app locally against a real share:

```sh
cd app && SMB_HOST=... SMB_SHARE=... SMB_USER=... SMB_PASSWORD=... DATA_DIR=../data python -m screensaver
```

## Security notes

- Give the service an account that can **only read** the photo folder. It never needs write access.
- Keep `.env` private; it holds the share password, and it is excluded from git.
- The page has no login. Bind the port to your home network only, as the example compose file does, and never expose it to the internet. For HTTPS, put it behind your existing reverse proxy with an IP allow list.

## License

[MIT](LICENSE)
