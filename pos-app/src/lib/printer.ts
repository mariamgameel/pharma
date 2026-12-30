import { PaperWidth } from "./escpos";
import { escapeHtml } from "./receipt";

export interface PrinterSettings {
  /** browser: the computer's own printing. usb / serial / lan: straight to a receipt printer. */
  mode: "browser" | "usb" | "serial" | "lan";
  paper: PaperWidth;
  autoPrint: boolean;
  openDrawer: boolean;
  baudRate: number;
  lanIp?: string;
  lanPort?: number;
}

export const DEFAULT_PRINTER: PrinterSettings = {
  mode: "browser",
  paper: 80,
  autoPrint: false,
  openDrawer: true,
  baudRate: 9600,
  lanIp: "",
  lanPort: 9100,
};

export class PrinterError extends Error {
  constructor(public reason: "not_connected" | "blocked" | "failed") {
    super(reason);
  }
}

// These browser features are missing from TypeScript's own definitions.
const usb = () => (navigator as any).usb;
const serial = () => (navigator as any).serial;
const tauriInvoke = (): ((cmd: string, args?: Record<string, unknown>) => Promise<unknown>) | null => {
  if (typeof window === "undefined") return null;
  const w = window as any;
  return w.__TAURI__?.core?.invoke || w.__TAURI_INTERNALS__?.invoke || w.__TAURI__?.tauri?.invoke || null;
};
export const isSupported = (mode: PrinterSettings["mode"]) =>
  mode === "browser" ||
  (mode === "lan" ? Boolean(tauriInvoke()) : Boolean(mode === "usb" ? usb() : serial()));

const PRINTER_CLASS = 7;

/** Ask the person to pick the printer. Browsers allow this only from a click. False when they closed the list. */
export async function choosePrinter(mode: "usb" | "serial"): Promise<boolean> {
  try {
    if (mode === "usb") {
      // One printer per till: forget the others, so there is no doubt which one is used.
      const chosen = await usb().requestDevice({ filters: [{ classCode: PRINTER_CLASS }] });
      for (const d of await usb().getDevices()) if (d !== chosen) await d.forget?.();
    } else {
      const chosen = await serial().requestPort();
      for (const p of await serial().getPorts()) if (p !== chosen) await p.forget?.();
    }
    return true;
  } catch (e) {
    if ((e as DOMException)?.name === "NotFoundError") return false;
    throw new PrinterError("failed");
  }
}

export async function isConnected(mode: PrinterSettings["mode"], lanIp?: string): Promise<boolean> {
  if (mode === "browser") return true;
  if (!isSupported(mode)) return false;
  if (mode === "lan") return Boolean(lanIp && lanIp.trim());
  return (await (mode === "usb" ? usb().getDevices() : serial().getPorts())).length > 0;
}

async function sendLan(bytes: Uint8Array, ip?: string, port = 9100) {
  const invoke = tauriInvoke();
  if (!invoke || !ip || !ip.trim()) throw new PrinterError("not_connected");
  try {
    await invoke("print_escpos_lan", {
      printerIp: ip.trim(),
      port: Number(port) || 9100,
      payload: Array.from(bytes),
    });
  } catch {
    throw new PrinterError("failed");
  }
}

async function sendUsb(bytes: Uint8Array) {
  const device = (await usb().getDevices())[0];
  if (!device) throw new PrinterError("not_connected");
  try {
    await device.open();
  } catch {
    throw new PrinterError("blocked"); // Windows' own printer driver holds it
  }
  try {
    if (!device.configuration) await device.selectConfiguration(1);
    for (const itf of device.configuration.interfaces) {
      const alt = itf.alternates.find((a: any) => a.interfaceClass === PRINTER_CLASS);
      const out = alt?.endpoints.find((e: any) => e.direction === "out");
      if (!out) continue;
      try {
        await device.claimInterface(itf.interfaceNumber);
      } catch {
        throw new PrinterError("blocked");
      }
      for (let i = 0; i < bytes.length; i += 4096) {
        const res = await device.transferOut(out.endpointNumber, bytes.slice(i, i + 4096));
        if (res.status !== "ok") throw new PrinterError("failed");
      }
      return;
    }
    throw new PrinterError("failed");
  } finally {
    await device.close().catch(() => {});
  }
}

