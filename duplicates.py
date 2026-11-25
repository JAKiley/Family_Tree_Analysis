"""Find people who appear to be entered in the tree more than once.

Pairs are only compared when their surnames sound alike (Soundex), so
"Keeny", "Keeney" and "Kenney" are checked against each other. Each pair is
then scored on how well the given names, birth and death years, birthplace,
parents and spouses agree. Pairs that clearly can't be the same person are
skipped: different sex, birth or death years more than 5 apart, or one is
the other's parent, child or spouse.

Siblings with the same name (a child who died young and a later child given
the same name) are common in older families. When two same-named people are
children of the same couple and their birth years differ, they are treated as
siblings, not duplicates.
"""
import re
from collections import defaultdict
from difflib import SequenceMatcher
from itertools import combinations

import pandas as pd

from places import parse_place, area_label
from lifespan import date_precision

LIKELY = 70     # score at or above this: "Likely duplicate" - probably safe to merge
RESEARCH = 58   # score from here up to LIKELY: "Needs research" - could be one person,
                # but the tree doesn't hold enough to say. Raise to see fewer, lower to see more.

TITLES = {"rev", "dr", "capt", "captain", "lt", "col", "sgt", "deacon", "dea",
          "sir", "mr", "mrs", "miss", "ms", "jr", "sr", "ii", "iii", "iv", "esq", "hon"}


def soundex(word):
    """American Soundex code, e.g. Keeney -> K500."""
    word = re.sub(r"[^a-z]", "", str(word).lower())
    if not word:
        return ""
    codes = {**dict.fromkeys("bfpv", "1"), **dict.fromkeys("cgjkqsxz", "2"),
             **dict.fromkeys("dt", "3"), "l": "4", **dict.fromkeys("mn", "5"), "r": "6"}
    result, last = word[0].upper(), codes.get(word[0], "")
    for ch in word[1:]:
        code = codes.get(ch, "")
        if code and code != last:
            result += code
        if ch not in "hw":
            last = code
    return (result + "000")[:4]


def _given_tokens(row):
    given = row["first_name"]
    if given is None or pd.isna(given):
        full = row["full_name"]
        given = str(full).split("/")[0] if full is not None and pd.notna(full) else ""
    words = re.sub(r"[^a-z ]", " ", str(given).lower()).split()
    return [w for w in words if w not in TITLES]


