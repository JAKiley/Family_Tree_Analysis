"""Unmatched-places drill-down tests, using a made-up tree."""
from Gedcom import analyze, parse_gedcom

GED = """0 HEAD
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Ann /Tester/
1 SEX F
1 BIRT
2 DATE 1590
2 PLAC Zz
0 @I2@ INDI
1 NAME Bob /Tester/
1 SEX M
1 BIRT
2 DATE 1588
2 PLAC Boston, Massachusetts, USA
1 DEAT
2 DATE 1650
2 PLAC Zz
1 MARR
2 DATE 1612
2 PLAC Zz
0 @F1@ FAM
1 HUSB @I2@
1 WIFE @I1@
1 MARR
2 DATE 1612
2 PLAC Zz
0 TRLR
""".splitlines()


def test_family_marriage_goes_to_both_spouses():
    people, _, _ = parse_gedcom(GED)
    ann, bob = people
    assert {"date": "1612", "place": "Zz", "spouse": "@I2@"} in ann["marriages"]
    assert {"date": "1612", "place": "Zz", "spouse": "@I1@"} in bob["marriages"]


def test_drilldown_lists_people_with_birth_marriage_death():
    report, _ = analyze(GED, "", "t.ged")
    page = report.to_html()
    assert '<span class="dd-label">Zz</span><span class="dd-count">4</span>' in page
    assert "<details>" in page
    assert "Birth, Marriage" in page                      # Ann
    assert "Death, Marriage" in page                      # Bob: the repeated marriage counts once
    assert "1612, Zz (to Bob Tester)" in page
    assert "1650, Zz" in page
