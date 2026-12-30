import { CartLine, DeliveryOrderItem, OfflineSaleRecord, PaymentSplit, PharmacyItem } from "../types/pharmacy";
import { lineUnits } from "./cartRules";
import { makeLine, pickLines } from "./prescriptions";

/** The back office's service item for the delivery charge. */
export const DELIVERY_FEE_ITEM = "DELIVERY-FEE";

export interface DeliverySettings {
  drivers: { name: string; full_name: string }[];
  fee: number;
  fee_vat_rate: number;
}

export const isOpenOrder = (o: DeliveryOrderItem) => o.status !== "Delivered" && o.status !== "Cancelled";

export function feeLine(fee: number, vatRate: number): CartLine {
  return {
    id: DELIVERY_FEE_ITEM,
    itemCode: DELIVERY_FEE_ITEM,
    brandNameAr: "رسوم التوصيل",
    brandNameEn: "Delivery fee",
    batchNo: "",
    expiryDate: "",
    sellingUnit: "unit",
    unitsPerPack: 1,
    qty: 1,
    unitPrice: fee,
    discountPct: 0,
    vatRate,
    isControlled: false,
  };
}

/** The order's goods as sale lines: the batches and prices it left with, or what would be picked now. */
export function orderLines(o: DeliveryOrderItem, catalog: PharmacyItem[]): { lines: CartLine[]; missing: string[] } {
  const lines: CartLine[] = [];
  const missing: string[] = [];
  const taken = new Map<string, number>();
  for (const i of o.items) {
    const item = catalog.find((c) => c.itemCode === i.itemCode);
    if (!item) {
      missing.push(i.itemCode);
    } else if (i.batchNo) {
      lines.push(makeLine(item, { batchNo: i.batchNo, expiryDate: i.expiryDate || "" }, i.units, `${o.id}-${lines.length}`, i.rate));
    } else {
      const picked = pickLines(item, i.units, taken, `${o.id}-${lines.length}`);
      lines.push(...picked.lines);
      if (picked.left > 0) missing.push(item.itemCode);
    }
  }
  return { lines, missing };
}

export function totalsOf(lines: CartLine[]) {
  const subtotal = Number(lines.reduce((s, l) => s + l.qty * l.unitPrice, 0).toFixed(2));
  const taxTotal = Number(lines.reduce((s, l) => s + l.qty * l.unitPrice * l.vatRate, 0).toFixed(2));
  return { subtotal, taxTotal, grandTotal: Number((subtotal + taxTotal).toFixed(2)) };
}

/** What the customer pays, fee included. Uses list prices, so it is right even while something is out of stock. */
export function orderTotal(o: DeliveryOrderItem, catalog: PharmacyItem[], feeVatRate: number): number {
  const goods = o.items.reduce((sum, i) => {
    const item = catalog.find((c) => c.itemCode === i.itemCode);
    if (!item) return sum;
    const rate = i.rate || item.packPrice / Math.max(1, item.unitsPerPack);
    return sum + i.units * rate * (1 + item.vatRate);
  }, 0);
  return Number((goods + o.deliveryFee * (1 + feeVatRate)).toFixed(2));
}

/** Fix the batches and prices as the order leaves the pharmacy. */
export function lockItems(lines: CartLine[]): DeliveryOrderItem["items"] {
  return lines.map((l) => ({
    itemCode: l.itemCode,
    units: lineUnits(l),
    batchNo: l.batchNo,
    expiryDate: l.expiryDate,
    rate: Number((l.sellingUnit === "pack" ? l.unitPrice / Math.max(1, l.unitsPerPack) : l.unitPrice).toFixed(4)),
  }));
}

/** Shelf stock without the goods that are out with drivers. They become a sale only when delivered. */
export function holdForDelivery(items: PharmacyItem[], orders: DeliveryOrderItem[]): PharmacyItem[] {
  const out = new Map<string, number>();
  for (const o of orders) {
    if (o.status !== "Out for Delivery") continue;
    for (const i of o.items) {
      if (i.batchNo) out.set(`${i.itemCode}:${i.batchNo}`, (out.get(`${i.itemCode}:${i.batchNo}`) || 0) + i.units);
    }
  }
  if (out.size === 0) return items;
  return items.map((item) =>
    item.batches.some((b) => out.has(`${item.itemCode}:${b.batchNo}`))
      ? {
          ...item,
          batches: item.batches.map((b) => ({
            ...b,
            qtyInSmallestUnit: Math.max(0, b.qtyInSmallestUnit - (out.get(`${item.itemCode}:${b.batchNo}`) || 0)),
          })),
        }
      : item
  );
}

