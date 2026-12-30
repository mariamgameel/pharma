import { describe, expect, it } from "vitest";
import { CfdSnapshot, publishCfdState } from "./cfd";

describe("Customer-Facing Display (POS-14)", () => {
  it("publishes cart snapshots cleanly to localStorage", () => {
    const store = new Map<string, string>();
    (globalThis as any).localStorage = {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => store.set(k, v),
    };
    const snap: CfdSnapshot = {
      pharmacyName: "Nexus Pharmacy",
      currency: "EGP",
      lines: [{ nameAr: "بانادول", nameEn: "Panadol", qty: 2, unitPrice: 25, discountPct: 0, lineTotal: 50 }],
      subtotal: 50,
      taxTotal: 0,
      grandTotal: 50,
      insurerShare: 0,
      patientDue: 45,
      loyaltyDiscount: 5,
      updatedAt: "2026-12-30T10:00:00Z",
    };
    publishCfdState(snap);
    const stored = JSON.parse(localStorage.getItem("nexus_pharma_cfd_latest") || "null");
    expect(stored?.patientDue).toBe(45);
    expect(stored?.lines?.length).toBe(1);
  });
});
