import { describe, expect, it } from "vitest";
import { CartLine } from "../types/pharmacy";
import { computeInsuranceSplit } from "./insurance";

function makeLine(overrides: Partial<CartLine> = {}): CartLine {
  return {
    id: "L1",
    itemCode: "EG-PANADOL-500",
    brandNameAr: "بنادول",
    brandNameEn: "Panadol",
    batchNo: "B1",
    expiryDate: "2028-01-01",
    sellingUnit: "pack",
    unitsPerPack: 2,
    qty: 1,
    unitPrice: 100,
    discountPct: 0,
    vatRate: 0,
    isControlled: false,
    ...overrides,
  };
}

describe("computeInsuranceSplit", () => {
  it("splits each line by copay percentage and caps patient share", () => {
    const res = computeInsuranceSplit([makeLine({ unitPrice: 1000 })], 20, 150);
    expect(res.patientShare).toBe(150);
    expect(res.insurerShare).toBe(850);
  });

  it("applies the co-pay limit once per visit, not per item", () => {
    const res = computeInsuranceSplit([1, 2, 3].map((i) => makeLine({ id: `L${i}`, unitPrice: 1000 })), 20, 100);
    expect(res.patientShare).toBe(100);
    expect(res.insurerShare).toBe(2900);
    expect(res.lines.reduce((s, l) => s + l.patientShare, 0)).toBeCloseTo(100, 2);
  });

  it("follows the contract's rules for single items", () => {
    const rules = [
      { itemCode: "NO", covered: false, copayPct: null, needsApproval: false },
      { itemCode: "HALF", covered: true, copayPct: 50, needsApproval: true },
    ];
    const res = computeInsuranceSplit([makeLine({ itemCode: "NO" }), makeLine({ itemCode: "HALF" }), makeLine()], 10, 20, rules);
    // The item that isn't covered is paid in full, on top of the limit.
    expect(res).toMatchObject({ patientShare: 120, insurerShare: 180, needsApproval: true });
  });

  it("includes VAT and discounts in the split", () => {
    const res = computeInsuranceSplit([makeLine({ unitPrice: 200, discountPct: 10, vatRate: 0.14 })], 25, 0);
    // net = 180, with 14% VAT = 205.20 -> 25% patient = 51.30, insurer = 153.90
    expect(res.patientShare).toBe(51.3);
    expect(res.insurerShare).toBe(153.9);
  });
});
