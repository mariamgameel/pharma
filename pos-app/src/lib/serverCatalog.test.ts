import { describe, expect, it } from "vitest";
import { applyLocalChanges, ServerCatalog, StockChange } from "./serverCatalog";

const T = "2026-12-29T10:00:00Z";
const base = (over: Partial<ServerCatalog> = {}): ServerCatalog => ({
  version: "v", fetchedAt: T, skipped: [], pendingSaleIds: [], pendingChangeIds: [],
  items: [{ itemCode: "A", unitsPerPack: 2, batches: [{ batchNo: "B", expiryDate: "2028-01-01", qtyInSmallestUnit: 10, costPerSmallestUnit: 1 }] } as any],
  ...over,
});
const sale = (id: string, createdAt: string, over = {}) =>
  ({ offlineClientId: id, createdAt, isReturn: false, lines: [{ itemCode: "A", batchNo: "B", qty: 1, sellingUnit: "pack", unitsPerPack: 2 }], ...over }) as any;
const change = (kind: StockChange["kind"], id: string, createdAt: string, delta: number): StockChange =>
  ({ id, kind, createdAt, approvedBy: "p", lines: [{ itemCode: "A", batchNo: "B", delta }], syncStatus: "queued" });
const qty = (...a: Parameters<typeof applyLocalChanges>) => applyLocalChanges(...a)[0].batches[0].qtyInSmallestUnit;

const before = "2026-12-29T09:00:00Z";
const after = "2026-12-29T11:00:00Z";

describe("stock from the back office", () => {
  it("counts each sale once: here until the back office's copy includes it", () => {
    expect(qty(base(), [sale("S1", before)], [])).toBe(10); // already in the copy
    expect(qty(base({ pendingSaleIds: ["S1"] }), [sale("S1", before)], [])).toBe(8); // was not sent yet
    expect(qty(base(), [sale("S2", after, { syncStatus: "synced" })], [])).toBe(8); // sent since, copy still old
  });

  it("does not put returns back on the shelf until they are released", () => {
    const ret = sale("R1", after, { isReturn: true });
    expect(qty(base(), [ret], [])).toBe(10);
    expect(qty(base(), [ret], [change("release", "C1", after, 2)])).toBe(12);
    expect(qty(base(), [ret], [change("dispose", "C1", after, 2)])).toBe(10);
  });

  it("keeps an approved count until the back office has it, and never goes below zero", () => {
    expect(qty(base({ pendingChangeIds: ["C1"] }), [], [change("count", "C1", before, -3)])).toBe(7);
    expect(qty(base(), [], [change("count", "C1", before, -3)])).toBe(10);
    expect(qty(base(), [], [change("count", "C1", after, -30)])).toBe(0);
  });
});
