"""Lifespan analysis for GEDCOM data.

Ages are computed from the cleaned dates in Gedcom.py. Those cleaned dates fill
in missing pieces (year only -> 1 July, month and year -> the 15th) and drop
qualifiers like "Abt" and "Bef", so every age here is labelled with how exact
its dates were, and the month analysis only uses dates whose month is known.
"""
import calendar
import re

import pandas as pd

from report import Bar

MAX_AGE = 110   # ages above this are treated as data errors

QUALIFIER = re.compile(r'^\s*(abt|about|circa|cir|ca|c\.|est|cal|bef|before|aft|after)\b',
                       re.IGNORECASE)
YEAR_ONLY = re.compile(r'^\s*\d{4}\s*$')
MONTH_YEAR = re.compile(r'^\s*[A-Za-z]+\.?\s+\d{4}\s*$')

SEX_LABEL = {"M": "Men", "F": "Women"}


def date_precision(raw, cleaned):
    """'day', 'month', 'year' or 'approx' for a raw GEDCOM date; None if unusable."""
    if cleaned is None or pd.isna(cleaned) or raw is None or pd.isna(raw):
        return None
    s = str(raw)
    if QUALIFIER.match(s):
        return 'approx'
    if YEAR_ONLY.match(s):
        return 'year'
    if MONTH_YEAR.match(s):
        return 'month'
    return 'day'


def _name(row):
    name = row["full_name"]
    if name is None or pd.isna(name):
        return "(no name)"
    return " ".join(str(name).replace("/", " ").split())


def _pct(part, whole):
    return f"{part * 100 / whole:.0f}%" if whole else "-"


def _bar(count, biggest, width=30):
    return "#" * round(count * width / biggest) if biggest else ""


