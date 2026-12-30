/** Local-time formatting. Records store UTC ISO timestamps; receipts and "today" filters must use the shop's clock. */
const pad = (n: number) => String(n).padStart(2, "0");

export function localDateIso(value: string | Date = new Date()): string {
  const d = typeof value === "string" ? new Date(value) : value;
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

export function localDateTime(value: string | Date): string {
  const d = typeof value === "string" ? new Date(value) : value;
  return `${localDateIso(d)} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

/** Format Hijri (Umm al-Qura) date for Saudi Arabia receipts & headers (NFR-07). */
export function formatHijriDate(value: string | Date = new Date()): string {
  const d = typeof value === "string" ? new Date(value) : value;
  try {
    return new Intl.DateTimeFormat("ar-SA-u-ca-islamic-umalqura", {
      day: "numeric",
      month: "long",
      year: "numeric",
    }).format(d);
  } catch {
    return localDateIso(d);
  }
}

const ARABIC_INDIC = ["٠", "١", "٢", "٣", "٤", "٥", "٦", "٧", "٨", "٩"];

/** Convert Latin 0-9 digits to Arabic-Indic ٠-٩ when enabled (NFR-06). */
export function toArabicIndicDigits(value: string | number): string {
  return String(value).replace(/\d/g, (d) => ARABIC_INDIC[Number(d)]);
}

/** Currency decimals per ISO code (NFR-07: 2 decimals for EGP/SAR/EUR, 3 for KWD/BHD/OMR/JOD). */
export function currencyDecimals(currency = "EGP"): number {
  return ["KWD", "BHD", "OMR", "JOD", "TND"].includes(currency.toUpperCase()) ? 3 : 2;
}

export function formatMoney(
  amount: number,
  currency = "EGP",
  useArabicDigits = false
): string {
  const dec = currencyDecimals(currency);
  const raw = `${Number(amount || 0).toFixed(dec)} ${currency}`;
  return useArabicDigits ? toArabicIndicDigits(raw) : raw;
}
