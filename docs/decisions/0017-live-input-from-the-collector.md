# 0017: Live input from the collector's files

Status: Accepted · 2026-12-17

## Context
Up to Phase 2, Kafka only ever held past days (0013). Phase 3 needs the current feed: an alert is only worth something if it goes out while the rider can still act on it. The collector on the VM already polls the production feed once a minute and staging every five minutes, and writes every snapshot to `data/raw` with a sidecar (0003). VBB allows 7 requests a minute, so a second client polling the same feed would have to share that with the collector.

## Decision
- The collector stays the only client that talks to VBB.
- `rt-publisher` gets a follow mode. It watches `data/raw` on the same machine and publishes each new snapshot to the topics from 0004, in fetch order. A snapshot counts as new once its sidecar exists, because the collector writes the sidecar last.
- Replay mode stays as it is, and both modes share the archive code in `libs/feed-archive`, so a live day and a replayed day give the same records.
- Live input is production only. Staging keeps being collected, but nothing downstream reads it live.
- The poll interval stays at one minute for now. If the alert engine needs fresher data, I measure how often production actually changes between polls before polling faster.

## Alternatives
- The collector publishes to Kafka itself: the collector would need a broker to be up to do its main job, which is keeping the archive complete.
- A second poller inside the pipeline: two clients on one rate limit, and two copies of the fetch code.
- Skip Kafka for the live path and write straight to Postgres: less to run, but then live and replayed days go through different code, and the replay tests stop covering the live path.

## Consequences
The pipeline has to run on the same machine as the collector, or at least see its folder, which ties this to the deployment decision. If the publisher falls behind or restarts, it catches up from the files, because nothing is deleted before the nightly pack. A snapshot reaches Kafka up to a minute after VBB published it, plus the time to notice the file.
