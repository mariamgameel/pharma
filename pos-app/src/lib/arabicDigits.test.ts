import { describe, expect, it } from "vitest";
import { arabicDigitsInHtml } from "./arabicDigits";

describe("Arabic digits on a receipt", () => {
  it("changes the words and leaves the markup and escaped characters alone", () => {
    expect(arabicDigitsInHtml('<div class="r2"><bdi>Total 12.50</bdi><bdi>A&#39;s 3</bdi></div>')).toBe('<div class="r2"><bdi>Total ١٢.٥٠</bdi><bdi>A&#39;s ٣</bdi></div>');
  });
});
