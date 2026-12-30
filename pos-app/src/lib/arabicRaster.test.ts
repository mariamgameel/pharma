import { describe, expect, it } from "vitest";
import { encodeMonochromeToEscPosRaster } from "./arabicRaster";

describe("Arabic ESC/POS GS v 0 Raster Encoder (POS-10)", () => {
  it("encodes monochrome RGBA buffer with valid GS v 0 header and black bitmask", () => {
    // 8x2 image: row 0 = first pixel black, row 1 = all white
    const rgba = new Uint8ClampedArray(8 * 2 * 4).fill(255);
    rgba[0] = 0; // R
    rgba[1] = 0; // G
    rgba[2] = 0; // B
    rgba[3] = 255; // A

    const raster = encodeMonochromeToEscPosRaster(rgba, 8, 2);
    // Header: 1D 76 30 00 xL=1 xH=0 yL=2 yH=0
    expect(Array.from(raster.slice(0, 8))).toEqual([0x1d, 0x76, 0x30, 0x00, 1, 0, 2, 0]);
    // Row 0 bit 7 set (0x80), Row 1 empty (0x00)
    expect(raster[8]).toBe(0x80);
    expect(raster[9]).toBe(0x00);
  });
});
