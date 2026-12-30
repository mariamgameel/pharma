"""Egypt EDA Drug Catalog & Official Regulated Price Importer (CAT-01, CAT-04)."""

from __future__ import annotations

import csv
import io
import json
import math
from dataclasses import asdict, dataclass
from typing import Any, cast

MAX_ROWS = 20_000
MAX_COLUMNS = 200
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_SHEET_BYTES = 50 * 1024 * 1024


@dataclass
class CatalogCsvRow:
    item_code: str
    brand_name_ar: str
    brand_name_en: str
    generic_name: str
    dosage_form: str
    pack_size: str
    gtin: str
    egs_code: str
    registration_no: str
    regulated_price: float
    vat_rate: float
    is_rx_only: bool
    controlled_schedule: str
    storage_condition: str

    def to_dict(self) -> dict:
        return asdict(self)


def parse_eda_catalog_csv(csv_text: str) -> list[CatalogCsvRow]:
    """Parse an Egypt EDA-style drug catalog CSV into structured rows."""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    rows: list[CatalogCsvRow] = []
    for raw in reader:
        code = (raw.get("item_code") or raw.get("registration_no") or "").strip()
        if not code:
            continue
        rows.append(
            CatalogCsvRow(
                item_code=code,
                brand_name_ar=(raw.get("brand_name_ar") or "").strip(),
                brand_name_en=(raw.get("brand_name_en") or code).strip(),
                generic_name=(raw.get("generic_name") or "").strip(),
                dosage_form=(raw.get("dosage_form") or "Tablet").strip(),
                pack_size=(raw.get("pack_size") or "").strip(),
                gtin=(raw.get("gtin") or "").strip(),
                egs_code=(raw.get("egs_code") or "").strip(),
                registration_no=(raw.get("registration_no") or "").strip(),
                regulated_price=float(raw.get("regulated_price") or 0),
                vat_rate=float(raw.get("vat_rate") or 0),
                is_rx_only=str(raw.get("is_rx_only", "0")).strip().lower() in ("1", "true", "yes", "rx"),
                controlled_schedule=(raw.get("controlled_schedule") or "None").strip(),
                storage_condition=(raw.get("storage_condition") or "Room Temperature (15-25C)").strip(),
            )
        )
    return rows


def compute_price_diff(
    incoming_rows: list[CatalogCsvRow],
    existing_prices: dict[str, float],
) -> list[dict]:
    """Preview official regulated price changes before applying (CAT-04)."""
    diffs: list[dict] = []
    for row in incoming_rows:
        old_price = existing_prices.get(row.item_code)
        if old_price is None:
            diffs.append(
                {
                    "item_code": row.item_code,
                    "brand_name_en": row.brand_name_en,
                    "action": "new_item",
                    "old_price": 0.0,
                    "new_price": row.regulated_price,
                    "change_pct": 0.0,
                }
            )
        elif abs(old_price - row.regulated_price) > 0.01:
            pct = round(((row.regulated_price - old_price) / old_price) * 100, 2) if old_price > 0 else 100.0
            diffs.append(
                {
                    "item_code": row.item_code,
                    "brand_name_en": row.brand_name_en,
                    "action": "price_update",
                    "old_price": old_price,
                    "new_price": row.regulated_price,
                    "change_pct": pct,
                }
            )
    return diffs


def row_problem(row: dict) -> str | None:
    """Why a row can't be applied, or None."""
    code = str(row.get("item_code") or "").strip()
    try:
        price, vat = float(row.get("regulated_price") or 0), float(row.get("vat_rate") or 0)
    except (TypeError, ValueError):
        return f"{code or '(no code)'}: the price is not a number."
    if not code or len(code) > 140:
        return "A row has no item code."
    if not math.isfinite(price) or not 0 < price < 10_000_000:
        return f"{code}: the price must be above 0."
    if not math.isfinite(vat) or not 0 <= vat <= 100:
        return f"{code}: the VAT rate must be between 0 and 100."
    return None


def apply_price_update_batch(batch_name: str, price_list: str = "Standard Selling") -> dict:
    """Apply a previewed official price import batch and log Drug Price History (CAT-04)."""
    import frappe
    from nexus_pharmacy.api.security import MANAGEMENT_ROLES, assert_company_access, require_role

    require_role(MANAGEMENT_ROLES)
    assert_company_access(str(frappe.db.get_value("Price Update Import Batch", batch_name, "company") or ""))
    return _apply_price_update_batch(batch_name, price_list)


