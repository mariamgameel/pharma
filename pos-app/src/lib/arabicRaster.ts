/**
 * Convert a 1-bit monochrome bitmap (rendered from Arabic HTML5 Canvas text)
 * into an ESC/POS `GS v 0` raster bit image command (POS-10, SRS §9).
 *
 * This guarantees crisp Arabic RTL shaping on any 58mm (384px) or 80mm (576px)
 * thermal receipt printer even when the printer lacks built-in Arabic fonts.
 */
export function encodeMonochromeToEscPosRaster(
  rgbaPixels: Uint8ClampedArray,
  width: number,
  height: number,
  luminanceThreshold = 160
): Uint8Array {
  const bytesPerRow = Math.ceil(width / 8);
  const xL = bytesPerRow & 0xff;
  const xH = (bytesPerRow >> 8) & 0xff;
  const yL = height & 0xff;
  const yH = (height >> 8) & 0xff;

  const out = new Uint8Array(8 + bytesPerRow * height);
  // GS v 0 m xL xH yL yH (m=0 normal mode)
  out.set([0x1d, 0x76, 0x30, 0x00, xL, xH, yL, yH], 0);

  let offset = 8;
  for (let y = 0; y < height; y++) {
    for (let bx = 0; bx < bytesPerRow; bx++) {
      let byteVal = 0;
      for (let bit = 0; bit < 8; bit++) {
        const x = bx * 8 + bit;
        if (x < width) {
          const idx = (y * width + x) * 4;
          const r = rgbaPixels[idx];
          const g = rgbaPixels[idx + 1];
          const b = rgbaPixels[idx + 2];
          const a = rgbaPixels[idx + 3];
          const lum = 0.299 * r + 0.587 * g + 0.114 * b;
          const isBlack = a > 128 && lum < luminanceThreshold;
          if (isBlack) {
            byteVal |= 0x80 >> bit;
          }
        }
      }
      out[offset++] = byteVal;
    }
  }
  return out;
}

/** Render Arabic/bilingual receipt lines onto an offscreen canvas and return ESC/POS raster bytes. */
export function renderArabicLinesToEscPosRaster(lines: string[], paperWidthPx = 384): Uint8Array {
  const lineHeight = 26;
  const height = Math.max(lineHeight, lines.length * lineHeight + 16);
  const canvas = document.createElement("canvas");
  canvas.width = paperWidthPx;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas 2D context unavailable.");

  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, paperWidthPx, height);
  ctx.fillStyle = "#000000";
  ctx.font = "18px Tahoma, Arial, sans-serif";
  ctx.direction = "rtl";
  ctx.textAlign = "right";

  lines.forEach((line, idx) => {
    ctx.fillText(line, paperWidthPx - 8, (idx + 1) * lineHeight);
  });

  const img = ctx.getImageData(0, 0, paperWidthPx, height);
  return encodeMonochromeToEscPosRaster(img.data, paperWidthPx, height);
}
