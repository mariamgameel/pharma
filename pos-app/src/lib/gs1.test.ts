import { describe, expect, it } from "vitest";
import { GS, parseGs1DataMatrix } from "./gs1";
import { evaluateExpiry, findAlternatives, pickFefoBatch } from "./expiry";
import { DEMO_CATALOG } from "../data/demoCatalog";

describe("GS1 DataMatrix Parser (POS-01, POS-02)", () => {
  it("parses raw GS1 DataMatrix with AIM prefix and GS separator", () => {
    const raw = `]d201062212345678901727060010LOT45A${GS}21SER987654`;
    const parsed = parseGs1DataMatrix(raw);
    expect(parsed.isGs1).toBe(true);
    expect(parsed.gtin).toBe("06221234567890");
    expect(parsed.expiryDate).toBe("2027-06-30");
    expect(parsed.batchNo).toBe("LOT45A");
    expect(parsed.serialNo).toBe("SER987654");
  });

  it("parses 1D EAN-13 barcode", () => {
    const parsed = parseGs1DataMatrix("3337875737562");
    expect(parsed.isGs1).toBe(false);
    expect(parsed.gtin).toBe("3337875737562");
  });
});

describe("FEFO, Expiry Guard & Alternatives (POS-04, POS-12, STK-02)", () => {
  it("blocks expired batches and picks earliest non-expired FEFO batch", () => {
    const panadol = DEMO_CATALOG[0];
    const picked = pickFefoBatch(panadol.batches, 1, "2026-12-29");
    expect(picked?.batchNo).toBe("PAN-NEAR-27");
    const status = evaluateExpiry(picked!.expiryDate, 60, "2026-12-29");
    expect(status.isExpired).toBe(false);
    expect(status.isNearExpiry).toBe(true);
  });

  it("finds active-ingredient alternatives when Augmentin is out of stock", () => {
    const augmentin = DEMO_CATALOG[2];
    const byStock = findAlternatives(augmentin, DEMO_CATALOG, "stock");
    expect(byStock.map((x) => x.itemCode)).toEqual(["EG-HIBIOTIC-1G", "EG-CURAM-1G"]);

    const byMargin = findAlternatives(augmentin, DEMO_CATALOG, "margin");
    expect(byMargin[0].itemCode).toBe("EG-CURAM-1G");
  });
});
