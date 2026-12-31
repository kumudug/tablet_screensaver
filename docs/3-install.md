# 3. Install and verify

On the always-on server, in the folder where you keep your Docker stacks:

```sh
git clone https://github.com/kumudug/tablet_screensaver.git
cd tablet_screensaver
cp .env.example .env
cp compose.example.yaml compose.yaml
chmod 600 .env
```

1. **Edit `.env`:** set `SMB_HOST`, `SMB_SHARE`, `SMB_PATH`, `SMB_USER` and `SMB_PASSWORD`. Add `EXCLUDE_DIRS` for folders you do not want on the screen, and set `TZ` to your time zone.

2. **Edit `compose.yaml`:** replace `192.0.2.10` with the server's own LAN address, and pick a free port if `8099` is taken.

3. **Create the data folder.** The container runs as user ID `10001`, which must be able to write here:
   ```sh
   mkdir -p data && sudo chown 10001 data
   ```

4. **Start it:**
   ```sh
   docker compose up -d --build
   docker compose logs -f
   ```

## What to expect

When the source is offline, the log shows only the start-up line. As soon as the source is reachable:

```
INFO screensaver.sync: Share is online, listing photos
INFO screensaver.sync: 17803 photos on the share: 17803 new, 0 changed, 0 removed
INFO screensaver.sync: Copying 17803 photos
INFO screensaver.sync: 500 copied so far
...
INFO screensaver.sync: Pass done: 17803 photos listed, 17790 copied, 13 failed
```

A first copy of about 20,000 photos takes roughly 30 to 60 minutes with 4 workers, mostly depending on the network and the size of the originals. If it hits `PASS_TIME_LIMIT`, it continues the next time the source comes online.

## Checks

```sh
curl -s http://<server>:8099/api/status
```

```json
{"photos_ready": 17790, "photos_pending": 0, "photos_failed": 13, "round": 1,
 "shown_this_round": 0, "last_pass": "2027-01-01T14:52:10-0800",
 "last_pass_result": "17803 photos listed, 17790 copied, 13 failed",
 "source_online": true, "time": "2027-01-01T14:53:02-0800"}
```

- `photos_failed` counts files that could not be read or converted, usually damaged files or unusual formats. The reasons are in the log.
- Open `http://<server>:8099/` in a desktop browser: you should see a photo, and a new one every 30 seconds.

## Updating

```sh
git pull
docker compose up -d --build
```

The deck, the index and the copies live in `data/` and survive updates.

## Starting over

To rebuild everything from the source, for example after changing `MAX_SIZE`:

```sh
docker compose down
rm -rf data/*
docker compose up -d
```

Next: [4. Set up the tablet's screensaver](4-tablet.md)
