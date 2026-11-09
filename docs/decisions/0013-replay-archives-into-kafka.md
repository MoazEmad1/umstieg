# 0013: Replay archived snapshots into Kafka

Status: Accepted · 2026-11-08

## Context
0004 fixed the Kafka topics, but not where the records come from. The collector on the VM is already the only client polling VBB, and the feed allows 7 requests a minute. In Phase 1 I don't need live data in Kafka: everything I measure works on finished days, and the archives on Hugging Face hold every snapshot since 1 November. 0003 already says the pipeline needs a replay mode.

## Decision
- A new service, `rt-publisher`, reads a day archive or the `data/raw` folder in fetch-time order and publishes to the topics in 0004. It doesn't poll VBB.
- The code that reads archives and sidecars moves out of the collector into a small shared module, `libs/feed-archive`, so both read the files the same way.
- It uses Spring Kafka in the version Spring Boot manages (4.1.2, with kafka-clients 4.2.2). The producer is idempotent with `acks=all`. There are no Kafka transactions: a consumer knows a snapshot is complete when its snapshot record arrives, and rerunning a day sends duplicates that the sink has to ignore (0005).
- Replay runs as fast as it can. Times come from the sidecars and headers, never from the clock.

## Alternatives
- Poll VBB again from the publisher: a second client on the same feed, and a second copy of the fetch code.
- Have the collector publish to Kafka: the VM would need a broker it doesn't have, and the collector should stay small.
- Plain kafka-clients without Spring Kafka: works, but I'd write the topic setup and configuration binding myself.

## Consequences
Kafka only ever holds past days in Phase 1. Live input comes with the Phase 3 deployment, and gets its own decision then. A replayed day is about 10 million trip-update records, so how long that takes and how much disk it uses still needs measuring.
