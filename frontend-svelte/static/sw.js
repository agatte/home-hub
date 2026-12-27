/**
 * Home Hub — Service Worker
 *
 * Keep the packaged root network-first. Reuse only immutable scripts and
 * styles on ordinary requests. Leave live state and other URLs to the browser.
 */

const ROOT = new URL("/", self.location.origin).href;
const SHELL_CACHE = "home-hub-v4";
const BUILD_CACHE = "home-hub-immutable-v1";
const MAX_ASSETS = 256;
const SCRIPT = /^\/_app\/immutable\/(?:entry\/\w+\.|nodes\/\d+\.|chunks\/)[\w-]{8}\.js$/;
const STYLE = /^\/_app\/immutable\/assets\/[\w-]+\.[\w-]{8}\.css$/;

function cacheable(response) {
  const headers = response.headers;
  return response.status === 200 && !response.redirected &&
    !headers.has("Cache-Control") && !headers.has("Expires") &&
    !headers.has("Pragma") && !headers.has("Content-Range");
}

function mediaType(response) {
  return response.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase();
}

// The worker can outlive many SvelteKit builds. Keep the most recent successful
// root navigation, even when earlier fetches or cache writes finish late.
let navigation = 0;
let newestShell = 0;
let shellWrite = Promise.resolve();

function saveShell(response, sequence) {
  if (sequence <= newestShell || !cacheable(response) || mediaType(response) !== "text/html" ||
      (response.url && response.url !== ROOT)) return;
  newestShell = sequence;
  const copy = response.clone();
  shellWrite = shellWrite.then(async () => {
    const cache = await caches.open(SHELL_CACHE);
    await cache.put(ROOT, copy);
  }).catch(() => {});
  return shellWrite;
}

self.addEventListener("install", (event) => {
  const sequence = ++navigation;
  event.waitUntil(fetch(ROOT, { cache: "no-cache", redirect: "error" }).then((response) => saveShell(response, sequence)));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys.filter((key) => /^home-hub-v[123]$/.test(key)).map((key) => caches.delete(key))
      )
    )
  );
  self.clients.claim();
});

async function navigate(event) {
  const sequence = ++navigation;
  let response;
  try {
    response = await fetch(event.request);
  } catch {
    return caches.match(event.request, { cacheName: SHELL_CACHE });
  }
  const write = saveShell(response, sequence);
  if (write) event.waitUntil(write);
  return response;
}

// Cache.keys() is insertion ordered. Remember recent hits in memory so shared
// chunks keep their places through deploys without rewriting them on every hit.
const recent = new Set();
function touch(url) {
  recent.delete(url);
  recent.add(url);
  if (recent.size > MAX_ASSETS) recent.delete(recent.values().next().value);
}

let writesInFlight = 0;
let trimFailed = false;
async function storeAsset(cache, request, response) {
  // Check the size once at the end of a burst of parallel module preloads.
  writesInFlight++;
  try {
    await cache.put(request, response.clone());
    touch(request.url);
  } catch {
    // Even a failed final put must leave earlier writes subject to the cap.
  } finally {
    writesInFlight--;
  }
  if (writesInFlight) return;
  const keys = await cache.keys();
  const excess = keys.length - MAX_ASSETS;
  if (excess > 0) {
    const oldest = keys.filter((key) => !recent.has(key.url)).slice(0, excess);
    await Promise.all(oldest.map((key) => cache.delete(key)));
  }
}

async function loadAsset(event, isScript) {
  const request = event.request;
  let cache;
  try {
    cache = await caches.open(BUILD_CACHE);
    const hit = await cache.match(request);
    if (hit) {
      touch(request.url);
      return hit;
    }
  } catch {
    // Private browsing or storage pressure must not prevent a normal fetch.
    return fetch(request);
  }

  const response = await fetch(request);
  const type = mediaType(response);
  const correctType = isScript
    ? type === "text/javascript" || type === "application/javascript"
    : type === "text/css";
  if (!trimFailed && correctType && cacheable(response)) {
    // Stop growing a cache we can no longer inspect or trim in this worker.
    event.waitUntil(storeAsset(cache, request, response).catch(() => { trimFailed = true; }));
  }
  return response;
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (
    request.method !== "GET" || url.origin !== self.location.origin || url.search ||
    request.cache !== "default" || request.headers.has("Range") ||
    request.headers.has("Authorization") ||
    request.headers.has("Cache-Control") || request.headers.has("Pragma")
  ) return;

  if (request.mode === "navigate") {
    if (request.url === ROOT) event.respondWith(navigate(event));
    return;
  }

  const isScript = SCRIPT.test(url.pathname);
  if (isScript || STYLE.test(url.pathname)) {
    event.respondWith(loadAsset(event, isScript));
  }
});
