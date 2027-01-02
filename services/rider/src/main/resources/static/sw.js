self.addEventListener('install', () => self.skipWaiting());

self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));

self.addEventListener('push', event => {
  const { title, body, tag } = event.data.json();
  event.waitUntil(Promise.all([
    self.registration.showNotification(title, { body, tag, icon: 'icon-192.png', badge: 'badge.png' }),
    pages().then(open => open.forEach(page => page.postMessage('refresh'))),
  ]));
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil(pages().then(open => (open.length ? open[0].focus() : self.clients.openWindow('/'))));
});

function pages() {
  return self.clients.matchAll({ type: 'window', includeUncontrolled: true });
}