async function sendSerial(bytes: Uint8Array, baudRate: number) {
  const port = (await serial().getPorts())[0];
  if (!port) throw new PrinterError("not_connected");
  try {
    await port.open({ baudRate, bufferSize: 4096 });
  } catch {
    throw new PrinterError("blocked"); // another program uses it, or it is switched off
  }
  try {
    const writer = port.writable.getWriter();
    try {
      await writer.write(bytes);
      await writer.close();
    } finally {
      writer.releaseLock();
    }
  } finally {
    await port.close().catch(() => {});
  }
}

// One job at a time: a printer can't be opened twice.
let last: Promise<unknown> = Promise.resolve();

export function sendToPrinter(settings: PrinterSettings, bytes: Uint8Array): Promise<void> {
  const job = last.then(async () => {
    try {
      await Promise.race([
        settings.mode === "usb"
          ? sendUsb(bytes)
          : settings.mode === "lan"
            ? sendLan(bytes, settings.lanIp, settings.lanPort)
            : sendSerial(bytes, settings.baudRate),
        // A printer out of paper stops answering instead of reporting an error.
        new Promise((_, reject) => setTimeout(() => reject(new PrinterError("failed")), 60_000)),
      ]);
    } catch (e) {
      throw e instanceof PrinterError ? e : new PrinterError("failed");
    }
  });
  last = job.catch(() => {});
  return job;
}

export const RECEIPT_CSS = `
.receipt{font-family:Tahoma,Arial,sans-serif;font-size:12px;line-height:1.45;color:#000;background:#fff}
.receipt hr{border:0;border-top:1px dashed #000;margin:4px 0}
.receipt .r-center{text-align:center;overflow-wrap:anywhere}
.receipt .r-pair{display:flex;justify-content:space-between;gap:8px}
.receipt .r-pair bdi:last-child{text-align:end;overflow-wrap:anywhere}
.receipt .r-bold{font-weight:700;font-size:13px}
.receipt .r-small{font-size:10px}
`;

/** Print with the computer's own printer, on paper of this width. No pop-up window, so nothing can block it. */
export function printHtml(title: string, bodyHtml: string, paper: PaperWidth) {
  const frame = document.createElement("iframe");
  frame.setAttribute("aria-hidden", "true");
  // Kept wide and off screen: a hidden frame would have no layout to measure.
  frame.style.cssText = `position:fixed;left:-10000px;top:0;width:${paper}mm;height:10px;border:0`;
  document.body.appendChild(frame);
  const doc = frame.contentDocument!;
  const margin = paper === 58 ? 3 : 4;
  doc.open();
  doc.write(
    `<!doctype html><html><head><meta charset="utf-8"/><title>${escapeHtml(title)}</title><style>` +
      `body{margin:0;padding:${margin}mm;box-sizing:border-box;width:${paper}mm;font-family:monospace;font-size:12px;background:#fff;color:#000}` +
      `pre{white-space:pre-wrap;margin:0}${RECEIPT_CSS}</style></head><body>${bodyHtml}</body></html>`
  );
  doc.close();
  const heightMm = Math.ceil((doc.body.scrollHeight * 25.4) / 96) + 4;
  const page = doc.createElement("style");
  page.textContent = `@page{size:${paper}mm ${heightMm}mm;margin:0}`;
  doc.head.appendChild(page);
  const win = frame.contentWindow!;
  const remove = () => frame.remove();
  win.addEventListener("afterprint", () => setTimeout(remove, 1000));
  setTimeout(remove, 5 * 60_000);
  win.focus();
  win.print();
}
