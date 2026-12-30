import { describe, expect, it } from "vitest";
import { newDataKey, openValue, removable, sealValue } from "./protect";

describe("stored patient data", () => {
  it("is unreadable without the key, and can't be passed off as another record", async () => {
    const key = await newDataKey();
    const sealed = await sealValue(key, "prescriptions/RX-1", { patientName: "Mona" });
    expect(new TextDecoder().decode(sealed.data)).not.toContain("Mona");
    expect(await openValue(key, "prescriptions/RX-1", sealed)).toEqual({ patientName: "Mona" });
    await expect(openValue(key, "prescriptions/RX-2", sealed)).rejects.toThrow();
    await expect(openValue(await newDataKey(), "prescriptions/RX-1", sealed)).rejects.toThrow();
    await expect(crypto.subtle.exportKey("raw", key)).rejects.toThrow();
  });

  it("is removed after 90 days only when nothing still needs it", () => {
    const now = Date.parse("2026-12-30T00:00:00Z");
    const old = "2026-06-01T00:00:00Z";
    const sale = (offlineClientId: string, over = {}) => ({ offlineClientId, createdAt: old, syncStatus: "synced", isReturn: false, ...over }) as any;
    const rx = (id: string, over = {}) => ({ id, createdAt: old, syncStatus: "synced", ...over }) as any;
    const out = removable(
      [
        sale("OLD"),
        sale("NEW", { createdAt: "2026-12-01T00:00:00Z" }),
        sale("UNSENT", { syncStatus: "queued" }),
        sale("CONFLICT", { syncStatus: "conflict" }),
        sale("RET-WAITING", { isReturn: true }),
        sale("RET-DONE", { isReturn: true }),
        sale("COUNTS-FOR-RX", { prescriptionRef: "SRV-2" }),
      ],
      [rx("RX-OLD"), rx("RX-UNSENT", { syncStatus: "queued", serverName: "SRV-2" })],
      [{ returnId: "RET-DONE" } as any],
      now
    );
    expect(out).toEqual({ sales: ["OLD", "RET-DONE"], prescriptions: ["RX-OLD"] });
  });
});
