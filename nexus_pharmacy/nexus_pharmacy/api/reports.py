"""The report centre (REP-01..06): every report as data on screen, CSV, Excel or PDF, now or on a schedule."""

from __future__ import annotations

import base64
import csv
import io
from datetime import date, timedelta
from html import escape
from typing import Any

from nexus_pharmacy.api.security import (
    ACCOUNTING_ROLES,
    CLAIM_ROLES,
    MANAGEMENT_ROLES,
    PHARMACIST_ROLES,
    STOCK_ROLES,
    as_bool,
    assert_branch,
    assert_company_access,
    log_audit_event,
    require_role,
    sanitize_csv_cell,
)

MAX_ROWS = 5000
STOCK_READERS = tuple(dict.fromkeys(STOCK_ROLES + ACCOUNTING_ROLES))
CLAIM_READERS = tuple(dict.fromkeys(CLAIM_ROLES + ACCOUNTING_ROLES))

# field: (type, English, Arabic, German)
COLUMNS: dict[str, tuple[str, str, str, str]] = {
    "day": ("date", "Date", "التاريخ", "Datum"),
    "hour": ("int", "Hour", "الساعة", "Stunde"),
    "branch": ("text", "Branch", "الفرع", "Filiale"),
    "cashier": ("text", "Cashier", "الكاشير", "Kassierer"),
    "item_code": ("text", "Item", "الصنف", "Artikel"),
    "item_name": ("text", "Name", "الاسم", "Name"),
    "category": ("text", "Category", "الفئة", "Kategorie"),
    "segment": ("text", "Type", "النوع", "Typ"),
    "customer": ("text", "Customer", "العميل", "Kunde"),
    "mode": ("text", "Payment", "طريقة الدفع", "Zahlart"),
    "invoice": ("text", "Document", "المستند", "Beleg"),
    "reason": ("text", "Reason", "السبب", "Grund"),
    "approver": ("text", "Approved by", "اعتمده", "Freigegeben von"),
    "status": ("text", "Status", "الحالة", "Status"),
    "batch_no": ("text", "Batch", "التشغيلة", "Charge"),
    "expiry_date": ("date", "Expiry", "الصلاحية", "Verfall"),
    "days_left": ("int", "Days left", "الأيام المتبقية", "Tage übrig"),
    "supplier": ("text", "Supplier", "المورد", "Lieferant"),
    "insurer": ("text", "Insurer", "شركة التأمين", "Versicherung"),
    "account": ("text", "Account", "الحساب", "Konto"),
    "driver": ("text", "Driver", "السائق", "Fahrer"),
    "channel": ("text", "Channel", "القناة", "Kanal"),
    "kind": ("text", "Kind", "النوع", "Art"),
    "note": ("text", "Note", "ملاحظة", "Hinweis"),
    "serial_no": ("text", "Serial", "الرقم التسلسلي", "Seriennummer"),
    "authority_id": ("text", "Authority number", "رقم الجهة", "Behördennummer"),
    "prescriber": ("text", "Prescriber", "الطبيب", "Arzt"),
    "patient": ("text", "Patient", "المريض", "Patient"),
    "from_place": ("text", "From", "من", "Von"),
    "to_place": ("text", "To", "إلى", "Nach"),
    "due_date": ("date", "Due", "الاستحقاق", "Fällig"),
    "sales": ("int", "Sales", "عدد الفواتير", "Belege"),
    "count": ("int", "Count", "العدد", "Anzahl"),
    "qty": ("number", "Quantity", "الكمية", "Menge"),
    "sold": ("number", "Sold", "المباع", "Verkauft"),
    "min_qty": ("number", "Minimum", "الحد الأدنى", "Minimum"),
    "balance": ("number", "Balance", "الرصيد", "Saldo"),
    "temperature": ("number", "°C", "°م", "°C"),
    "revenue": ("money", "Net sales", "صافي المبيعات", "Nettoumsatz"),
    "total": ("money", "Total", "الإجمالي", "Summe"),
    "vat": ("money", "VAT", "الضريبة", "USt"),
    "discount": ("money", "Discount", "الخصم", "Rabatt"),
    "average": ("money", "Average", "المتوسط", "Durchschnitt"),
    "cost": ("money", "Cost", "التكلفة", "Kosten"),
    "profit": ("money", "Gross profit", "مجمل الربح", "Rohertrag"),
    "value": ("money", "Value", "القيمة", "Wert"),
    "expected": ("money", "Expected", "المتوقع", "Erwartet"),
    "counted": ("money", "Counted", "المعدود", "Gezählt"),
    "difference": ("money", "Over / short", "زيادة / عجز", "Differenz"),
    "outstanding": ("money", "Outstanding", "المستحق", "Offen"),
    "d30": ("money", "0-30 days", "0-30 يوم", "0-30 Tage"),
    "d60": ("money", "31-60 days", "31-60 يوم", "31-60 Tage"),
    "d90": ("money", "61-90 days", "61-90 يوم", "61-90 Tage"),
    "d90_plus": ("money", "Over 90 days", "أكثر من 90 يوم", "Über 90 Tage"),
    "old_price": ("money", "Old price", "السعر القديم", "Alter Preis"),
    "new_price": ("money", "New price", "السعر الجديد", "Neuer Preis"),
    "margin": ("percent", "Margin %", "الهامش %", "Marge %"),
    "rejection": ("percent", "Rejected %", "نسبة الرفض %", "Abgelehnt %"),
    "change": ("percent", "Change %", "التغير %", "Änderung %"),
}

BRANCH = "COALESCE(NULLIF(pi.branch_warehouse, ''), pi.set_warehouse, '')"
SALE = f"""pi.docstatus = 1 AND pi.company = %(company)s AND pi.posting_date BETWEEN %(from_date)s AND %(to_date)s
    AND (%(branch)s IS NULL OR {BRANCH} = %(branch)s)"""
