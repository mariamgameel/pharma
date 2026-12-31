import { listOfflineSales, loadKvState, saveKvState } from "./offlineDb";
import { callErp, SyncConfig } from "./sync";

/** Which till this computer is. The back office gives it once, for a connection code (nexus_pharmacy/api/devices.py). */
export interface TillIdentity {
  device: string;
  key: string;
  company: string;
  pos_profile: string;
}

const STORED = "till_identity";
/** Sales kept by versions that knew only the demo branch. */
const EARLIER_PROFILE = "Main Branch POS";
/** `npm run dev` with VITE_ENABLE_DEV_AUTH=1 has no back office to connect to. Not in the built till. */
export const DEV_TILL = import.meta.env.DEV && import.meta.env.VITE_ENABLE_DEV_AUTH === "1";

/** Filled in by loadTill() before the till's screens are shown, so they can use it like a constant. */
export const ERP_CONFIG: SyncConfig & { deviceCode: string } = {
  erpBaseUrl: import.meta.env.VITE_ERP_URL || "http://localhost:8080",
  company: DEV_TILL ? "Demo Egypt Pharmacy" : "",
  posProfile: DEV_TILL ? EARLIER_PROFILE : "",
  deviceCode: DEV_TILL ? "POS-DEV" : "",
};

function use(till: TillIdentity) {
  Object.assign(ERP_CONFIG, { company: till.company, posProfile: till.pos_profile, deviceCode: till.device, deviceKey: till.key });
}

/** True when this computer is already connected as a till. */
export async function loadTill(): Promise<boolean> {
  if (DEV_TILL) return true;
  const till = await loadKvState<TillIdentity>(STORED);
  if (till) use(till);
  return Boolean(till);
}

export async function connectTill(code: string): Promise<{ ok: boolean; reason?: string }> {
  // What is stored here belongs to one branch, so the back office refuses a code for another.
  const known = await loadKvState<TillIdentity>(STORED);
  const holds = known?.pos_profile || ((await listOfflineSales()).length > 0 ? EARLIER_PROFILE : undefined);
  const { data, reason } = await callErp(ERP_CONFIG, "devices.pair_till", { code, pos_profile: holds }, 15_000);
  if (!data?.key) return { ok: false, reason };
  const till: TillIdentity = { device: data.device, key: data.key, company: data.company, pos_profile: data.pos_profile };
  await saveKvState(STORED, till);
  use(till);
  return { ok: true };
}
