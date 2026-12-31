// Makes a signed installer and the update for tills that already have the app: npm run desktop:release -- 0.2.0
// See DESKTOP-APP-PLAN.md, step 5. Other options go on to "tauri build", such as --config my-signing.json.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { BUNDLES, CONFIG, KEY, PUBLIC_KEY, TAURI, UPDATES } from "./desktop-files.mjs";

const stop = (why) => {
  console.error(why);
  process.exit(1);
};
const args = process.argv.slice(2);
const unsigned = args.includes("--unsigned");
const [version, ...more] = args.filter((a) => a !== "--unsigned");
const thumbprint = (process.env.NEXUS_SIGN_THUMBPRINT || "").replace(/\s/g, "");

if (!/^\d+\.\d+\.\d+$/.test(version || "")) stop("Give the new version: npm run desktop:release -- 0.2.0");
if (!fs.existsSync(KEY) || !fs.existsSync(PUBLIC_KEY)) stop(`There is no update key (${KEY}). Make it once with: npm run desktop:key`);
const pubkey = fs.readFileSync(PUBLIC_KEY, "utf8").trim();
if (fs.existsSync(`${KEY}.pub`) && fs.readFileSync(`${KEY}.pub`, "utf8").trim() !== pubkey)
  stop("This is not the key the installed apps know, so they would refuse the update.");
if (!thumbprint && !unsigned && !more.includes("--config"))
  stop("Set NEXUS_SIGN_THUMBPRINT to your code-signing certificate, or add --unsigned for your own tests: Windows warns about unsigned installers.");

const list = path.join(UPDATES, "latest.json");
const number = (v) => v.split(".").reduce((n, part) => n * 100000 + Number(part), 0);
const last = fs.existsSync(list) ? JSON.parse(fs.readFileSync(list, "utf8")).version : null;
if (last && number(version) <= number(last)) stop(`Version ${last} is out already. The new one must be higher.`);

const config = {
  version,
  bundle: {
    createUpdaterArtifacts: true,
    ...(thumbprint && {
      windows: { certificateThumbprint: thumbprint, digestAlgorithm: "sha256", timestampUrl: process.env.NEXUS_SIGN_TIMESTAMP || "http://timestamp.digicert.com" },
    }),
  },
  plugins: { updater: { pubkey } },
};
const built = spawnSync(process.execPath, [TAURI, "build", "--config", JSON.stringify(config), ...more], {
  stdio: "inherit",
  cwd: path.dirname(path.dirname(CONFIG)),
  env: { ...process.env, TAURI_SIGNING_PRIVATE_KEY: KEY },
});
if (built.status !== 0) stop("The build failed. Nothing was published.");

const product = JSON.parse(fs.readFileSync(CONFIG, "utf8")).productName;
const setup = path.join(BUNDLES, `${product}_${version}_x64-setup.exe`);
const signature = fs.readFileSync(`${setup}.sig`, "utf8").trim();
const name = `nexus-pharmaos-pos-${version}-setup.exe`;
fs.mkdirSync(UPDATES, { recursive: true });
fs.copyFileSync(setup, path.join(UPDATES, name));
// The app takes only the file name from this address and downloads it from its own till server.
const platforms = { "windows-x86_64": { signature, url: `https://till.invalid/desktop/${name}` } };
fs.writeFileSync(list, JSON.stringify({ version, pub_date: new Date().toISOString(), platforms }, null, 2) + "\n");
// Only now: a failed build must not use up the version.
fs.writeFileSync(CONFIG, fs.readFileSync(CONFIG, "utf8").replace(/("version": )"[^"]+"/, `$1"${version}"`));

console.log(`\n${thumbprint || !unsigned ? "" : "NOT SIGNED for Windows: for your own tests only.\n"}Ready in ${UPDATES}
Copy the folder to the server, into the project folder: the .exe first, latest.json last.
First install on a new computer: https://TILL_DOMAIN/desktop/${name}`);
