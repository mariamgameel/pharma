import { loadKvState, saveKvState } from "./offlineDb";
import { callErp, SyncConfig } from "./sync";

/** A person who may use the till, as managed in the back office. PINs are never sent here. */
export interface StaffMember {
  user: string;
  full_name: string;
  role: "cashier" | "pharmacist" | "manager";
  can_approve: boolean;
  /** Only an owner may sign off their own discounts and returns. */
  can_self_approve?: boolean;
  /** The highest discount (%) this person may give without someone else's PIN. Missing in lists saved by earlier versions. */
  max_discount_pct?: number;
  can_view_phi: boolean;
  can_view_cost: boolean;
  /** Changes when the PIN does. */
  pin_stamp: string;
}

export const SIGNED_OUT: StaffMember = {
  user: "", full_name: "", role: "cashier", can_approve: false, can_view_phi: false, can_view_cost: false, pin_stamp: "",
};

export type PinPurpose = "sign_in" | "approve";
export type PinResult =
  | { ok: true; proof?: string; session?: string }
  | { ok: false; reason: "wrong"; left: number }
  | { ok: false; reason: "locked" | "not_allowed" | "second_person" | "offline_unknown" }
  | { ok: false; reason: "refused"; message: string };

/** What is kept so a person can still use their PIN without internet, for a week after the back office last accepted it. */
interface OfflinePin {
  stamp: string;
  salt: Uint8Array<ArrayBuffer>;
  mac: ArrayBuffer;
  checkedAt: number;
}

export const OFFLINE_DAYS = 7;
const MAX_OFFLINE_TRIES = 5;
const OFFLINE_LOCK_MS = 10 * 60_000;
const DEV_AUTH_ENABLED = import.meta.env.DEV && import.meta.env.VITE_ENABLE_DEV_AUTH === "1";
const DEV_PIN = DEV_AUTH_ENABLED ? "4829" : null;
/** Only for `npm run dev` with VITE_ENABLE_DEV_AUTH=1, which has no back office. Not in the built till. */
const DEV_STAFF: StaffMember[] = DEV_AUTH_ENABLED
  ? [{ user: "dev@localhost", full_name: "Dev", role: "manager", can_approve: true, can_self_approve: true, can_view_phi: true, can_view_cost: true, pin_stamp: "dev" }]
  : [];

/** Null when the back office can't be reached or refuses. */
export async function fetchStaff(config: SyncConfig): Promise<StaffMember[] | null> {
  const { data } = await callErp(config, "security.get_till_staff", {}, 8000);
  if (Array.isArray(data?.staff)) return data.staff;
  return DEV_STAFF.length > 0 ? DEV_STAFF : null;
}

/** The PIN mixed with a key this browser will use but not reveal, so a copied database is no help in guessing it. */
async function seal(key: CryptoKey, pin: string, salt: Uint8Array<ArrayBuffer>): Promise<ArrayBuffer> {
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(pin), "PBKDF2", false, ["deriveBits"]);
  const stretched = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt, iterations: 210_000 }, base, 256);
  return crypto.subtle.sign("HMAC", key, stretched);
}

export async function rememberPin(member: StaffMember, pin: string, now = Date.now()): Promise<void> {
  // Browsers offer this only on https or on this computer; elsewhere the till simply needs the back office.
  if (!globalThis.crypto?.subtle) return;
  let key = await loadKvState<CryptoKey>("pin_key");
  if (!key) {
    key = (await crypto.subtle.generateKey({ name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"])) as CryptoKey;
    await saveKvState("pin_key", key);
  }
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const pins = (await loadKvState<Record<string, OfflinePin>>("offline_pins")) || {};
  pins[member.user] = { stamp: member.pin_stamp, salt, mac: await seal(key, pin, salt), checkedAt: now };
  await saveKvState("offline_pins", pins);
}

export async function checkOffline(member: StaffMember, pin: string, now = Date.now()): Promise<PinResult> {
  const key = globalThis.crypto?.subtle ? await loadKvState<CryptoKey>("pin_key") : null;
  const known = ((await loadKvState<Record<string, OfflinePin>>("offline_pins")) || {})[member.user];
  const age = known ? now - known.checkedAt : Infinity;
  if (!key || !known || known.stamp !== member.pin_stamp || age > OFFLINE_DAYS * 86_400_000 || age < -86_400_000) {
    return { ok: false, reason: "offline_unknown" };
  }
  // Saved, so reloading the page doesn't give more tries.
  const tries = (await loadKvState<Record<string, { count: number; at: number }>>("pin_tries")) || {};
  const recent = tries[member.user] && now - tries[member.user].at < OFFLINE_LOCK_MS ? tries[member.user].count : 0;
  if (recent >= MAX_OFFLINE_TRIES) return { ok: false, reason: "locked" };
  await saveKvState("pin_tries", { ...tries, [member.user]: { count: recent + 1, at: now } });
  const typed = new Uint8Array(await seal(key, pin, known.salt));
  const right = new Uint8Array(known.mac);
  if (typed.every((b, i) => b === right[i])) {
    await saveKvState("pin_tries", { ...tries, [member.user]: { count: 0, at: now } });
    return { ok: true };
  }
  const left = MAX_OFFLINE_TRIES - recent - 1;
  return left > 0 ? { ok: false, reason: "wrong", left } : { ok: false, reason: "locked" };
}

/** The back office decides whenever it can be reached. */
export async function checkPin(config: SyncConfig, member: StaffMember, pin: string, purpose: PinPurpose, details?: string): Promise<PinResult> {
  if (purpose === "approve" && !member.can_approve) return { ok: false, reason: "not_allowed" };
  if (DEV_PIN && member.pin_stamp === "dev") return pin === DEV_PIN ? { ok: true } : { ok: false, reason: "wrong", left: 1 };
  const { data, reason } = await callErp(config, "security.check_till_pin", { user: member.user, pin, purpose, details }, 8000);
  if (reason) return { ok: false, reason: "refused", message: reason };
  if (!data) return checkOffline(member, pin);
  if (data.ok === true) {
    await rememberPin(member, pin).catch(() => {});
    return { ok: true, ...(data.proof ? { proof: data.proof } : {}), ...(data.session ? { session: data.session } : {}) };
  }
  if (data.reason === "wrong") return { ok: false, reason: "wrong", left: data.attempts_left };
  return { ok: false, reason: data.reason === "locked" || data.reason === "second_person" ? data.reason : "not_allowed" };
}
