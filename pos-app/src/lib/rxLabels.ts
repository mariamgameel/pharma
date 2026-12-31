import { PharmacyInfo, PharmacyItem, PrescriptionRecord } from "../types/pharmacy";

function esc(s: unknown): string {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/**
 * Bilingual 50x30mm RTL HTML label sheet for Egypt-standard thermal label printers
 * (Xprinter XP-370B, TSC, Zebra via Windows/OS thermal driver).
 * It holds no script: the till's security rules block those, so whoever opens it calls print().
 */
export function buildRxLabelsHtml(rx: PrescriptionRecord, catalog: PharmacyItem[], pharmacy?: PharmacyInfo | null): string {
  const byCode = new Map(catalog.map((c) => [c.itemCode, c]));
  const pharmacyName = pharmacy?.name_ar || pharmacy?.name_en || "Nexus Pharmacy";
  const cards = rx.items
    .map((line) => {
      const item = byCode.get(line.itemCode);
      const drugAr = item?.brandNameAr || line.itemCode;
      const drugEn = item?.brandNameEn || line.itemCode;
      return `<section class="lbl">
  <div class="hdr">${esc(pharmacyName)}</div>
  <div class="pt"><strong>المريض:</strong> ${esc(rx.patientName)}</div>
  <div class="drug">${esc(drugAr)} <span dir="ltr">(${esc(drugEn)})</span></div>
  <div class="dose"><div>${esc(line.doseAr || "")}</div><div dir="ltr">${esc(line.doseEn || "")}</div></div>
  ${line.warnings ? `<div class="warn">⚠ ${esc(line.warnings)}</div>` : ""}
  <div class="meta" dir="ltr">${esc(rx.date)} | Rx: ${esc(rx.id)} | RPh: ${esc(rx.recordedBy)}</div>
</section>`;
    })
    .join("\n");

  return `<!doctype html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8" />
<title>Rx Labels - ${esc(rx.id)}</title>
<style>
  @page { size: 50mm 30mm; margin: 1mm; }
  body { font-family: Tahoma, Arial, sans-serif; margin: 0; padding: 0; font-size: 9px; color: #000; }
  .lbl { width: 48mm; min-height: 28mm; page-break-after: always; padding: 1.5mm; box-sizing: border-box; border: 0.3px dashed #999; }
  .lbl:last-child { page-break-after: auto; }
  .hdr { font-weight: bold; border-bottom: 1px solid #000; padding-bottom: 1px; margin-bottom: 2px; font-size: 9px; }
  .pt { font-size: 8.5px; margin-bottom: 2px; }
  .drug { font-size: 10px; font-weight: bold; margin: 2px 0; }
  .dose { background: #f3f4f6; padding: 2px; margin: 2px 0; font-size: 8.5px; }
  .warn { font-weight: bold; border-top: 1px dashed #000; padding-top: 1px; margin-top: 2px; font-size: 8px; }
  .meta { font-size: 7.5px; color: #333; margin-top: 2px; }
  @media print { .lbl { border: none; } }
</style>
</head>
<body>${cards}</body>
</html>`;
}

/** Zebra / Xprinter ZPL-II payload for direct thermal label printing. */
export function buildRxLabelsZpl(rx: PrescriptionRecord, catalog: PharmacyItem[], pharmacy?: PharmacyInfo | null): string {
  const byCode = new Map(catalog.map((c) => [c.itemCode, c]));
  const safe = (s: string) => (s || "").replace(/\^/g, " ").replace(/~/g, " ").slice(0, 48);
  const pharmacyName = safe(pharmacy?.name_en || "Nexus Pharmacy");
  return rx.items
    .map((line) => {
      const item = byCode.get(line.itemCode);
      const drugEn = safe(item?.brandNameEn || line.itemCode);
      return [
        "^XA",
        "^PW400",
        "^LL240",
        `^FO15,12^A0N,22,22^FD${pharmacyName}^FS`,
        `^FO15,42^A0N,20,20^FDPatient: ${safe(rx.patientName)}^FS`,
        `^FO15,72^A0N,24,24^FD${drugEn}^FS`,
        `^FO15,108^A0N,20,20^FDDose: ${safe(line.doseEn || line.doseAr)}^FS`,
        `^FO15,142^A0N,18,18^FDWarn: ${safe(line.warnings)}^FS`,
        `^FO15,180^A0N,16,16^FDDate: ${safe(rx.date)} | ${safe(rx.id)}^FS`,
        "^XZ",
      ].join("\n");
    })
    .join("\n\n");
}
