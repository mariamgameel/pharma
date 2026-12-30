import { describe, expect, it } from "vitest";
import { CartLine, PharmacyItem } from "../types/pharmacy";
import { checkCartInteractions } from "./interactions";

function makeItem(code: string, generic: string): PharmacyItem {
  return {
    itemCode: code,
    brandNameAr: code,
    brandNameEn: code,
    genericName: generic,
    activeIngredientSignature: `${generic.toLowerCase()}:500mg|tablet`,
    dosageForm: "Tablet",
    gtin: "",
    egsCode: "",
    packPrice: 50,
    unitsPerPack: 1,
    unitLabelAr: "علبة",
    unitLabelEn: "Box",
    costPerPack: 30,
    vatRate: 0,
    isRxOnly: true,
    controlledSchedule: "None",
    batches: [],
  };
}

function makeLine(code: string): CartLine {
  return {
    id: code,
    itemCode: code,
    brandNameAr: code,
    brandNameEn: code,
    batchNo: "B1",
    expiryDate: "2028-01-01",
    sellingUnit: "pack",
    unitsPerPack: 1,
    qty: 1,
    unitPrice: 50,
    discountPct: 0,
    vatRate: 0,
    isControlled: false,
  };
}

describe("checkCartInteractions", () => {
  it("flags Major warfarin + ibuprofen interaction", () => {
    const catalog = [makeItem("W1", "Warfarin 5mg"), makeItem("I1", "Ibuprofen 400mg")];
    const warnings = checkCartInteractions([makeLine("W1"), makeLine("I1")], catalog);
    expect(warnings).toHaveLength(1);
    expect(warnings[0].severity).toBe("Major");
  });

  it("returns empty array when no interacting ingredients are present", () => {
    const catalog = [makeItem("P1", "Paracetamol 500mg"), makeItem("V1", "Vitamin C 1000mg")];
    expect(checkCartInteractions([makeLine("P1"), makeLine("V1")], catalog)).toHaveLength(0);
  });
});
