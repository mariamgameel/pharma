import { afterEach, describe, expect, it, vi } from "vitest";

const saved = vi.hoisted(() => ({ sales: [] as any[], writes: [] as any[], rx: [] as any[] }));
vi.mock("./offlineDb", () => ({
  listOfflineSales: async () => saved.sales,
  listPrescriptions: async () => saved.rx,
  savePrescription: async (r: any) => void (saved.rx = [r]),
  saveOfflineSale: async (s: any) => void saved.writes.push(s),
}));
import { setTillSession, syncAll, syncQueuedSales } from "./sync";

const config = { erpBaseUrl: "/erp", company: "C", posProfile: "P" };
const sale = {
  offlineClientId: "A1", createdAt: "2026-12-29T10:00:00Z", posDevice: "D", customerName: "Mona", customerPhone: "010",
  isReturn: false, syncStatus: "queued", payments: [], insurerShare: 0,
  lines: [{ itemCode: "X", batchNo: "B", sellingUnit: "pack", qty: 1, unitsPerPack: 2, unitPrice: 30, discountPct: 0 }],
};
const reply = (status: number, body: unknown) =>
  vi.stubGlobal("fetch", vi.fn(async (..._args: any[]) => new Response(JSON.stringify(body), { status })));

describe("syncQueuedSales", () => {
  afterEach(() => { vi.unstubAllGlobals(); saved.writes = []; });

  it("sends strips with the customer's phone and stores the invoice", async () => {
    saved.sales = [sale];
    reply(200, { message: { status: "synced", pos_invoice: "INV-1" } });
    expect(await syncQueuedSales(config)).toMatchObject({ synced: 1, failed: 0 });
    const sent = JSON.parse((fetch as any).mock.calls[0][1].body).payload_json;
    expect(sent.customer_phone).toBe("010");
    expect(sent.items[0]).toMatchObject({ qty: 2, rate: 15 });
    expect(saved.writes[0]).toMatchObject({ syncStatus: "synced", serverInvoice: "INV-1" });
  });

  it("says who sold, what the points were worth, and who is signed in now", async () => {
    saved.sales = [{ ...sale, cashier: "mona@x", loyaltyPointsRedeemed: 40, loyaltyDiscount: 2 }];
    reply(200, { message: { status: "synced", pos_invoice: "INV-1" } });
    const lastCall = () => (fetch as any).mock.calls.at(-1)[1];
    setTillSession("S-1");
    await syncQueuedSales(config);
    expect(JSON.parse(lastCall().body).payload_json).toMatchObject({ cashier: "mona@x", loyalty_points_redeemed: 40, loyalty_discount: 2 });
    expect(lastCall().headers["X-Till-Session"]).toBe("S-1");
    setTillSession(undefined);
    await syncQueuedSales(config);
    expect(lastCall().headers).not.toHaveProperty("X-Till-Session");
  });

  it("reports why the back office refused a sale and keeps it queued", async () => {
    saved.sales = [sale];
    reply(417, { _server_messages: JSON.stringify([JSON.stringify({ message: "No stock in <b>Main</b>" })]) });
    expect(await syncQueuedSales(config)).toMatchObject({ failed: 1, rejectedReason: "No stock in Main" });
    expect(saved.writes).toHaveLength(0);
  });

  it("gives no reason when the server is down", async () => {
    saved.sales = [sale];
    reply(502, {});
    expect((await syncQueuedSales(config)).rejectedReason).toBeUndefined();
  });
});

describe("syncAll", () => {
  afterEach(() => { vi.unstubAllGlobals(); saved.writes = []; });
  const shift = (id: string, closedAt: string, syncStatus?: "queued" | "synced") =>
    ({ shiftId: id, closedAt, openedAt: closedAt, cashier: "a", openingFloat: 0, expectedCash: 0, countedCash: 0, syncStatus }) as any;
  const track = (respond: (id: string) => Response) => {
    const sent: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init: any) => {
      const p = JSON.parse(init.body).payload_json;
      sent.push(p.till_prescription_id || p.shift_id || p.offline_client_id);
      const resp = respond(p.till_prescription_id || p.shift_id || p.offline_client_id);
      if (resp.ok) saved.sales = saved.sales.map((s) => (s.offlineClientId === p.offline_client_id ? { ...s, syncStatus: "synced" } : s));
      return resp;
    }));
    return sent;
  };
  const ok = () => new Response(JSON.stringify({ message: { status: "synced" } }), { status: 200 });
  const twoSales = () => [sale, { ...sale, offlineClientId: "B1", createdAt: "2026-12-29T20:00:00Z" }];

  it("sends each shift after its own sales and before later ones", async () => {
    saved.sales = twoSales();
    const sent = track(ok);
    const res = await syncAll(config, [shift("OLD", "2026-12-28T00:00:00Z"), shift("S2", "2026-12-29T21:00:00Z", "queued"), shift("S1", "2026-12-29T12:00:00Z", "queued")]);
    expect(sent).toEqual(["A1", "S1", "B1", "S2"]);
    expect(res).toMatchObject({ synced: 2, failed: 0, shiftsFailed: 0, syncedShiftIds: ["S1", "S2"] });
  });

  it("does not close a shift while the server is unreachable", async () => {
    saved.sales = [sale];
    const sent = track(() => new Response("", { status: 502 }));
    const res = await syncAll(config, [shift("S1", "2026-12-29T12:00:00Z", "queued")]);
    expect(sent).not.toContain("S1");
    expect(res).toMatchObject({ failed: 1, shiftsFailed: 1 });
  });

  it("closes the shift even if one of its sales was refused", async () => {
    saved.sales = twoSales();
    const sent = track((id) => (id === "A1" ? new Response(JSON.stringify({ exception: "No prescription" }), { status: 417 }) : ok()));
    const res = await syncAll(config, [shift("S1", "2026-12-29T12:00:00Z", "queued")]);
    expect(sent).toContain("S1");
    expect(res).toMatchObject({ synced: 1, failed: 1, syncedShiftIds: ["S1"], rejectedReason: "No prescription" });
  });

  it("sends a new prescription before the sale that needs it", async () => {
    saved.sales = [sale];
    saved.rx = [{ id: "RX-1", items: [], syncStatus: "queued" }];
    const sent = track(ok);
    const res = await syncAll(config, []);
    expect(sent).toEqual(["RX-1", "A1"]);
    expect(res.prescriptionsSent).toBe(1);
    expect(saved.rx[0].syncStatus).toBe("synced");
    saved.rx = [];
  });
});