def _apply_price_update_batch(batch_name: str, price_list: str = "Standard Selling") -> dict:
    """The caller has checked who approved it."""
    import frappe
    from frappe.utils import flt, now_datetime
    from nexus_pharmacy.api.security import log_audit_event

    # Locked, so pressing the button twice doesn't apply it twice.
    batch = frappe.get_doc("Price Update Import Batch", batch_name, for_update=True)
    if batch.get("status") == "Applied":
        frappe.throw("This price update batch has already been applied.")
    if not frappe.db.get_value("Price List", price_list, "selling"):
        frappe.throw(f"{price_list} is not a selling price list.")

    payload = json.loads(str(batch.get("preview_json") or "{}"))
    rows = payload.get("rows", [])
    if not rows:
        frappe.throw("This batch has no rows to apply.")
    problems = [p for p in map(row_problem, rows) if p]
    if problems:
        frappe.throw("Nothing was changed. " + " ".join(problems[:5]))
    updated = 0
    created = 0

    for row in rows:
        code = row["item_code"]
        new_price = float(row["regulated_price"] or 0)
        if not frappe.db.exists("Item", code):
            item_doc = frappe.get_doc(
                {
                    "doctype": "Item",
                    "item_code": code,
                    "item_name": row["brand_name_en"],
                    "item_group": "Pharmaceuticals",
                    "stock_uom": "Nos",
                    "is_stock_item": 1,
                    "has_batch_no": 1,
                    "has_expiry_date": 1,
                    "brand_name_ar": row["brand_name_ar"],
                    "brand_name_en": row["brand_name_en"],
                    "generic_scientific_name": row["generic_name"],
                    "dosage_form": row["dosage_form"],
                    "pack_size_description": row["pack_size"],
                    "drug_registration_no": row["registration_no"],
                    "egs_gs1_item_code": row["egs_code"],
                    "regulated_public_price": new_price,
                    "is_rx_only": 1 if row["is_rx_only"] else 0,
                    "controlled_drug_schedule": row["controlled_schedule"],
                    "storage_condition": row["storage_condition"],
                    "barcodes": [{"barcode": row["gtin"]}] if row.get("gtin") else [],
                }
            )
            item_doc.insert(ignore_permissions=True)
            created += 1
        else:
            raw_old = frappe.db.get_value("Item", code, "regulated_public_price")
            old_price = flt(raw_old) if isinstance(raw_old, (int, float, str)) else 0.0
            if abs(old_price - new_price) > 0.01:
                frappe.db.set_value("Item", code, {"regulated_public_price": new_price, "standard_rate": new_price})
                pct = round(((new_price - old_price) / old_price) * 100, 2) if old_price > 0 else 100.0
                frappe.get_doc(
                    {
                        "doctype": "Drug Price History",
                        "item_code": code,
                        "old_price": old_price,
                        "new_price": new_price,
                        "change_pct": pct,
                        "source_batch": batch.name,
                        "changed_by": frappe.session.user,
                    }
                ).insert(ignore_permissions=True)
                updated += 1

        # Official prices are per pack; the price list holds the price of one stock unit (a strip).
        item_values: Any = frappe.db.get_value("Item", code, cast(Any, ["stock_uom", "units_per_pack"]), as_dict=True)
        if not isinstance(item_values, dict):
            # get_value() returns None when the Item row isn't found
            continue
        stock_uom = item_values.get("stock_uom")
        per_pack = max(1, int(flt(item_values.get("units_per_pack") or 1)))
        unit_price = new_price / per_pack
        existing_ip = frappe.db.get_value(
            "Item Price",
            {"item_code": code, "price_list": price_list, "uom": stock_uom, "customer": ["is", "not set"], "batch_no": ["is", "not set"]},
            "name",
            order_by="valid_from desc",
        )
        if existing_ip:
            frappe.db.set_value("Item Price", str(existing_ip), "price_list_rate", unit_price)
        elif new_price > 0:
            frappe.get_doc(
                {
                    "doctype": "Item Price",
                    "item_code": code,
                    "price_list": price_list,
                    "selling": 1,
                    "price_list_rate": unit_price,
                }
            ).insert(ignore_permissions=True)

    frappe.db.set_value(
        "Price Update Import Batch",
        batch.name or "",
        {"status": "Applied", "applied_at": now_datetime()},
    )
    log_audit_event(
        action="price_update_batch_applied",
        reference_doctype="Price Update Import Batch",
        reference_name=batch.name or "",
        after_data={"created": created, "updated": updated},
    )
    return {"batch": batch.name, "created": created, "updated": updated}


