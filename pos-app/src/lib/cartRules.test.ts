import { describe, expect, it } from "vitest";
import { DEMO_CATALOG } from "../data/demoCatalog";
import { CartLine, OfflineSaleRecord } from "../types/pharmacy";
import { findUnsellableLine, gtinMatches, isSerialSold, maxQtyForLine, withCartReservations } from "./cartRules";
import { parseGs1DataMatrix } from "./gs1";
import { computeOwnerDashboardSnapshot, parsePriceCsv } from "./phase1Helpers";
import { createQuarantineReturnSale } from "./returns";

const line = (over: Partial<CartLine>): CartLine => ({
  id: "a",
  itemCode: "EG-LAROCHE-SPF50",
  brandNameAr: "",
  brandNameEn: "La Roche",
  batchNo: "LRP-2805",
  expiryDate: "2099-05-31",
  sellingUnit: "pack",
  unitsPerPack: 1,
  qty: 1,
  unitPrice: 890,
  discountPct: 0,
  vatRate: 0,
  isControlled: false,
  ...over,
});

describe("cart stock rules", () => {
  it("shares one batch's stock across all cart lines", () => {
    const lines = [line({ id: "a", qty: 5 }), line({ id: "b", qty: 5 })];
    expect(maxQtyForLine(lines[1], lines, DEMO_CATALOG)).toBe(3); // batch holds 8
    expect(findUnsellableLine(lines, DEMO_CATALOG)?.reason).toBe("stock");
    const item = DEMO_CATALOG.find((i) => i.itemCode === "EG-LAROCHE-SPF50")!;
    expect(withCartReservations(item, [lines[0]]).batches[0].qtyInSmallestUnit).toBe(3);
  });

  it("flags expired lines and limits a serialized pack to one", () => {
    expect(findUnsellableLine([line({ expiryDate: "2020-01-01" })], DEMO_CATALOG)?.reason).toBe("expired");
    const serial = line({ gs1SerialNo: "S1" });
    expect(maxQtyForLine(serial, [serial], DEMO_CATALOG)).toBe(1);
  });

  it("matches GTIN-13 with GTIN-14 but never partial codes", () => {
    expect(gtinMatches("03337875737562", "3337875737562")).toBe(true);
    expect(gtinMatches("75737562", "3337875737562")).toBe(false);
    expect(gtinMatches("", "")).toBe(false);
  });
});

describe("GS1 codes with extra identifiers", () => {
  it("skips production date and count without losing batch and serial", () => {
    const p = parseGs1DataMatrix("0106221234567890112601011728063010PAN-FRESH-28\x1d3012\x1d21S9");
    expect(p).toMatchObject({ gtin: "06221234567890", expiryDate: "2028-06-30", batchNo: "PAN-FRESH-28", serialNo: "S9" });
  });
});

describe("price CSV", () => {
  it("rejects blank, zero and negative prices and reads quoted commas", () => {
    const { diffs, invalidRows } = parsePriceCsv(
      'item_code,brand_name_en,regulated_price\nEG-CETAL-500,Cetal,\nEG-CURAM-1G,"Curam, 1g",-5\nEG-X,"Drug, new",40',
      DEMO_CATALOG
    );
    expect(invalidRows).toBe(2);
    expect(diffs).toHaveLength(1);
    expect(diffs[0]).toMatchObject({ itemCode: "EG-X", brandNameEn: "Drug, new", newPrice: 40, isRxOnly: true });
  });
});

describe("insured returns", () => {
  const sale: OfflineSaleRecord = {
    offlineClientId: "S1",
    createdAt: new Date().toISOString(),
    posDevice: "P",
    cashier: "c",
    customerName: "Mona",
    isReturn: false,
    insuranceCompany: "MetLife Egypt",
    insurerShare: 80,
    patientShare: 20,
    lines: [line({ qty: 2, unitPrice: 50, gs1SerialNo: "S1" })],
    payments: [
      { method: "Cash", amount: 20 },
      { method: "Insurance Share", amount: 80 },
    ],
    subtotal: 100,
    taxTotal: 0,
    grandTotal: 100,
    syncStatus: "queued",
  };

  it("refunds only the patient's share and reverses the insurer's", () => {
    const ret = createQuarantineReturnSale(sale, ["a"], "x", "Cash", "c", { a: 1 });
    expect(ret.grandTotal).toBe(-50);
    expect(ret.payments).toEqual([
      { method: "Cash", amount: -10 },
      { method: "Insurance Share", amount: -40, reference: "MetLife Egypt" },
    ]);
    const snap = computeOwnerDashboardSnapshot([sale, ret], DEMO_CATALOG, new Set());
    expect(snap.insuranceReceivable).toBe(40);
    expect(snap.topItems[0].qty).toBe(1);
  });

  it("allows a serial again only after it was returned", () => {
    expect(isSerialSold([sale], "EG-LAROCHE-SPF50", "S1")).toBe(true);
    const ret = createQuarantineReturnSale(sale, ["a"], "x");
    expect(isSerialSold([sale, ret], "EG-LAROCHE-SPF50", "S1")).toBe(false);
  });
});
