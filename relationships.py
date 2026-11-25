"""How everyone in the tree connects to one root person.

Follows the parent, child and spouse links in the GEDCOM family (FAM) records
and sorts every person into one of these groups:

  Root person           the person the report is measured from
  Direct ancestor       parent, grandparent, ... of the root
  Blood relative        anyone else descended from one of those ancestors
                        (siblings, cousins, aunts, nieces, the root's children, ...)
  Spouse of relative    married to a direct ancestor or blood relative
  Related by marriage   connected only through someone's spouse (in-laws' families)
  Separate group        linked to other people, but with no path to the root
  Orphan                no parents, spouse or children in the tree at all
"""
from collections import defaultdict, deque

import pandas as pd


def _walk(starts, step):
    """Everyone reachable from starts by repeatedly applying step()."""
    seen, queue = set(starts), deque(starts)
    while queue:
        person = queue.popleft()
        for nxt in step(person):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen


def _clean_name(name):
    if name is None or pd.isna(name):
        return "(no name)"
    return " ".join(str(name).replace("/", " ").split())


def _find_root(df, root):
    """Accept either a GEDCOM id (@I123@) or a full name."""
    if root in set(df["id"]):
        return root
    matches = df[df["full_name"].map(_clean_name).str.lower() == root.strip().lower()]
    if matches.empty:
        return None
    if len(matches) > 1:
        print(f"  Note: {len(matches)} people are named {root}; using {matches.iloc[0]['id']}.")
    return matches.iloc[0]["id"]


def relationship_report(df, families, root, report, csv_path=None):
    """Add how each person connects to root to the report; return a Series of groups by id."""
    sec = report.section("Relationship to Root Person", "🧬")

    root_id = _find_root(df, root)
    if root_id is None:
        sec.note(f"Couldn't find '{root}' in the tree. Use a full name exactly as it "
                 f"appears in the tree, or a GEDCOM id like @I123@.")
        return None

    people = set(df["id"])
    names = dict(zip(df["id"], df["full_name"].map(_clean_name)))
    birth_years = dict(zip(df["id"], df["birth_year"]))

    parents, children, spouses = defaultdict(set), defaultdict(set), defaultdict(set)
    for fam in families.values():
        fam_parents = [p for p in (fam["husb"], fam["wife"]) if p in people]
        if len(fam_parents) == 2:
            a, b = fam_parents
            spouses[a].add(b)
            spouses[b].add(a)
        for child in fam.get("chil", []):
            if child not in people:
                continue
            for parent in fam_parents:
                parents[child].add(parent)
                children[parent].add(child)

    def neighbours(p):
        return parents[p] | children[p] | spouses[p]

    ancestors = _walk([root_id], lambda p: parents[p])
    blood = _walk(list(ancestors), lambda p: children[p])
    blood_spouses = {s for b in blood for s in spouses[b]} - blood
    connected = _walk([root_id], neighbours)
    linked = {p for p in people if neighbours(p)}

    # Split the unconnected-but-linked people into their separate family groups
    groups = []
    remaining = (people - connected) & linked
    while remaining:
        group = _walk([next(iter(remaining))], neighbours)
        groups.append(group)
        remaining -= group
    groups.sort(key=len, reverse=True)

    group_of = {}
    for p in people:
        if p == root_id:
            group_of[p] = "Root person"
        elif p in ancestors:
            group_of[p] = "Direct ancestor"
        elif p in blood:
            group_of[p] = "Blood relative"
        elif p in blood_spouses:
            group_of[p] = "Spouse of relative"
        elif p in connected:
            group_of[p] = "Related by marriage"
        elif p in linked:
            group_of[p] = "Separate group"
        else:
            group_of[p] = "Orphan"
    group_number = {p: i + 1 for i, g in enumerate(groups) for p in g}

    def label(p):
        year = birth_years.get(p)
        year = year if year is not None and pd.notna(year) else "?"
        return f"{names[p]} (b. {year})"

    def by_birth(p):
        year = birth_years.get(p)
        return year if year is not None and pd.notna(year) else 9999

    total = len(people)
    counts = pd.Series(group_of).value_counts()
    sec.note(f"Measured from {names[root_id]} across {total} people")
    rows = []
    for name in ("Root person", "Direct ancestor", "Blood relative", "Spouse of relative",
                 "Related by marriage", "Separate group", "Orphan"):
        n = int(counts.get(name, 0))
        rows.append([name, n, f"{n * 100 / total:.1f}%"])
    unconnected = int(counts.get("Separate group", 0) + counts.get("Orphan", 0))
    sec.table(["Group", "People", "Share"], rows, left={0},
              more=f"Not connected to {names[root_id]} at all: {unconnected}")
    sec.note("Blood relative = descended from a direct ancestor (siblings, cousins, aunts, ...). "
             "Related by marriage = connected only through someone's spouse. "
             "Separate group = linked to others but with no path to the root. "
             "Orphan = no parents, spouse or children in the tree.")

    if groups:
        rows = []
        for i, group in enumerate(groups, 1):
            members = sorted(group, key=by_birth)
            shown = "; ".join(label(p) for p in members[:4])
            more = f" ... +{len(members) - 4} more" if len(members) > 4 else ""
            rows.append([i, len(group), shown + more])
        sec.table(["Group", "People", "Members (oldest first)"], rows,
                  caption=f"Separate groups ({len(groups)}), largest first", left={2})

    orphans = sorted((p for p, g in group_of.items() if g == "Orphan"), key=lambda p: names[p])
    if orphans:
        sec.table(["Name", "Born"],
                  [[names[p], by_birth(p) if by_birth(p) != 9999 else "?"] for p in orphans],
                  caption=f"Orphans ({len(orphans)}): no parents, spouse or children in the tree", left={0})

    if csv_path:
        out = pd.DataFrame({
            "id": list(group_of),
            "name": [names[p] for p in group_of],
            "birth_year": [birth_years.get(p) for p in group_of],
            "relationship": list(group_of.values()),
            "separate_group": pd.array([group_number.get(p) for p in group_of], dtype="Int64"),
        })
        order = {"Root person": 0, "Direct ancestor": 1, "Blood relative": 2,
                 "Spouse of relative": 3, "Related by marriage": 4,
                 "Separate group": 5, "Orphan": 6}
        out = out.sort_values(["relationship", "separate_group", "name"],
                              key=lambda col: col.map(order) if col.name == "relationship" else col)
        out.to_csv(csv_path, index=False)
        sec.note(f"Everyone's relationship group is saved to {csv_path}")

    return pd.Series(group_of, name="relationship")
