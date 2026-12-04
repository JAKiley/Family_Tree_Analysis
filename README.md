Uses Python, pandas and Flask to analyze a GEDCOM family tree file and show the results as an HTML page styled like RedSox_Stats.

1. Overview - total people, average lifespan, earliest and latest birth years, most common last names
2. Relationship to Root Person - how everyone connects to the root person (ancestor, blood relative, in-law, ...)
3. Possible Duplicate People - people who look like they were entered twice, scored and explained
4. Children With More Than One Set of Parents - unmarked step-parents and parents entered twice
5. Gender Check - people with no gender recorded, and first names that usually belong to the other gender
6. Profile Pictures - who has one, and pictures that look attached to the wrong person
7. Lifespan Analysis - by century, men vs women, surname, and birth/death month
8. Places and Migration - birthplaces, immigrants, moves within a lifetime and between generations

## Web app

A visitor uploads a .ged file. Relationships are measured from the tree's home person,
which Ancestry exports as the first person in the file. The file is analyzed in memory
and never saved.

    python -m venv .venv
    .venv\Scripts\pip install -r requirements.txt
    .venv\Scripts\python app.py          # then open http://127.0.0.1:5001

On Render: `render.yaml` sets it up (Dashboard > New > Blueprint > this repo).
Build command `pip install -r requirements.txt`, start command `gunicorn app:app --workers 1 --timeout 120`.

## Command line

    python Gedcom.py --ged MyTree.ged                  # measured from the tree's home person
    python Gedcom.py --ged MyTree.ged --root "John Smith" --out static/smith.html

The page is written to `static/family_tree.html` by default. GEDCOM files and the
pages built from them are in `.gitignore` so family data stays out of the repository.

## Tests

They use a small made-up GEDCOM, so no real family data is needed.

    .venv\Scripts\pip install -r requirements-dev.txt
    .venv\Scripts\python -m pytest

## How it fits together

- `Gedcom.py` reads the GEDCOM lines, cleans the dates, and `analyze()` runs each report.
- Each report module (`relationships.py`, `duplicates.py`, `parents.py`, `gender.py`, `photos.py`,
  `lifespan.py`, `places.py`) adds a section of stats and tables to a `Report`.
- `report.py` turns those sections into HTML. Styling is in `static/Family_Tree.css`.
- `app.py` and `templates/index.html` are the upload form and web routes.
