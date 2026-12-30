import { describe, expect, it } from "vitest";
import conf from "../../nginx/default.conf.template?raw";

const files = import.meta.glob<string>("../**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true });
const [till, shop] = conf.split(/listen 8081;/);
const allowed = (block: string) => {
  const names = new Set<string>();
  for (const [, body] of block.matchAll(/location ~ \^\/erp\/api\/method\/nexus_pharmacy\\\.api\\?\.\((.*)\)\$/g))
    for (const [, module, fns] of body.matchAll(/(\w+)\\\.\(([^)]*)\)/g)) fns.split("|").forEach((f) => names.add(`${module}.${f}`));
  for (const [, name] of block.matchAll(/location = \/erp\/api\/method\/nexus_pharmacy\.api\.([\w.]+)/g)) names.add(name);
  return names;
};
const sources = Object.keys(files).filter((f) => !f.includes(".test."));
const calls = (file: string) =>
  [...files[file].matchAll(/(?:nexus_pharmacy\.api\.|(?:callErp|call)(?:<[^>]*>)?\(\s*\w+,\s*["'`])(\w+\.\w+)/g)].map((m) => m[1]);

describe("the gateway in front of the back office", () => {
  it("lets through everything the till calls, and no role or sign-on setup", () => {
    const open = allowed(till);
    const used = sources.filter((f) => !f.includes("CustomerStorefrontView")).flatMap(calls);
    expect(used.length).toBeGreaterThan(40);
    expect([...new Set(used)].filter((c) => !open.has(c))).toEqual([]);
    expect([...open].filter((c) => /clone|sso|setup|demo/.test(c))).toEqual([]);
  });

  it("gives the public shop only its own calls, and never the key", () => {
    const used = calls("../components/CustomerStorefrontView.tsx");
    expect(used.length).toBeGreaterThan(5);
    for (const name of new Set(used)) expect(shop).toContain(name.split(".")[1]);
    expect(shop).not.toContain("ERP_SYNC_TOKEN");
    expect(shop).not.toContain("sync_offline_sale");
  });
});