LINES = "`tabPOS Invoice Item` pii JOIN `tabPOS Invoice` pi ON pi.name = pii.parent JOIN `tabItem` i ON i.name = pii.item_code"
NAME = "COALESCE(NULLIF(i.brand_name_en, ''), i.item_name)"
SEGMENT = "CASE WHEN i.is_rx_only = 1 THEN 'Prescription' WHEN i.dosage_form IN ('Cosmetic', 'Device') THEN i.dosage_form ELSE 'OTC' END"
# What each batch was received at. ERPNext v15 keeps batch movements in bundles.
BATCH_COST = """LEFT JOIN (
    SELECT sbe.batch_no, SUM(sbe.qty * sbe.incoming_rate) / SUM(sbe.qty) AS unit_cost
    FROM `tabSerial and Batch Entry` sbe JOIN `tabSerial and Batch Bundle` sbb ON sbb.name = sbe.parent
    WHERE sbb.docstatus = 1 AND sbb.is_cancelled = 0 AND sbb.type_of_transaction = 'Inward' AND sbe.qty > 0
      AND sbb.voucher_type != 'POS Invoice'
    GROUP BY sbe.batch_no
) bc ON bc.batch_no = pii.batch_no"""
COST = "SUM(pii.stock_qty * COALESCE(bc.unit_cost, NULLIF(i.valuation_rate, 0), 0))"
PROFIT = f"""ROUND(SUM(pii.base_net_amount), 2) AS revenue, ROUND({COST}, 2) AS cost, ROUND(SUM(pii.base_net_amount) - {COST}, 2) AS profit,
    ROUND(100 * (SUM(pii.base_net_amount) - {COST}) / NULLIF(SUM(pii.base_net_amount), 0), 1) AS margin"""
# What is on the shelf per batch and place.
BATCH_STOCK = """(
    SELECT sbe.batch_no, sbe.warehouse, SUM(sbe.qty) AS qty, SUM(sbe.stock_value_difference) AS value
    FROM `tabSerial and Batch Entry` sbe JOIN `tabSerial and Batch Bundle` sbb ON sbb.name = sbe.parent
    WHERE sbb.docstatus = 1 AND sbb.is_cancelled = 0 AND sbb.company = %(company)s AND sbb.voucher_type != 'POS Invoice'
      AND (%(branch)s IS NULL OR sbe.warehouse = %(branch)s)
    GROUP BY sbe.batch_no, sbe.warehouse HAVING SUM(sbe.qty) > 0
) s JOIN `tabBatch` b ON b.name = s.batch_no JOIN `tabItem` i ON i.name = b.item"""
PLACE = "w.company = %(company)s AND (%(branch)s IS NULL OR w.name = %(branch)s)"
MOVES = """`tabStock Entry Detail` d JOIN `tabStock Entry` se ON se.name = d.parent JOIN `tabItem` i ON i.name = d.item_code
    WHERE se.docstatus = 1 AND se.company = %(company)s AND se.posting_date BETWEEN %(from_date)s AND %(to_date)s
      AND (%(branch)s IS NULL OR d.s_warehouse = %(branch)s OR d.t_warehouse = %(branch)s)"""


def _ageing(amount: str, day: str) -> str:
    age = f"DATEDIFF(%(today)s, {day})"
    return f"""ROUND(SUM(CASE WHEN {age} <= 30 THEN {amount} ELSE 0 END), 2) AS d30,
        ROUND(SUM(CASE WHEN {age} BETWEEN 31 AND 60 THEN {amount} ELSE 0 END), 2) AS d60,
        ROUND(SUM(CASE WHEN {age} BETWEEN 61 AND 90 THEN {amount} ELSE 0 END), 2) AS d90,
        ROUND(SUM(CASE WHEN {age} > 90 THEN {amount} ELSE 0 END), 2) AS d90_plus, ROUND(SUM({amount}), 2) AS total"""


def _sales_by(key: str, joins: str = "") -> str:
    return f"""SELECT {key}, COUNT(*) AS sales, ROUND(SUM(pi.base_net_total), 2) AS revenue,
        ROUND(SUM(pi.base_total_taxes_and_charges), 2) AS vat, ROUND(SUM(pi.base_grand_total), 2) AS total,
        ROUND(AVG(pi.base_grand_total), 2) AS average
        FROM `tabPOS Invoice` pi {joins} WHERE {SALE}"""


def _report(group: str, en: str, ar: str, de: str, columns: str, roles: tuple[str, ...], sql: str, health: bool = False) -> dict:
    return {"group": group, "title": {"en": en, "ar": ar, "de": de}, "columns": columns.split(), "roles": roles, "sql": sql, "health": health}


