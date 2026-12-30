import { describe, expect, it } from "vitest";
import { createQuarantineReturnSale } from "./returns";
import { OfflineSaleRecord } from "../types/pharmacy";

const SAMPLE_SALE: OfflineSaleRecord = {
  offlineClientId: "POS-EG1-1000",
  createdAt: "2026-12-29T10:00:00.000Z",
  posDevice: "POS-EG-CAIRO-01",
  cashier: "cashier@pharmacy.eg",
  customerName: "Walk-in Customer",
  isReturn: false,
  lines: [
    {
      id: "line-1",
      itemCode: "EG-PANADOL-500",
      brandNameAr: "بانادول 500",
      brandNameEn: "Panadol Advance 500mg",
      batchNo: "PAN-NEAR-27",
      expiryDate: "2027-02-01",
      sellingUnit: "pack",
      unitsPerPack: 2,
      qty: 2,
      unitPrice: 54,
      discountPct: 0,
      vatRate: 0,
      isControlled: false,
    },
  ],
  payments: [{ method: "Cash", amount: 108 }],
  subtotal: 108,
  taxTotal: 0,
  grandTotal: 108,
  syncStatus: "queued",
  etaUuid: "abc123uuid",
  etaQrUrl: "https://preprod.invoicing.eta.gov.eg/receipts/search/abc123uuid/share/2026-12-29T10:00:00Z",
};

describe("Returns & Quarantine Flow (POS-07)", () => {
  it("creates a linked negative return record flagged for Quarantine", () => {
    const ret = createQuarantineReturnSale(SAMPLE_SALE, ["line-1"], "Wrong dosage", "Cash");
    expect(ret.isReturn).toBe(true);
    expect(ret.returnAgainst).toBe("POS-EG1-1000");
    expect(ret.returnReason).toContain("QUARANTINE");
    expect(ret.grandTotal).toBe(-108);
    expect(ret.lines[0].qty).toBe(-2);
    expect(ret.syncStatus).toBe("queued");
  });

  it("does not refund in cash what was paid with loyalty points", () => {
    const sale = { ...SAMPLE_SALE, loyaltyPointsRedeemed: 160, loyaltyDiscount: 8, patientShare: 100, payments: [{ method: "Cash" as const, amount: 100 }] };
    const all = createQuarantineReturnSale(sale, ["line-1"], "", "Cash");
    expect(all.payments).toEqual([{ method: "Cash", amount: -100 }]);
    expect(all).toMatchObject({ grandTotal: -108, loyaltyDiscount: 8, patientShare: -100 });
    const half = createQuarantineReturnSale(sale, ["line-1"], "", "Cash", "c", { "line-1": 1 });
    expect(half.payments[0].amount).toBe(-50);
  });
});
