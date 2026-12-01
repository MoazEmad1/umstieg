# End-to-end test

`make e2e` builds the publisher and the sink, starts Kafka and Postgres in a separate compose project with their own volumes and no ports on the host, and replays two snapshots through the whole pipeline. It checks the rows in Postgres against `expected.txt`, replays the same snapshots again and checks that nothing changed. Everything is removed at the end.

The snapshots are production from 6 November 2026, 03:00:58 and 03:01:58 UTC, cut down to the same 300 trips with `Trim.java`: the first 60 trips that have a stop without `stop_sequence`, then 120 trips that differ between the two, then the rest in `trip_id` order. I counted the numbers in `expected.txt` from the trimmed files with a separate program before writing them down, and they matched what the sink wrote.

The data is from VBB, under CC BY 4.0.
