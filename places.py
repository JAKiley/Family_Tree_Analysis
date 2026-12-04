"""Place normalization and migration analysis for GEDCOM data.

GEDCOM place strings are free text, so the same location shows up many ways:
"Dedham, Norfolk, Massachusetts, USA", "Dedham MA", "Massachusetts",
"Boston, Suffolk, Massachusetts, United States of America", "N.Y.", ...

parse_place() reduces each one to (country, state/province) by reading the
comma-separated parts from right to left, which is how GEDCOM orders them
(smallest place first, country last).
"""
import re
from collections import Counter, defaultdict

import pandas as pd

US_STATES = {
    'AL': 'Alabama', 'AK': 'Alaska', 'AZ': 'Arizona', 'AR': 'Arkansas',
    'CA': 'California', 'CO': 'Colorado', 'CT': 'Connecticut', 'DE': 'Delaware',
    'FL': 'Florida', 'GA': 'Georgia', 'HI': 'Hawaii', 'ID': 'Idaho',
    'IL': 'Illinois', 'IN': 'Indiana', 'IA': 'Iowa', 'KS': 'Kansas',
    'KY': 'Kentucky', 'LA': 'Louisiana', 'ME': 'Maine', 'MD': 'Maryland',
    'MA': 'Massachusetts', 'MI': 'Michigan', 'MN': 'Minnesota', 'MS': 'Mississippi',
    'MO': 'Missouri', 'MT': 'Montana', 'NE': 'Nebraska', 'NV': 'Nevada',
    'NH': 'New Hampshire', 'NJ': 'New Jersey', 'NM': 'New Mexico', 'NY': 'New York',
    'NC': 'North Carolina', 'ND': 'North Dakota', 'OH': 'Ohio', 'OK': 'Oklahoma',
    'OR': 'Oregon', 'PA': 'Pennsylvania', 'RI': 'Rhode Island', 'SC': 'South Carolina',
    'SD': 'South Dakota', 'TN': 'Tennessee', 'TX': 'Texas', 'UT': 'Utah',
    'VT': 'Vermont', 'VA': 'Virginia', 'WA': 'Washington', 'WV': 'West Virginia',
    'WI': 'Wisconsin', 'WY': 'Wyoming', 'DC': 'District of Columbia',
}
STATE_NAMES = {name.lower(): name for name in US_STATES.values()}
STATE_NAMES.update({
    'mass': 'Massachusetts', 'conn': 'Connecticut', 'penn': 'Pennsylvania',
    'penna': 'Pennsylvania', 'calif': 'California', 'tenn': 'Tennessee',
    'washington dc': 'District of Columbia', 'washington d c': 'District of Columbia',
})

CANADA_ABBR = {
    'NS': 'Nova Scotia', 'NB': 'New Brunswick', 'QC': 'Quebec', 'PQ': 'Quebec',
    'ON': 'Ontario', 'PE': 'Prince Edward Island', 'PEI': 'Prince Edward Island',
    'NL': 'Newfoundland', 'BC': 'British Columbia', 'AB': 'Alberta',
    'SK': 'Saskatchewan', 'MB': 'Manitoba',
}
CANADA_NAMES = {name.lower(): name for name in CANADA_ABBR.values()}
CANADA_NAMES.update({
    'upper canada': 'Ontario', 'lower canada': 'Quebec',
    'newfoundland and labrador': 'Newfoundland',
})

COUNTRIES = {
    'usa': 'USA', 'us': 'USA', 'united states': 'USA',
    'united states of america': 'USA', 'america': 'USA',
    'new england': 'USA', 'colonial america': 'USA',
    'england': 'England', 'scotland': 'Scotland', 'wales': 'Wales',
    'ireland': 'Ireland', 'northern ireland': 'Northern Ireland',
    'united kingdom': 'United Kingdom', 'uk': 'United Kingdom',
    'great britain': 'United Kingdom',
    'canada': 'Canada',
    'germany': 'Germany', 'prussia': 'Germany', 'france': 'France',
    'italy': 'Italy', 'sweden': 'Sweden', 'norway': 'Norway', 'denmark': 'Denmark',
    'netherlands': 'Netherlands', 'holland': 'Netherlands', 'belgium': 'Belgium',
    'switzerland': 'Switzerland', 'portugal': 'Portugal', 'azores': 'Portugal',
    'spain': 'Spain', 'poland': 'Poland', 'russia': 'Russia', 'austria': 'Austria',
    'mexico': 'Mexico', 'finland': 'Finland',
}

