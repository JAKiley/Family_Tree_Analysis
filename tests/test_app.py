"""Web app tests. They use a tiny made-up GEDCOM, so no real family data is needed."""
import io

import pytest

import app as app_module

SAMPLE_GED = """0 HEAD
1 SOUR Test
1 DATE 1 Jan 2026
2 TIME 12:00:00
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Ann /Tester/
2 GIVN Ann
2 SURN Tester
1 SEX F
1 BIRT
2 DATE 3 Mar 1990
2 PLAC Boston, Suffolk, Massachusetts, USA
1 FAMC @F1@
0 @I2@ INDI
1 NAME Bob /Tester/
1 SEX M
1 BIRT
2 DATE 1960
2 PLAC Dublin, Ireland
1 DEAT
2 DATE 5 May 2020
2 PLAC Boston, Massachusetts, USA
1 FAMS @F1@
0 @I3@ INDI
1 NAME Cara /Smith/
1 SEX F
1 BIRT
2 DATE Abt 1962
1 FAMS @F1@
0 @F1@ FAM
1 HUSB @I2@
1 WIFE @I3@
1 CHIL @I1@
0 TRLR
"""


@pytest.fixture
def client():
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as client:
        yield client


def upload(client, text=SAMPLE_GED, filename="test.ged"):
    data = {"ged": (io.BytesIO(text.encode("utf-8")), filename)}
    return client.post("/report", data=data, content_type="multipart/form-data")


def test_form_page(client):
    res = client.get("/")
    assert res.status_code == 200
    assert b'type="file"' in res.data
    assert b"not saved" in res.data


def test_report_uses_home_person(client):
    res = upload(client)
    assert res.status_code == 200
    page = res.get_data(as_text=True)
    assert "test.ged: 3 people" in page
    assert 'datetime="2026-01-01T12:00:00Z">01 Jan 2026 12:00 UTC</time>' in page
    assert "Measured from Ann Tester" in page
    assert "<h3>Home person: Ann Tester</h3>" in page
    assert "/static/Family_Tree.css" in page
    assert "@I1@" not in page   # GEDCOM ids are kept off the page


def test_missing_file(client):
    res = client.post("/report", data={}, content_type="multipart/form-data")
    assert res.status_code == 400
    assert b"Choose a GEDCOM" in res.data


def test_wrong_file_type(client):
    res = upload(client, filename="tree.txt")
    assert res.status_code == 400
    assert b"ending in .ged" in res.data


def test_file_with_no_people(client):
    res = upload(client, text="0 HEAD\n1 CHAR UTF-8\n0 TRLR\n")
    assert res.status_code == 400
    assert b"No people found" in res.data