export const deliverySaleId = (o: DeliveryOrderItem) => `DELSALE-${o.id}`;

/** The sale for a delivered order. Its ID comes from the order, so one order can never be sold twice. */
export function deliverySale(
  o: DeliveryOrderItem,
  catalog: PharmacyItem[],
  feeVatRate: number,
  method: PaymentSplit["method"],
  cashier: string,
  posDevice: string
): OfflineSaleRecord {
  const lines = orderLines(o, catalog).lines;
  if (o.deliveryFee > 0) lines.push(feeLine(o.deliveryFee, feeVatRate));
  const totals = totalsOf(lines);
  return {
    offlineClientId: deliverySaleId(o),
    createdAt: new Date().toISOString(),
    posDevice,
    cashier,
    customerName: o.customerName,
    customerPhone: o.phone || undefined,
    isReturn: false,
    prescriptionRef: o.prescriptionRef,
    lines,
    payments: [{ method, amount: totals.grandTotal, reference: o.paidOnline ? "Paid online" : undefined }],
    ...totals,
    syncStatus: "queued",
  };
}

/** Prescription medicines out with drivers count as dispensed, so the prescription can't be used again meanwhile. */
export function heldSales(orders: DeliveryOrderItem[], catalog: PharmacyItem[], exceptId?: string): OfflineSaleRecord[] {
  return orders
    .filter((o) => o.status === "Out for Delivery" && o.prescriptionRef && o.id !== exceptId)
    .map((o) => ({ ...deliverySale(o, catalog, 0, "Cash", "", ""), createdAt: "9999" }));
}

export function fromServer(r: any): DeliveryOrderItem {
  return {
    id: r.id,
    version: r.version,
    channel: r.channel,
    customerName: r.customer,
    phone: r.phone,
    address: r.address,
    note: r.note || undefined,
    items: r.items.map((i: any) => ({
      itemCode: i.item_code,
      units: i.qty,
      batchNo: i.batch_no || undefined,
      expiryDate: i.expiry || undefined,
      rate: i.rate || undefined,
    })),
    hasRx: r.has_rx,
    hasScan: r.has_scan,
    prescriptionRef: r.prescription || undefined,
    rxVerifiedBy: r.rx_verified_by || undefined,
    driver: r.driver || undefined,
    deliveryFee: r.delivery_fee,
    cancelReason: r.cancel_reason || undefined,
    receivedBy: r.received_by || undefined,
    paidOnline: r.paid_online || undefined,
    createdAt: r.created,
    status: r.status,
    syncStatus: "synced",
  };
}

/** Combine the back office's answer with this till's orders. `sent` is what was sent; orders edited since then stay. */
export function mergeOrders(
  local: DeliveryOrderItem[],
  sent: DeliveryOrderItem[],
  answer: { results: { id: string; result: string; reason?: string }[]; orders: any[] }
): DeliveryOrderItem[] {
  const server = new Map(answer.orders.map((r) => [r.id as string, fromServer(r)]));
  const results = new Map(answer.results.map((r) => [r.id, r]));
  const merged = local.map((o) => {
    const theirs = server.get(o.id);
    server.delete(o.id);
    const result = results.get(o.id);
    if (o.syncStatus === "queued") {
      const editedSince = sent.find((s) => s.id === o.id)?.editedAt !== o.editedAt;
      // Known to the server now, so the next change is based on this version.
      if (editedSince) return result?.result === "ok" && theirs ? { ...o, version: theirs.version } : o;
      if (result?.result === "refused") return { ...o, syncNote: result.reason };
      if (result?.result === "waiting" || !result) return o;
    }
    if (!theirs) return o;
    return {
      ...theirs,
      // Kept here only: the amount and time for the day's figures.
      codAmount: o.codAmount,
      deliveredAt: o.deliveredAt,
      dispatchedAt: o.dispatchedAt,
      changedElsewhere: result?.result === "changed_elsewhere" || undefined,
    };
  });
  return [...merged, ...server.values()];
}
