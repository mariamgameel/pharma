import { expect, it } from "vitest";
import { InsightsAnswer, visibleInsights } from "./insights";

it("hides a dismissed card for that day only", () => {
  const answer = { as_of: "", history_days: 28, needed_days: 14, cards: [{ id: "a" }, { id: "b" }] } as unknown as InsightsAnswer;
  expect(visibleInsights(answer, { a: "2026-01-02" }, "2026-01-02").map((c) => c.id)).toEqual(["b"]);
  expect(visibleInsights(answer, { a: "2026-01-02" }, "2026-01-03")).toHaveLength(2);
  expect(visibleInsights(null, {}, "2026-01-02")).toEqual([]);
});
