import argparse
import os
import re
import calendar
from datetime import datetime, timezone

import pandas as pd

from places import migration_report
from lifespan import lifespan_report
from relationships import relationship_report
from duplicates import duplicate_report
from parents import multiple_parents_report
from photos import profile_photo_report
from gender import gender_report
from report import Report

MONTH_MAP = {
    'jan': 1, 'january': 1,
    'feb': 2, 'february': 2,
    'mar': 3, 'march': 3,
    'apr': 4, 'april': 4,
    'may': 5,
    'jun': 6, 'june': 6,
    'jul': 7, 'july': 7,
    'aug': 8, 'august': 8,
    'sep': 9, 'sept': 9, 'september': 9,
    'oct': 10, 'october': 10,
    'nov': 11, 'november': 11,
    'dec': 12, 'december': 12,
}
MONTH_ALT = '|'.join(sorted(MONTH_MAP.keys(), key=len, reverse=True))

# Regular expressions for parsing various date formats in GEDCOM files
RANGE_MARKERS = re.compile(r'^(between|bet\.?)\b', re.IGNORECASE)
APPROX_PREFIX = re.compile(r'^(about|abt\.?|circa|cir\.?|est\.?|c\.)\s*', re.IGNORECASE)
BOUND_PREFIX = re.compile(r'^(before|bef\.?|after|aft\.?)\s*', re.IGNORECASE)

# Regular expressions for various date formats
RE_ISO = re.compile(r'^(\d{4})-(\d{2})-(\d{2})$')
RE_DMY_ABBR = re.compile(rf'^(\d{{1,2}})[\s-]({MONTH_ALT})[\s-](\d{{4}})$', re.IGNORECASE)
RE_DMONTHY_FULL = re.compile(rf'^(\d{{1,2}})\s+({MONTH_ALT})\s+(\d{{4}})$', re.IGNORECASE)
RE_DMONY_NOSPACE = re.compile(rf'^(\d{{1,2}})({MONTH_ALT})(\d{{4}})$', re.IGNORECASE)
RE_MDY_SLASH = re.compile(r'^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$')
RE_MONTHDAY_COMMA = re.compile(rf'^({MONTH_ALT})\.?\s+(\d{{1,2}}),?\s+(\d{{4}})$', re.IGNORECASE)
RE_MONTH_YEAR = re.compile(rf'^({MONTH_ALT})\.?\s+(\d{{4}})$', re.IGNORECASE)
RE_DAY_MONTH_NOYEAR = re.compile(rf'^(\d{{1,2}})\s+({MONTH_ALT})$', re.IGNORECASE)
RE_YEAR_ONLY = re.compile(r'^(\d{4})$')
RE_YEAR_RANGE = re.compile(r'^(\d{4})\s*-\s*(\d{4})$')
RE_MULTI = re.compile(r'[;,]')  # multiple candidate dates e.g. "1819;1850" or "1887, 1888"
RE_EN_DASH_RANGE = re.compile(r'\u2013')  # en-dash range e.g. "1996–May 2008"


def safe_day(year, month, day):
    """Clamp day to last valid day of month (handles bad GEDCOM data like 31 Feb)."""
    last = calendar.monthrange(year, month)[1]
    return min(day, last)


