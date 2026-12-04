"""Gender check tests, using made-up people."""
import pandas as pd

from gender import gender_report
from report import Report


def person(name, sex, given=None, year=1900):
    return {"full_name": name, "first_name": given, "sex": sex, "birth_year": year}


def run(people):
    report = Report("test")
    gender_report(pd.DataFrame(people), report)
    return report.to_html()


def test_unknown_gender_listed():
    page = run([person("Pat /Doe/", "U"), person("Sam /Doe/", None), person("Ann /Doe/", "F")])
    assert "Gender unknown (2)" in page
    assert "Recorded as &#x27;U&#x27;" in page
    assert "Not recorded" in page
    assert "Ann Doe" not in page


def test_name_mismatch_from_tree_counts():
    people = [person(f"John /Smith{i}/", "M") for i in range(3)] + [person("John /Typo/", "F")]
    page = run(people)
    assert "John Typo" in page
    assert "All 3 other people named John in the tree are male" in page
    assert "John Smith0" not in page


def test_name_mismatch_from_common_name_list():
    page = run([person("Frances /Wells/", "M"), person("Ann /Doe/", "F")])
    assert "Frances is usually a female name" in page


def test_tree_counts_win_over_common_list():
    # In this tree Marion is mostly male, so a male Marion is not flagged
    people = [person(f"Marion /M{i}/", "M") for i in range(3)] + [person("Marion /Last/", "M")]
    page = run(people)
    assert "No first names look mismatched" in page
