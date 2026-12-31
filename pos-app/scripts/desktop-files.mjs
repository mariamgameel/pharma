import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";

const APP = path.resolve(import.meta.dirname, "..");
export const TAURI = createRequire(import.meta.url).resolve("@tauri-apps/cli/tauri.js");
export const CONFIG = path.join(APP, "src-tauri", "tauri.conf.json");
export const BUNDLES = path.join(APP, "src-tauri", "target", "release", "bundle", "nsis");
/** The public half: it goes into the app, and may be seen by anyone. */
export const PUBLIC_KEY = path.join(APP, "src-tauri", "update-key.pub");
/** The private half stays out of the project. */
export const KEY = process.env.NEXUS_UPDATE_KEY || path.join(os.homedir(), ".nexus-pharma", "update.key");
/** What the server offers at <till address>/desktop/. */
export const UPDATES = path.resolve(APP, "..", "desktop-updates");
