"""Find children linked to more than one set of parents.

In a GEDCOM, each set of parents is a family (FAM) record, and a child can be
listed in several. That's normal for step and adopted children, which
Ancestry and Family Tree Maker mark on the link (_FREL / _MREL "step",
"adopted", ...). A link with no mark counts as a birth parent, so a child with
two unmarked fathers or two unmarked mothers usually means one of:

  - a parent entered twice (e.g. a mother under her married and maiden names)
  - a step-parent who was never marked as step
  - a person attached in the wrong place
"""
from collections import defaultdict

import pandas as pd

from duplicates import given_similarity, _given_tokens

BIRTH = {"", "birth", "natural", "biological"}


def _clean_name(name):
    if name is None or pd.isna(name):
        return "(no name)"
    return " ".join(str(name).replace("/", " ").split())


def multiple_parents_report(df, families, report, csv_path=None):
    sec = report.section("Children With More Than One Set of Parents", "👪")

    rows = {r["id"]: r for _, r in df.iterrows()}

    def name(pid):
        if pid not in rows:
            return "-"
        year = rows[pid]["birth_year"]
        return f"{_clean_name(rows[pid]['full_name'])} (b. {year if pd.notna(year) else '?'})"

    def maybe_same(x, y):
        """Do two parents look like one person entered twice?"""
        if x not in rows or y not in rows:
            return False
        gx, gy = _given_tokens(rows[x]), _given_tokens(rows[y])
        if (not gx or not gy) and rows[x]["last_name"] == rows[y]["last_name"]:
            return True   # one has only a surname (often a hidden living person)
        if given_similarity(_given_tokens(rows[x]), _given_tokens(rows[y])) < 0.8:
            return False
        bx, by = rows[x]["birth_year"], rows[y]["birth_year"]
        return pd.isna(bx) or pd.isna(by) or abs(int(bx) - int(by)) <= 3

    # Families with a second HUSB or WIFE line: more than two parents in one record
    extra = [f"The family of {name(fam['husb'])} & {name(fam['wife'])} has a second "
             f"{'husband' if tag == 'HUSB' else 'wife'}: {name(pid)}"
             for fam_id, fam in families.items() for tag, pid in fam.get("extra_parents", [])]
    if extra:
        sec.list(extra, caption="Families with more than two parents")

    child_fams = defaultdict(list)
    for fam_id, fam in families.items():
        for child in fam.get("chil", []):
            child_fams[child].append(fam_id)
    multi = {c: f for c, f in child_fams.items() if len(f) > 1 and c in rows}

    if not multi:
        sec.note("Everyone has at most one set of parents.")
        return pd.DataFrame()

    links, entries = [], defaultdict(list)
    for child, fam_ids in multi.items():
        birth_fathers, birth_mothers, all_fathers, all_mothers = [], [], set(), set()
        for fam_id in fam_ids:
            fam = families[fam_id]
            rel = fam.get("child_rel", {}).get(child, {})
            frel, mrel = rel.get("father", ""), rel.get("mother", "")
            if fam["husb"]:
                all_fathers.add(fam["husb"])
                if frel in BIRTH and fam["husb"] not in birth_fathers:
                    birth_fathers.append(fam["husb"])
            if fam["wife"]:
                all_mothers.add(fam["wife"])
                if mrel in BIRTH and fam["wife"] not in birth_mothers:
                    birth_mothers.append(fam["wife"])
            links.append({"child_id": child, "child": name(child), "family": fam_id,
                          "father": name(fam["husb"]), "father_link": frel or "birth",
                          "mother": name(fam["wife"]), "mother_link": mrel or "birth"})

        issues = []
        for pid in sorted(all_fathers & all_mothers):
            issues.append(f"{name(pid)} is the father in one family and the mother in another")
        for role, parents in (("father", birth_fathers), ("mother", birth_mothers)):
            if len(parents) < 2:
                continue
            a, b = parents[0], parents[1]
            if maybe_same(a, b):
                issues.append(f"{role} may be entered twice: {name(a)} / {name(b)}")
            else:
                issues.append(f"two birth {role}s: {name(a)} and {name(b)} "
                              f"(one may be a step{role} who isn't marked)")
        status = "Needs review" if issues else "OK - step/adopted links marked"
        for link in links:
            if link["child_id"] == child:
                link["status"] = status
                link["issue"] = "; ".join(issues)
        # Group brothers and sisters who share the same two families and problem
        entries[(status, tuple(sorted(fam_ids)), tuple(issues))].append(child)

    review = {k: v for k, v in entries.items() if k[0] == "Needs review"}
    ok = {k: v for k, v in entries.items() if k[0] != "Needs review"}
    sec.note(f"{len(multi)} people are linked to two or more sets of parents: "
             f"{sum(len(v) for v in review.values())} need review, "
             f"{sum(len(v) for v in ok.values())} are marked step/adopted. "
             f"[step], [adopted], ... shows how a parent is linked; no mark means a birth parent.")

    def show(group, caption, with_issues):
        table = []
        for (status, fam_ids, issues), children in sorted(group.items(), key=lambda kv: -len(kv[1])):
            fams = []
            for fam_id in fam_ids:
                fam = families[fam_id]
                rel = fam.get("child_rel", {}).get(children[0], {})
                f_mark = f" [{rel['father']}]" if rel.get("father", "") not in BIRTH else ""
                m_mark = f" [{rel['mother']}]" if rel.get("mother", "") not in BIRTH else ""
                fams.append(f"{name(fam['husb'])}{f_mark} & {name(fam['wife'])}{m_mark}")
            row = [[name(c) for c in sorted(
                children, key=lambda c: rows[c]['birth_year'] if pd.notna(rows[c]['birth_year']) else 9999)],
                fams]
            if with_issues:
                row.append(list(issues))
            table.append(row)
        columns = ["Children", "Families"] + (["Problem"] if with_issues else [])
        sec.table(columns, table, caption=caption, left={0, 1, 2})

    if review:
        show(review, "Needs review", True)
    if ok:
        show(ok, "Step or adopted links already marked (probably fine)", False)

    result = pd.DataFrame(links)
    if csv_path:
        result.to_csv(csv_path, index=False)
        sec.note(f"Every parent link for these people is saved to {csv_path}")
    return result
