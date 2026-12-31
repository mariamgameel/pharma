// Makes the pharmacy's update key, once: npm run desktop:key
// Desktop apps accept only updates signed with it. If it is lost, every computer needs a new installer by hand.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { KEY, PUBLIC_KEY, TAURI } from "./desktop-files.mjs";

if (fs.existsSync(KEY) || fs.existsSync(PUBLIC_KEY)) {
  console.error(`There is an update key already (${fs.existsSync(KEY) ? KEY : PUBLIC_KEY}). Nothing was changed.`);
  process.exit(1);
}
fs.mkdirSync(path.dirname(KEY), { recursive: true });
console.log("Choose a password for the key, and keep it in your password manager.\n");
const made = spawnSync(process.execPath, [TAURI, "signer", "generate", "-w", KEY, ...process.argv.slice(2)], { stdio: "inherit" });
if (made.status !== 0 || !fs.existsSync(`${KEY}.pub`)) process.exit(made.status || 1);
fs.copyFileSync(`${KEY}.pub`, PUBLIC_KEY);
console.log(`\nPrivate key: ${KEY}\nCopy it to a safe place outside this computer. Never put it in the project or on the server.`);