IGNORED_PARTS = {'living', 'unknown', 'deceased'}


def _resolve(token):
    """Classify one place part as ('country'|'state'|'province', name) or None."""
    low = ' '.join(token.lower().replace('.', ' ').split())
    squashed = re.sub(r'[\s.]', '', token)

    if low in COUNTRIES:
        return 'country', COUNTRIES[low]
    if squashed.lower() in ('usa', 'us'):  # "U.S.A.", "U S"
        return 'country', 'USA'
    if low in STATE_NAMES:
        return 'state', STATE_NAMES[low]
    if low in CANADA_NAMES:
        return 'province', CANADA_NAMES[low]
    # Abbreviations only when written in capitals ("MA", "N.Y.", "N H"),
    # so ordinary words like "in" or "me" are never mistaken for states.
    if squashed.isalpha() and squashed.isupper():
        if squashed in US_STATES:
            return 'state', US_STATES[squashed]
        if squashed in CANADA_ABBR:
            return 'province', CANADA_ABBR[squashed]
    return None


def _split_trailing(token):
    """Split "Dedham MA" -> ["Dedham", "MA"], "Suffolk England" -> ["Suffolk", "England"]."""
    words = token.split()
    for n in (4, 3, 2, 1):
        if len(words) > n:
            tail = ' '.join(words[-n:])
            if _resolve(tail):
                return [' '.join(words[:-n]), tail]
    return [token]


def parse_place(place):
    """Return (country, state_or_province) for a GEDCOM place string.

    Either value can be None. For countries other than the USA and Canada,
    the second value is the next-smaller part (usually an English county).
    """
    if place is None or pd.isna(place):
        return None, None
    parts = []
    for raw in str(place).replace('?', ' ').split(','):
        token = ' '.join(raw.split()).strip(' .')
        if not token or token.lower() in IGNORED_PARTS:
            continue
        parts.extend(_split_trailing(token) if not _resolve(token) else [token])

    country = sub = None
    for token in reversed(parts):
        found = _resolve(token)
        if found is None:
            if country not in (None, 'USA', 'Canada'):
                sub = token
            break
        kind, name = found
        if kind == 'country':
            if country is None:
                country = name
                continue
            break
        if kind == 'state' and country in (None, 'USA'):
            return 'USA', name
        if kind == 'province' and country in (None, 'Canada'):
            return 'Canada', name
        break
    return country, sub


def area_label(country, sub):
    """The level used for migration: US state, Canadian province, or country."""
    if country is None:
        return None
    if country == 'USA':
        return sub or 'USA (state unknown)'
    if country == 'Canada':
        return f"{sub}, Canada" if sub else 'Canada'
    return country


def _first_year(date_str):
    if date_str is None or pd.isna(date_str):
        return None
    m = re.search(r'\b(1[0-9]{3}|20[0-9]{2})\b', str(date_str))
    return int(m.group(1)) if m else None


def _century(year):
    return f"{(int(year) // 100) * 100}s"


def _clean_name(name):
    if name is None or pd.isna(name):
        return '(no name)'
    return ' '.join(str(name).replace('/', ' ').split())


def _unique_marriages(marriages):
    """A person's marriages with exact repeats removed (a tree can record the same
    marriage on the family and on the person)."""
    seen, result = set(), []
    ordered = sorted(marriages, key=lambda m: m.get("spouse") is None) if isinstance(marriages, list) else []
    for m in ordered:   # ones that name the spouse first
        key = (m.get("date"), m.get("place"), m.get("spouse"))
        loose = (m.get("date"), m.get("place"))
        if key in seen or (m.get("spouse") is None and loose in {k[:2] for k in seen}):
            continue
        seen.add(key)
        result.append(m)
    return result


def _count_rows(counter_or_series, limit):
    items = (counter_or_series.most_common(limit) if isinstance(counter_or_series, Counter)
             else list(counter_or_series.head(limit).items()))
    return [[str(key), int(count)] for key, count in items]


