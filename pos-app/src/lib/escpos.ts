import { makeQr, ReceiptRow } from "./receipt";

export type PaperWidth = 58 | 80;
/** Printable dots at 203 dpi, the standard for these printers. */
export const PAPER_DOTS: Record<PaperWidth, number> = { 58: 384, 80: 576 };

/**
 * ESC/POS commands that print a picture of the receipt. A picture because most printers have no Arabic font.
 * `rgba` is canvas pixel data; `width` is a multiple of 8.
 */
export function escPosImage(
  rgba: Uint8ClampedArray | Uint8Array,
  width: number,
  height: number,
  opts: { openDrawer?: boolean } = {}
): Uint8Array {
  const rowBytes = width / 8;
  const out: number[] = [0x1b, 0x40]; // ESC @: reset
  if (opts.openDrawer) out.push(0x1b, 0x70, 0x00, 0x19, 0xfa); // ESC p: open the cash drawer
  const BAND = 128; // small bands, so printers with little memory keep up
  for (let top = 0; top < height; top += BAND) {
    const rows = Math.min(BAND, height - top);
    out.push(0x1d, 0x76, 0x30, 0x00, rowBytes & 0xff, rowBytes >> 8, rows & 0xff, rows >> 8); // GS v 0: raster image
    for (let y = top; y < top + rows; y++) {
      for (let b = 0; b < rowBytes; b++) {
        let byte = 0;
        for (let bit = 0; bit < 8; bit++) {
          const p = (y * width + b * 8 + bit) * 4;
          if (0.3 * rgba[p] + 0.59 * rgba[p + 1] + 0.11 * rgba[p + 2] < 150) byte |= 0x80 >> bit;
        }
        out.push(byte);
      }
    }
  }
  out.push(0x1b, 0x64, 0x04, 0x1d, 0x56, 0x42, 0x00); // feed past the blade, then cut
  return new Uint8Array(out);
}

/** Paint the receipt at printer resolution. The browser shapes the Arabic. */
export function paintReceipt(rows: ReceiptRow[], paper: PaperWidth): HTMLCanvasElement {
  const width = PAPER_DOTS[paper];
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
  const setFont = (r: { bold?: boolean; small?: boolean }) => {
    const size = r.small ? 19 : r.bold ? 25 : 22;
    ctx.font = `${r.bold ? "bold " : ""}${size}px Tahoma, Arial, sans-serif`;
    return size + 8;
  };
  const wrap = (text: string, max: number): string[] => {
    const lines: string[] = [];
    let line = "";
    for (const word of text.split(/\s+/)) {
      if (ctx.measureText(line ? `${line} ${word}` : word).width <= max) {
        line = line ? `${line} ${word}` : word;
        continue;
      }
      if (line) lines.push(line);
      line = word;
      // A long number has no spaces to break at.
      while (ctx.measureText(line).width > max) {
        let n = line.length - 1;
        while (n > 1 && ctx.measureText(line.slice(0, n)).width > max) n -= 1;
        lines.push(line.slice(0, n));
        line = line.slice(n);
      }
    }
    if (line) lines.push(line);
    return lines;
  };
  const isRtl = (s: string) => /^[^A-Za-z\u0600-\u06FF]*[\u0600-\u06FF]/.test(s);

  /** Runs twice: first to measure the height, then to draw. */
  const draw = (paint: boolean): number => {
    let y = 4;
    const put = (text: string, x: number, align: CanvasTextAlign, rtl: boolean) => {
      if (!paint) return;
      ctx.direction = rtl ? "rtl" : "ltr";
      ctx.textAlign = align;
      ctx.fillText(text, x, y);
    };
    for (const r of rows) {
      if (r.kind === "divider") {
        if (paint) for (let x = 0; x < width; x += 12) ctx.fillRect(x, y + 6, 7, 2);
        y += 16;
      } else if (r.kind === "qr") {
        const qr = makeQr(r.data);
        const n = qr.getModuleCount();
        const cell = Math.max(3, Math.min(6, Math.floor((width * 0.75) / n)));
        const left = Math.floor((width - n * cell) / 2);
        if (paint)
          for (let row = 0; row < n; row++)
            for (let col = 0; col < n; col++) if (qr.isDark(row, col)) ctx.fillRect(left + col * cell, y + 16 + row * cell, cell, cell);
        y += n * cell + 32;
      } else if (r.kind === "pair") {
        const step = setFont(r);
        const valueWidth = ctx.measureText(r.value).width;
        const labels = wrap(r.label, Math.max(width * 0.35, width - valueWidth - 12));
        const fits = ctx.measureText(labels[labels.length - 1]).width + valueWidth + 12 <= width;
        labels.forEach((l, i) => {
          put(l, 0, "left", isRtl(r.label));
          if (i < labels.length - 1) y += step;
        });
        if (!fits) y += step;
        const values = wrap(r.value, width);
        values.forEach((v, i) => {
          put(v, width, "right", isRtl(r.value));
          if (i < values.length - 1) y += step;
        });
        y += step;
      } else {
        const step = setFont(r);
        const rtl = isRtl(r.text);
        for (const l of wrap(r.text, width)) {
          if (r.kind === "center") put(l, width / 2, "center", rtl);
          else put(l, rtl ? width : 0, rtl ? "right" : "left", rtl);
          y += step;
        }
      }
    }
    return y + 8;
  };

  canvas.width = width;
  canvas.height = draw(false);
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "#000";
  ctx.textBaseline = "top";
  draw(true);
  return canvas;
}

export function receiptBytes(rows: ReceiptRow[], paper: PaperWidth, openDrawer: boolean): Uint8Array {
  const canvas = paintReceipt(rows, paper);
  const { data } = canvas.getContext("2d")!.getImageData(0, 0, canvas.width, canvas.height);
  return escPosImage(data, canvas.width, canvas.height, { openDrawer });
}
