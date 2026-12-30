import { describe, expect, it } from "vitest";
import { OfflineSaleRecord, PharmacyInfo } from "../types/pharmacy";
import { escPosImage } from "./escpos";
import { receiptHtml, receiptRows } from "./receipt";

const pharmacy: PharmacyInfo = { name_en: "Shifa", name_ar: "الشفاء", tax_no: "123-456-789", license_no: "L1", address: "Cairo", phone: "02", footer: "" };
const sale = (over: Partial<OfflineSaleRecord> = {}): OfflineSaleRecord => ({
  offlineClientId: "POS-1", createdAt: "2026-12-29T10:00:00.000Z", posDevice: "P", cashier: "ahmed@x", customerName: "<b>Mona</b>", isReturn: false,
  lines: [{ id: "1", itemCode: "I", brandNameAr: "كريم", brandNameEn: "Cream", batchNo: "B1", expiryDate: "2028-01-01", sellingUnit: "pack", unitsPerPack: 1, qty: 2, unitPrice: 100, discountPct: 10, vatRate: 0.14, isControlled: false }],
  payments: [{ method: "Cash", amount: 205.2 }], subtotal: 180, taxTotal: 25.2, grandTotal: 205.2, syncStatus: "queued", ...over,
});
const text = (s = sale()) => JSON.stringify(receiptRows(s, pharmacy));

describe("receipt", () => {
  it("shows the seller's tax number, VAT, discount and total", () => {
    expect(text()).toContain("123-456-789");
    for (const v of ["20.00", "180.00", "25.20", "205.20 EGP"]) expect(text()).toContain(`"value":"${v}"`);
  });

  it("shows points as a line, so total and payment add up", () => {
    const rows = receiptRows(sale({ loyaltyDiscount: 5.2, payments: [{ method: "Cash", amount: 200 }] }), pharmacy);
    expect(JSON.stringify(rows)).toMatch(/Loyalty points","value":"-5\.20"/);
    expect(text()).not.toContain("Loyalty points");
  });

  it("carries the tax UUID and its QR once accepted, and says so while it is pending", () => {
    expect(text()).toContain("pending");
    const live = sale({ etaUuid: "abc", etaQrUrl: "https://invoicing.eta.gov.eg/receipts/search/abc" });
    expect(receiptRows(live, pharmacy)).toContainEqual({ kind: "qr", data: live.etaQrUrl });
    expect(text(live)).not.toMatch(/pending|TEST/);
    expect(text(sale({ etaUuid: "abc", etaQrUrl: "https://preprod.invoicing.eta.gov.eg/abc" }))).toContain("TEST");
  });

  it("never lets a customer name inject markup", () => {
    expect(receiptHtml(receiptRows(sale(), pharmacy))).not.toContain("<b>Mona");
  });
});

describe("receipt printer commands", () => {
  it("turns dark pixels into dots, in bands, and opens the drawer only when asked", () => {
    const [w, h] = [16, 130];
    const px = new Uint8Array(w * h * 4).fill(255);
    px.fill(0, 0, 3); // first pixel black
    const bytes = escPosImage(px, w, h);
    expect([...bytes.slice(0, 12)]).toEqual([0x1b, 0x40, 0x1d, 0x76, 0x30, 0, 2, 0, 128, 0, 0x80, 0]);
    expect([...bytes.slice(10 + 256, 10 + 256 + 8)]).toEqual([0x1d, 0x76, 0x30, 0, 2, 0, 2, 0]);
    expect([...bytes.slice(-4)]).toEqual([0x1d, 0x56, 0x42, 0]);
    expect(escPosImage(px, w, h, { openDrawer: true }).length).toBe(bytes.length + 5);
  });
});
