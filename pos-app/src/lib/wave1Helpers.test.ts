import { describe, expect, it } from "vitest";
import { currencyDecimals, formatHijriDate, formatMoney, toArabicIndicDigits } from "./localTime";
import { receiptRows } from "./receipt";
import { OfflineSaleRecord } from "../types/pharmacy";

describe("Wave 1 NFR-06/07 helpers", () => {
  it("converts digits to Arabic-Indic and respects 2/3 currency decimals", () => {
    expect(toArabicIndicDigits("123.45")).toBe("١٢٣.٤٥");
    expect(currencyDecimals("EGP")).toBe(2);
    expect(currencyDecimals("SAR")).toBe(2);
    expect(currencyDecimals("KWD")).toBe(3);
    expect(formatMoney(50, "SAR", false)).toBe("50.00 SAR");
    expect(formatMoney(50, "KWD", true)).toBe("٥٠.٠٠٠ KWD");
  });

  it("formats Hijri dates and renders Saudi currency & Hijri line on receipts", () => {
    const hijri = formatHijriDate("2026-12-30T10:00:00Z");
    expect(hijri.length).toBeGreaterThan(4);

    const sale: OfflineSaleRecord = {
      offlineClientId: "OFF-SA-1",
      createdAt: "2026-12-30T10:00:00Z",
      posDevice: "POS-SA-01",
      cashier: "cashier@demo.sa",
      customerName: "Walk-in Customer",
      isReturn: false,
      lines: [],
      payments: [{ method: "Cash", amount: 115 }],
      subtotal: 100,
      taxTotal: 15,
      grandTotal: 115,
      syncStatus: "queued",
    };
    const rows = receiptRows(sale, {
      name_en: "Riyadh Care",
      name_ar: "صيدلية رعاية الرياض",
      tax_no: "300000000000003",
      license_no: "LIC-SA-1",
      address: "Riyadh",
      phone: "0110000000",
      footer: "",
      country_pack: "Saudi Arabia",
      currency: "SAR",
    });
    expect(rows.some((r) => r.kind === "pair" && r.label.includes("Hijri"))).toBe(true);
    expect(rows.some((r) => r.kind === "pair" && r.value === "115.00 SAR")).toBe(true);
  });
});
