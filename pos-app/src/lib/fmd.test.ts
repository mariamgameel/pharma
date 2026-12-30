import { describe, expect, it } from "vitest";
import { verifyFmdPackBeforeSale } from "./fmd";

describe("EU FMD pre-checkout verification (CMP-EU-01)", () => {
  it("hard-blocks dispensing when anti-tampering seal is broken (Art. 30)", async () => {
    const res = await verifyFmdPackBeforeSale("http://127.0.0.1:8040", {
      tenantId: "de-demo",
      gtin: "04150123456789",
      serialNo: "SN-999",
      batchNo: "B1",
      expiryDate: "2027-06-30",
      tamperSealBroken: true,
    });
    expect(res.allowDispense).toBe(false);
    expect(res.status).toBe("blocked_art30_falsification");
  });
});