REPORTS: dict[str, dict] = {
    # Sales (REP-01)
    "sales_by_day": _report("sales", "Sales by day", "المبيعات باليوم", "Umsatz nach Tag", "day sales revenue vat total average", ACCOUNTING_ROLES,
        f"{_sales_by('pi.posting_date AS day')} GROUP BY pi.posting_date ORDER BY day"),
    "sales_by_hour": _report("sales", "Sales by hour", "المبيعات بالساعة", "Umsatz nach Stunde", "hour sales revenue total average", ACCOUNTING_ROLES,
        f"{_sales_by('HOUR(pi.posting_time) AS hour')} GROUP BY HOUR(pi.posting_time) ORDER BY hour"),
    "sales_by_branch": _report("sales", "Sales by branch", "المبيعات بالفرع", "Umsatz nach Filiale", "branch sales revenue vat total average", ACCOUNTING_ROLES,
        f"{_sales_by(f'{BRANCH} AS branch')} GROUP BY {BRANCH} ORDER BY total DESC"),
    "sales_by_cashier": _report("sales", "Sales by cashier", "المبيعات بالكاشير", "Umsatz nach Kassierer", "cashier sales revenue total average", ACCOUNTING_ROLES,
        f"""{_sales_by("COALESCE(NULLIF(pi.till_cashier, ''), pi.owner) AS cashier")}
        GROUP BY COALESCE(NULLIF(pi.till_cashier, ''), pi.owner) ORDER BY total DESC"""),
    "sales_by_item": _report("sales", "Sales by item", "المبيعات بالصنف", "Umsatz nach Artikel", "item_code item_name category qty revenue", ACCOUNTING_ROLES,
        f"""SELECT pii.item_code, {NAME} AS item_name, i.item_group AS category, ROUND(SUM(pii.stock_qty), 2) AS qty,
        ROUND(SUM(pii.base_net_amount), 2) AS revenue FROM {LINES} WHERE {SALE}
        GROUP BY pii.item_code, {NAME}, i.item_group ORDER BY revenue DESC"""),
    "sales_by_category": _report("sales", "Sales by category", "المبيعات بالفئة", "Umsatz nach Kategorie", "category segment qty revenue", ACCOUNTING_ROLES,
        f"""SELECT i.item_group AS category, {SEGMENT} AS segment, ROUND(SUM(pii.stock_qty), 2) AS qty,
        ROUND(SUM(pii.base_net_amount), 2) AS revenue FROM {LINES} WHERE {SALE} GROUP BY i.item_group, {SEGMENT} ORDER BY revenue DESC"""),
    "sales_by_payment": _report("sales", "Sales by payment method", "المبيعات بطريقة الدفع", "Umsatz nach Zahlart", "mode sales total", ACCOUNTING_ROLES,
        f"""SELECT p.mode_of_payment AS mode, COUNT(DISTINCT pi.name) AS sales, ROUND(SUM(p.base_amount), 2) AS total
        FROM `tabSales Invoice Payment` p JOIN `tabPOS Invoice` pi ON pi.name = p.parent AND p.parenttype = 'POS Invoice'
        WHERE {SALE} GROUP BY p.mode_of_payment ORDER BY total DESC"""),
    "sales_by_customer": _report("sales", "Sales by customer", "المبيعات بالعميل", "Umsatz nach Kunde", "customer sales total average", MANAGEMENT_ROLES,
        f"{_sales_by('pi.customer AS customer')} GROUP BY pi.customer ORDER BY total DESC"),
    "returns": _report("sales", "Returns", "المرتجعات", "Retouren", "day invoice branch reason approver total", ACCOUNTING_ROLES,
        f"""SELECT pi.posting_date AS day, pi.name AS invoice, {BRANCH} AS branch, pi.return_reason AS reason,
        pi.approved_by_pin_user AS approver, pi.base_grand_total AS total FROM `tabPOS Invoice` pi WHERE {SALE} AND pi.is_return = 1 ORDER BY day DESC"""),
    "voids": _report("sales", "Voided sales", "الفواتير الملغاة", "Stornierte Belege", "day invoice reason approver total", MANAGEMENT_ROLES,
        f"""SELECT pi.posting_date AS day, pi.name AS invoice, pi.return_reason AS reason, pi.approved_by_pin_user AS approver,
        pi.base_grand_total AS total FROM `tabPOS Invoice` pi WHERE {SALE.replace('docstatus = 1', 'docstatus = 2')} ORDER BY day DESC"""),
    "discounts": _report("sales", "Discounts given", "الخصومات", "Rabatte", "day invoice cashier approver discount total", ACCOUNTING_ROLES,
        f"""SELECT pi.posting_date AS day, pi.name AS invoice, COALESCE(NULLIF(pi.till_cashier, ''), pi.owner) AS cashier,
        pi.approved_by_pin_user AS approver, ROUND(SUM((pii.price_list_rate - pii.rate) * pii.qty) + MAX(pi.base_discount_amount), 2) AS discount,
        pi.base_grand_total AS total FROM {LINES} WHERE {SALE} AND pi.is_return = 0
        GROUP BY pi.name, pi.posting_date, pi.till_cashier, pi.owner, pi.approved_by_pin_user, pi.base_grand_total
        HAVING SUM((pii.price_list_rate - pii.rate) * pii.qty) + MAX(pi.base_discount_amount) > 0.01 ORDER BY discount DESC"""),
    # Profit (REP-02)
    "profit_by_item": _report("profit", "Profit by item", "الربح بالصنف", "Rohertrag nach Artikel", "item_code item_name qty revenue cost profit margin", ACCOUNTING_ROLES,
        f"""SELECT pii.item_code, {NAME} AS item_name, ROUND(SUM(pii.stock_qty), 2) AS qty, {PROFIT} FROM {LINES} {BATCH_COST}
        WHERE {SALE} GROUP BY pii.item_code, {NAME} ORDER BY profit DESC"""),
    "profit_by_category": _report("profit", "Profit by category", "الربح بالفئة", "Rohertrag nach Kategorie", "category revenue cost profit margin", ACCOUNTING_ROLES,
        f"SELECT i.item_group AS category, {PROFIT} FROM {LINES} {BATCH_COST} WHERE {SALE} GROUP BY i.item_group ORDER BY profit DESC"),
    "profit_by_branch": _report("profit", "Profit by branch", "الربح بالفرع", "Rohertrag nach Filiale", "branch revenue cost profit margin", ACCOUNTING_ROLES,
        f"SELECT {BRANCH} AS branch, {PROFIT} FROM {LINES} {BATCH_COST} WHERE {SALE} GROUP BY {BRANCH} ORDER BY profit DESC"),
    # Stock (REP-03)
    "stock_value": _report("stock", "Stock value", "قيمة المخزون", "Lagerwert", "item_code item_name branch qty value", STOCK_READERS,
        f"""SELECT bin.item_code, {NAME} AS item_name, w.name AS branch, bin.actual_qty AS qty, ROUND(bin.stock_value, 2) AS value
        FROM `tabBin` bin JOIN `tabItem` i ON i.name = bin.item_code JOIN `tabWarehouse` w ON w.name = bin.warehouse
        WHERE {PLACE} AND bin.actual_qty != 0 ORDER BY value DESC"""),
    "batch_expiry": _report("stock", "Batches and expiry", "التشغيلات والصلاحية", "Chargen und Verfall", "item_code item_name batch_no branch expiry_date days_left qty value", STOCK_READERS,
        f"""SELECT b.item AS item_code, {NAME} AS item_name, s.batch_no, s.warehouse AS branch, b.expiry_date,
        DATEDIFF(b.expiry_date, %(today)s) AS days_left, s.qty, ROUND(s.value, 2) AS value FROM {BATCH_STOCK}
        WHERE b.expiry_date IS NOT NULL AND DATEDIFF(b.expiry_date, %(today)s) <= 180 ORDER BY b.expiry_date"""),
    "expiry_losses": _report("stock", "Expiry and damage losses", "خسائر انتهاء الصلاحية والتلف", "Verluste durch Verfall und Bruch", "day item_code item_name batch_no reason qty value", STOCK_READERS,
        f"""SELECT se.posting_date AS day, d.item_code, {NAME} AS item_name, d.batch_no, se.adjustment_reason_code AS reason,
        d.transfer_qty AS qty, ROUND(d.amount, 2) AS value FROM {MOVES} AND se.purpose = 'Material Issue'
        AND se.adjustment_reason_code IN ('Expiry', 'Damage', 'Quarantine Disposal') ORDER BY day DESC"""),
    "slow_movers": _report("stock", "Slow and dead stock", "الأصناف الراكدة", "Ladenhüter", "item_code item_name qty sold value", STOCK_READERS,
        f"""SELECT bin.item_code, {NAME} AS item_name, SUM(bin.actual_qty) AS qty, COALESCE(MAX(sale.sold), 0) AS sold, ROUND(SUM(bin.stock_value), 2) AS value
        FROM `tabBin` bin JOIN `tabItem` i ON i.name = bin.item_code JOIN `tabWarehouse` w ON w.name = bin.warehouse
        LEFT JOIN (SELECT pii.item_code, SUM(pii.stock_qty) AS sold FROM `tabPOS Invoice Item` pii JOIN `tabPOS Invoice` pi ON pi.name = pii.parent
            WHERE {SALE} GROUP BY pii.item_code) sale ON sale.item_code = bin.item_code
        WHERE {PLACE} AND bin.actual_qty > 0 GROUP BY bin.item_code, {NAME}
        HAVING COALESCE(MAX(sale.sold), 0) < SUM(bin.actual_qty) * 0.25 ORDER BY sold, value DESC"""),
    "low_stock": _report("stock", "Low and out of stock", "الأصناف الناقصة", "Niedriger Bestand", "item_code item_name branch qty min_qty", STOCK_READERS,
        f"""SELECT r.parent AS item_code, {NAME} AS item_name, w.name AS branch, COALESCE(bin.actual_qty, 0) AS qty, r.warehouse_reorder_level AS min_qty
        FROM `tabItem Reorder` r JOIN `tabItem` i ON i.name = r.parent JOIN `tabWarehouse` w ON w.name = r.warehouse
        LEFT JOIN `tabBin` bin ON bin.item_code = r.parent AND bin.warehouse = r.warehouse
        WHERE {PLACE} AND i.disabled = 0 AND COALESCE(bin.actual_qty, 0) <= r.warehouse_reorder_level ORDER BY qty"""),
    "stock_movements": _report("stock", "Stock movements", "حركة المخزون", "Lagerbewegungen", "day item_code branch kind invoice qty balance", STOCK_READERS,
        """SELECT sle.posting_date AS day, sle.item_code, sle.warehouse AS branch, sle.voucher_type AS kind, sle.voucher_no AS invoice,
        sle.actual_qty AS qty, sle.qty_after_transaction AS balance FROM `tabStock Ledger Entry` sle
        WHERE sle.company = %(company)s AND sle.is_cancelled = 0 AND sle.posting_date BETWEEN %(from_date)s AND %(to_date)s
          AND (%(branch)s IS NULL OR sle.warehouse = %(branch)s) ORDER BY sle.posting_date DESC, sle.creation DESC"""),
    "adjustments": _report("stock", "Stock adjustments and counts", "تسويات وجرد المخزون", "Korrekturen und Inventuren", "day invoice item_code item_name batch_no reason approver qty value", STOCK_READERS,
        f"""SELECT se.posting_date AS day, se.name AS invoice, d.item_code, {NAME} AS item_name, d.batch_no, se.adjustment_reason_code AS reason,
        se.approved_by_pin_user AS approver, CASE WHEN se.purpose = 'Material Issue' THEN -d.transfer_qty ELSE d.transfer_qty END AS qty,
        ROUND(CASE WHEN se.purpose = 'Material Issue' THEN -d.amount ELSE d.amount END, 2) AS value FROM {MOVES}
        AND COALESCE(se.adjustment_reason_code, '') != '' ORDER BY day DESC"""),
    "transfers": _report("stock", "Transfers between branches", "التحويلات بين الفروع", "Umlagerungen", "day invoice item_code item_name from_place to_place qty value", STOCK_READERS,
        f"""SELECT se.posting_date AS day, se.name AS invoice, d.item_code, {NAME} AS item_name, d.s_warehouse AS from_place, d.t_warehouse AS to_place,
        d.transfer_qty AS qty, ROUND(d.amount, 2) AS value FROM {MOVES} AND se.purpose = 'Material Transfer' ORDER BY day DESC"""),
    "cold_chain": _report("stock", "Fridge temperatures", "درجات حرارة الثلاجات", "Kühlschranktemperaturen", "day branch temperature status", STOCK_READERS,
        """SELECT c.recorded_at AS day, c.fridge_warehouse AS branch, c.temperature_c AS temperature, c.severity AS status
        FROM `tabCold Chain Temperature Log` c WHERE c.company = %(company)s AND DATE(c.recorded_at) BETWEEN %(from_date)s AND %(to_date)s
          AND (%(branch)s IS NULL OR c.fridge_warehouse = %(branch)s) ORDER BY c.recorded_at DESC"""),
    "price_changes": _report("stock", "Price changes", "تغييرات الأسعار", "Preisänderungen", "day item_code item_name old_price new_price change approver", STOCK_READERS,
        f"""SELECT h.effective_date AS day, h.item_code, {NAME} AS item_name, h.old_price, h.new_price, h.change_pct AS `change`, h.changed_by AS approver
        FROM `tabDrug Price History` h JOIN `tabItem` i ON i.name = h.item_code
        WHERE h.effective_date BETWEEN %(from_date)s AND %(to_date)s ORDER BY h.effective_date DESC"""),
    # Shifts (REP-04)
    "shifts": _report("shifts", "Shifts and cash over / short", "الورديات وفروق النقدية", "Schichten und Kassendifferenz", "day invoice cashier mode expected counted difference", ACCOUNTING_ROLES,
        """SELECT c.posting_date AS day, c.name AS invoice, COALESCE(NULLIF(c.till_cashier, ''), c.user) AS cashier, d.mode_of_payment AS mode,
        d.expected_amount AS expected, d.closing_amount AS counted, d.difference FROM `tabPOS Closing Entry` c
        JOIN `tabPOS Closing Entry Detail` d ON d.parent = c.name JOIN `tabPOS Profile` pr ON pr.name = c.pos_profile
        WHERE c.docstatus = 1 AND c.company = %(company)s AND c.posting_date BETWEEN %(from_date)s AND %(to_date)s
          AND (%(branch)s IS NULL OR pr.warehouse = %(branch)s) ORDER BY c.posting_date DESC, c.name"""),
    # Insurance (REP-05, INS-05)
    "insurance_ageing": _report("insurance", "Insurance owed, by age", "مستحقات التأمين بالعمر", "Offene Versicherungsforderungen", "insurer d30 d60 d90 d90_plus total", CLAIM_READERS,
        f"""SELECT k.insurer_name AS insurer, {_ageing('c.insurer_share', 'DATE(c.creation)')} FROM `tabInsurance Claim` c
        JOIN `tabInsurance Contract` k ON k.name = c.contract WHERE c.company = %(company)s AND c.status IN ('Draft', 'Submitted', 'Approved', 'Resubmitted', 'Rejected')
        GROUP BY k.insurer_name ORDER BY total DESC"""),
    "insurance_rejections": _report("insurance", "Rejected claims by insurer", "نسبة رفض المطالبات", "Ablehnungsquote", "insurer count value rejection", CLAIM_READERS,
        """SELECT k.insurer_name AS insurer, COUNT(*) AS count, ROUND(SUM(c.insurer_share), 2) AS value,
        ROUND(100.0 * SUM(CASE WHEN c.status = 'Rejected' OR c.resubmission_count > 0 THEN 1 ELSE 0 END) / COUNT(*), 1) AS rejection
        FROM `tabInsurance Claim` c JOIN `tabInsurance Contract` k ON k.name = c.contract
        WHERE c.company = %(company)s AND c.status != 'Cancelled' AND DATE(c.creation) BETWEEN %(from_date)s AND %(to_date)s
        GROUP BY k.insurer_name ORDER BY rejection DESC"""),
    "claims": _report("insurance", "Insurance claims", "مطالبات التأمين", "Versicherungsansprüche", "day invoice insurer status value reason", CLAIM_READERS,
        """SELECT DATE(c.creation) AS day, c.name AS invoice, k.insurer_name AS insurer, c.status, c.insurer_share AS value, c.rejection_reason AS reason
        FROM `tabInsurance Claim` c JOIN `tabInsurance Contract` k ON k.name = c.contract
        WHERE c.company = %(company)s AND DATE(c.creation) BETWEEN %(from_date)s AND %(to_date)s ORDER BY c.creation DESC"""),
    # Buying and money (ACC-02, ACC-03)
    "supplier_ageing": _report("money", "Owed to suppliers, by age", "مستحقات الموردين بالعمر", "Offene Verbindlichkeiten", "supplier d30 d60 d90 d90_plus total", ACCOUNTING_ROLES,
        f"""SELECT p.supplier, {_ageing('p.outstanding_amount', 'COALESCE(p.due_date, p.posting_date)')} FROM `tabPurchase Invoice` p
        WHERE p.company = %(company)s AND p.docstatus = 1 AND p.outstanding_amount != 0 GROUP BY p.supplier ORDER BY total DESC"""),
    "purchases_by_supplier": _report("money", "Purchases by supplier", "المشتريات بالمورد", "Einkauf nach Lieferant", "supplier count total outstanding", ACCOUNTING_ROLES,
        """SELECT p.supplier, COUNT(*) AS count, ROUND(SUM(p.base_grand_total), 2) AS total, ROUND(SUM(p.outstanding_amount), 2) AS outstanding
        FROM `tabPurchase Invoice` p WHERE p.company = %(company)s AND p.docstatus = 1 AND p.posting_date BETWEEN %(from_date)s AND %(to_date)s
        GROUP BY p.supplier ORDER BY total DESC"""),
    "open_purchase_orders": _report("money", "Open purchase orders", "أوامر الشراء المفتوحة", "Offene Bestellungen", "day invoice supplier due_date status total", STOCK_READERS,
        """SELECT o.transaction_date AS day, o.name AS invoice, o.supplier, o.schedule_date AS due_date, o.status, o.base_grand_total AS total
        FROM `tabPurchase Order` o WHERE o.company = %(company)s AND o.docstatus < 2 AND o.status NOT IN ('Completed', 'Closed', 'Cancelled')
        ORDER BY o.schedule_date"""),
    "customer_credit": _report("money", "Owed by customers, by age", "مديونية العملاء بالعمر", "Kundenkredite", "customer d30 d60 d90 d90_plus total", ACCOUNTING_ROLES,
        f"""SELECT x.customer, {_ageing('x.amount', 'x.day')} FROM (
            SELECT pi.customer, pi.posting_date AS day, p.base_amount AS amount FROM `tabSales Invoice Payment` p
            JOIN `tabPOS Invoice` pi ON pi.name = p.parent AND p.parenttype = 'POS Invoice'
            WHERE pi.docstatus = 1 AND pi.company = %(company)s AND p.mode_of_payment = 'Customer Credit'
            UNION ALL
            SELECT j.credit_customer AS customer, j.posting_date AS day, -j.total_credit AS amount FROM `tabJournal Entry` j
            WHERE j.docstatus = 1 AND j.company = %(company)s AND COALESCE(j.credit_customer, '') != ''
        ) x GROUP BY x.customer HAVING ABS(SUM(x.amount)) > 0.01 ORDER BY total DESC"""),
    "expenses": _report("money", "Expenses by branch", "المصروفات بالفرع", "Ausgaben nach Filiale", "day branch account note total", ACCOUNTING_ROLES,
        """SELECT g.posting_date AS day, g.cost_center AS branch, g.account, g.remarks AS note, ROUND(g.debit - g.credit, 2) AS total
        FROM `tabGL Entry` g JOIN `tabAccount` a ON a.name = g.account
        WHERE g.company = %(company)s AND g.is_cancelled = 0 AND a.root_type = 'Expense' AND g.voucher_type IN ('Journal Entry', 'Purchase Invoice')
          AND g.posting_date BETWEEN %(from_date)s AND %(to_date)s ORDER BY g.posting_date DESC"""),
    # Delivery (DEL-01..03)
    "deliveries": _report("delivery", "Delivery orders", "طلبات التوصيل", "Lieferungen", "day invoice channel driver status value", ACCOUNTING_ROLES,
        """SELECT DATE(o.creation) AS day, o.name AS invoice, o.channel, o.driver, o.status, o.cod_amount AS value FROM `tabDelivery Order` o
        WHERE o.company = %(company)s AND DATE(o.creation) BETWEEN %(from_date)s AND %(to_date)s
          AND (%(branch)s IS NULL OR o.branch_warehouse = %(branch)s) ORDER BY o.creation DESC"""),
    "driver_cash": _report("delivery", "Cash still with drivers", "نقدية لدى السائقين", "Bargeld bei Fahrern", "driver count total", ACCOUNTING_ROLES,
        """SELECT o.driver, COUNT(*) AS count, ROUND(SUM(o.cod_amount), 2) AS total FROM `tabDelivery Order` o
        WHERE o.company = %(company)s AND o.status = 'Delivered' AND o.cod_settled = 0 AND o.cod_amount > 0
          AND (%(branch)s IS NULL OR o.branch_warehouse = %(branch)s) GROUP BY o.driver ORDER BY total DESC"""),
    # Medicines and patients (RX-02, RX-03, RX-06): health data
    "prescriptions": _report("clinical", "Prescriptions", "الروشتات", "Rezepte", "day invoice patient prescriber status", PHARMACIST_ROLES,
        """SELECT p.prescription_date AS day, p.name AS invoice, p.patient_name AS patient, p.prescriber_name AS prescriber, p.status
        FROM `tabPrescription` p WHERE p.company = %(company)s AND p.prescription_date BETWEEN %(from_date)s AND %(to_date)s
        ORDER BY p.prescription_date DESC""", health=True),
    "controlled_register": _report("clinical", "Controlled drug register", "سجل الأدوية المراقبة", "Betäubungsmittelbuch", "day item_code batch_no kind qty balance patient prescriber approver invoice", PHARMACIST_ROLES,
        """SELECT r.creation AS day, r.item_code, r.batch_no, r.movement_type AS kind, r.qty_change AS qty, r.running_balance AS balance,
        r.patient_name AS patient, r.prescriber_name AS prescriber, r.pharmacist AS approver, r.voucher_no AS invoice
        FROM `tabControlled Drug Register Entry` r WHERE r.company = %(company)s AND DATE(r.creation) BETWEEN %(from_date)s AND %(to_date)s
          AND (%(branch)s IS NULL OR r.branch_warehouse = %(branch)s) ORDER BY r.creation, r.name""", health=True),
    "refills_due": _report("clinical", "Refills due", "إعادة الصرف المستحقة", "Fällige Folgeverordnungen", "customer item_code due_date", PHARMACIST_ROLES,
        """SELECT c.customer, c.item_code, c.next_refill_date AS due_date FROM `tabCustomer Chronic Profile` c
        WHERE c.next_refill_date BETWEEN %(from_date)s AND %(to_date)s AND EXISTS (SELECT 1 FROM `tabPOS Invoice` pi
            WHERE pi.customer = c.customer AND pi.company = %(company)s AND pi.docstatus = 1) ORDER BY c.next_refill_date""", health=True),
    # Authorities (CMP-*, NFR-09)
    "tax_log": _report("compliance", "Tax receipts and invoices sent", "سجل الإيصالات والفواتير الضريبية", "Steuerbelege", "day kind invoice status authority_id reason", ACCOUNTING_ROLES,
        """SELECT m.creation AS day, m.message_type AS kind, m.reference_name AS invoice, m.status, m.authority_uuid AS authority_id, m.error_message AS reason
        FROM `tabCompliance Message Queue` m WHERE m.company = %(company)s AND DATE(m.creation) BETWEEN %(from_date)s AND %(to_date)s
          AND m.message_type IN ('ETA e-Receipt', 'ETA e-Invoice', 'ZATCA Phase 2', 'German TSE', 'XRechnung') ORDER BY m.creation DESC"""),
    "track_and_trace_log": _report("compliance", "Track and trace messages", "سجل التتبع الدوائي", "Track-and-Trace-Protokoll", "day kind invoice status authority_id reason", STOCK_READERS,
        """SELECT m.creation AS day, m.message_type AS kind, m.reference_name AS invoice, m.status, m.authority_uuid AS authority_id, m.error_message AS reason
        FROM `tabCompliance Message Queue` m WHERE m.company = %(company)s AND DATE(m.creation) BETWEEN %(from_date)s AND %(to_date)s
          AND m.message_type IN ('SFDA RSD', 'EU FMD', 'EDA EPTTS') ORDER BY m.creation DESC"""),
    "serials": _report("compliance", "Serial numbers", "الأرقام التسلسلية", "Seriennummern", "serial_no item_code batch_no branch status", STOCK_READERS,
        """SELECT s.name AS serial_no, s.item_code, s.batch_no, s.warehouse AS branch, s.track_and_trace_status AS status FROM `tabSerial No` s
        WHERE s.company = %(company)s AND (%(branch)s IS NULL OR s.warehouse = %(branch)s) ORDER BY s.modified DESC"""),
}


