# Changelog

## 1.1.1

- A conversion worker that crashes (usually out of memory on a very large photo) no longer stops the copy pass. The photos that were in progress are retried one at a time, only the one that still crashes is marked failed, and the pass carries on.
- Workers are replaced every 50 photos, so memory can't build up during a long first copy.
- The example compose file allows 2 GB of memory.

## 1.1.0

- Caption with the event, taken from the photo's folder name. Dates, sort numbers and storage folders (`picasa`, `fav`, day folders) are skipped, and names are tidied for display. New settings `SHOW_FOLDER` and `FOLDER_SKIP`.
- `/api/next` returns the caption as `folder`.

## 1.0.0

- First release: read-only SMB copy loop for sources that sleep, persistent once-per-round deck, slideshow page with cross-fades, blurred backdrop and date taken.
