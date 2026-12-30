import type { OfflineSaleRecord, PrescriptionRecord, QuarantineDecision } from "../types/pharmacy";

/** A stored record whose contents only this browser can read. Its ID stays readable, so it can be found and replaced. */
export interface Sealed {
  iv: Uint8Array<ArrayBuffer>;
  data: ArrayBuffer;
}

export const newDataKey = () =>
  crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]) as Promise<CryptoKey>;

/** `label` is where the record is kept, so a sealed record can't be passed off as another one. */
export async function sealValue(key: CryptoKey, label: string, value: unknown): Promise<Sealed> {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const additionalData = new TextEncoder().encode(label);
  const data = await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData }, key, new TextEncoder().encode(JSON.stringify(value)));
  return { iv, data };
}

export async function openValue<T>(key: CryptoKey, label: string, sealed: Sealed): Promise<T> {
  const additionalData = new TextEncoder().encode(label);
  const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: sealed.iv, additionalData }, key, sealed.data);
  return JSON.parse(new TextDecoder().decode(plain)) as T;
}

/** How long the till keeps what the back office already has. */
export const KEEP_DAYS = 90;

/**
 * Records old enough to remove from the till. Nothing unsent goes, and neither does a return still in quarantine.
 * A prescription is always made before its sales, so it goes first and is never left looking less used than it is.
 */
export function removable(
  sales: OfflineSaleRecord[],
  prescriptions: PrescriptionRecord[],
  decisions: QuarantineDecision[],
  now = Date.now()
): { sales: string[]; prescriptions: string[] } {
  const cutoff = new Date(now - KEEP_DAYS * 86_400_000).toISOString();
  const decided = new Set(decisions.map((d) => d.returnId));
  const kept = prescriptions.filter((r) => r.syncStatus !== "synced" || r.createdAt >= cutoff);
  const keptNumbers = new Set(kept.flatMap((r) => [r.id, r.serverName]));
  return {
    sales: sales
      .filter(
        (s) =>
          s.syncStatus === "synced" &&
          s.createdAt < cutoff &&
          (!s.isReturn || decided.has(s.offlineClientId)) &&
          !(s.prescriptionRef && keptNumbers.has(s.prescriptionRef))
      )
      .map((s) => s.offlineClientId),
    prescriptions: prescriptions.filter((r) => !kept.includes(r)).map((r) => r.id),
  };
}
