# 0015: Quieter alerts

Status: Accepted · 2026-12-01

## Context
The alert from 0008 fires several times every night, as 0001 already saw. In the week of 24 to 30 November there were 32 gaps of 15 minutes or more without a fresh snapshot, each one a message and a recovery. All of them started between 22:00 and 05:10 Berlin time, all looked the same (the server answers 304, then serves an empty feed), and the longest was 81 minutes. In the daytime the longest gap was 12 minutes. None of the 10,080 polls that week failed on my side. I counted this from the sidecars with the same rule the collector uses.

The alert also can't tell VBB's night pauses from my own fetches failing, because both end up as "no fresh snapshot". After a week of these messages I'd stop reading them.

## Decision
- Between 22:00 and 06:00 Berlin time, a source only counts as stale after 2 hours without a fresh snapshot. In the daytime it stays at 15 minutes.
- Failed fetches get their own alert. After 5 failed polls in a row (an exception, a timeout or an HTTP status other than 200 or 304) I get one message with the last error, and another when a fetch works again.
- Fresh still means what 0008 says: trips in the feed and a header under 5 minutes old.
- No daily summary. The gaps can be counted from the sidecars when I need them.

## Alternatives
- One limit of 90 minutes all day: simpler, but a daytime outage would reach me 75 minutes later.
- Keep 15 minutes and mute the chat at night: the morning would start with ten messages to scroll past.
- A summary every morning: more messages, not fewer, for numbers I can get from the archive.

## Consequences
Last week would have sent no feed alerts at all. A night gap over 2 hours still alerts, and a gap that's still going at 06:00 alerts then, if it's over 15 minutes. If my fetches fail for long, I get the fetch alert after 5 polls and the stale alert later, which says the same thing twice. If the VM itself goes down, still nothing alerts, as in 0008.
