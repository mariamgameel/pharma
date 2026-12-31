import { describe, expect, it } from "vitest";
import type { PrescriptionRecord } from "../types/pharmacy";
import { buildRxLabelsHtml } from "./rxLabels";

describe("prescription labels", () => {
  it("hold no script, which the till's security rules would block", () => {
    const rx = { id: "RX-1", date: "2026-01-01", patientName: "<script>x</script>", recordedBy: "sara", items: [{ itemCode: "PAN", doseEn: "1x3" }] };
    const html = buildRxLabelsHtml(rx as unknown as PrescriptionRecord, []);
    expect(html).toContain("1x3");
    expect(html).not.toMatch(/<script|\son\w+=/i);
  });
});
