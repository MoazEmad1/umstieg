# 0004: Replaying a day into Kafka

Status: predictions written · 2026-11-10. Results added 2026-11-10.

## Why

Everything after this step reads from Kafka, and in Phase 1 Kafka only gets data from replays (ADR 0013). Before I build the sink I want to know that a replayed day arrives complete, how long it takes, and how much disk it uses. The last one decides whether I need compression or a shorter retention before replaying more days.

## Data

- Production, 2026-11-06, the same archive as in 0003. Its manifest lists 1,440 sidecars, 1,270 of them with a feed, and 11.2 GB of unpacked protobuf in a 61.8 MB archive.
- `make replay` on my laptop: Apple M4, 16 GB, Docker Desktop with 10 CPUs and 8 GB. One Kafka broker, topics from step 2 (6 partitions for trip updates), producer with `acks=all`, idempotence on, no compression.
- Kafka starts with an empty data volume.

## What I've already seen

- A smoke run on two raw snapshots from 1 November: 9,567 trip updates, 2 snapshot records, nothing in the DLQ, and the app exited by itself.
- From 0001, production snapshots on a weekday averaged about 2 MB unpacked.
- I haven't timed anything larger than those two snapshots.

## Predictions

**P1. Nothing is lost or added.** The trip-update records plus the DLQ records equal the sum of `entityCount` over the sidecars. There are exactly 1,440 snapshot records, and the DLQ is empty. Confidence: 90%.

**P2. It's quick enough.** The whole day replays in 5 to 30 minutes, measured by the runner's own log line. Confidence: 60%.

**P3. Disk.** The trip-updates topic takes 11 to 15 GB on disk, because the values are the same protobuf bytes as in the snapshots plus some per-record overhead. Confidence: 70%.

**P4. Memory.** It finishes with the 512 MB heap, without an `OutOfMemoryError`. Confidence: 85%.

## How I'll check

- P1: the end offsets of the three topics from `kafka-get-offsets.sh`, against the sum of `entityCount` from the sidecars in the archive.
- P2: the seconds in the `replayed` log line. It doesn't include the image build or the JVM start.
- P3: `du` on the trip-updates partition folders inside the Kafka container, after the run.
- P4: the exit code and the log.

Next to the judged numbers I'll write down, without judging them: records and MB per second, bytes per record on disk, and the same day replayed again into an empty Kafka with producer compression set to zstd, to see how much that saves.

If a prediction is wrong, I write down why I think it was, and I don't change the ranges.

## Results

I deleted the Kafka volume, ran `make replay REPLAY=download/production/2026/production-2026-11-06.tar.zst`, then read the end offsets with `kafka-get-offsets.sh` and the partition sizes with `du -sb` inside the container. The sidecar sum comes from unpacking only the `.json` files of the archive. The numbers are in [output.txt](0004/output.txt).

- P1 right. 11,178,438 trip-update records, exactly the sum of `entityCount` over the 1,440 sidecars. 1,440 snapshot records, nothing in the DLQ.
- P2 wrong. The replay took 236 seconds, under my lower bound of 5 minutes.
- P3 right. The trip-updates partitions take 13.04 GB.
- P4 right. Exit code 0, no `OutOfMemoryError`.

Three right, one wrong.

Not judged: about 47,000 records and 48 MB of protobuf per second. On disk that's 1,166 bytes per record, against about 1,004 bytes of protobuf per record in the snapshots, so headers, key and batch overhead add roughly 160 bytes. The second run, again into an empty Kafka but with `compression-type=zstd` on the producer, took 221 seconds and 2.99 GB, 4.35 times less, with the same counts.

## Why the wrong one was wrong

P2: I had only timed two snapshots before, which took under a second, so the range was a guess. I expected waiting for every snapshot's acks before sending its snapshot record to slow things down. It doesn't much: that wait happens 1,440 times, once per 7,800 records, and in between the producer batches freely across six partitions on a local broker. I also didn't expect zstd to be slightly faster than no compression. Smaller batches mean less to write, which seems to outweigh the compression work here, but that's one run each, so I wouldn't read much into 15 seconds.

## What this changes

- Producer compression goes to zstd by default. It's a setting, not a new tool, and it cuts a day from 13 GB to 3 GB.
- With Kafka's default retention of 7 days, a week of replayed production days is about 21 GB with zstd. That's fine on the laptop, so I'll leave retention alone until the sink exists and I know whether anything needs to read old days from Kafka again.
- The day archive is 62 MB because zstd with a long window sees the same trips again hours later. Kafka compresses each batch on its own, so it can't get near that, and the archive stays the copy I keep.
- Replaying a day twice sends every record twice. I haven't measured that; the sink has to ignore duplicates by `snapshot_id` (0005).