def _roles_of(user: str) -> set[str]:
    import frappe

    return {"System Manager"} if user == "Administrator" else set(frappe.get_roles(user))


def list_reports() -> list[dict[str, Any]]:
    """The reports this person may open."""
    mine = _roles_of(require_role(tuple({r for d in REPORTS.values() for r in d["roles"]})))
    return [{"key": k, "group": d["group"], "title": d["title"]} for k, d in REPORTS.items() if mine & (set(d["roles"]) | {"System Manager"})]


def report_period(from_date: str | None, to_date: str | None, today: date) -> tuple[date, date]:
    """The days a report covers: this month unless told otherwise."""
    start = date.fromisoformat(str(from_date)[:10]) if from_date else today.replace(day=1)
    end = date.fromisoformat(str(to_date)[:10]) if to_date else today
    if start > end:
        raise ValueError("The first day is after the last day.")
    if (end - start).days > 1100:
        raise ValueError("Choose a period of at most three years.")
    return start, end


def _fetch(key: str, company: str, start: date, end: date, branch: str | None) -> dict[str, Any]:
    import frappe
    from frappe.utils import getdate

    spec = REPORTS[key]
    params = {"company": company, "from_date": start, "to_date": end, "branch": branch or None, "today": getdate()}
    rows = [dict(r) for r in frappe.db.sql(f"{spec['sql']} LIMIT {MAX_ROWS + 1}", params, as_dict=True)]
    columns = [{"field": f, "type": COLUMNS[f][0], "label": dict(zip(("en", "ar", "de"), COLUMNS[f][1:]))} for f in spec["columns"]]
    shown = [{f: r.get(f) for f in spec["columns"]} for r in rows[:MAX_ROWS]]
    totals = {
        c["field"]: round(sum(float(r[c["field"]] or 0) for r in shown), 2)
        for c in columns
        if c["type"] == "money" and c["field"] not in ("average", "old_price", "new_price")
    }
    return {
        "key": key, "title": spec["title"], "from_date": str(start), "to_date": str(end), "branch": branch or "",
        "columns": columns, "rows": shown, "totals": totals, "cut_off": len(rows) > MAX_ROWS,
    }


