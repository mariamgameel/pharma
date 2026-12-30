import { CartLine, OfflineSaleRecord, PharmacyItem } from "../types/pharmacy";
import { evaluateExpiry } from "./expiry";

/** Quantity of a line in the smallest sellable unit (POS-03). */
export function lineUnits(line: CartLine): number {
  return Math.abs(line.qty) * (line.sellingUnit === "pack" ? Math.max(1, line.unitsPerPack) : 1);
}

/** Smallest units of a batch already claimed by cart lines, optionally ignoring one line. */
export function reservedUnits(lines: CartLine[], itemCode: string, batchNo: string, exceptLineId?: string): number {
  return lines
    .filter((l) => l.itemCode === itemCode && l.batchNo === batchNo && l.id !== exceptLineId)
    .reduce((sum, l) => sum + lineUnits(l), 0);
}

/** The item with its batch quantities reduced by what the cart already holds. */
export function withCartReservations(item: PharmacyItem, lines: CartLine[]): PharmacyItem {
  return {
    ...item,
    batches: item.batches.map((b) => ({
      ...b,
      qtyInSmallestUnit: Math.max(0, b.qtyInSmallestUnit - reservedUnits(lines, item.itemCode, b.batchNo)),
    })),
  };
}

/** Highest quantity this line can hold in its selling unit; may be 0. */
export function maxQtyForLine(line: CartLine, lines: CartLine[], catalog: PharmacyItem[]): number {
  const batch = catalog.find((i) => i.itemCode === line.itemCode)?.batches.find((b) => b.batchNo === line.batchNo);
  if (!batch) return 0;
  const free = batch.qtyInSmallestUnit - reservedUnits(lines, line.itemCode, line.batchNo, line.id);
  const max = Math.max(0, Math.floor(free / (line.sellingUnit === "pack" ? Math.max(1, line.unitsPerPack) : 1)));
  return line.gs1SerialNo ? Math.min(1, max) : max; // one serial = one physical pack
}

/** First line that can no longer be sold (expired, or more than the batch holds). */
export function findUnsellableLine(
  lines: CartLine[],
  catalog: PharmacyItem[]
): { line: CartLine; reason: "expired" | "stock" } | null {
  for (const line of lines) {
    if (evaluateExpiry(line.expiryDate).isExpired) return { line, reason: "expired" };
    if (line.qty > maxQtyForLine(line, lines, catalog)) return { line, reason: "stock" };
  }
  return null;
}

/** Compare GTIN-8/12/13/14 codes regardless of zero padding. */
export function gtinMatches(a: string, b: string): boolean {
  const isGtin = (s: string) => /^\d{8}$|^\d{12,14}$/.test(s);
  return isGtin(a) && isGtin(b) && a.padStart(14, "0") === b.padStart(14, "0");
}

/** True when this pack serial was sold here and not returned since. */
export function isSerialSold(sales: OfflineSaleRecord[], itemCode: string, serial: string): boolean {
  let net = 0;
  for (const s of sales) {
    for (const l of s.lines) {
      if (l.itemCode === itemCode && l.gs1SerialNo === serial) net += l.qty;
    }
  }
  return net > 0;
}
