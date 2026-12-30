/** Synchronous EU FMD (Delegated Reg. 2016/161) pre-checkout verification helper (CMP-EU-01 Art. 25/29/30). */

export interface FmdCheckResult {
  allowDispense: boolean;
  status: "decommissioned" | "queued_offline_art29" | "blocked_art30_falsification";
  reason?: string;
}

export async function verifyFmdPackBeforeSale(
  euBaseUrl: string,
  pack: { tenantId: string; gtin: string; serialNo: string; batchNo: string; expiryDate: string; tamperSealBroken?: boolean }
): Promise<FmdCheckResult> {
  if (pack.tamperSealBroken) {
    return {
      allowDispense: false,
      status: "blocked_art30_falsification",
      reason: "Art. 30 STOP: Anti-tampering seal is broken. Do not dispense and notify national authority.",
    };
  }
  try {
    const resp = await fetch(`${euBaseUrl.replace(/\/$/, "")}/api/v1/eu/fmd/decommission`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        tenant_id: pack.tenantId,
        gtin: pack.gtin,
        serial_no: pack.serialNo,
        batch_no: pack.batchNo,
        expiry_date: pack.expiryDate,
        repository_online: true,
        tamper_seal_broken: false,
      }),
      signal: AbortSignal.timeout(5_000),
    });
    if (resp.status === 409) {
      const body = await resp.json().catch(() => null);
      return {
        allowDispense: false,
        status: "blocked_art30_falsification",
        reason: body?.detail?.alert_message || "Art. 30 STOP: Suspected falsified/duplicate pack — do not supply.",
      };
    }
    if (resp.ok) {
      return { allowDispense: true, status: "decommissioned" };
    }
  } catch {
    // Art. 29: If the national repository is unreachable, record the identifier and decommission later.
  }
  return {
    allowDispense: true,
    status: "queued_offline_art29",
    reason: "National FMD repository unreachable — buffered for Art. 29 deferred decommissioning.",
  };
}