def _open_report(key: str, company: str, from_date: str | None, to_date: str | None, branch: str | None) -> dict[str, Any]:
    import frappe
    from frappe.utils import getdate
    from nexus_pharmacy.api.security import assert_phi_access

    spec = REPORTS.get(key)
    if not spec:
        frappe.throw("Unknown report.")
        return {}
    person = require_role(spec["roles"])
    if spec["health"]:
        assert_phi_access(person)
    assert_branch(person, company, branch)
    try:
        start, end = report_period(from_date, to_date, getdate() or date.today())
    except ValueError as exc:
        frappe.throw(str(exc))
        return {}
    return _fetch(key, company, start, end, branch)


def run_report(key: str, company: str, from_date: str | None = None, to_date: str | None = None, branch: str | None = None) -> dict[str, Any]:
    """One report as rows (REP-01..05)."""
    return _open_report(key, company, from_date, to_date, branch)


def _table(data: dict[str, Any], lang: str) -> list[list[Any]]:
    head = [c["label"].get(lang) or c["label"]["en"] for c in data["columns"]]
    body = [[r[c["field"]] if c["type"] in ("money", "number", "int", "percent") else sanitize_csv_cell(r[c["field"]]) for c in data["columns"]] for r in data["rows"]]
    if data["totals"] and body:
        last: list[Any] = [data["totals"].get(c["field"], "") for c in data["columns"]]
        if last[0] == "":
            last[0] = {"ar": "الإجمالي", "de": "Summe"}.get(lang, "Total")
        body.append(last)
    return [head, *body]


