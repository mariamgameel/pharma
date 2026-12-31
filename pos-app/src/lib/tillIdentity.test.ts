import { beforeEach, expect, it, vi } from "vitest";

const kv = new Map<string, unknown>();
const sales: unknown[] = [];
vi.mock("./offlineDb", () => ({
  loadKvState: async (k: string) => kv.get(k) ?? null,
  saveKvState: async (k: string, v: unknown) => void kv.set(k, v),
  listOfflineSales: async () => sales,
}));

import { callErp, TILL_DISCONNECTED } from "./sync";
import { connectTill, ERP_CONFIG, loadTill } from "./tillIdentity";

const answer = { device: "TILL-2", key: "secret", company: "Al Shifa", pos_profile: "Giza" };
const reply = (status: number, body: unknown) => vi.fn(async (_url: string, _init: RequestInit) => new Response(JSON.stringify(body), { status }));

beforeEach(() => {
  kv.clear();
  sales.length = 0;
});

it("is no till until connected, then uses its own company, branch, device and key", async () => {
  expect(await loadTill()).toBe(false);
  vi.stubGlobal("fetch", reply(200, { message: answer }));
  expect(await connectTill("abcd-2345")).toEqual({ ok: true });
  expect(await loadTill()).toBe(true);
  expect(ERP_CONFIG).toMatchObject({ company: "Al Shifa", posProfile: "Giza", deviceCode: "TILL-2" });

  const call = reply(200, { message: {} });
  vi.stubGlobal("fetch", call);
  await callErp(ERP_CONFIG, "security.get_till_staff", {});
  expect(call.mock.calls[0][1].headers).toMatchObject({ "X-Till-Device": "secret" });
});

it("tells the back office which branch's data it holds, and keeps its identity when refused", async () => {
  const call = reply(417, { exception: "ValidationError: This computer still holds the data" });
  vi.stubGlobal("fetch", call);
  const sent = () => JSON.parse(String(call.mock.calls.at(-1)![1].body)).pos_profile;
  await connectTill("X");
  expect(sent()).toBeUndefined();
  sales.push({}); // from a version that knew only the demo branch
  await connectTill("X");
  expect(sent()).toBe("Main Branch POS");
  kv.set("till_identity", answer);
  expect((await connectTill("X")).ok).toBe(false);
  expect(sent()).toBe("Giza");
  expect(kv.get("till_identity")).toBe(answer);
});

it("says so when its key no longer counts, but not for other refusals", async () => {
  const lost = vi.fn();
  vi.stubGlobal("dispatchEvent", (e: Event) => lost(e.type));
  vi.stubGlobal("fetch", reply(403, { exception: "PermissionError: Not permitted." }));
  await callErp(ERP_CONFIG, "x.y", {});
  expect(lost).not.toHaveBeenCalled();
  vi.stubGlobal("fetch", reply(403, { exception: "frappe.exceptions.PermissionError: This till is not connected to the back office." }));
  await callErp(ERP_CONFIG, "x.y", {});
  expect(lost).toHaveBeenCalledWith(TILL_DISCONNECTED);
});
