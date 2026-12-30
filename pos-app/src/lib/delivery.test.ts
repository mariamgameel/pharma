import { describe, expect, it } from "vitest";
import { DEMO_CATALOG } from "../data/demoCatalog";
import { DeliveryOrderItem } from "../types/pharmacy";
import { deliverySale, heldSales, holdForDelivery, lockItems, mergeOrders, orderLines, orderTotal } from "./delivery";

const order = (over: Partial<DeliveryOrderItem> = {}): DeliveryOrderItem => ({
  id: "D1", channel: "Phone", customerName: "Mona", phone: "010", address: "x", items: [{ itemCode: "EG-PANADOL-500", units: 8 }],
  hasRx: false, deliveryFee: 25, createdAt: "2026-12-29T08:00:00Z", status: "Confirmed", syncStatus: "queued", editedAt: "1", ...over,
});
const stock = (items = DEMO_CATALOG) =>
  items.find((i) => i.itemCode === "EG-PANADOL-500")!.batches.reduce((s, b) => s + b.qtyInSmallestUnit, 0);
const reply = (o: any, result: string) => ({ results: [{ id: "D1", result, reason: "no" }], orders: o ? [{ id: "D1", version: "v2", items: [], ...o }] : [] });

describe("delivery orders", () => {
  it("picks real batches, and holds them until the order is delivered or comes back", () => {
    const { lines, missing } = orderLines(order(), DEMO_CATALOG);
    expect(missing).toEqual([]);
    const out = order({ items: lockItems(lines), status: "Out for Delivery" });
    expect(out.items.reduce((s, i) => s + i.units, 0)).toBe(8);
    expect(stock(holdForDelivery(DEMO_CATALOG, [out]))).toBe(stock() - 8);
    expect(stock(holdForDelivery(DEMO_CATALOG, [{ ...out, status: "Delivered" }]))).toBe(stock());
  });

  it("reports what is short instead of sending less", () => {
    expect(orderLines(order({ items: [{ itemCode: "EG-PANADOL-500", units: 9999 }] }), DEMO_CATALOG).missing).toEqual(["EG-PANADOL-500"]);
  });

  it("charges the goods at the price they left with, VAT and the fee", () => {
    const o = order({ items: [{ itemCode: "EG-LAROCHE-SPF50", units: 1 }] });
    const out = order({ items: lockItems(orderLines(o, DEMO_CATALOG).lines), status: "Out for Delivery" });
    const dearer = DEMO_CATALOG.map((i) => ({ ...i, packPrice: i.packPrice * 2 }));
    const sale = deliverySale(out, dearer, 0, "Cash", "c", "p");
    expect(sale.grandTotal).toBe(Number((890 * 1.14 + 25).toFixed(2)));
    expect(sale.payments).toEqual([{ method: "Cash", amount: sale.grandTotal }]);
    expect(orderTotal(out, dearer, 0)).toBe(sale.grandTotal);
    expect(sale.offlineClientId).toBe(deliverySale(out, DEMO_CATALOG, 0, "Card", "x", "y").offlineClientId);
  });

  it("counts prescription goods with a driver as dispensed, except for the order itself", () => {
    const out = order({ status: "Out for Delivery", prescriptionRef: "RX1" });
    expect(heldSales([out], DEMO_CATALOG)).toHaveLength(1);
    expect(heldSales([out], DEMO_CATALOG, "D1")).toHaveLength(0);
  });

  it("keeps newer local edits and waiting orders, and takes the back office's version otherwise", () => {
    const sent = [order()];
    const answer = { status: "Cancelled" };
    expect(mergeOrders([order({ editedAt: "2" })], sent, reply(answer, "ok"))[0]).toMatchObject({ status: "Confirmed", version: "v2" });
    expect(mergeOrders(sent, sent, reply(answer, "changed_elsewhere"))[0]).toMatchObject({ status: "Cancelled", changedElsewhere: true });
    expect(mergeOrders(sent, sent, reply(answer, "waiting"))[0]).toBe(sent[0]);
    expect(mergeOrders(sent, sent, reply(null, "refused"))[0]).toMatchObject({ status: "Confirmed", syncNote: "no", syncStatus: "queued" });
    expect(mergeOrders([], [], reply({ status: "New" }, "ok"))).toHaveLength(1);
  });
});