def report_html(data: dict[str, Any], lang: str = "en") -> str:
    head, *body = _table(data, lang)
    cells = "".join("<tr>" + "".join(f"<td>{escape('' if v is None else str(v))}</td>" for v in row) + "</tr>" for row in body)
    note = f"<p>Only the first {MAX_ROWS} rows are shown.</p>" if data["cut_off"] else ""
    return (
        f"<!doctype html><html dir='{'rtl' if lang == 'ar' else 'ltr'}'><head><meta charset='utf-8'/><style>body{{font-family:Arial,sans-serif;font-size:11px}}"
        "table{width:100%;border-collapse:collapse}th,td{border:1px solid #ccc;padding:4px}</style></head>"
        f"<body><style>th,td{{text-align:{'right' if lang == 'ar' else 'left'}}}</style>"
        f"<h2>{escape(data['title'].get(lang) or data['title']['en'])}</h2><p>{data['from_date']} – {data['to_date']} {escape(data['branch'])}</p>{note}"
        f"<table><thead><tr>{''.join(f'<th>{escape(h)}</th>' for h in head)}</tr></thead><tbody>{cells}</tbody></table></body></html>"
    )


def report_file(data: dict[str, Any], file_format: str, lang: str = "en") -> tuple[str, bytes]:
    """The report as a file: its name and its bytes."""
    name = f"{data['key']}-{data['from_date']}-{data['to_date']}.{file_format}"
    if file_format == "csv":
        buf = io.StringIO()
        csv.writer(buf).writerows(_table(data, lang))
        return name, ("\ufeff" + buf.getvalue()).encode("utf-8")  # Excel needs the mark to read Arabic
    if file_format == "xlsx":
        from frappe.utils.xlsxutils import make_xlsx

        return name, make_xlsx([[v if isinstance(v, (int, float)) else str("" if v is None else v) for v in r] for r in _table(data, lang)], "Report").getvalue()
    if file_format == "pdf":
        from frappe.utils.pdf import get_pdf

        return name, get_pdf(report_html(data, lang), {"orientation": "Landscape"})
    raise ValueError("Choose csv, xlsx or pdf.")


