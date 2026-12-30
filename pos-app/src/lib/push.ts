import { ApiResult, backofficeApi } from "./backofficeApi";
import { SyncConfig } from "./sync";

export const pushSupported = () => typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

/** Turns on alerts for this browser (NOT-01): asks the person, subscribes, and tells the back office where to send. */
export async function turnOnPush(cfg: SyncConfig): Promise<ApiResult<unknown>> {
  const no = (error: string) => ({ ok: false, error });
  if (!pushSupported()) return no("This browser can't show alerts.");
  const key = await backofficeApi.getPushKey(cfg);
  if (!key.ok) return no(key.error);
  if (!key.data?.public_key) return no("Alerts aren't set up on the server yet.");
  const worker = await navigator.serviceWorker.getRegistration();
  if (!worker) return no("Alerts work in the installed app only, not in the development version.");
  if ((await Notification.requestPermission()) !== "granted") return no("Alerts are blocked for this site in the browser.");
  const raw = atob(key.data.public_key.replace(/-/g, "+").replace(/_/g, "/"));
  const sub = await worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: Uint8Array.from(raw, (c) => c.charCodeAt(0)) });
  return backofficeApi.savePushSubscription(cfg, sub.toJSON());
}
