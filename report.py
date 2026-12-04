"""Collects the analysis results and writes them out as one HTML page.

Each report module adds a section and fills it with blocks:

    sec = report.section("Lifespan Analysis", "⏳")
    sec.note("Ages use cleaned dates ...")
    sec.stats([("Average age at death", "66.0 years"), ...])
    sec.table(["Name", "Born", "Died"], rows, caption="Longest lives")

Report.write_html() then renders every section, in the order added, into a page
that uses static/Family_Tree.css (styled like RedSox_Stats).
"""
from datetime import datetime, timezone
from html import escape

import pandas as pd


class Bar:
    """A table cell drawn as a number plus a horizontal bar (e.g. births by month)."""

    def __init__(self, value, biggest):
        self.value = value
        # biggest is NaN when nothing was counted (e.g. a tree with no full dates)
        self.width = round(value * 100 / biggest) if biggest and not pd.isna(biggest) else 0


class Section:
    def __init__(self, title, icon=""):
        self.title = title
        self.icon = icon
        self.blocks = []

    def note(self, text):
        """A line of explanation under the heading (like the h3 legends on the Red Sox page)."""
        self.blocks.append(("note", text))

    def stats(self, rows, caption=None):
        """A two-column label/value table with no header row."""
        self.blocks.append(("stats", caption, [list(r) for r in rows]))

    def table(self, columns, rows, caption=None, left=(), more=None):
        """A regular table. left = indexes of columns to left-align (names, places).
        more = a line shown under the table, e.g. "... and 56 more".
        A cell can be a list, which is shown one item per line."""
        self.blocks.append(("table", caption, list(columns), [list(r) for r in rows],
                            set(left), more))

    def drilldown(self, columns, items, caption=None, left=(), note=None):
        """Rows that open to show detail, without JavaScript.
        items: (label, count, rows) - clicking the label shows `rows` under `columns`."""
        self.blocks.append(("drilldown", caption, list(columns),
                            [(label, count, [list(r) for r in rows]) for label, count, rows in items],
                            set(left), note))

    def list(self, items, caption=None):
        """A short bulleted list."""
        self.blocks.append(("list", caption, list(items)))


def _blank(value):
    return value is None or (not isinstance(value, (str, Bar, list, tuple)) and pd.isna(value))


def _cell(value):
    if isinstance(value, (list, tuple)):   # several lines in one cell
        return "<br>".join(_cell(v) for v in value)
    if _blank(value):
        return ""
    if isinstance(value, float):
        return f"{value:.1f}"
    return escape(str(value))


def _time_html(when):
    """A UTC datetime as a <time> tag; the page's script rewrites it in local time."""
    if when is None:
        return "unknown"
    utc = when.astimezone(timezone.utc)
    return (f'<time class="local" datetime="{utc.strftime("%Y-%m-%dT%H:%M:%SZ")}">'
            f'{utc.strftime("%d %b %Y %H:%M")} UTC</time>')


def _render_table(caption, columns, rows, left=(), more=None, header=True):
    out = []
    if caption:
        out.append(f'<h3 class="report-text">{escape(caption)}</h3>')
    out.append("<table>")
    if header:
        out.append("<thead><tr>" + "".join(f"<th>{escape(c)}</th>" for c in columns)
                   + "</tr></thead>")
    out.append("<tbody>")
    for row in rows:
        out.append("<tr>")
        for i, value in enumerate(row):
            if isinstance(value, Bar):
                out.append(f'<td class="left"><span class="bar-num">{value.value}</span>'
                           f'<span class="bar-track"><span class="bar" style="width:{value.width}%">'
                           f'</span></span></td>')
                continue
            c = ' class="left"' if i in left else ""
            out.append(f"<td{c}>{_cell(value)}</td>")
        out.append("</tr>")
    out.append("</tbody></table>")
    if more:
        out.append(f'<p class="more">{escape(more)}</p>')
    return "\n".join(out)


