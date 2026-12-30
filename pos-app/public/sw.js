/* Offline shell for the POS (POS-11, NFR-01): the till must open with no network. */
const CACHE = "nexus-pos-shell-v2";
const STATIC_EXTENSIONS = [".js", ".css", ".html", ".svg", ".png", ".woff2"];

function isBypassedPath(pathname) {
  return pathname === "/erp" || pathname.startsWith("/erp/") || pathname === "/api" || pathname.startsWith("/api/");
}

function isStaticAssetPath(pathname) {
  if (isBypassedPath(pathname)) return false;
  if (pathname === "/" || pathname === "/manifest.webmanifest" || pathname.startsWith("/assets/")) return true;
  const lower = pathname.toLowerCase();
  return STATIC_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

function isCacheableResponse(resp) {
  if (!resp || !resp.ok) return false;
  const cc = (resp.headers.get("Cache-Control") || "").toLowerCase();
  if (cc.includes("no-store") || cc.includes("private")) return false;
  return true;
}

async function precacheShell() {
  const cache = await caches.open(CACHE);
  const page = await fetch("/", { cache: "no-store" });
  const html = await page.clone().text();
  if (isCacheableResponse(page)) {
    await cache.put("/", page);
  }
  const assets = [...html.matchAll(/(?:src|href)="(\/[^"]+)"/g)].map((m) => m[1]);
  for (const url of new Set(assets)) {
    const pathname = new URL(url, self.location.origin).pathname;
    if (!isStaticAssetPath(pathname)) continue;
    const resp = await fetch(url);
    if (!isCacheableResponse(resp)) continue;
    await cache.put(url, resp.clone());
    if (pathname.endsWith(".css")) {
      const css = await resp.text();
      const fonts = [...css.matchAll(/url\(["']?(\/[^"')]+)["']?\)/g)].map((m) => m[1]);
      await Promise.all(
        [...new Set(fonts)].map(async (f) => {
          const fPath = new URL(f, self.location.origin).pathname;
          if (!isStaticAssetPath(fPath)) return;
          const fontResp = await fetch(f).catch(() => null);
          if (isCacheableResponse(fontResp)) {
            await cache.put(f, fontResp);
          }
        })
      );
    }
  }
}

self.addEventListener("install", (e) => e.waitUntil(precacheShell().then(() => self.skipWaiting())));

self.addEventListener("activate", (e) =>
  e.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  )
);

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== self.location.origin) return;
  if (isBypassedPath(url.pathname)) return;

  if (e.request.mode === "navigate") {
    // Network first so a new release is picked up; the cached page when offline.
    e.respondWith(
      fetch(e.request)
        .then((resp) => {
          if (isCacheableResponse(resp)) {
            const copy = resp.clone();
            e.waitUntil(caches.open(CACHE).then((c) => c.put("/", copy)));
          }
          return resp;
        })
        .catch(() => caches.match("/"))
    );
    return;
  }

  if (!isStaticAssetPath(url.pathname)) return;

  e.respondWith(
    caches.match(e.request).then(
      (hit) =>
        hit ||
        fetch(e.request).then((resp) => {
          if (isCacheableResponse(resp)) {
            const copy = resp.clone();
            e.waitUntil(caches.open(CACHE).then((c) => c.put(e.request, copy)));
          }
          return resp;
        })
    )
  );
});

// Alerts from the back office (NOT-01). The text is only shown, never run.
self.addEventListener("push", (e) => {
  let msg = {};
  try {
    msg = e.data ? e.data.json() : {};
  } catch {
    msg = {};
  }
  e.waitUntil(self.registration.showNotification(String(msg.title || "Nexus PharmaOS"), { body: String(msg.body || "") }));
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: "window" }).then((open) => (open[0] ? open[0].focus() : self.clients.openWindow("/"))));
});
