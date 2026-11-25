"""Who has a profile picture, and does each picture look right?

Family Tree Maker stores the profile ("preferred") picture as _PHOTO on the
person; Ancestry marks it with _PRIM Y on the attached media. Gedcom.py reads
either one into the "profile_photo" column, and every media item attached
directly to the person into "media".

A picture is flagged for a look when:
  - its file name and title (Ancestry exports only the title) mention neither the person's surname nor any of
    their first names (e.g. a husband's gravestone on the wife's profile)
  - the same picture is the profile picture for more than one person
  - the picture isn't in the GEDCOM's media list at all
"""
import os
import re
from collections import defaultdict
from difflib import SequenceMatcher

import pandas as pd


def _clean_name(name):
    if name is None or pd.isna(name):
        return "(no name)"
    return " ".join(str(name).replace("/", " ").split())


def _words(text):
    return set(re.findall(r"[a-z]+", str(text or "").lower()))


def _mentions(name_words, text):
    """Does the picture's name mention the person? Allows run-together words
    ("FrankSAkin") and small spelling differences ("Alice" for "Allice")."""
    joined = re.sub(r"[^a-z]", "", str(text).lower())
    for word in name_words:
        if word in joined:
            return True
        if any(SequenceMatcher(None, word, w).ratio() >= 0.8 for w in _words(text)):
            return True
    return False


def _label(r):
    """Show the picture's file name (FTM), else its title (Ancestry leaves FILE blank)."""
    return r["photo_file"] or r["photo_title"] or r["profile_photo"]


def _file_name(item):
    return os.path.basename(str(item.get("file") or "").replace("\\", "/"))


def profile_photo_report(df, media, report, relationships=None, csv_path=None):
    sec = report.section("Profile Pictures", "📷")

    total = len(df)
    has_photo = df["profile_photo"].notna()
    has_media = df["media"].map(len) > 0
    sec.stats([
        ("People", total),
        ("With a profile picture", f"{int(has_photo.sum())} ({has_photo.mean() * 100:.1f}%)"),
        ("With any photo attached", int(has_media.sum())),
        ("Photos attached, none chosen", int((has_media & ~has_photo).sum())),
        ("Pictures and records in the file", len(media)),
    ])

    used_by = defaultdict(list)
    for _, row in df[has_photo].iterrows():
        used_by[row["profile_photo"]].append(_clean_name(row["full_name"]))

    rows = []
    for _, row in df.iterrows():
        name = _clean_name(row["full_name"])
        photo_id = row["profile_photo"]
        if pd.isna(photo_id) and not row["media"]:
            continue
        item = media.get(photo_id, {}) if pd.notna(photo_id) else {}
        issue = ""
        if pd.notna(photo_id):
            name_words = {w for w in _words(row["first_name"]) | _words(row["last_name"])
                          | _words(name) if len(w) >= 3}
            if not item:
                issue = "picture not found in the file's media list"
            elif not _mentions(name_words, f"{_file_name(item)} {item.get('title') or ''}"):
                issue = "picture's name doesn't mention this person"
            if len(used_by[photo_id]) > 1:
                others = ", ".join(n for n in used_by[photo_id] if n != name)
                issue = "; ".join(filter(None, [issue, f"same picture as {others}"]))
        year = row["birth_year"]
        rows.append({
            "id": row["id"], "name": name,
            "birth_year": year if pd.notna(year) else None,
            "relationship": relationships.get(row["id"]) if relationships is not None else None,
            "profile_photo": photo_id if pd.notna(photo_id) else None,
            "photo_file": _file_name(item) or None,
            "photo_title": item.get("title") or None,
            "photos_attached": len(row["media"]),
            "check": issue,
        })
    result = pd.DataFrame(rows)

    chosen = result[result["profile_photo"].notna()].sort_values("name") if len(result) else result
    if len(chosen):
        sec.table(["Name", "Picture", "Check"],
                  [[r["name"], _label(r), r["check"]] for _, r in chosen.iterrows()],
                  caption=f"Profile pictures ({len(chosen)})", left={0, 1, 2})
        flagged = chosen[chosen["check"] != ""]
        if len(flagged):
            sec.table(["Name", "Picture", "Why"],
                      [[r["name"], _label(r), r["check"]] for _, r in flagged.iterrows()],
                      caption=f"Worth a look ({len(flagged)})", left={0, 1, 2})
    else:
        sec.note("Nobody has a profile picture set.")

    if csv_path and len(result):
        result["birth_year"] = pd.array(result["birth_year"], dtype="Int64")
        result.sort_values(["profile_photo", "name"], na_position="last").to_csv(csv_path, index=False)
        sec.note(f"Everyone with a picture or attached photo is saved to {csv_path}")
    return result