def clean_gedcom_date(raw_date):
    """Normalize a wide range of GEDCOM date strings to ISO 'YYYY-MM-DD',
    or None when the date can't be resolved to a single point in time.

    Rules:
      - Explicit ranges (BET/Between, "YYYY-YYYY", "X;Y", "X, Y", en-dash
        ranges) -> None (missing)
      - Approximate/boundary qualifiers (Abt, About, Circa, Est, Bef, Aft)
        are stripped and the remaining date parsed normally
      - Month + year only (e.g. "Dec 1994") -> day 15 of that month
      - Year only (e.g. "1987") -> July 1 of that year
      - Day + month with no year -> None (can't place in time)
    """
    if pd.isna(raw_date) or not raw_date:
        return None
    s = str(raw_date).strip()
    if not s:
        return None

    # Explicit ranges -> None (missing), per spec
    if RANGE_MARKERS.match(s):
        return None
    if RE_EN_DASH_RANGE.search(s):
        return None
    if RE_YEAR_RANGE.match(s):
        return None
    if RE_MULTI.search(s):
        return None

    # Strip approximate / boundary qualifiers, then parse what's left as a single date
    s = APPROX_PREFIX.sub('', s)
    s = BOUND_PREFIX.sub('', s)
    s = s.strip().rstrip('.').strip()
    if not s:
        return None

    # Already ISO
    m = RE_ISO.match(s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return f"{y:04d}-{mo:02d}-{safe_day(y, mo, d):02d}"
        except ValueError:
            return None

    # DD Mon YYYY / DD-Mon-YYYY
    m = RE_DMY_ABBR.match(s)
    if m:
        d, mon_s, y = int(m.group(1)), m.group(2).lower(), int(m.group(3))
        mo = MONTH_MAP[mon_s]
        return f"{y:04d}-{mo:02d}-{safe_day(y, mo, d):02d}"

    # D Month YYYY (full month name)
    m = RE_DMONTHY_FULL.match(s)
    if m:
        d, mon_s, y = int(m.group(1)), m.group(2).lower(), int(m.group(3))
        mo = MONTH_MAP[mon_s]
        return f"{y:04d}-{mo:02d}-{safe_day(y, mo, d):02d}"

    # DDMonYYYY no spaces
    m = RE_DMONY_NOSPACE.match(s)
    if m:
        d, mon_s, y = int(m.group(1)), m.group(2).lower(), int(m.group(3))
        mo = MONTH_MAP[mon_s]
        return f"{y:04d}-{mo:02d}-{safe_day(y, mo, d):02d}"

    # MM/DD/YYYY or MM-DD-YYYY
    m = RE_MDY_SLASH.match(s)
    if m:
        mo, d, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12:
            return f"{y:04d}-{mo:02d}-{safe_day(y, mo, d):02d}"
        return None

    # Month DD, YYYY  (e.g. "August 28, 1937", "Mar 8, 1837")
    m = RE_MONTHDAY_COMMA.match(s)
    if m:
        mon_s, d, y = m.group(1).lower(), int(m.group(2)), int(m.group(3))
        mo = MONTH_MAP[mon_s]
        return f"{y:04d}-{mo:02d}-{safe_day(y, mo, d):02d}"

    # Month YYYY -> day 15
    m = RE_MONTH_YEAR.match(s)
    if m:
        mon_s, y = m.group(1).lower(), int(m.group(2))
        mo = MONTH_MAP[mon_s]
        return f"{y:04d}-{mo:02d}-15"

    # Day Month, no year -> can't place in time -> missing
    if RE_DAY_MONTH_NOYEAR.match(s):
        return None

    # Year only -> Jul 1
    m = RE_YEAR_ONLY.match(s)
    if m:
        y = int(m.group(1))
        return f"{y:04d}-07-01"

    return None

def gedcom_export_time(lines, modified=None):
    """When the GEDCOM was created, as a UTC datetime, or None if unknown.

    Uses the header's DATE and TIME lines. Ancestry writes these in UTC (a real
    header says 02:36:58 and the download was saved at 02:38 UTC). Without a header
    date, falls back to `modified` (a local datetime, e.g. the file's saved time).
    """
    date_value = time_value = None
    for i, line in enumerate(lines):
        parts = line.strip().split(" ", 2)
        if i > 0 and parts[0] == "0":
            break   # end of the HEAD record
        if parts[:2] == ["1", "DATE"] and len(parts) > 2:
            date_value = parts[2]
        elif parts[:2] == ["2", "TIME"] and len(parts) > 2 and date_value:
            time_value = parts[2]
    if date_value:
        for fmt, text in (("%d %b %Y %H:%M:%S", f"{date_value} {time_value}"),
                          ("%d %b %Y %H:%M", f"{date_value} {time_value}"),
                          ("%d %b %Y", date_value)):
            try:
                return datetime.strptime(text.title(), fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
    if modified is not None:
        return modified.astimezone(timezone.utc)
    return None


# Single-value events: which fields their DATE and PLAC fill in (first one wins)
EVENT_FIELDS = {
    "BIRT": ("birth_date", "birth_place"),
    "DEAT": ("death_date", "death_place"),
    "BURI": (None, "burial_place"),
}


def parse_gedcom(lines):
    """Read GEDCOM lines into (individuals, families, media)."""
    individuals = []
    families = {}          # FAM id -> {"husb": INDI id, "wife": INDI id, "chil": [INDI ids]}
    media = {}             # OBJE id -> {"file": path, "title": ...}  (photos and scanned records)
    current_media: dict[str, str | None] | None = None
    current_person = None
    current_family = None
    current_event = None   # the level-1 tag that following level-2 lines belong to

    for line in lines:
        parts = line.strip().split(" ", 2)
        if len(parts) < 2:
            continue
        try:
            level = int(parts[0])
        except ValueError:
            continue
        tag = parts[1]
        value = parts[2].strip() if len(parts) > 2 else None

        # --- A new top-level record ends the previous one ---
        # (Without this, NAME lines in later REPO/SOUR records overwrite the last person.)
        if level == 0:
            current_person = current_family = current_event = current_media = None
            if value == "INDI":
                current_person = {
                    "id": tag,
                    "first_name": None,
                    "last_name": None,
                    "full_name": None,
                    "sex": None,
                    "birth_date": None,
                    "birth_place": None,
                    "death_date": None,
                    "death_place": None,
                    "burial_place": None,
                    "residences": [],   # list of {"date": ..., "place": ...}
                    "marriages": [],    # list of {"date": ..., "place": ..., "spouse": INDI id or None}
                    "famc": None,       # family this person was a child in
                    "profile_photo": None,  # FTM _PHOTO, or Ancestry's OBJE marked _PRIM Y
                    "media": [],            # every photo/record attached directly to the person
                }
                individuals.append(current_person)
            elif value == "FAM":
                current_family = {
                    "husb": None, "wife": None, "chil": [],
                    "child_rel": {},      # child id -> {"father": "step", "mother": "adopted", ...}
                    "extra_parents": [],  # a 2nd HUSB or WIFE line (shouldn't happen)
                    "marr_date": None, "marr_place": None,
                }
                families[tag] = current_family
            elif value == "OBJE":
                current_media = {"file": None, "title": None}
                media[tag] = current_media
            continue

        # --- Media records: the picture's file name and title ---
        if current_media is not None:
            if tag == "FILE" and current_media["file"] is None:
                current_media["file"] = value
            elif tag == "TITL" and current_media["title"] is None:
                current_media["title"] = value
            continue

        # --- Family records: parents and children ---
        if current_family is not None:
            if level == 1:
                current_event = tag
            if level == 2 and current_event == "MARR" and tag in ("DATE", "PLAC"):
                field = "marr_date" if tag == "DATE" else "marr_place"
                if current_family[field] is None:
                    current_family[field] = value
            elif level == 1 and tag in ("HUSB", "WIFE") and value is not None:
                if current_family[tag.lower()] is None:
                    current_family[tag.lower()] = value
                else:
                    current_family["extra_parents"].append((tag, value))
            elif level == 1 and tag == "CHIL" and value is not None:
                current_family["chil"].append(value)
            # Ancestry/FTM mark step, adopted and foster links under the CHIL line
            # (_FREL = relationship to father, _MREL = to mother); PEDI is the standard tag.
            elif level == 2 and tag in ("_FREL", "_MREL", "PEDI") and value and current_family["chil"]:
                rel = current_family["child_rel"].setdefault(current_family["chil"][-1], {})
                if tag in ("_FREL", "PEDI"):
                    rel["father"] = value.lower()
                if tag in ("_MREL", "PEDI"):
                    rel["mother"] = value.lower()
            continue

        if current_person is None:
            continue

        if level == 1:
            current_event = tag
            if tag == "NAME":
                # Keep the first (primary) name; later NAME lines are alternates.
                if current_person["full_name"] is None:
                    current_person["full_name"] = value
                else:
                    current_event = "ALT_NAME"
            elif tag == "SEX" and current_person["sex"] is None:
                current_person["sex"] = value
            elif tag == "FAMC" and current_person["famc"] is None:
                current_person["famc"] = value
            elif tag == "RESI":
                current_person["residences"].append({"date": None, "place": None})
            elif tag == "MARR":   # some trees put the marriage on the person, not the family
                current_person["marriages"].append({"date": None, "place": None, "spouse": None})
            elif tag == "_PHOTO" and value:
                current_person["profile_photo"] = value
            elif tag == "OBJE" and value:
                current_person["media"].append(value)

        elif level == 2:
            if current_event == "NAME" and tag in ("GIVN", "SURN"):
                field = "first_name" if tag == "GIVN" else "last_name"
                if current_person[field] is None:
                    current_person[field] = value
            elif current_event in EVENT_FIELDS and tag in ("DATE", "PLAC"):
                date_field, place_field = EVENT_FIELDS[current_event]
                field = date_field if tag == "DATE" else place_field
                if field and current_person[field] is None:
                    current_person[field] = value
            elif current_event == "RESI" and tag in ("DATE", "PLAC"):
                current_person["residences"][-1]["date" if tag == "DATE" else "place"] = value
            elif current_event == "MARR" and tag in ("DATE", "PLAC"):
                current_person["marriages"][-1]["date" if tag == "DATE" else "place"] = value
            elif current_event == "OBJE" and tag == "_PRIM" and (value or "").upper().startswith("Y"):
                if current_person["profile_photo"] is None and current_person["media"]:
                    current_person["profile_photo"] = current_person["media"][-1]

    # Family marriages belong to both spouses
    by_id = {p["id"]: p for p in individuals}
    for fam in families.values():
        if not (fam["marr_date"] or fam["marr_place"]):
            continue
        for me, spouse in ((fam["husb"], fam["wife"]), (fam["wife"], fam["husb"])):
            if me in by_id:
                by_id[me]["marriages"].append(
                    {"date": fam["marr_date"], "place": fam["marr_place"], "spouse": spouse})

    return individuals, families, media


# Fall back to extracting surname from full_name (GEDCOM format: "Given /Surname/")
# when SURN wasn't populated separately.
def extract_surname(row):
    if pd.notna(row["last_name"]) and row["last_name"]:
        return row["last_name"]
    if pd.notna(row["full_name"]) and row["full_name"]:
        match = re.search(r"/(.*?)/", row["full_name"])
        if match and match.group(1).strip():
            return match.group(1).strip()
    return None


class RootNotFound(LookupError):
    pass


def analyze(lines, root_person, source_name, modified=None, strict_root=False):
    """Run every report on GEDCOM lines; return (Report, subtitle) ready for to_html().

    root_person: a full name or GEDCOM id; blank means the first person in the file
    (Ancestry exports the tree's home person first). With strict_root, a name that
    isn't in the tree raises RootNotFound instead of noting it on the page.
    """
    lines = list(lines)
    individuals, families, media = parse_gedcom(lines)
    if not individuals:
        raise ValueError("No people found. Is this a GEDCOM (.ged) file?")
    is_home_person = not (root_person or "").strip()
    if is_home_person:
        root_person = individuals[0]["id"]

    # Convert to DataFrame
    df = pd.DataFrame(individuals)

    df["last_name"] = df.apply(extract_surname, axis=1)

    # Clean dates (strips ABT/BEF/AFT/EST/etc. so approximate dates still parse)
    df["birth_date_clean"] = pd.to_datetime(df["birth_date"].apply(clean_gedcom_date), format="%Y-%m-%d", errors="coerce")
    df["death_date_clean"] = pd.to_datetime(df["death_date"].apply(clean_gedcom_date), format="%Y-%m-%d", errors="coerce")
    df["lifespan"] = df["death_date_clean"] - df["birth_date_clean"]

    df["birth_year"] = df["birth_date_clean"].dt.year.astype('Int64')


    report = Report("Family Tree Analysis")

    # --- Overview: the numbers the console version printed first ---
    overview = report.section("Overview", "📊")
    mean_lifespan = df["lifespan"].mean()
    if pd.isna(mean_lifespan):
        average = "not enough data"
    else:
        mean_lifespan_days = df["lifespan"].dt.total_seconds().mean() / (24 * 60 * 60)
        average = f"{mean_lifespan_days / 365.25:.1f} years"
    overview.stats([
        ("Total individuals", len(df)),
        ("Average lifespan", average),
        ("Earliest birth year", df["birth_year"].min()),
        ("Latest birth year", df["birth_year"].max()),
    ])
    overview.table(["Last name", "People"],
                   [[name, int(count)] for name, count in df["last_name"].value_counts().head(10).items()],
                   caption="Top 10 most common last names", left={0})

    # --- How everyone connects to the root person (see relationships.py) ---
    relationships = relationship_report(df, families, root_person, report)
    if relationships is None and strict_root:
        raise RootNotFound(root_person)

    # --- People entered more than once (see duplicates.py) ---
    duplicate_report(df, families, report, show=None)   # every pair on the page, no CSV

    # --- Children linked to more than one set of parents (see parents.py) ---
    multiple_parents_report(df, families, report)

    # --- Unknown gender and names that don't match the gender (see gender.py) ---
    gender_report(df, report)

    # --- Profile pictures (see photos.py) ---
    profile_photo_report(df, media, report, relationships)

    # --- Lifespan analysis (see lifespan.py) ---
    lifespan_report(df, report)

    # --- Places and migration (see places.py) ---
    migration_report(df, families, report)

    report.gedcom_time = gedcom_export_time(lines, modified)   # shown in the viewer's time zone
    if relationships is not None:
        root_id = relationships[relationships == "Root person"].index[0]
        root_name = " ".join(str(df.loc[df["id"] == root_id, "full_name"].iloc[0]).replace("/", " ").split())
        # The first person in the file is the tree's home person; --root picks someone else
        report.home_person = ("Home person" if is_home_person else "Root person", root_name)
    subtitle = f"{source_name}: {len(df)} people"
    return report, subtitle


def main():
    # Defaults; override on the command line, e.g.
    #   python Gedcom.py --ged Smith.ged --root "John Smith"
    parser = argparse.ArgumentParser(description="Analyze a GEDCOM file and write an HTML report.")
    parser.add_argument("--ged", required=True, help="GEDCOM file to analyze")
    parser.add_argument("--root", default="",
                        help="root person: full name or GEDCOM id like @I123@ (default: the home person, first in the file)")
    parser.add_argument("--out", default=os.path.join("static", "family_tree.html"),
                        help="HTML file to write; keep it in static/ so it finds Family_Tree.css")
    args = parser.parse_args()

    with open(args.ged, "r", encoding="utf-8", errors="ignore") as f:
        lines = f.readlines()
    modified = datetime.fromtimestamp(os.path.getmtime(args.ged))
    report, subtitle = analyze(lines, args.root, os.path.basename(args.ged), modified)
    report.write_html(args.out, subtitle=subtitle)
    print(f"Report written to {os.path.abspath(args.out)}")


if __name__ == "__main__":
    main()