def lifespan_report(df, report):
    """Add lifespan statistics to the report. df needs the columns built in Gedcom.py."""
    d = df.copy()
    d["age"] = (d["death_date_clean"] - d["birth_date_clean"]).dt.days / 365.25
    d["birth_prec"] = [date_precision(r, c) for r, c in zip(d["birth_date"], d["birth_date_clean"])]
    d["death_prec"] = [date_precision(r, c) for r, c in zip(d["death_date"], d["death_date_clean"])]
    d["century"] = (d["birth_year"] // 100 * 100).astype("Int64")

    # "Abt 1878" becomes 1 Jul 1878, so a baby who died 7 Jan 1878 looks -0.5 years old.
    # When the birth date is approximate and the gap is under a year, call it age 0.
    infant = (d["age"] < 0) & (d["age"] > -1) & (d["birth_prec"] != "day")
    d.loc[infant, "age"] = 0.0

    sec = report.section("Lifespan Analysis", "⏳")

    # --- Data problems: impossible ages ---
    both = d[d["age"].notna()]
    bad = both[(both["age"] < 0) | (both["age"] > MAX_AGE)]
    good = both[(both["age"] >= 0) & (both["age"] <= MAX_AGE)].copy()
    exact = good[(good["birth_prec"] == "day") & (good["death_prec"] == "day")]

    if good.empty:
        sec.note("Not enough dated people for a lifespan analysis.")
        return d

    # --- Overall ---
    adults = good[good["age"] >= 20]
    sec.stats([
        ("People with both a birth and a death date", f"{len(both)} of {len(d)}"),
        ("Both dates exact to the day", len(exact)),
        ("At least one date approximate (Abt/Bef/year only)", len(good) - len(exact)),
        ("Average age at death", f"{good['age'].mean():.1f} years (median {good['age'].median():.1f}) "
                                 f"across {len(good)} people"),
        ("Average for those who reached 20", f"{adults['age'].mean():.1f} years"),
        ("Died before age 1", _pct((good['age'] < 1).sum(), len(good))),
        ("Died before age 5", _pct((good['age'] < 5).sum(), len(good))),
        ("Died before age 18", _pct((good['age'] < 18).sum(), len(good))),
    ])

    if len(bad):
        sec.table(["Name", "Born", "Died", "Age"],
                  [[_name(r), r["birth_date"], r["death_date"], f"{r['age']:.0f}"]
                   for _, r in bad.sort_values("age").iterrows()],
                  caption=f"{len(bad)} impossible ages left out (died before birth, or over {MAX_AGE})",
                  left={0})

    # --- Oldest ---
    rows = []
    for _, row in good.sort_values("age", ascending=False).head(10).iterrows():
        mark = "" if row["birth_prec"] == "day" and row["death_prec"] == "day" else "~"
        rows.append([_name(row), row["birth_year"], row["death_date_clean"].year, f"{mark}{row['age']:.0f}"])
    sec.table(["Name", "Born", "Died", "Age"], rows,
              caption="Longest lives (~ means at least one date is approximate)", left={0})

    # --- By century of birth ---
    rows = []
    for century, g in good.groupby("century"):
        if len(g) < 10:
            continue
        g20 = g[g["age"] >= 20]
        avg20 = round(g20['age'].mean(), 1) if len(g20) else None
        rows.append([f"{century}s", len(g), round(g['age'].mean(), 1), round(g['age'].median(), 1),
                     _pct((g['age'] < 5).sum(), len(g)), avg20])
    sec.table(["Century", "People", "Average", "Median", "Died before 5", "Average if reached 20"],
              rows, caption="By century of birth (centuries with 10+ people)")

    # --- Men vs women ---
    rows = []
    for sex, label in SEX_LABEL.items():
        g = good[good["sex"] == sex]
        if g.empty:
            continue
        g20 = g[g["age"] >= 20]
        g15 = g[g["age"] >= 15]
        rows.append([label, len(g), round(g['age'].mean(), 1), round(g20['age'].mean(), 1),
                     _pct((g15["age"] < 45).sum(), len(g15))])
    sec.table(["", "People", "Average", "Average if reached 20", "Died 15-45 (of those reaching 15)"],
              rows, caption="Men vs women", left={0})

    rows = []
    for century, g in good[good["age"] >= 20].groupby("century"):
        cells = []
        for sex in SEX_LABEL:
            s_ = g[g["sex"] == sex]["age"]
            cells.append(f"{s_.mean():.1f} ({len(s_)})" if len(s_) >= 5 else "-")
        if any(c != "-" for c in cells):
            rows.append([f"{century}s"] + cells)
    sec.table(["Century", "Men", "Women"], rows,
              caption="Average age at death for adults (reached 20), by century (number of people)")

    # --- By surname ---
    by_name = good.groupby("last_name")["age"].agg(["count", "mean", "median"])
    by_name = by_name[by_name["count"] >= 10].sort_values("mean", ascending=False)
    sec.table(["Surname", "People", "Average", "Median"],
              [[surname, int(r["count"]), round(r["mean"], 1), round(r["median"], 1)]
               for surname, r in by_name.iterrows()],
              caption="By surname (surnames with 10+ dated lifespans)", left={0})

    # --- Birth and death months ---
    births = d[d["birth_prec"].isin(["day", "month"])]["birth_date_clean"].dt.month.value_counts()
    deaths = d[d["death_prec"].isin(["day", "month"])]["death_date_clean"].dt.month.value_counts()
    top_b, top_d = births.max(), deaths.max()
    rows = []
    for m in range(1, 13):
        b, dd = int(births.get(m, 0)), int(deaths.get(m, 0))
        rows.append([calendar.month_abbr[m], Bar(b, top_b), Bar(dd, top_d)])
    sec.table(["Month", "Births", "Deaths"], rows,
              caption=f"Birth and death months (only dates with a known month: "
                      f"{int(births.sum())} births, {int(deaths.sum())} deaths)")

    # --- Missing death dates ---
    no_death = d[d["death_date_clean"].isna() & d["birth_year"].notna() & (d["birth_year"] < 1926)]
    sec.table(["Century", "People"],
              [[f"{century}s", len(g)] for century, g in no_death.groupby("century")],
              caption=f"Born before 1926 with no death date (likely missing records): {len(no_death)}")

    return d
