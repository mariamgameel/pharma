"""Bilingual Arabic/English Prescription Dispensing Label Generator (RX-04)."""

from __future__ import annotations

import html


def render_rx_label_html(
    pharmacy_name: str,
    patient_name: str,
    drug_name_ar: str,
    drug_name_en: str,
    dose_ar: str,
    dose_en: str,
    warnings: str = "",
    dispensed_date: str = "",
    pharmacist: str = "",
) -> str:
    """Render a compact 50x30mm / 58mm printable bilingual prescription label (AR/EN)."""
    return f"""<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8" />
<style>
  body {{ font-family: Tahoma, Arial, sans-serif; margin: 0; padding: 6px; width: 220px; font-size: 11px; }}
  .hdr {{ font-weight: bold; border-bottom: 1px solid #000; padding-bottom: 3px; margin-bottom: 4px; }}
  .drug {{ font-size: 12px; font-weight: bold; margin: 4px 0; }}
  .dose {{ background: #f3f4f6; padding: 4px; border-radius: 3px; margin: 4px 0; }}
  .warn {{ font-weight: bold; border-top: 1px dashed #000; padding-top: 3px; margin-top: 4px; }}
  .meta {{ font-size: 9px; color: #333; margin-top: 4px; }}
</style>
</head>
<body>
  <div class="hdr">{html.escape(pharmacy_name)}</div>
  <div><strong>المريض / Patient:</strong> {html.escape(patient_name)}</div>
  <div class="drug">{html.escape(drug_name_ar)}<br/><span dir="ltr">{html.escape(drug_name_en)}</span></div>
  <div class="dose">
    <div>{html.escape(dose_ar)}</div>
    <div dir="ltr">{html.escape(dose_en)}</div>
  </div>
  {f'<div class="warn">⚠ {html.escape(warnings)}</div>' if warnings else ''}
  <div class="meta" dir="ltr">{html.escape(dispensed_date)} | RPh: {html.escape(pharmacist)}</div>
</body>
</html>"""


def render_rx_label_zpl(
    pharmacy_name: str,
    patient_name: str,
    drug_name_en: str,
    dose_en: str,
    warnings: str = "",
    dispensed_date: str = "",
) -> str:
    """Generate Zebra ZPL command payload for thermal label printers (RX-04)."""
    # ^ and ~ start printer commands; line breaks could start one too.
    safe = lambda s: " ".join((s or "").replace("^", " ").replace("~", " ").split())[:48]
    return "\n".join(
        [
            "^XA",
            "^PW400",
            "^LL240",
            f"^FO15,12^A0N,22,22^FD{safe(pharmacy_name)}^FS",
            f"^FO15,42^A0N,20,20^FDPatient: {safe(patient_name)}^FS",
            f"^FO15,72^A0N,24,24^FD{safe(drug_name_en)}^FS",
            f"^FO15,108^A0N,20,20^FDDose: {safe(dose_en)}^FS",
            f"^FO15,142^A0N,18,18^FDWarn: {safe(warnings)}^FS",
            f"^FO15,180^A0N,16,16^FDDate: {safe(dispensed_date)}^FS",
            "^XZ",
        ]
    )


def get_prescription_labels(prescription_name: str) -> list[dict]:
    """Return printable HTML & ZPL labels for every drug on a Prescription (RX-04, ROLE-03)."""
    import frappe
    from nexus_pharmacy.api.security import acting_user, assert_company_access, assert_phi_access

    assert_phi_access()
    rx = frappe.get_doc("Prescription", prescription_name)
    assert_company_access(str(rx.get("company") or ""))
    pharmacy_name = str(rx.get("company") or "")
    patient_label = str(rx.get("patient_name") or rx.get("patient") or "")
    rx_date = str(rx.get("prescription_date") or "")
    rx_items = rx.get("items") or []
    labels = []
    for row in rx_items:
        item = frappe.db.get_value(
            "Item",
            row.item_code,
            ["brand_name_ar", "brand_name_en", "item_name"],
            as_dict=True,
        ) or {}
        drug_ar = str(item.get("brand_name_ar") or item.get("item_name") or row.item_code) if isinstance(item, dict) else str(row.item_code)
        drug_en = str(item.get("brand_name_en") or item.get("item_name") or row.item_code) if isinstance(item, dict) else str(row.item_code)
        labels.append(
            {
                "item_code": row.item_code,
                "html": render_rx_label_html(
                    pharmacy_name=pharmacy_name,
                    patient_name=patient_label,
                    drug_name_ar=drug_ar,
                    drug_name_en=drug_en,
                    dose_ar=row.dosage_instructions_ar or "",
                    dose_en=row.dosage_instructions_en or "",
                    warnings=row.warnings or "",
                    dispensed_date=rx_date,
                    pharmacist=str(acting_user() or ""),
                ),
                "zpl": render_rx_label_zpl(
                    pharmacy_name=pharmacy_name,
                    patient_name=patient_label,
                    drug_name_en=drug_en,
                    dose_en=row.dosage_instructions_en or "",
                    warnings=row.warnings or "",
                    dispensed_date=rx_date,
                ),
            }
        )
    return labels


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        get_prescription_labels = frappe.whitelist(methods=["POST"])(get_prescription_labels)
except ImportError:
    pass
