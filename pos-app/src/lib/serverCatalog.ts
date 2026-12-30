import type { Approval } from "./approval";
import { CartLine, OfflineSaleRecord, PharmacyItem } from "../types/pharmacy";
import { lineUnits } from "./cartRules";

/** Longest list drawn at once; a real pharmacy has thousands of items. */
export const MAX_ROWS = 100;

/** A stock count or quarantine decision approved here, for the back office to post. */
export interface StockChange {
  id: string;
  kind: "count" | "release" | "dispose";
  createdAt: string;
  approvedBy: string;
  approval?: Approval;
  returnId?: string;
  lines: { itemCode: string; batchNo: string; delta: number }[];
  syncStatus: "queued" | "synced";
  /** Why the back office refused it, or that it waits for the shift to close. */
  note?: string;
}

/** Items, prices and stock as the back office last gave them. */
export interface ServerCatalog {
  version: string;
  fetchedAt: string;
  items: PharmacyItem[];
  skipped: { item_code: string; name: string; reason: "no_batch_tracking" | "no_price" }[];
  /** Sales and changes made here that this copy does not include yet. */
  pendingSaleIds: string[];
  pendingChangeIds: string[];
}

export function toPharmacyItem(r: any): PharmacyItem {
  // Left out by the back office unless the person signed in may see what goods cost.
  const unitCost = Number(r.unit_cost) || 0;
  return {
    itemCode: r.item_code,
    brandNameAr: r.name_ar,
    brandNameEn: r.name_en,
    genericName: r.generic,
    activeIngredientSignature: r.signature,
    dosageForm: r.dosage_form,
    shelf: r.shelf || undefined,
    gtin: r.gtin,
    egsCode: r.egs_code,
    packPrice: r.pack_price,
    unitsPerPack: r.units_per_pack,
    unitLabelAr: r.unit_ar,
    unitLabelEn: r.unit_en,
    costPerPack: Number((unitCost * r.units_per_pack).toFixed(2)),
    vatRate: r.vat_rate,
    isRxOnly: r.is_rx_only,
    controlledSchedule: r.schedule,
    batches: r.batches.map((b: any) => ({
      batchNo: b.batch_no,
      expiryDate: b.expiry,
      qtyInSmallestUnit: b.qty,
      costPerSmallestUnit: unitCost,
    })),
  };
}

export function releaseLines(lines: CartLine[]): StockChange["lines"] {
  return lines.map((l) => ({ itemCode: l.itemCode, batchNo: l.batchNo, delta: lineUnits(l) }));
}

/** Back-office stock adjusted for what this till has done since. Returns sit in quarantine, so they add nothing here. */
export function applyLocalChanges(
  base: ServerCatalog,
  sales: OfflineSaleRecord[],
  changes: StockChange[]
): PharmacyItem[] {
  const delta = new Map<string, number>();
  const add = (itemCode: string, batchNo: string, units: number) => {
    const key = `${itemCode}:${batchNo}`;
    delta.set(key, (delta.get(key) || 0) + units);
  };
  const pendingSales = new Set(base.pendingSaleIds);
  for (const s of sales) {
    if (s.isReturn || (s.createdAt <= base.fetchedAt && !pendingSales.has(s.offlineClientId))) continue;
    for (const l of s.lines) add(l.itemCode, l.batchNo, -lineUnits(l));
  }
  const pendingChanges = new Set(base.pendingChangeIds);
  for (const c of changes) {
    // Disposed goods were never on the shelf.
    if (c.kind === "dispose" || (c.createdAt <= base.fetchedAt && !pendingChanges.has(c.id))) continue;
    for (const l of c.lines) add(l.itemCode, l.batchNo, l.delta);
  }
  if (delta.size === 0) return base.items;
  return base.items.map((item) => {
    if (!item.batches.some((b) => delta.has(`${item.itemCode}:${b.batchNo}`))) return item;
    return {
      ...item,
      batches: item.batches.map((b) => ({
        ...b,
        qtyInSmallestUnit: Math.max(0, b.qtyInSmallestUnit + (delta.get(`${item.itemCode}:${b.batchNo}`) || 0)),
      })),
    };
  });
}
