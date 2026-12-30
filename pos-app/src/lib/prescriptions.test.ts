import { describe, expect, it } from "vitest";
import { DEMO_CATALOG } from "../data/demoCatalog";
import { PrescriptionRecord } from "../types/pharmacy";
import { cartFromPrescription, checkPrescription, findPrescription, newPrescriptionId, prescriptionLines } from "./prescriptions";

const line = (itemCode: string, qty: number) => ({ itemCode, qty, dispensedBefore: 0, doseAr: "", doseEn: "1x2", warnings: "" });
const rx = (over: Partial<PrescriptionRecord> = {}): PrescriptionRecord => ({
  id: "RX-T1", patientName: "Mona", patientPhone: "010", prescriberName: "Dr", prescriberLicenseNo: "", date: "2026-12-29",
  items: [line("EG-HIBIOTIC-1G", 4)], recordedBy: "p", createdAt: "2026-12-29T08:00:00Z", syncStatus: "queued", ...over,
});
const cart = (itemCode: string, qty: number) =>
  [{ ...cartFromPrescription(rx({ items: [line("EG-HIBIOTIC-1G", 1)] }), [], DEMO_CATALOG).lines[0], itemCode, qty, sellingUnit: "unit" as const }];
const sold = (qty: number, over = {}) =>
  ({ prescriptionRef: "RX-T1", createdAt: "2026-12-29T09:00:00Z", isReturn: qty < 0, lines: cart("EG-HIBIOTIC-1G", qty), ...over }) as any;
const check = (c: any, sales: any[] = [], r = rx(), phone?: string) => checkPrescription("rx-t1", [r], c, sales, DEMO_CATALOG, phone, 90, "2026-12-29");

describe("prescriptions", () => {
  it("is found by either number, whatever the letter case", () => {
    const r = rx({ serverName: "RX-2026-00001" });
    expect(findPrescription(" rx-2026-00001 ", [r])).toBe(r);
    expect(findPrescription("", [r])).toBeUndefined();
    expect(newPrescriptionId([])).toMatch(/^RX-T\d{6}-[A-Z0-9]{5}$/);
  });

  it("allows prescribed items and an equal medicine, but nothing else", () => {
    expect(check(cart("EG-HIBIOTIC-1G", 2))).toHaveProperty("rx");
    expect(check(cart("EG-CURAM-1G", 2))).toHaveProperty("rx"); // same active ingredient
    expect(check(cart("EG-NIGHTCALM-3MG", 1))).toMatchObject({ problem: { kind: "not_covered" } });
    expect(check(cart("EG-HIBIOTIC-1G", 1), [], rx(), "011")).toMatchObject({ problem: { kind: "other_patient" } });
  });

  it("expires, and can't be dated in the future", () => {
    const on = (date: string, days?: number) => checkPrescription("rx-t1", [rx({ date })], cart("EG-HIBIOTIC-1G", 1), [], DEMO_CATALOG, undefined, days, "2026-12-29");
    expect(on("2026-09-30")).toHaveProperty("rx"); // 90 days
    expect(on("2026-09-29")).toMatchObject({ problem: { kind: "too_old", days: 90 } });
    expect(on("2026-12-20", 7)).toMatchObject({ problem: { kind: "too_old", days: 7 } });
    expect(on("2026-12-30")).toMatchObject({ problem: { kind: "future_date" } });
    expect(on("")).toMatchObject({ problem: { kind: "too_old" } });
  });

  it("cannot be used for more than was prescribed, across sales and returns", () => {
    expect(check(cart("EG-HIBIOTIC-1G", 5))).toMatchObject({ problem: { kind: "too_much" } });
    expect(check(cart("EG-HIBIOTIC-1G", 2), [sold(3)])).toMatchObject({ problem: { kind: "too_much" } });
    expect(check(cart("EG-HIBIOTIC-1G", 2), [sold(3), sold(-1)])).toHaveProperty("rx");
  });

  it("does not count sales twice after a refresh from the back office", () => {
    const r = rx({ importedAt: "2026-12-29T10:00:00Z", items: [{ ...line("EG-HIBIOTIC-1G", 4), dispensedBefore: 3 }] });
    expect(prescriptionLines(r, [sold(3)], DEMO_CATALOG)[0]).toMatchObject({ dispensed: 3, remaining: 1 });
  });

  it("fills the cart with what is owed and reports what is out of stock", () => {
    const r = rx({ items: [line("EG-HIBIOTIC-1G", 4), line("EG-AUGMENTIN-1G", 2)] });
    const out = cartFromPrescription(r, [sold(1)], DEMO_CATALOG);
    expect(out.lines).toHaveLength(1);
    expect(out.lines[0]).toMatchObject({ sellingUnit: "unit", qty: 3 });
    expect(out.missing.map((i) => i.itemCode)).toEqual(["EG-AUGMENTIN-1G"]);
  });
});

it("keeps counting a sale the back office had not received when the copy was refreshed", () => {
  const r = rx({ importedAt: "2026-12-29T10:00:00Z", pendingSaleIds: ["S1"] });
  expect(prescriptionLines(r, [sold(3, { offlineClientId: "S1" })], DEMO_CATALOG)[0].remaining).toBe(1);
});
