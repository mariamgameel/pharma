import { CartLine, DeliveryOrderItem } from "../types/pharmacy";
import { StockChange } from "./serverCatalog";

/** A PIN approval. `proof` is the back office's signature on `details`; it is missing when the PIN was checked offline. */
export interface Approval {
  user: string;
  details: string;
  proof?: string;
}

/** Cart lines as the back office records them: smallest units, price before discount. */
export function saleItems(lines: CartLine[]) {
  return lines.map((line) => {
    // Convert to smallest unit consistently so qty * rate == exact line subtotal (fixes POS-03 pack double-charge bug)
    const smallestQty = line.sellingUnit === "pack" ? line.qty * line.unitsPerPack : line.qty;
    const smallestRate =
      line.sellingUnit === "pack" ? Number((line.unitPrice / Math.max(1, line.unitsPerPack)).toFixed(4)) : line.unitPrice;
    return {
      item_code: line.itemCode,
      batch_no: line.batchNo,
      gs1_serial_no: line.gs1SerialNo,
      fefo_override_reason: line.fefoOverrideReason || undefined,
      qty: smallestQty,
      rate: smallestRate,
      discount_percentage: line.discountPct,
    };
  });
}

// The back office compares these with what it is asked to record, so they must list the same things in the same order.
export const saleDetails = (id: string, lines: CartLine[]) =>
  JSON.stringify({ type: "sale", id, items: saleItems(lines).map((i) => [i.item_code, i.batch_no, i.qty, i.rate, i.discount_percentage]) });

export const stockDetails = (c: Pick<StockChange, "id" | "kind" | "returnId" | "lines">) =>
  JSON.stringify({ type: c.kind, id: c.id, return_id: c.returnId ?? null, lines: c.lines.map((l) => [l.itemCode, l.batchNo, l.delta]) });

export const deliveryDetails = (o: Pick<DeliveryOrderItem, "id" | "prescriptionRef" | "items">) =>
  JSON.stringify({ type: "delivery", id: o.id, prescription: o.prescriptionRef ?? null, items: o.items.map((i) => [i.itemCode, i.units]) });

export const approvalPayload = (a?: Approval) => (a?.proof ? { details: a.details, proof: a.proof } : undefined);
