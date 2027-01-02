# 0022: A web app on the home screen

Status: Accepted · 2027-01-02

## Context
0021 chose a Telegram bot, mostly because a web page on an iPhone can only send notifications once it's on the home screen, and because a page needs a public address. I gave the first point too much weight. Adding a page to the home screen takes a few taps, once. After that it opens like an app and its notifications arrive like those of an app, which I've seen in another project of mine. Apple doesn't ask for a developer account for this. Android works the same way.

A native app I install myself doesn't solve it. With a free Apple account there are no push notifications, and the app has to be installed again every seven days.

## Decision
- Riders use a web app. They add it to the home screen, allow notifications and pick a connection: station, arriving trip, departing trip, walk time. It works on iPhone and Android and needs no store.
- The server sends notifications itself with the Web Push standard. Only an alert becomes a notification. New scores just show up in the app while it's open.
- It's one new Java service, `rider`, with the page and a small JSON API. It's plain HTML, CSS and JavaScript, without a framework or a build step. Searching stations and trips is in a library of its own, `timetable`.
- The server gets a public address: the free name Azure gives a VM, with a certificate from Let's Encrypt. A small web server, Caddy, holds the certificate and is the only thing that listens on the open port. Kafka and Postgres stay closed.
- The service has its own database user. It can read the timetable, the live times and the scores, add connections and mark alerts as sent, nothing else. Its memory is capped like the others', so it can't push out the collector.
- There are no accounts. The app makes up a random ID on the phone, and the server stores a hash of it with the notification address and the connections. Both are deleted a day after the last connection ended, or right away with a button.
- Until the two live weeks are over, the app only opens with a code that I give out. Before it opens to everyone, it gets a privacy page.

These parts of 0021 stay: it only offers connections the engine can score, what an alert says, at most five open connections, no alert after the second trip has left, sending again after a timeout, and the random connections every day.

## Alternatives
- The Telegram bot from 0021: no public address, and delivery is solved. But riders need Telegram, and nobody can try it from a link in the README.
- A native app, or one app for both systems with Flutter or React Native: alerts on an iPhone need the paid developer account, which is about $99 a year.
- The page on a free host like GitHub Pages and only the API on my server: the server still needs the public address, and then there are two places to deploy.

## Consequences
The machine that collects my data now has an open port. If that causes trouble, I close it, and collecting and scoring go on without the app.

A rider who doesn't allow notifications gets no alert, so the app has to say so clearly. I have to check on a real iPhone and a real Android phone that an alert arrives with the screen locked, and how fast.

## Added on 2 January
On Android, umstieg can also be installed from an APK. It's a thin shell around the same web app. It opens the page in Chrome without the address bar, and Chrome passes the notifications on to it. There's no code of mine in it, only a manifest, an icon and Google's library for this, `androidbrowserhelper`. Chrome knows that the app and the page belong together because the server names the app's signing key in `/.well-known/assetlinks.json`.

The key isn't in the repo. If I lose it, nobody can update the app, and everyone has to remove it and install a new one. An iPhone can't use the APK, so there it stays with the home screen.
