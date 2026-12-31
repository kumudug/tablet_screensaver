# 4. The tablet's screensaver

The slideshow is an ordinary web page, so any kiosk browser that can show a web page as its screensaver will do. The steps below are for **Fully Kiosk Browser** on Android, whose screensaver needs the PLUS license.

## Fully Kiosk Browser

In Fully, open **Settings → Screensaver**:

| Setting | Value |
|---|---|
| **Screensaver Timer** | Seconds without touch before the slideshow starts, for example `120` |
| **Screensaver Wallpaper URL** | `http://<server>:8099/` |
| **Screensaver Playlist** | Leave empty |
| **Screensaver Brightness** | Empty to keep the normal brightness, or a value from 0 to 255 |

Touch the screen to leave the screensaver as usual.

## Other kiosk browsers and displays

Point the screensaver, idle page or start page at `http://<server>:8099/`. The page fills the screen, hides the cursor and needs no interaction. It also works as a photo frame on a spare monitor: open the address in any browser and press F11.

## Several screens

All screens share one deck: each photo is shown on one of them, and the round still covers the whole library before anything repeats.

## Tips

- **Time zone and date format:** the date comes from the photo's EXIF data and is shown in the tablet's language and date format.
- **Photos without a date** (scans, edited exports, screenshots) are shown without a date.
- **The caption** is the nearest folder that names something: `Trips/12_SummerWedding/fav/` shows *Summer Wedding*. If a folder name is unhelpful (a phone model, for example), add it to `FOLDER_SKIP` and the folder above it is used instead. Set `SHOW_FOLDER=false` to show only the date.
- **No photos are wasted while the screen is off:** the deck only advances when the page asks for the next photo, so a photo counts as shown only when it was actually on screen.

Back to the [README](../README.md)
