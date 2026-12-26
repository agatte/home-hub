/**
 * Home Hub — Service Worker
 *
 * Keep navigation network-first for deploys. Reuse only the SvelteKit build's
 * content-addressed scripts and styles. Leave live state to the network.
 */

const CACHE_NAME = "home-hub-v3";
const SHELL_ASSETS = ["/"];
const BUILD_CACHE = "home-hub-immutable-v1";
const MAX_ASSETS = 256; // About two complete builds, even across frequent deploys.
const SCRIPT = /^\/_app\/immutable\/(?:entry\/\w+\.|nodes\/\d+\.|chunks\/)[\w-]{8}\.js$/;
const STYLE = /^\/_app\/immutable\/assets\/[\w-]+\.[\w-]{8}\.css$/;

// Install — cache the app shell
self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_ASSETS))
  );
  self.skipWaiting();
});

// Retire only our previous shell caches. Other origin caches are independent.
self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => key === "home-hub-v1" || key === "home-hub-v2")
          .map((key) => caches.delete(key))
      )
    )
  );
  self.clients.claim();
});

let writesInFlight = 0;
async function storeAsset(cache, request, response) {
  // Check the size once at the end of a burst of parallel module preloads.
  writesInFlight++;
  try {
    await cache.put(request, response.clone());
  } catch {
    // Even a failed final put must leave earlier writes subject to the cap.
  } finally {
    writesInFlight--;
  }
  if (writesInFlight) return;
  const keys = await cache.keys();
  const excess = keys.length - MAX_ASSETS;
  if (excess > 0) {
    await Promise.all(keys.slice(0, excess).map((key) => cache.delete(key)));
  }
}

async function loadAsset(event, isScript) {
  const request = event.request;
  let cache;
  try {
    cache = await caches.open(BUILD_CACHE);
    const hit = await cache.match(request);
    if (hit) return hit;
  } catch {
    // Private browsing or storage pressure must not prevent a normal fetch.
    return fetch(request);
  }

  const response = await fetch(request);
  const type = response.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase();
  const correctType = isScript
    ? type === "text/javascript" || type === "application/javascript"
    : type === "text/css";
  if (
    response.status === 200 && !response.redirected && correctType &&
    !response.headers.has("Cache-Control") && !response.headers.has("Expires") &&
    !response.headers.has("Pragma")
  ) {
    // A cache write is optional and must never delay or fail the response.
    event.waitUntil(storeAsset(cache, request, response).catch(() => {}));
  }
  return response;
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (
    request.method !== "GET" || url.origin !== self.location.origin ||
    url.pathname.startsWith("/api/") ||
    url.pathname.startsWith("/ws") ||
    url.pathname.startsWith("/health") ||
    url.pathname.startsWith("/static/")
  ) {
    return;
  }

  if (request.mode === "navigate" || url.pathname === "/" || url.pathname.endsWith(".html")) {
    event.respondWith(
      fetch(request).catch(() => caches.match(request, { cacheName: CACHE_NAME }))
    );
    return;
  }

  const isScript = SCRIPT.test(url.pathname);
  if (
    (isScript || STYLE.test(url.pathname)) && !url.search &&
    request.cache === "default" && !request.headers.has("Range") &&
    !request.headers.has("Authorization") &&
    !request.headers.has("Cache-Control") && !request.headers.has("Pragma")
  ) {
    event.respondWith(loadAsset(event, isScript));
  }
});
