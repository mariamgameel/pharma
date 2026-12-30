"""An SQLite database with the tables ERPNext, Frappe and this app really define, so report SQL is run and not just read."""

from __future__ import annotations

import importlib.util
import json
import re
import sqlite3
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parents[3]
STANDARD = ("name", "creation", "modified", "owner", "modified_by", "docstatus", "idx", "parent", "parenttype", "parentfield")
NO_COLUMN = {"Section Break", "Column Break", "Tab Break", "HTML", "Button", "Fold", "Heading", "Table", "Table MultiSelect", "Image"}
AVAILABLE = (ROOT / "erpnext" / "erpnext").is_dir() and (ROOT / "frappe" / "frappe").is_dir()


def table_columns() -> dict[str, list[str]]:
    tables: dict[str, list[str]] = {}
    for base in (ROOT / "frappe" / "frappe", ROOT / "erpnext" / "erpnext", ROOT / "nexus_pharmacy" / "nexus_pharmacy"):
        for path in base.glob("**/doctype/*/*.json"):
            if path.stem != path.parent.name:
                continue
            d = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(d, dict) and d.get("doctype") == "DocType":
                tables[d["name"]] = [*STANDARD, *(f["fieldname"] for f in d["fields"] if f["fieldtype"] not in NO_COLUMN and f.get("fieldname"))]
    spec = importlib.util.spec_from_file_location("cf", Path(__file__).parents[1] / "setup" / "custom_fields.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for doctype, fields in module.CUSTOM_FIELDS.items():
        tables[doctype] += [f["fieldname"] for f in fields if f["fieldtype"] not in NO_COLUMN]
    return tables


class Db:
    def __init__(self):
        self.tables = table_columns()
        self.con = sqlite3.connect(":memory:")
        self.con.row_factory = sqlite3.Row
        day = lambda v: date.fromisoformat(str(v)[:10])
        self.con.create_function("DATEDIFF", 2, lambda a, b: None if a is None or b is None else (day(a) - day(b)).days)
        self.con.create_function("HOUR", 1, lambda v: None if v is None else int(str(v).split(":")[0]))
        self.con.create_function("CURDATE", 0, lambda: date.today().isoformat())
        self.con.create_function("CONCAT", -1, lambda *a: None if None in a else "".join(map(str, a)))
        for name, columns in self.tables.items():
            cols = ", ".join(f"`{c}`" for c in dict.fromkeys(columns))
            self.con.execute(f"CREATE TABLE `tab{name}` ({cols})")

    def add(self, doctype: str, **values):
        values = {"docstatus": 0, **values}
        unknown = set(values) - set(self.tables[doctype])
        assert not unknown, f"{doctype} has no {unknown}"
        self.con.execute(f"INSERT INTO `tab{doctype}` ({', '.join(f'`{k}`' for k in values)}) VALUES ({', '.join('?' * len(values))})", list(values.values()))

    def sql(self, query: str, params=None, as_dict=False):
        named = {}
        for key, value in (params or {}).items():
            if isinstance(value, (list, tuple)):
                names = [f"{key}_{n}" for n in range(len(value))]
                query = query.replace(f"%({key})s", f"({', '.join(':' + n for n in names)})")
                named.update(zip(names, value))
            else:
                named[key] = str(value) if isinstance(value, date) else value
        query = re.sub(r"%\((\w+)\)s", r":\1", query).replace("%%", "%")
        rows = self.con.execute(query, named).fetchall()
        return [dict(r) for r in rows] if as_dict else [tuple(r) for r in rows]
