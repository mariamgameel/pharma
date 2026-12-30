import { DrugBatch, PharmacyItem } from "../types/pharmacy";
import { localDateIso } from "./localTime";

export interface ExpiryStatus {
  daysLeft: number;
  isExpired: boolean;
  isNearExpiry: boolean;
}

export function evaluateExpiry(
  expiryDateIso: string,
  warningDays = 60,
  referenceDateIso = localDateIso()
): ExpiryStatus {
  const expMs = Date.parse(`${expiryDateIso}T00:00:00Z`);
  const refMs = Date.parse(`${referenceDateIso}T00:00:00Z`);
  const daysLeft = Math.floor((expMs - refMs) / 86_400_000);
  return {
    daysLeft,
    isExpired: daysLeft <= 0,
    isNearExpiry: daysLeft > 0 && daysLeft <= warningDays,
  };
}

/** Pick earliest non-expired batch with stock > 0 (FEFO - STK-02). */
export function pickFefoBatch(
  batches: DrugBatch[],
  requiredUnits = 1,
  referenceDateIso = localDateIso()
): DrugBatch | undefined {
  return [...batches]
    .filter((b) => b.qtyInSmallestUnit >= requiredUnits && !evaluateExpiry(b.expiryDate, 60, referenceDateIso).isExpired)
    .sort((a, b) => a.expiryDate.localeCompare(b.expiryDate))[0];
}

export type AlternativeSort = "stock" | "price" | "margin";

/** Find drug alternatives sharing active ingredient + strength + dosage form (CAT-03, POS-12). */
export function findAlternatives(
  item: PharmacyItem,
  catalog: PharmacyItem[],
  sortBy: AlternativeSort = "stock"
): Array<PharmacyItem & { totalStock: number; margin: number }> {
  const candidates = catalog
    .filter(
      (c) =>
        c.itemCode !== item.itemCode &&
        c.activeIngredientSignature === item.activeIngredientSignature &&
        c.dosageForm === item.dosageForm
    )
    .map((c) => {
      const totalStock = c.batches
        .filter((b) => !evaluateExpiry(b.expiryDate).isExpired)
        .reduce((sum, b) => sum + b.qtyInSmallestUnit, 0);
      return {
        ...c,
        totalStock,
        margin: Number((c.packPrice - c.costPerPack).toFixed(2)),
      };
    });

  if (sortBy === "price") {
    return candidates.sort((a, b) => a.packPrice - b.packPrice || b.totalStock - a.totalStock);
  }
  if (sortBy === "margin") {
    return candidates.sort((a, b) => b.margin - a.margin || b.totalStock - a.totalStock);
  }
  return candidates.sort((a, b) => b.totalStock - a.totalStock || a.packPrice - b.packPrice);
}
