self.addEventListener("install", (event) => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(clients.claim());
});

self.addEventListener("fetch", (event) => {
  // Pass all requests straight to the network so video uploads & YOLO results stay live
  event.respondWith(fetch(event.request));
});