def migration_report(df, families, report, csv_path=None):
    """Add where people were born, lived and died, and how families moved, to the report.

    df needs: id, full_name, last_name, birth_year, death_date_clean,
              birth_place, death_place, burial_place, residences, famc
    families maps a FAM id to {"husb": id, "wife": id}.
    """
    df = df.copy()
    df["death_year"] = df["death_date_clean"].dt.year.astype('Int64')

    for prefix in ("birth", "death", "burial"):
        parsed = [parse_place(p) for p in df[f"{prefix}_place"]]
        df[f"{prefix}_country"] = [c for c, _ in parsed]
        df[f"{prefix}_area"] = [area_label(c, s) for c, s in parsed]

    # Last known location: death place, else burial place, else latest residence.
    last_country, last_area = [], []
    for _, row in df.iterrows():
        choice = None
        for prefix in ("death", "burial"):
            if pd.notna(row[f"{prefix}_area"]):
                choice = (row[f"{prefix}_country"], row[f"{prefix}_area"])
                break
        if choice is None:
            best_year = None
            for resi in row["residences"]:
                c, s = parse_place(resi["place"])
                a = area_label(c, s)
                if a is None:
                    continue
                y = _first_year(resi["date"]) or -1
                if best_year is None or y >= best_year:
                    best_year, choice = y, (c, a)
        last_country.append(choice[0] if choice else None)
        last_area.append(choice[1] if choice else None)
    df["last_country"] = last_country
    df["last_area"] = last_area

    n = len(df)
    sec = report.section("Places and Migration", "🗺️")

    # Places that couldn't be matched, with who uses them, so they can be fixed in the tree
    unresolved = Counter()
    users = defaultdict(list)    # place -> [(row, ["Birth", "Marriage", ...])]
    for _, row in df.iterrows():
        events = [("Birth", row["birth_place"]), ("Death", row["death_place"]),
                  ("Burial", row["burial_place"])]
        events += [("Marriage", m["place"]) for m in _unique_marriages(row["marriages"])]
        used = defaultdict(list)
        for label, place in events:
            if place is None or pd.isna(place) or str(place).strip().lower() in IGNORED_PARTS:
                continue
            if area_label(*parse_place(place)) is None:
                unresolved[place] += 1
                used[place].append(label)
        for place, labels in used.items():
            users[place].append((row, labels))

    if unresolved:
        names = dict(zip(df["id"], df["full_name"].map(_clean_name)))

        def event(date, place):
            parts = [str(v) for v in (date, place) if v is not None and pd.notna(v) and str(v).strip()]
            return ", ".join(parts)

        items = []
        for place, count in unresolved.most_common(10):
            rows = []
            for row, labels in sorted(users[place], key=lambda u: _clean_name(u[0]["full_name"])):
                marriages = [event(m["date"], m["place"])
                             + (f" (to {names[m['spouse']]})" if m["spouse"] in names else "")
                             for m in _unique_marriages(row["marriages"])]
                rows.append([_clean_name(row["full_name"]), ", ".join(labels),
                             event(row["birth_date"], row["birth_place"]),
                             marriages, event(row["death_date"], row["death_place"])])
            items.append((place, count, rows))
        sec.drilldown(["Name", "Uses it for", "Birth", "Marriage", "Death"], items,
                      caption="Most common places that couldn't be matched (add them to places.py)",
                      left={0, 1, 2, 3, 4},
                      note="👉 Click a place to see the individuals who use it, with their birth, "
                           "marriage and death.")

    # --- Where people were born / died ---
    sec.table(["State / country", "Births"], _count_rows(df["birth_area"].value_counts(), 15),
              caption="Top birth places", left={0})
    sec.table(["State / country", "Deaths"], _count_rows(df["death_area"].value_counts(), 10),
              caption="Top death places", left={0})

    # --- When each place first appears ---
    births = df.dropna(subset=["birth_area"])
    births = births[births["birth_year"].notna()]
    timeline = (births.groupby("birth_area")["birth_year"]
                .agg(first="min", median="median", count="count"))
    timeline = timeline[timeline["count"] >= 5].sort_values("median")
    sec.table(["Place", "First birth", "Typical birth year", "Births"],
              [[area, int(r["first"]), int(r["median"]), int(r["count"])]
               for area, r in timeline.iterrows()],
              caption="When each place enters the tree (places with 5+ dated births)", left={0})

    # --- Births by century ---
    by_century = births.assign(century=births["birth_year"].map(_century))
    rows = []
    for century, group in sorted(by_century.groupby("century"), key=lambda g: g[0]):
        counts = group["birth_area"].value_counts()
        top = ", ".join(f"{area} {count * 100 // len(group)}%"
                        for area, count in counts.head(4).items())
        rows.append([century, len(group), top])
    sec.table(["Century", "Births", "Top birthplaces"], rows,
              caption="Where people were born, by century", left={2})

    # --- Immigrants ---
    immigrants = df[df["birth_country"].notna() & (df["birth_country"] != "USA")
                    & (df["last_country"] == "USA")]
    sec.note(f"Immigrants (born outside the USA, died or last lived in the USA): {len(immigrants)}")
    if len(immigrants):
        sec.table(["Country of birth", "People"], _count_rows(immigrants["birth_area"].value_counts(), 10),
                  caption="Immigrants by country of birth", left={0})
        rows = []
        for _, row in immigrants.sort_values("birth_year", na_position="last").head(12).iterrows():
            year = row["birth_year"] if pd.notna(row["birth_year"]) else "?"
            rows.append([_clean_name(row["full_name"]), year, row["birth_area"], row["last_area"]])
        sec.table(["Name", "Born", "From", "To"], rows,
                  caption="Earliest arrivals in the tree", left={0, 2, 3})

    # --- Moves within a lifetime ---
    lived = df.dropna(subset=["birth_area", "last_area"])
    movers = lived[lived["birth_area"] != lived["last_area"]]
    if len(lived):
        lifetime_routes = Counter(f"{a} -> {b}" for a, b in
                                  zip(movers["birth_area"], movers["last_area"]))
        sec.table(["Route (birth -> death or last residence)", "People"],
                  _count_rows(lifetime_routes, 15),
                  caption=f"Moves within a lifetime: {len(movers)} of {len(lived)} people "
                          f"({len(movers) * 100 // len(lived)}%) died or last lived somewhere "
                          f"other than their birth state/country",
                  left={0})

    # --- Moves between generations ---
    birth_area_by_id = dict(zip(df["id"], df["birth_area"]))
    routes = Counter()
    route_years = {}
    for _, child in births.iterrows():
        fam = families.get(child["famc"])
        if not fam:
            continue
        parent_area = None
        for parent_id in (fam["husb"], fam["wife"]):  # father first, then mother
            area = birth_area_by_id.get(parent_id)
            if area is not None and pd.notna(area):
                parent_area = area
                break
        if parent_area is None or parent_area == child["birth_area"]:
            continue
        route = f"{parent_area} -> {child['birth_area']}"
        routes[route] += 1
        route_years.setdefault(route, []).append(int(child["birth_year"]))
    rows = []
    for route, count in routes.most_common(15):
        years = sorted(route_years[route])
        rows.append([route, count, years[len(years) // 2]])
    sec.table(["Route", "Children", "Children born around"], rows,
              caption="Moves between generations (parent's birthplace -> child's birthplace)", left={0})

    # --- Surname trails ---
    rows = []
    for surname in df["last_name"].value_counts().head(10).index:
        group = by_century[by_century["last_name"] == surname]
        steps = []
        for century, cgroup in sorted(group.groupby("century"), key=lambda g: g[0]):
            area = cgroup["birth_area"].mode().iloc[0]
            if not steps or steps[-1][0] != area:
                steps.append((area, century))
        if steps:
            rows.append([surname, " -> ".join(f"{area} ({century})" for area, century in steps)])
    sec.table(["Surname", "Trail"], rows,
              caption="Surname trails (most common birthplace for each surname, by century)",
              left={0, 1})

    if csv_path:
        cols = ["id", "full_name", "last_name", "birth_year", "birth_place", "birth_area",
                "death_year", "death_place", "death_area", "last_area"]
        df[cols].to_csv(csv_path, index=False)
        sec.note(f"Per-person places are saved to {csv_path}")

    return df
