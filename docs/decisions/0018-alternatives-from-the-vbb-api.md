# 0018: Alternatives from VBB's official API

Status: Superseded by [0023](0023-routes-from-transitous.md) · 2026-12-17

## Context
When a connection is likely to break, an alert should say what to do instead. 0009 rules out building a router, so the alternative has to come from an existing journey planner. Two can be reached from code.

VBB's own API offers trip planning, departure boards and trip details. Access starts with an email to VBB and a test server; production needs a registration form and their usage rules. The rules I read on 2026-12-16 say there is no right to use the API, there is no guarantee of accuracy or uptime, an ID that loads the system too much can be switched off, and VBB is to be named as the data source. A finished app may then be used privately or publicly. They give no number of requests.

transport.rest (`v6.vbb.transport.rest`) has a `/journeys` endpoint with realtime and works today without a key, at 100 requests a minute. It wraps VBB's backend, and neither the service nor the code publishes terms of use. Self-hosting it doesn't change that, because it still calls the same backend.

## Decision
- Alternatives come from VBB's official API. I ask for access now, so the test server is there when the alert engine is.
- The API is only called when an alert goes out, for that one connection, not to watch stops. Results are cached per connection for a few minutes.
- Until access is granted, and whenever the API fails, an alert links to the VBB journey planner instead, with the stop names. Whether the link can fill in the origin and destination I still have to check.
- VBB is named as the source wherever an alternative is shown, as their rules ask.

## Alternatives
- transport.rest: the easiest to start with, but I can't say I'm allowed to use what it wraps.
- Only a link to a planner: no terms to worry about, but the rider has to do the work at the worst moment.
- Google or another commercial routing API: costs money, and its Berlin realtime comes from VBB anyway.

## Consequences
The alternatives depend on VBB answering. They haven't answered my email from 8 November yet, so the link has to be good enough to ship on its own. Every alert with an alternative costs one or two requests, so even a few hundred alerts a day stay far from anything that would load their system.
