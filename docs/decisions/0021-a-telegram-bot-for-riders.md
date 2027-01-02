# 0021: A Telegram bot for riders

Status: Superseded by [0022](0022-a-web-app-on-the-home-screen.md) · 2027-01-02

## Context
The engine from 0020 runs on the server now, but nobody can add a connection, and alerts stop in the outbox table. I need a way for a rider to pick a connection, and a way to reach them about ten minutes before it breaks, with the phone in their pocket.

A web page alone can't do the second part. On an iPhone a page can only send notifications after the rider has added it to the home screen. It also needs open ports, a domain and a certificate on the machine that collects my data.

The rider has to pick from the timetable, because 20 minutes ahead the feed still misses one of the two trips for half of the connections (0020). So I checked whether the timetable is good enough, between 16:00 and 18:00 on four days. Of the departures that ran with live data, it had 97% to 99% for trams, 98% for buses, 99% for the S-Bahn and almost all for the U-Bahn, with the same stop, line and minute. That was still true when the file was 24 days old. The other way round it's worse: about a fifth of the planned bus and tram departures never got a live time.

## Decision
- Riders use a Telegram bot. It asks for the station, the line and trip they arrive with, and the line and trip they want to catch. Everything after the station name is a button. The walk time starts at the timetable's value, or 3 minutes if there is none, and the rider can change it.
- The bot only offers what the engine can score: pairs of stops that are the same station or have a listed walk time, and arrivals at least 5 minutes away. If a trip has no live data yet, it says so.
- One connection is one message. The bot edits it when there's a new score, and sends a second message only for the alert. Before I rely on this, I check on a phone that an edit stays silent, because Telegram's documentation doesn't say.
- The alert says what changed, the chance rounded to 10%, and the next trip of the same line in the same direction that the rider can still reach. That's a look at the departures of one stop, not a router. VBB's alternatives (0018) come on top once I have access. Until then there's a plain link to their journey planner, because I found no documented way to fill in the stops.
- It's a new Java service, `rider-bot`, that asks Telegram for new messages and needs no open port. It uses Java's HTTP client like the collector does, so there's no new library. It also empties the outbox. If a request times out, it sends again, because two alerts are better than none. It sends nothing once the second trip has left.
- The bot stores the chat ID and which connections belong to it, in tables of their own. Both are deleted a day after the last connection ended, or right away with `/stop`. The engine's log stays, without the chat ID. Names and messages aren't stored.
- At first the bot only answers me. It opens to others after a week without serious problems, with a privacy page and at most five open connections per chat.
- Every day the server also watches a few hundred random connections that belong to nobody. They're scored and logged like the others but never sent, so I can count false alarms without waiting for riders.

## Alternatives
- A web page with notifications: anyone could open it from a link, but see above. If people without Telegram want this, a page can write to the same tables later.
- A web page to pick, Telegram to send: nicer for picking, but two things to build and explain.
- Email or SMS: email is too slow to notice on a platform, SMS costs money per message.

## Consequences
Riders need Telegram, and if Telegram is down, no alert arrives. Someone who only reads the README can't try it in the browser, so it needs a short recording. New timetables still have to be downloaded by hand, at the latest when VBB changes the timetable.

The engine needs one change first. If a rider adds a connection 12 minutes ahead, it's scored right away by the model for 20 minutes, which I never tested that close. Moments that have already passed have to be skipped. Two settings wait for later: changing the cut-off of 0.75, which 0020 promised, and repeating a connection every workday.
