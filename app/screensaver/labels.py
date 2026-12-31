"""Turns a photo's folder path into a short caption, such as the event it belongs to.

Photo libraries are usually organised by event ("2015-07 Snow trip/IMG_0012.jpg"),
but the photo often sits a level or two below the folder that names the event: in
a day folder ("2015-04-06"), an export folder ("picasa") or a picks folder ("fav").
So the caption comes from the nearest folder that says something about the photo,
tidied up for display. Dates are removed from it, because the date taken is shown
separately:

    Trips/43_SummerWedding/fav/IMG_1.jpg                           -> "Summer Wedding"
    Trips/27-04_April-11_April_2015_Coast Trip/2015-04-06/IMG.jpg  -> "Coast Trip"
    Trips/32-Harbour walk-26_Sep_2015/Picasa/IMG.jpg               -> "Harbour walk"
    2022/Apr 17, 2022/IMG.jpg                                      -> None
"""

from __future__ import annotations

import re

# Folder names that say how photos were stored, not what they show.
GENERIC_FOLDERS = frozenset({
    "camera", "camera roll", "dcim", "100apple", "100andro", "phone", "my phone", "mobile",
    "picasa", "picasa export", "export", "exports", "exported", "temp", "tmp",
    "edited", "edits", "originals", "original", "original size", "small size", "small",
    "large", "resized", "my phone", "raw", "jpg", "jpeg", "heic", "png",
    "fav", "favs", "favourites", "favorites", "best", "selected", "picks",
    "vid", "vids", "video", "videos", "new folder", "misc", "other", "others",
    "transfer", "upload", "uploads", "import", "imports",
    "photos", "pictures", "images", "img",
})

MONTH = (r"(?:jan(?:u(?:ary)?)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
         r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
YEAR = r"(?:19|20)\d{2}"
DATE_SEP = r"[\s,.\-–]"
# One "date word": a month (optionally with a day stuck to it, "Sept23"), a day
# ("12", "3rd", "13to15"), a year, a compact date ("20210428", "06-24-2023"),
# or "to" between two of them.
DATE_WORD = (
    rf"(?:{MONTH}\d{{0,2}}|\d{{1,2}}(?:st|nd|rd|th)?(?:to\d{{1,2}})?|{YEAR}|{YEAR}\d{{4}}"
    rf"|\d{{2}}-\d{{2}}-{YEAR}|to\d{{1,2}}|to(?={DATE_SEP}*(?:\d|{MONTH})))"
)
LEADING_DATES = re.compile(rf"^(?:{DATE_WORD}(?:{DATE_SEP}+|$))+", re.IGNORECASE)
TRAILING_DATES = re.compile(rf"(?:{DATE_SEP}+{DATE_WORD})+$", re.IGNORECASE)
ONLY_DATES = re.compile(rf"^(?:{DATE_WORD}|{DATE_SEP}|_)+$", re.IGNORECASE)

# "36-", "45_", "02 - " in front of a name or a date
SORT_PREFIX = re.compile(r"^\d{1,3}\s*[-_.]\s*(?=\D|(?:\d{1,2}[-_ ])+[A-Za-z])")
CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z][a-z])")
DIGIT_MONTH = re.compile(rf"(?<=\d)(?={MONTH}(?![a-z]))", re.IGNORECASE)
YEAR_WORD = re.compile(rf"(?<=\b{YEAR})(?=[A-Za-z])")
WORD_HYPHEN = re.compile(r"(?<=[A-Za-z'])-(?=[A-Za-z])")
COUNTER = re.compile(r"(?<=[a-z])\d{1,2}$")   # Trip2, Party3 (not Model15, PhoneS6, r610)


def _key(name: str) -> str:
    return re.sub(r"[\s_\-.]", "", name.lower())


GENERIC_KEYS = frozenset(_key(n) for n in GENERIC_FOLDERS)


def folder_label(path: str, skip: frozenset[str] = frozenset()) -> str | None:
    """The caption for a photo at `path` (relative to the library, / separators)."""
    folders = path.replace("\\", "/").split("/")[:-1]
    generic = GENERIC_KEYS | {_key(s) for s in skip}
    for name in reversed(folders):
        if _key(name) in generic:
            continue
        label = tidy(name)
        if label and _key(label) not in generic:
            return label
    return None


def tidy(name: str) -> str:
    """A folder name made readable, without sort numbers or dates. Empty if nothing is left."""
    text = name.strip()
    if ONLY_DATES.match(text):
        return ""
    text = SORT_PREFIX.sub("", text, count=1)
    text = text.replace("_", " ")
    text = DIGIT_MONTH.sub(" ", text)   # 2Oct -> 2 Oct
    text = YEAR_WORD.sub(" ", text)     # 2015Camping -> 2015 Camping
    text = CAMEL.sub(" ", text)         # HarbourWalk -> Harbour Walk
    text = re.sub(r"\s+", " ", text).strip()
    text = LEADING_DATES.sub("", text)
    text = TRAILING_DATES.sub("", text)
    text = WORD_HYPHEN.sub(" ", text)   # Glacier-Snow-Hike -> Glacier Snow Hike
    text = re.sub(r"^[\s\-–,.]+|[\s\-–,.]+$", "", text)
    text = COUNTER.sub("", text).strip()
    return text