def export_report(
    key: str, company: str, file_format: str = "xlsx", from_date: str | None = None, to_date: str | None = None, branch: str | None = None, language: str = "en"
) -> dict[str, Any]:
    """The same report as a file (REP-06)."""
    import frappe

    data = _open_report(key, company, from_date, to_date, branch)
    if file_format not in ("csv", "xlsx", "pdf"):
        frappe.throw("Choose csv, xlsx or pdf.")
    name, content = report_file(data, file_format, language)
    log_audit_event(action="report_exported", reference_doctype="Company", reference_name=company, after_data={"report": key, "file": name, "rows": len(data["rows"])})
    return {"filename": name, "rows": len(data["rows"]), "content_base64": base64.b64encode(content).decode("ascii")}


# Scheduled reports (REP-06)
def schedule_period(frequency: str, today: date) -> tuple[date, date]:
    """The finished period a scheduled report covers: yesterday, the last seven days, or last month."""
    yesterday = today - timedelta(days=1)
    if frequency == "Weekly":
        return today - timedelta(days=7), yesterday
    if frequency == "Monthly":
        end = today.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end
    return yesterday, yesterday


def schedule_due(frequency: str, last_sent: date | None, today: date) -> bool:
    if last_sent is None:
        return True
    if frequency == "Monthly":
        return (last_sent.year, last_sent.month) != (today.year, today.month)
    return (today - last_sent).days >= (7 if frequency == "Weekly" else 1)