def extract_xlsx_rows(xlsx_bytes: bytes) -> list[list[str]]:
    """Dependency-free XLSX worksheet reader using stdlib zipfile + XML (CAT-06)."""
    import xml.etree.ElementTree as ET
    import zipfile

    with zipfile.ZipFile(io.BytesIO(xlsx_bytes)) as zf:

        def read_xml(name: str):
            with zf.open(name) as f:
                data = f.read(MAX_SHEET_BYTES + 1)  # counted while unpacking: the size in the file can lie
            if len(data) > MAX_SHEET_BYTES:
                raise ValueError("The spreadsheet is too large.")
            plain = data.replace(b"\0", b"").upper()  # also finds it in UTF-16
            if b"<!DOCTYPE" in plain or b"<!ENTITY" in plain:
                raise ValueError("The spreadsheet contains something that isn't allowed.")
            return ET.fromstring(data)

        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            ss_root = read_xml("xl/sharedStrings.xml")
            for si in ss_root.iter():
                if si.tag.endswith("}si") or si.tag == "si":
                    shared_strings.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t") or t.tag == "t"))

        sheet_name = next((n for n in sorted(zf.namelist()) if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")), None)
        if not sheet_name:
            return []
        ws_root = read_xml(sheet_name)
        rows: list[list[str]] = []
        for row_el in ws_root.iter():
            if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                continue
            vals: list[str] = []
            for cell in row_el:
                if not (cell.tag.endswith("}c") or cell.tag == "c"):
                    continue
                # Excel leaves empty cells out, so the column comes from the cell's address ("C5").
                column = 0
                for ch in cell.attrib.get("r", ""):
                    if not ch.isalpha():
                        break
                    column = column * 26 + ord(ch.upper()) - 64
                if column > MAX_COLUMNS:
                    continue
                vals.extend([""] * (column - 1 - len(vals)))
                ctype = cell.attrib.get("t", "")
                val = ""
                for child in cell:
                    if child.tag.endswith("}v") or child.tag == "v":
                        raw = child.text or ""
                        val = shared_strings[int(raw)] if ctype == "s" and raw.isdigit() and int(raw) < len(shared_strings) else raw
                    elif child.tag.endswith("}is") or child.tag == "is":
                        val = "".join(t.text or "" for t in child.iter() if t.tag.endswith("}t") or t.tag == "t")
                vals.append(val.strip())
            if any(vals):
                rows.append(vals)
        return rows


def parse_mapped_catalog_rows(
    raw_rows: list[dict[str, str]],
    column_mapping: dict[str, str] | None = None,
) -> list[CatalogCsvRow]:
    """Map arbitrary Excel/CSV column headers to CAT-02 CatalogCsvRow fields (CAT-06)."""
    mapping = {k.strip().lower(): v.strip() for k, v in (column_mapping or {}).items() if v}
    out: list[CatalogCsvRow] = []
    for raw in raw_rows:
        norm: dict[str, str] = {}
        for k, v in raw.items():
            kl = (k or "").strip().lower()
            target = mapping.get(kl, kl)
            norm[target] = (v or "").strip()
        code = norm.get("item_code") or norm.get("registration_no") or ""
        if not code:
            continue
        out.append(
            CatalogCsvRow(
                item_code=code,
                brand_name_ar=norm.get("brand_name_ar", ""),
                brand_name_en=norm.get("brand_name_en", "") or code,
                generic_name=norm.get("generic_name", ""),
                dosage_form=norm.get("dosage_form", "") or "Tablet",
                pack_size=norm.get("pack_size", ""),
                gtin=norm.get("gtin", ""),
                egs_code=norm.get("egs_code", ""),
                registration_no=norm.get("registration_no", ""),
                regulated_price=float(norm.get("regulated_price") or 0),
                vat_rate=float(norm.get("vat_rate") or 0),
                # Not stated counts as prescription-only: selling it freely by mistake is the worse error.
                is_rx_only=(norm.get("is_rx_only") or "1").lower() in ("1", "true", "yes", "rx"),
                controlled_schedule=norm.get("controlled_schedule", "") or "None",
                storage_condition=norm.get("storage_condition", "") or "Room Temperature (15-25C)",
            )
        )
    return out


def preview_mapped_catalog_import(
    file_b64: str,
    filename: str,
    column_mapping_json: str | dict | None = None,
) -> dict:
    """Parse an uploaded .csv or .xlsx catalog file with custom column mapping and return preview diffs (CAT-06)."""
    import base64
    import xml.etree.ElementTree as ET
    import zipfile

    import frappe
    from nexus_pharmacy.api.security import MANAGEMENT_ROLES, require_role

    require_role(MANAGEMENT_ROLES)
    if len(file_b64 or "") > MAX_UPLOAD_BYTES * 4 // 3 + 4:
        frappe.throw(f"The file is larger than {MAX_UPLOAD_BYTES // 1024 // 1024} MB.")
    headers: list[str] = []
    parsed: list[CatalogCsvRow] = []
    try:
        raw_bytes = base64.b64decode(file_b64, validate=True)
        if filename.lower().endswith(".xlsx"):
            grid = extract_xlsx_rows(raw_bytes)
            headers = grid[0] if grid else []
            raw_dicts = [dict(zip(headers, r)) for r in grid[1:]]
        else:
            reader = csv.DictReader(io.StringIO(raw_bytes.decode("utf-8-sig", errors="replace")))
            headers = list(reader.fieldnames or [])
            raw_dicts = [{k: v for k, v in r.items() if isinstance(k, str)} for r in reader]
        if len(raw_dicts) > MAX_ROWS:
            raise ValueError(f"The file has more than {MAX_ROWS} rows. Split it up.")
        col_map = json.loads(column_mapping_json) if isinstance(column_mapping_json, str) else (column_mapping_json or {})
        parsed = parse_mapped_catalog_rows(raw_dicts, col_map)
    except (ValueError, KeyError, zipfile.BadZipFile, ET.ParseError, csv.Error) as exc:
        frappe.throw(f"The file can't be read: {str(exc)[:200]}")
    return {
        "problems": [p for p in (row_problem(r.to_dict()) for r in parsed) if p][:20],
        "headers": headers,
        "row_count": len(parsed),
        "rows": [r.to_dict() for r in parsed],
    }


def commit_mapped_catalog_import(
    company: str,
    rows_json: str | list[dict],
    source_label: str = "Bulk Mapped Import",
) -> dict:
    """Create and apply a Price Update Import Batch from mapped Excel/CSV preview rows (CAT-06)."""
    import frappe
    from nexus_pharmacy.api.security import MANAGEMENT_ROLES, assert_company_access, require_role

    require_role(MANAGEMENT_ROLES)
    assert_company_access(company)
    rows = json.loads(rows_json) if isinstance(rows_json, str) else list(rows_json or [])
    if not rows or len(rows) > MAX_ROWS:
        frappe.throw(f"An import needs between 1 and {MAX_ROWS} rows.")
    problems = [p for p in map(row_problem, rows) if p]
    if problems:
        frappe.throw("Nothing was imported. " + " ".join(problems[:5]))
    clean = [
        r.to_dict()
        for r in parse_mapped_catalog_rows([{k: "" if v is None else str(v) for k, v in row.items()} for row in rows])
    ]
    batch = frappe.get_doc(
        {
            "doctype": "Price Update Import Batch",
            "company": company,
            "source_name": source_label[:140],
            "status": "Previewed",
            "total_rows": len(clean),
            "preview_json": json.dumps({"rows": clean}, ensure_ascii=False),
        }
    )
    batch.insert(ignore_permissions=True)
    return _apply_price_update_batch(batch.name or "")


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        apply_price_update_batch = frappe.whitelist(methods=["POST"])(apply_price_update_batch)
        preview_mapped_catalog_import = frappe.whitelist(methods=["POST"])(preview_mapped_catalog_import)
        commit_mapped_catalog_import = frappe.whitelist(methods=["POST"])(commit_mapped_catalog_import)
except ImportError:
    pass

