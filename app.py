# app.py
"""Web version: a visitor uploads a GEDCOM file and gets the report.

Relationships are measured from the tree's home person, which Ancestry and most
other programs export as the first person in the file.

Uploaded files are read in memory and analyzed, then discarded. Nothing is saved
on the server.
"""
from flask import Flask, render_template, request
from werkzeug.exceptions import RequestEntityTooLarge

from Gedcom import analyze

app = Flask(__name__, static_folder="static", static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 30 * 1024 * 1024   # 30 MB; most GEDCOMs are a few MB

CSS_HREF = "/static/Family_Tree.css"


def form(error=None, status=200):
    return render_template("index.html", error=error, css_href=CSS_HREF), status


@app.route("/")
def index():
    return form()


@app.route("/report", methods=["POST"])
def report():
    upload = request.files.get("ged")

    if upload is None or not upload.filename:
        return form("Choose a GEDCOM (.ged) file to analyze.", 400)
    if not upload.filename.lower().endswith(".ged"):
        return form("That doesn't look like a GEDCOM file. Choose a file ending in .ged.", 400)

    # Read in memory only; the file is never written to disk
    text = upload.read().decode("utf-8-sig", errors="ignore")
    try:
        # A blank root person means the first person in the file (the home person)
        result, subtitle = analyze(text.splitlines(), "", upload.filename)
    except ValueError as err:
        return form(str(err), 400)

    return result.to_html(subtitle, css_href=CSS_HREF, back_link=("/", "Analyze another file"))


@app.errorhandler(RequestEntityTooLarge)
def too_large(_err):
    return form("That file is too large (the limit is 30 MB).", 413)


if __name__ == "__main__":
    app.run(debug=True, port=5001)   # local only; Render runs gunicorn (see render.yaml)
