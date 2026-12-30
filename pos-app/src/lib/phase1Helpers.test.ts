import { describe, expect, it } from "vitest";
import { DEMO_CATALOG } from "../data/demoCatalog";
import { computeOwnerDashboardSnapshot, previewPriceCsv } from "./phase1Helpers";
import { OfflineSaleRecord } from "../types/pharmacy";

describe("EDA Price CSV Preview (CAT-04)", () => {
  it("detects price updates and new items cleanly", () => {
    const csv = `item_code,brand_name_en,regulated_price\nEG-PANADOL-500,Panadol Advance 500mg,62\nEG-NEW-1,New Drug,45`;
    const diffs = previewPriceCsv(csv, DEMO_CATALOG);
    expect(diffs.length).toBe(2);
    expect(diffs[0].action).toBe("price_update");
    expect(diffs[0].oldPrice).toBe(54);
    expect(diffs[0].newPrice).toBe(62);
    expect(diffs[1].action).toBe("new_item");
  });
});

describe("Owner Dashboard Live Snapshot (§4.13, BR-05)", () => {
  it("computes revenue, batch-cost profit, expiry risk, and quarantine count", () => {
    const sales: OfflineSaleRecord[] = [
      {
        offlineClientId: "S-1",
        createdAt: "2026-12-29T10:00:00Z",
        posDevice: "POS-1",
        cashier: "c",
        customerName: "Walk-in",
        isReturn: false,
        lines: [
          {
            id: "1",
            itemCode: "EG-PANADOL-500",
            brandNameAr: "بانادول",
            brandNameEn: "Panadol",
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
      },
    ];
    const snap = computeOwnerDashboardSnapshot(sales, DEMO_CATALOG, new Set(), "2026-12-29");
    expect(snap.revenueToday).toBe(108);
    expect(snap.grossProfitToday).toBe(26); // 108 - 2*41
    expect(snap.outOfStockCount).toBe(1); // Augmentin
    expect(snap.etaQueuedCount).toBe(1);
    expect(snap.expiryRisk60d).toBeGreaterThan(0); // PAN-NEAR-27 expires 2027-02-01 (34 days)
  });
});