def list_report_schedules(company: str) -> list[dict[str, Any]]:
    import frappe

    require_role(MANAGEMENT_ROLES)
    assert_company_access(company)
    return frappe.get_all(
        "Report Schedule", filters={"company": company},
        fields=["name", "report_key", "branch_warehouse", "frequency", "channel", "recipient", "file_format", "language", "active", "last_sent_on", "last_result"],
        order_by="creation desc",
    )


def save_report_schedule(
    company: str, report_key: str, frequency: str, channel: str, recipient: str, file_format: str = "xlsx", language: str = "ar",
    branch: str | None = None, name: str | None = None, active: bool = True,
) -> dict[str, Any]:
    """Send a report by email or WhatsApp every day, week or month."""
    import frappe
    from frappe.utils import validate_email_address
    from nexus_pharmacy.api.messaging import normalize_e164_phone

    person = require_role(MANAGEMENT_ROLES)
    assert_company_access(company)
    spec = REPORTS.get(report_key)
    if not spec:
        frappe.throw("Unknown report.")
        return {}
    if spec["health"]:
        frappe.throw("Reports with patient names are not sent out by themselves. Export them when needed.")
    if frequency not in ("Daily", "Weekly", "Monthly") or channel not in ("Email", "WhatsApp") or file_format not in ("xlsx", "pdf"):
        frappe.throw("Choose how often, how, and as which file to send it.")
    assert_branch(person, company, branch)
    to = (recipient or "").strip()
    if channel == "Email" and not validate_email_address(to):
        frappe.throw("Enter an email address.")
    if channel == "WhatsApp" and len(normalize_e164_phone(to)) < 10:
        frappe.throw("Enter a phone number with its country code.")
    values = {
        "company": company, "report_key": report_key, "frequency": frequency, "channel": channel, "recipient": to[:140],
        "file_format": file_format, "language": language if language in ("ar", "en", "de") else "ar", "branch_warehouse": branch or None, "active": int(as_bool(active)),
    }
    doc: Any = frappe.get_doc("Report Schedule", name) if name else frappe.new_doc("Report Schedule")
    if name:
        assert_company_access(str(doc.get("company") or ""))
    doc.update(values)
    doc.save(ignore_permissions=True)
    log_audit_event(action="report_schedule_saved", reference_doctype="Report Schedule", reference_name=doc.name, after_data=values)
    return {"name": doc.name, "active": bool(values["active"])}


def _send_schedule(row: dict[str, Any], today: date) -> str:
    import frappe
    from nexus_pharmacy.api.messaging import WhatsAppCloudClient

    start, end = schedule_period(row["frequency"], today)
    data = _fetch(row["report_key"], row["company"], start, end, row.get("branch_warehouse"))
    lang = row.get("language") or "ar"
    name, content = report_file(data, row.get("file_format") or "xlsx", lang)
    title = f"{data['title'].get(lang) or data['title']['en']} ({start} – {end})"
    if row["channel"] == "Email":
        frappe.sendmail(recipients=[row["recipient"]], subject=title, message=escape(title), attachments=[{"fname": name, "fcontent": content}])
        return "sent"
    answer = WhatsAppCloudClient().send_document(row["recipient"], name, content, title)
    return "sent" if answer["status"] == "sent" else str(answer.get("reason") or "WhatsApp isn't set up on the server.")


def send_scheduled_reports() -> dict[str, int]:
    """Daily scheduler. One that fails is tried again the next day and says why."""
    import frappe
    from frappe.utils import getdate

    today = getdate() or date.today()
    sent = failed = 0
    for row in frappe.get_all("Report Schedule", filters={"active": 1}, fields=["*"]):
        if row["report_key"] not in REPORTS or not schedule_due(row["frequency"], getdate(row["last_sent_on"]) if row["last_sent_on"] else None, today):
            continue
        try:
            result = _send_schedule(row, today)
        except Exception as exc:
            frappe.log_error(title=f"Scheduled report {row['name']}")
            result = f"Not sent: {type(exc).__name__}"
        values = {"last_result": result[:200]}
        if result == "sent":
            values["last_sent_on"] = str(today)
        frappe.db.set_value("Report Schedule", row["name"], values)
        frappe.db.commit()  # so a crash later never sends this one twice
        sent, failed = sent + (result == "sent"), failed + (result != "sent")
    return {"sent": sent, "failed": failed}


try:
    import frappe

    if hasattr(frappe, "whitelist"):
        list_reports = frappe.whitelist(methods=["POST"])(list_reports)
        run_report = frappe.whitelist(methods=["POST"])(run_report)
        export_report = frappe.whitelist(methods=["POST"])(export_report)
        list_report_schedules = frappe.whitelist(methods=["POST"])(list_report_schedules)
        save_report_schedule = frappe.whitelist(methods=["POST"])(save_report_schedule)
except ImportError:
    pass
