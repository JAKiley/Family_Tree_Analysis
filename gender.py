"""Gender check: people with no gender recorded, and people whose first name
usually belongs to the other gender (often a typo when the person was entered).

A name is judged first by the tree itself: if most other people in the tree with
the same first name are recorded as the other gender, the person is flagged.
That works for old names like Thankful or Ruhamah. Names nobody else in the tree
shares fall back to a short list of common names that are almost always one
gender. Names used for both (Marion, Leslie, Willie, ...) can still be flagged
by the tree counts, so the table says why each person was listed.
"""
from collections import Counter, defaultdict

import pandas as pd

from duplicates import _given_tokens

SEX_LABEL = {"M": "Male", "F": "Female"}

# Common first names that are almost always one gender. Spellings matter:
# Francis is usually male and Frances female.
USUALLY_MALE = set("""
aaron abraham adam albert alexander alfred allen andrew anthony arthur benjamin bernard
calvin carl charles christopher clarence daniel david donald douglas earl edgar edmund
edward edwin elijah elmer ernest eugene everett ezra francis frank frederick george gerald
gilbert harold harry henry herbert horace howard isaac jacob james jeremiah jesse john
jonathan joseph joshua kenneth lawrence leonard lewis louis martin matthew michael moses
nathan nathaniel nicholas oliver oscar patrick paul peter philip ralph raymond richard
robert roger ronald roy russell samuel stephen thomas timothy walter warren william
zachariah
""".split())

USUALLY_FEMALE = set("""
abigail ada agnes alice amanda amelia amy ann anna anne annie barbara betsey betty bridget
caroline catherine charlotte clara cora deborah dorothy edith edna eleanor elizabeth ella
ellen elsie emily emma esther ethel eunice florence frances grace hannah harriet helen
hester ida irene isabella jane janet jennie jennifer joan josephine judith julia katherine
laura lillian lois louisa lucy lydia mabel margaret maria marie martha mary mehitable
mildred minnie nancy nellie olive patience phebe phoebe priscilla rachel rebecca ruth
sally sarah sophia susan susanna susannah thankful ruhamah virginia
""".split())


def _clean_name(name):
    if name is None or pd.isna(name):
        return "(no name)"
    return " ".join(str(name).replace("/", " ").split())


def _born(year):
    return year if year is not None and pd.notna(year) else "?"


def gender_report(df, report):
    sec = report.section("Gender Check", "⚧️")

    sex = df["sex"].where(df["sex"].isin(["M", "F"]))
    first = [(_given_tokens(row) or [None])[0] for _, row in df.iterrows()]

    # --- No gender recorded ---
    unknown = df[sex.isna()]
    if len(unknown):
        rows = []
        for _, row in unknown.sort_values("full_name").iterrows():
            recorded = row["sex"] if isinstance(row["sex"], str) and row["sex"].strip() else None
            rows.append([_clean_name(row["full_name"]), _born(row["birth_year"]),
                         f"Recorded as '{recorded}'" if recorded else "Not recorded"])
        sec.table(["Name", "Born", "Gender"], rows,
                  caption=f"Gender unknown ({len(unknown)})", left={0})
    else:
        sec.note("Everyone has a gender recorded.")

    # --- First name usually belongs to the other gender ---
    counts = defaultdict(Counter)
    for name, s in zip(first, sex):
        if name and pd.notna(s):
            counts[name][s] += 1

    rows = []
    for (_, row), name, s in zip(df.iterrows(), first, sex):
        if not name or pd.isna(s):
            continue
        other = "F" if s == "M" else "M"
        others_same = counts[name][s] - 1          # everyone else with this name
        others_other = counts[name][other]
        why = None
        if others_other >= 2 and others_other > 3 * others_same:
            total = others_same + others_other
            share = f"All {total}" if others_other == total else f"{others_other} of the {total}"
            why = (f"{share} other people named {name.title()} in the tree are "
                   f"{SEX_LABEL[other].lower()}")
        elif others_same + others_other == 0:
            if s == "F" and name in USUALLY_MALE:
                why = f"{name.title()} is usually a male name"
            elif s == "M" and name in USUALLY_FEMALE:
                why = f"{name.title()} is usually a female name"
        if why:
            rows.append([_clean_name(row["full_name"]), _born(row["birth_year"]), SEX_LABEL[s], why])

    if rows:
        rows.sort(key=lambda r: r[0])
        sec.table(["Name", "Born", "Recorded as", "Why it was flagged"], rows,
                  caption=f"First name doesn't match the recorded gender ({len(rows)})", left={0, 3},
                  more="Some names are used for both (Marion, Leslie, Willie), so check each one "
                       "against the person's records before changing it.")
    else:
        sec.note("No first names look mismatched with the recorded gender.")