class Report:
    def __init__(self, title):
        self.title = title
        self.sections = []
        self.gedcom_time = None   # UTC datetime the GEDCOM was exported, if known
        self.home_person = None   # (label, name), e.g. ("Home person", "John Smith")

    def section(self, title, icon=""):
        sec = Section(title, icon)
        self.sections.append(sec)
        return sec

    def write_html(self, path, subtitle=""):
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.to_html(subtitle))

    def to_html(self, subtitle="", css_href="Family_Tree.css", back_link=None):
        """css_href: where the page finds its stylesheet (the web app passes /static/...).
        back_link: optional (url, text) shown under the title, e.g. back to the upload form."""
        body = []
        nav = "\n".join(f'<a href="#sec{i}">{escape(s.icon)} {escape(s.title)}</a>'
                        for i, s in enumerate(self.sections))
        for i, sec in enumerate(self.sections):
            body.append(f'<div class="section" id="sec{i}">')
            body.append(f"<h2>{escape(sec.icon)} {escape(sec.title)}</h2>")
            for block in sec.blocks:
                kind = block[0]
                if kind == "note":
                    body.append(f"<h3>{escape(block[1])}</h3>")
                elif kind == "stats":
                    _, caption, rows = block
                    body.append(_render_table(caption, ["", ""], rows, left={0}, header=False))
                elif kind == "table":
                    _, caption, columns, rows, left, more = block
                    body.append(_render_table(caption, columns, rows, left, more))
                elif kind == "drilldown":
                    _, caption, columns, items, left, note = block
                    if caption:
                        body.append(f'<h3 class="report-text">{escape(caption)}</h3>')
                    if note:
                        body.append(f'<p class="dd-hint">{escape(note)}</p>')
                    body.append('<div class="drilldown">')
                    for label, count, rows in items:
                        body.append(f'<details><summary><span class="dd-label">{escape(str(label))}</span>'
                                    f'<span class="dd-count">{escape(str(count))}</span></summary>')
                        body.append(_render_table(None, columns, rows, left))
                        body.append("</details>")
                    body.append("</div>")
                elif kind == "list":
                    _, caption, items = block
                    if caption:
                        body.append(f'<h3 class="report-text">{escape(caption)}</h3>')
                    body.append('<ul class="issues">'
                                + "".join(f"<li>{escape(str(x))}</li>" for x in items) + "</ul>")
            body.append('<p class="top"><a href="#top">Back to top</a></p>')
            body.append("</div>")

        sections = "\n".join(body)
        home = (f"<h3>{escape(self.home_person[0])}: {escape(self.home_person[1])}</h3>"
                if self.home_person else "")
        back = (f'<p class="more"><a href="{escape(back_link[0])}">{escape(back_link[1])}</a></p>'
                if back_link else "")
        return f"""<!DOCTYPE html>
<html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>{escape(self.title)}</title>
        <link rel="stylesheet" href="{escape(css_href)}" />
        <script src="{escape(css_href.replace('Family_Tree.css', 'Family_Tree_theme.js'))}"></script>
    </head>
    <body id="top">
        <h1 class="report-title">
            <span class="report-logo" aria-hidden="true">🌳</span>
            <span class="report-text">{escape(self.title)}</span>
        </h1>
        <h3>{escape(subtitle)}</h3>
        <h3>GEDCOM dated {_time_html(self.gedcom_time)}</h3>
        <h3>Generated {_time_html(datetime.now(timezone.utc))}</h3>
        {home}
        {back}
        <nav class="nav">
{nav}
        </nav>
{sections}
        <script>
            // Show UTC times in the viewer's own time zone, e.g. "11/24/2026, 8:36 PM CST".
            // Without JavaScript the UTC time written by Python stays on the page.
            document.querySelectorAll("time.local").forEach(function (el) {{
                var when = new Date(el.getAttribute("datetime"));
                if (!isNaN(when)) {{
                    el.textContent = when.toLocaleString(undefined, {{
                        year: "numeric", month: "short", day: "numeric",
                        hour: "numeric", minute: "2-digit", timeZoneName: "short"
                    }});
                }}
            }});
        </script>
    </body>
</html>
"""
