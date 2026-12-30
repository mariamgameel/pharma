/** Real-time Customer-Facing Display (CFD) sync over BroadcastChannel (POS-14). */

export interface CfdLine {
  nameAr: string;
  nameEn: string;
  qty: number;
  unitPrice: number;
  discountPct: number;
  lineTotal: number;
}

export interface CfdSnapshot {
  pharmacyName: string;
  currency: string;
  lines: CfdLine[];
  subtotal: number;
  taxTotal: number;
  grandTotal: number;
  insurerShare: number;
  patientDue: number;
  loyaltyDiscount: number;
  updatedAt: string;
}

const CHANNEL_NAME = "nexus_pharma_cfd_v1";
const STORAGE_KEY = "nexus_pharma_cfd_latest";

export function publishCfdState(snapshot: CfdSnapshot): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(snapshot));
  } catch {
    // ignore quota/private-mode errors
  }
  if (typeof BroadcastChannel !== "undefined") {
    const ch = new BroadcastChannel(CHANNEL_NAME);
    ch.postMessage(snapshot);
    ch.close();
  }
}

export function subscribeCfdState(onUpdate: (snap: CfdSnapshot) => void): () => void {
  try {
    const cached = localStorage.getItem(STORAGE_KEY);
    if (cached) onUpdate(JSON.parse(cached) as CfdSnapshot);
  } catch {
    // ignore
  }
  const onStorage = (e: StorageEvent) => {
    if (e.key === STORAGE_KEY && e.newValue) {
      try {
        onUpdate(JSON.parse(e.newValue) as CfdSnapshot);
      } catch {
        // ignore
      }
    }
  };
  window.addEventListener("storage", onStorage);

  let ch: BroadcastChannel | null = null;
  if (typeof BroadcastChannel !== "undefined") {
    ch = new BroadcastChannel(CHANNEL_NAME);
    ch.onmessage = (ev) => {
      if (ev.data) onUpdate(ev.data as CfdSnapshot);
    };
  }
  return () => {
    window.removeEventListener("storage", onStorage);
    ch?.close();
  };
}
