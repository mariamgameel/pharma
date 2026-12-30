import { beforeEach, expect, it, vi } from "vitest";

const kv = new Map<string, unknown>();
vi.mock("./offlineDb", () => ({
  loadKvState: async (k: string) => kv.get(k) ?? null,
  saveKvState: async (k: string, v: unknown) => void kv.set(k, v),
}));
const answer = vi.hoisted(() => ({ value: {} as { data?: unknown; reason?: string } }));
vi.mock("./sync", () => ({ callErp: async () => answer.value }));

import { checkOffline, checkPin, rememberPin, StaffMember } from "./staff";

const sara: StaffMember = {
  user: "sara", full_name: "Sara", role: "pharmacist", can_approve: true, can_view_phi: true, can_view_cost: true, pin_stamp: "s1",
};
const cfg = { erpBaseUrl: "", company: "", posProfile: "" };
const DAY = 86_400_000;
beforeEach(() => {
  kv.clear();
  answer.value = {};
});

it("works offline only after the back office has accepted the PIN here", async () => {
  expect(await checkPin(cfg, sara, "7305", "sign_in")).toEqual({ ok: false, reason: "offline_unknown" });
  answer.value = { data: { ok: true } };
  expect(await checkPin(cfg, sara, "7305", "sign_in")).toEqual({ ok: true });
  answer.value = {};
  expect(await checkPin(cfg, sara, "7305", "approve")).toEqual({ ok: true });
  expect(await checkPin(cfg, sara, "7306", "approve")).toMatchObject({ reason: "wrong", left: 4 });
});

it("never uses the offline copy when the back office answers", async () => {
  await rememberPin(sara, "7305");
  answer.value = { data: { ok: false, reason: "not_allowed" } };
  expect(await checkPin(cfg, sara, "7305", "sign_in")).toEqual({ ok: false, reason: "not_allowed" });
  answer.value = { reason: "HTTP 403" };
  expect(await checkPin(cfg, sara, "7305", "sign_in")).toMatchObject({ ok: false, reason: "refused" });
});

it("forgets a changed PIN and one not checked for a week", async () => {
  await rememberPin(sara, "7305", 0);
  expect(await checkOffline({ ...sara, pin_stamp: "s2" }, "7305", DAY)).toMatchObject({ reason: "offline_unknown" });
  expect(await checkOffline(sara, "7305", 8 * DAY)).toMatchObject({ reason: "offline_unknown" });
  expect(await checkOffline(sara, "7305", 6 * DAY)).toEqual({ ok: true });
});

it("locks after five wrong offline tries, then opens again", async () => {
  await rememberPin(sara, "7305", 0);
  for (let i = 0; i < 5; i++) await checkOffline(sara, "0000", 1000);
  expect(await checkOffline(sara, "7305", 2000)).toMatchObject({ reason: "locked" });
  expect(await checkOffline(sara, "7305", 1000 + 11 * 60_000)).toEqual({ ok: true });
});

it("keeps cashiers from approving and stores no readable PIN or key", async () => {
  expect(await checkPin(cfg, { ...sara, can_approve: false }, "7305", "approve")).toEqual({ ok: false, reason: "not_allowed" });
  await rememberPin(sara, "7305");
  expect((kv.get("pin_key") as CryptoKey).extractable).toBe(false);
  expect(JSON.stringify([...kv])).not.toContain("7305");
});
