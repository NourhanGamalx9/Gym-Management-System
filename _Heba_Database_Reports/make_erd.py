"""Draw the Entity Relationship Diagram (ERD) from the REAL database schema.

    python scripts/make_erd.py          writes docs/ERD.png and docs/ERD.svg

The diagram is built by reading app/schema.sql (tables, primary keys, foreign keys, NOT NULL,
UNIQUE), so it can never disagree with the database. It needs the free "Graphviz" program
(the `dot` command); it is only used to prepare the documentation, not to run the application.
"""
import sqlite3
import subprocess
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORDER = ["users", "trainers", "membership_plans", "members", "subscriptions", "payments"]
HEADER_COLOR, PK_COLOR, FK_COLOR = "#ea580c", "#fff7ed", "#eff6ff"


def read_schema():
    """{table: {"columns": [...], "fks": [...], "unique": set()}} read with PRAGMA from schema.sql."""
    db = sqlite3.connect(":memory:")
    db.executescript((ROOT / "app" / "schema.sql").read_text(encoding="utf-8"))
    tables = {}
    for name in ORDER:
        info = db.execute(f"PRAGMA table_info({name})").fetchall()
        fks = {row[3]: (row[2], row[4], row[6]) for row in db.execute(f"PRAGMA foreign_key_list({name})")}   # from col -> (table, col, on delete)
        unique = set()
        for index in db.execute(f"PRAGMA index_list({name})"):
            if index[2] and index[3] in ("u", "pk"):
                columns = [c[2] for c in db.execute(f"PRAGMA index_info({index[1]})")]
                if len(columns) == 1:
                    unique.add(columns[0])
        tables[name] = {"columns": info, "fks": fks, "unique": unique}
    return tables


def node(name, table):
    rows = []
    for _, column, kind, notnull, _, pk in table["columns"]:
        tags = []
        if pk:
            tags.append("PK")
        if column in table["fks"]:
            tags.append("FK")
        if column in table["unique"] and not pk:
            tags.append("UQ")
        if notnull and not pk:
            tags.append("NN")
        color = PK_COLOR if pk else (FK_COLOR if column in table["fks"] else "white")
        weight = "<B>%s</B>" if pk else "%s"
        rows.append(f'<TR><TD PORT="{column}" ALIGN="LEFT" BGCOLOR="{color}">{weight % escape(column)}</TD>'
                    f'<TD ALIGN="LEFT" BGCOLOR="{color}"><FONT COLOR="#475569">{escape(kind.lower())}</FONT></TD>'
                    f'<TD ALIGN="LEFT" BGCOLOR="{color}"><FONT COLOR="#64748b" POINT-SIZE="10">{" ".join(tags) or "&nbsp;"}</FONT></TD></TR>')
    return (f'{name} [label=<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" CELLPADDING="5" COLOR="#334155">'
            f'<TR><TD COLSPAN="3" BGCOLOR="{HEADER_COLOR}"><FONT COLOR="white"><B>{name}</B></FONT></TD></TR>{"".join(rows)}</TABLE>>];')


def build_dot(tables):
    lines = ["digraph ERD {", '  graph [rankdir=BT, splines=true, nodesep=1.0, ranksep=1.4, fontname="Helvetica", pad=0.3];',
             '  node [shape=plaintext, fontname="Helvetica", fontsize=11];',
             '  edge [fontname="Helvetica", fontsize=9, color="#475569", fontcolor="#475569", arrowsize=1.1];']
    lines += ["  " + node(name, tables[name]) for name in ORDER]
    for child in ORDER:
        for column, (parent, parent_column, on_delete) in tables[child]["fks"].items():
            # crow's foot at the child ("many") end; at the parent ("one") end a double bar = exactly one
            # (the foreign key is NOT NULL) and a single bar = zero or one (the foreign key is optional).
            mandatory = any(col[1] == column and col[3] for col in tables[child]["columns"])
            lines.append(f'  {child} -> {parent} [dir=both, arrowtail=crow, '
                         f'arrowhead={"teetee" if mandatory else "tee"}, label="{column}  (ON DELETE {on_delete})"];')
    lines.append("}")
    return "\n".join(lines)


def main():
    dot_source = build_dot(read_schema())
    out = ROOT / "docs"
    out.mkdir(exist_ok=True)
    (out / "ERD.dot").write_text(dot_source, encoding="utf-8")
    for fmt, extra in (("png", ["-Gdpi=170"]), ("svg", [])):
        result = subprocess.run(["dot", f"-T{fmt}", *extra, str(out / "ERD.dot"), "-o", str(out / f"ERD.{fmt}")], capture_output=True, text=True)
        if result.returncode:
            sys.exit(f"Graphviz failed: {result.stderr}")
    print("Written docs/ERD.png and docs/ERD.svg")


if __name__ == "__main__":
    main()
