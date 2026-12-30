import qrcode from "qrcode-generator";
import { OfflineSaleRecord, PharmacyInfo } from "../types/pharmacy";
import { currencyDecimals, formatHijriDate, localDateTime } from "./localTime";

export function escapeHtml(raw: string): string {
  return String(raw)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/** One line of a receipt. The screen, the browser's printing and the receipt printer all draw the same lines. */
export type ReceiptRow =
  | { kind: "center"; text: string; bold?: boolean; small?: boolean }
  | { kind: "text"; text: string; bold?: boolean; small?: boolean }
  | { kind: "pair"; label: string; value: string; bold?: boolean }
  | { kind: "divider" }
  | { kind: "qr"; data: string };

const money = (n: number) => n.toFixed(2);

/** Bilingual receipt with the seller's tax details, the tax number and its QR code (POS-10, CMP-EG-01). */
export function receiptRows(sale: OfflineSaleRecord, pharmacy: PharmacyInfo | null): ReceiptRow[] {
  const rows: ReceiptRow[] = [];
  const center = (text: string | undefined, over: { bold?: boolean; small?: boolean } = {}) =>
    text && rows.push({ kind: "center", text, ...over });
  const pair = (label: string, value: string, bold = false) => rows.push({ kind: "pair", label, value, bold });

  center(pharmacy?.name_ar, { bold: true });
  center(pharmacy?.name_en, { bold: true });
  center(pharmacy?.address, { small: true });
  center(pharmacy?.phone && `ت / Tel: ${pharmacy.phone}`, { small: true });
  center(pharmacy?.tax_no && `الرقم الضريبي / Tax No: ${pharmacy.tax_no}`);
  center(pharmacy?.license_no && `ترخيص / Licence: ${pharmacy.license_no}`, { small: true });
  rows.push({ kind: "divider" });
  center(sale.isReturn ? "إيصال مرتجع / Return receipt" : "إيصال بيع / Sales receipt", { bold: true });
  // The tax service's test portal has a "preprod" address; such a receipt has no legal value.
  if (sale.etaQrUrl?.includes("preprod")) center("تجريبي - ليس إيصالاً ضريبياً / TEST - not a tax receipt", { bold: true });
  pair("رقم / No", sale.serverInvoice || sale.offlineClientId);
  if (sale.isReturn && sale.returnAgainst) pair("مرتجع من / Return of", sale.returnAgainst);
  pair("التاريخ / Date", localDateTime(sale.createdAt));
  if (pharmacy?.country_pack === "Saudi Arabia") {
    pair("الهجري / Hijri", formatHijriDate(sale.createdAt));
  }
  pair("الكاشير / Cashier", sale.cashier.split("@")[0]);
  if (sale.customerName !== "Walk-in Customer") pair("العميل / Customer", sale.customerName);
  if (sale.customerPhone) pair("الهاتف / Phone", sale.customerPhone);
  if (sale.prescriptionRef) pair("الوصفة / Prescription", sale.prescriptionRef);
  rows.push({ kind: "divider" });

  let discount = 0;
  for (const l of sale.lines) {
    const gross = l.qty * l.unitPrice;
    discount += (gross * l.discountPct) / 100;
    rows.push({ kind: "text", text: l.brandNameAr || l.brandNameEn, bold: true });
    if (l.brandNameEn && l.brandNameEn !== l.brandNameAr) rows.push({ kind: "text", text: l.brandNameEn, small: true });
    const unit = !l.batchNo ? "" : l.sellingUnit === "pack" ? " (عبوة)" : " (وحدة)";
    pair(`${l.qty} × ${money(l.unitPrice)}${l.discountPct > 0 ? ` -${l.discountPct}%` : ""}${unit}`, money(gross * (1 - l.discountPct / 100)));
    if (l.batchNo) rows.push({ kind: "text", text: `B: ${l.batchNo}  EXP: ${l.expiryDate}`, small: true });
  }
  rows.push({ kind: "divider" });

  const currency = pharmacy?.currency || "EGP";
  const dec = currencyDecimals(currency);
  const fmt = (n: number) => n.toFixed(dec);
  if (Math.abs(discount) >= 0.005) pair("الخصم / Discount", fmt(discount));
  pair("قبل الضريبة / Before VAT", fmt(sale.subtotal));
  pair("ض.ق.م / VAT", fmt(sale.taxTotal));
  pair("الإجمالي / TOTAL", `${fmt(sale.grandTotal)} ${currency}`, true);
  if ((sale.insurerShare || 0) !== 0) {
    pair(`التأمين / Insurer ${sale.insuranceCompany || ""}`.trim(), money(sale.insurerShare || 0));
    pair("المريض / Patient", money(sale.patientShare ?? sale.grandTotal));
  }
  if (sale.loyaltyDiscount) pair("النقاط / Loyalty points", money(sale.isReturn ? sale.loyaltyDiscount : -sale.loyaltyDiscount));
  for (const p of sale.payments) {
    if (p.method !== "Insurance Share") pair(`${sale.isReturn ? "رد / Refund" : "مدفوع / Paid"} ${p.method}`, money(p.amount));
  }
  if (sale.cashTendered) {
    pair("المستلم / Cash received", money(sale.cashTendered));
    pair("الباقي / Change", money(sale.changeDue || 0));
  }
  rows.push({ kind: "divider" });

  if (sale.etaUuid) {
    center(
      pharmacy?.country_pack === "Germany"
        ? "TSE-Signatur / KassenSichV"
        : "رقم الإيصال الإلكتروني / Tax receipt UUID",
      { small: true }
    );
    center(sale.etaUuid, { small: true });
    rows.push({ kind: "qr", data: sale.etaQrUrl || sale.etaUuid });
  } else {
    center("الرقم الضريبي للإيصال قيد الإرسال، يمكن إعادة الطباعة لاحقاً", { small: true });
    center("Tax receipt number pending. Ask for a reprint.", { small: true });
    rows.push({ kind: "qr", data: sale.offlineClientId });
    center("للمرتجعات فقط / For returns only", { small: true });
  }
  center(pharmacy?.footer);
  return rows;
}

export function makeQr(data: string) {
  const qr = qrcode(0, "M");
  qr.addData(data);
  qr.make();
  return qr;
}

/** The receipt as HTML, for the screen and for the browser's own printing. */
export function receiptHtml(rows: ReceiptRow[]): string {
  const cls = (r: { bold?: boolean; small?: boolean }) => `${r.bold ? " r-bold" : ""}${r.small ? " r-small" : ""}`;
  return `<div class="receipt" dir="ltr">${rows
    .map((r) => {
      switch (r.kind) {
        case "divider":
          return `<hr/>`;
        case "pair":
          return `<div class="r-pair${cls(r)}"><bdi>${escapeHtml(r.label)}</bdi><bdi>${escapeHtml(r.value)}</bdi></div>`;
        case "qr":
          return `<div class="r-center">${makeQr(r.data).createSvgTag({ cellSize: 3, margin: 12, scalable: false })}</div>`;
        default:
          return `<div class="r-${r.kind}${cls(r)}" dir="auto">${escapeHtml(r.text)}</div>`;
      }
    })
    .join("")}</div>`;
}