def given_similarity(a, b):
    """0-1 score for two lists of given-name words."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    first_same = a[0] == b[0]
    # Spelling variants of the first name: Jonathon/Jonathan, Phillas/Phyllis
    first_variant = (not first_same and len(a[0]) >= 5 and len(b[0]) >= 5   # not John/Joan
                     and soundex(a[0]) == soundex(b[0])
                     and SequenceMatcher(None, a[0], b[0]).ratio() >= 0.7)
    if first_same or first_variant:
        # "John" vs "John Henry", or "John H" vs "John Henry"
        short, long_ = (a[1:], b[1:]) if len(a) <= len(b) else (b[1:], a[1:])
        if all(any(l == s or l.startswith(s) and len(s) == 1 or s.startswith(l) and len(l) == 1
                   for l in long_) for s in short):
            score = 0.92
        else:
            score = 0.8   # same first name, different middle names ("Daniel Dana" vs "Daniel Clap")
        if first_same and a == b:
            return 1.0
        return score if first_same else score - 0.04
    if len(a[0]) == 1 or len(b[0]) == 1:
        if a[0][0] == b[0][0]:
            return 0.7   # "J" vs "John"
        return 0.0
    return SequenceMatcher(None, " ".join(a), " ".join(b)).ratio()


def _year(value):
    return int(value) if value is not None and pd.notna(value) else None


def _clean_name(name):
    if name is None or pd.isna(name):
        return "(no name)"
    return " ".join(str(name).replace("/", " ").split())


def find_duplicates(df, families, likely=LIKELY, research=RESEARCH):
    """Return a DataFrame of candidate duplicate pairs, best matches first."""
    people = {}
    for _, row in df.iterrows():
        surname = row["last_name"] if pd.notna(row["last_name"]) else ""
        country, sub = parse_place(row["birth_place"])
        town = str(row["birth_place"]).split(",")[0].strip().lower() if pd.notna(row["birth_place"]) else None
        people[row["id"]] = {
            "name": _clean_name(row["full_name"]),
            "given": _given_tokens(row),
            "surname": surname,
            "sex": row["sex"] if row["sex"] in ("M", "F") else None,
            "birth": _year(row["birth_year"]),
            "death": _year(row["death_date_clean"].year) if pd.notna(row["death_date_clean"]) else None,
            "birth_raw": row["birth_date"], "death_raw": row["death_date"],
            # Full dates (day, month and year, no "Abt"), used to spot two different exact dates
            "birth_exact": row["birth_date_clean"]
            if date_precision(row["birth_date"], row["birth_date_clean"]) == "day" else None,
            "death_exact": row["death_date_clean"]
            if date_precision(row["death_date"], row["death_date_clean"]) == "day" else None,
            "area": area_label(country, sub), "town": town,
        }

    parents, children, spouses, child_fams = (defaultdict(set) for _ in range(4))
    for fam_id, fam in families.items():
        fam_parents = [p for p in (fam["husb"], fam["wife"]) if p in people]
        if len(fam_parents) == 2:
            spouses[fam_parents[0]].add(fam_parents[1])
            spouses[fam_parents[1]].add(fam_parents[0])
        for child in fam.get("chil", []):
            if child in people:
                child_fams[child].add(fam_id)
                for p in fam_parents:
                    parents[child].add(p)
                    children[p].add(child)

    def name_key(pid):
        p = people[pid]
        return (p["given"][0] if p["given"] else "", soundex(p["surname"]))

    ancestor_cache = {}

    def near_ancestors(pid, generations=8):
        """Parents, grandparents, ... up to `generations` back."""
        if pid not in ancestor_cache:
            found, level = set(), {pid}
            for _ in range(generations):
                level = {par for x in level for par in parents[x]} - found
                if not level:
                    break
                found |= level
            ancestor_cache[pid] = found
        return ancestor_cache[pid]

    def estimated_birth(pid):
        """Own birth year, or a rough one from relatives (spouse ~same, parent +28, child -28)."""
        own = people[pid]["birth"]
        if own is not None:
            return own
        guesses = ([people[s]["birth"] for s in spouses[pid]]
                   + [people[p]["birth"] + 28 for p in parents[pid] if people[p]["birth"]]
                   + [people[c]["birth"] - 28 for c in children[pid] if people[c]["birth"]])
        guesses = sorted(g for g in guesses if g is not None)
        return guesses[len(guesses) // 2] if guesses else None

    def direct_line(x, y):
        return x == y or x in near_ancestors(y) or y in near_ancestors(x)

    def names_match(ids_a, ids_b):
        """Do any of these relatives share a name (e.g. both fathers named John Smith)?

        Ignored when the two same-named relatives are themselves father and son
        (or grandfather, ...), which happens in lines where every eldest son
        gets the same name: that's a repeated name, not a duplicate.
        """
        return any(name_key(x)[0] and name_key(x) == name_key(y) and not direct_line(x, y)
                   for x in ids_a for y in ids_b)

    blocks = defaultdict(list)
    for pid, p in people.items():
        if p["surname"] and p["given"]:
            blocks[soundex(p["surname"])].append(pid)

    # Pairs to compare: people whose surnames sound alike, plus people of the
    # same sex who share a spouse or a child whatever their surnames. The second
    # group catches a woman entered under both her maiden and married names
    # (Alice Crigger / Allice Moore, both wives of Robert Crigger with the same children).
    candidates = set()
    for ids in blocks.values():
        candidates.update(combinations(sorted(ids), 2))
    for pid in people:
        # two spouses of the same person, and two parents of the same child
        for group in (spouses[pid], parents[pid]):
            named = sorted(p for p in group if people[p]["given"])
            candidates.update(combinations(named, 2))

    pairs = []
    for a, b in sorted(candidates):
        pa, pb = people[a], people[b]
        if pa["sex"] and pb["sex"] and pa["sex"] != pb["sex"]:
            continue
        if b in spouses[a] or direct_line(a, b):
            continue   # husband and wife, or parent/grandparent and child (e.g. two Ruhamah Tandys)
        gsim = given_similarity(pa["given"], pb["given"])
        if gsim < 0.8:
            continue

        reasons, evidence, score = [], 0, gsim * 40
        reasons.append("same given name" if gsim == 1 else f"similar given name ({gsim:.0%})")
        if pa["surname"].lower() == pb["surname"].lower():
            score += 10
        elif soundex(pa["surname"]) == soundex(pb["surname"]):
            score += 5
            reasons.append("surname spelled differently")
        else:
            reasons.append("different surnames (maiden and married name?)")

        rejected = False
        for key, label, points in (("birth", "birth", 20), ("death", "death", 15)):
            ya, yb = pa[key], pb[key]
            if ya is None or yb is None:
                continue
            diff = abs(ya - yb)
            if diff > 5:
                rejected = True
                break
            if diff == 0:
                score += points
                evidence += 1
                reasons.append(f"same {label} year")
            elif diff <= 2:
                score += points * 0.6
                evidence += 1
                reasons.append(f"{label} years {diff} apart")
        if rejected:
            continue

        # When a date is missing, use relatives' dates to tell the era apart
        # (a colonial John Williams vs. one born in 1918).
        if pa["birth"] is None or pb["birth"] is None:
            ea, eb = estimated_birth(a), estimated_birth(b)
            if ea is not None and eb is not None and abs(ea - eb) > 25:
                continue

        # Two exact dates that disagree point to two different people
        for key, label in (("birth_exact", "birth"), ("death_exact", "death")):
            da, db = pa[key], pb[key]
            if da is not None and db is not None and abs((da - db).days) > 31:
                score -= 10
                reasons.append(f"exact {label} dates differ")

        shared_fam = child_fams[a] & child_fams[b]
        if shared_fam and pa["birth"] and pb["birth"] and pa["birth"] != pb["birth"]:
            continue   # same-named siblings, not one person twice

        if pa["area"] and pa["area"] == pb["area"]:
            score += 5
            if pa["town"] and pa["town"] == pb["town"]:
                score += 5
                reasons.append("same birthplace")
            else:
                reasons.append(f"both born in {pa['area']}")

        if parents[a] & parents[b]:
            score += 25
            evidence += 1
            reasons.append("same parents in the tree")
        elif parents[a] and parents[b] and names_match(parents[a], parents[b]):
            score += 15
            evidence += 1
            reasons.append("parents have matching names")
        elif parents[a] and parents[b]:
            score -= 15
            reasons.append("different parents")

        if spouses[a] & spouses[b]:
            score += 25
            evidence += 1
            reasons.append("same spouse in the tree")
        elif spouses[a] and spouses[b] and names_match(spouses[a], spouses[b]):
            score += 15
            evidence += 1
            reasons.append("spouses have matching names")
        elif spouses[a] and spouses[b]:
            score -= 10   # could still be one person who married twice
            reasons.append("different spouses")

        if children[a] & children[b]:
            score += 35   # two same-named fathers (or mothers) of one child
            evidence += 1
            reasons.append("same child in the tree")
        elif children[a] and children[b] and names_match(children[a], children[b]):
            score += 10
            evidence += 1
            reasons.append("children have matching names")

        # A matching name and place alone isn't enough: common names like
        # John Lawrence recur for centuries. Need a date or a relative in common.
        if evidence == 0:
            continue

        # What couldn't be compared: the things to look up before deciding
        missing = []
        for key, label in (("birth", "birth year"), ("death", "death year")):
            if pa[key] is None or pb[key] is None:
                missing.append(label)
        for rel, label in ((parents, "parents"), (spouses, "spouse"), (children, "children")):
            if not rel[a] or not rel[b]:
                missing.append(label)

        if score >= research:
            pairs.append({
                "score": round(score),
                "confidence": "Likely duplicate" if score >= likely else "Needs research",
                "id_1": a, "name_1": pa["name"], "born_1": pa["birth_raw"], "died_1": pa["death_raw"],
                "id_2": b, "name_2": pb["name"], "born_2": pb["birth_raw"], "died_2": pb["death_raw"],
                "reasons": "; ".join(reasons),
                "missing": ", ".join(missing),
            })

    result = pd.DataFrame(pairs)
    if not result.empty:
        result = result.sort_values(["score", "name_1"], ascending=[False, True]).reset_index(drop=True)
    return result


def duplicate_report(df, families, report, csv_path=None, show=25, likely=LIKELY, research=RESEARCH):
    sec = report.section("Possible Duplicate People", "👯")

    pairs = find_duplicates(df, families, likely, research)
    if pairs.empty:
        sec.note("No likely duplicates found.")
        return pairs

    n_likely = int((pairs["confidence"] == "Likely duplicate").sum())
    people_involved = len(set(pairs["id_1"]) | set(pairs["id_2"]))
    sec.note(f"{len(pairs)} candidate pairs involving {people_involved} people")
    sec.table(["Confidence", "Score", "Pairs", "Meaning"], [
        ["Likely duplicate", f"{likely}+", n_likely, "probably safe to merge"],
        ["Needs research", f"{research}-{likely - 1}", len(pairs) - n_likely,
         "could be one person; check records first"],
    ], left={0, 3})
    sec.note("Scoring: given name up to 40, same surname 10, same birth year 20, same death year 15, "
             "same birthplace 10, same parents 25, same spouse 25, same child 35. "
             "Relatives who only share a name count less; different parents or spouses cost points.")

    def fmt(value):
        return str(value) if value is not None and pd.notna(value) else "?"

    for group in ("Likely duplicate", "Needs research"):
        rows = pairs[pairs["confidence"] == group]
        if rows.empty:
            continue
        table = []
        for _, row in (rows if show is None else rows.head(show)).iterrows():
            table.append([row["score"],
                          f"{row['name_1']}  (b. {fmt(row['born_1'])}, d. {fmt(row['died_1'])})",
                          f"{row['name_2']}  (b. {fmt(row['born_2'])}, d. {fmt(row['died_2'])})",
                          row["reasons"], row["missing"]])
        more = (f"... and {len(rows) - show} more (see the CSV)"
                if show is not None and len(rows) > show else None)
        sec.table(["Score", "Person 1", "Person 2", "Matches", "Missing, so not compared"], table,
                  caption=f"{group} ({len(rows)})", left={1, 2, 3, 4}, more=more)

    if csv_path:
        pairs.to_csv(csv_path, index=False)
        sec.note(f"All {len(pairs)} pairs are saved to {csv_path}")
    return pairs
