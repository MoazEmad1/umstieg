# 0019: Phase 3 on a larger Azure VM

Status: Accepted · 2026-12-17

## Context
0017 puts the live pipeline on the same machine as the collector. That machine is the Azure for Students VM from 0011, a B2ats_v2 with about 1 GB of memory, which costs nothing. The local stack after eleven days running takes about 990 MB for Kafka, 775 MB for Postgres and 264 MB for the sink, so it can't fit, before adding the publisher, the scorer and Grafana.

On 2026-12-17 I have €86 of the €91 student credit left, valid until 1 November 2027. When the credit runs out, Azure disables the whole subscription, so the collector would stop too. Listed prices for Sweden Central are about $31.5 a month for a B2s (2 vCPUs, 4 GB) and about $57 for a B2as_v2 (8 GB).

## Decision
- I resize the existing VM to a B2s for the time the product runs live. Everything runs there in Docker Compose, as it does locally, with the same images from GitHub's registry.
- Memory is capped per service: Kafka's heap at 512 MB, Postgres' shared buffers at 256 MB, the Java services at 256 MB each. The VM keeps its 2 GB swap. Grafana stays local and reads a copy of the reports, not the live database.
- Postgres keeps 14 days of change rows, then old partitions are dropped. Raw snapshots keep going to Hugging Face as before, so nothing is lost.
- A budget alert in Azure fires at €50 spent. Before the credit falls below €20, I resize the VM back to the free size and stop everything but the collector.

## Alternatives
- A B2as_v2 with 8 GB: no tight memory caps, but the credit lasts under two months.
- AWS: my first plan, and the stack would be the same, but it costs money from the first day, while the Azure credit is already there.
- A second VM for the pipeline: the collector stays free, but 0017 needs the collector's folder, and sharing it between two VMs adds a network file system to run.
- Keep Kafka off the live path to fit a smaller VM: gives up the shared code path that 0017 is for.

## Consequences
At about $31.5 a month the credit covers about two and a half months of live running, enough for a demo period and its measurements, not for a service people rely on. Whether 4 GB holds under the live load is untested, so the first week is also a measurement. If it doesn't hold, I cut Kafka's retention and heap further before buying a larger size. After the credit, a cheap paid VM or a university one is the next step, as 0011 already says.

## Update 2026-12-31: before the first deployment
0025 showed that the stack fits in the memory, but I had never added up the disk. On a weekday Postgres grows by 1.3 GB and Kafka by about 3 GB. With Kafka's default of seven days, I estimate close to 60 GB on a disk of 64 GB. So Kafka keeps two days on the server, which brings it to about 40 GB. If the sink is down for longer than that, I replay the missing days from the archive.

- rt-sink looks once an hour for days older than 14 and drops them. This is only switched on in `deploy/compose.yaml`, so my local database keeps everything. Snapshots, scores, alerts and outcomes stay.
- CI now publishes an image for every service that runs on the server, not only the collector, and only after all tests pass.
- On the server, `.env` sets `COMPOSE_FILE` to both compose files and `COMPOSE_PROFILES` to the services that run there. Every command there then sees the same setup. I checked what happens without it: a nightly job replaces Postgres with the local version, which has no restart policy.
- Kafka and Postgres start again by themselves after a crash or a reboot, like the other services. Their ports are only open on localhost, on my laptop too.

I tried this setup on my laptop with 34 minutes of real feed and 200 connections, and killed all five services at the same moment. They came back without help, and no snapshot was lost or counted twice. The try also found a bug: the timetable loader refused to start if the sink had already created its tables, which can easily happen on a new server. It's fixed.

## Update 2027-01-01: another size
I resized the VM today, but to a B2als_v2. Microsoft now lists the B2s as end of life. The B2als_v2 also has 2 vCPUs and 4 GB, can use 36 CPU seconds a minute all the time instead of 24, and costs $28.40 a month instead of $31.54. The restart fell between two polls, so no snapshot is missing.

The small VM wasn't completely free: I paid €7 of credit in the first two months. With that included, I expect to reach the last €20 after a little more than two months. The budget alert at €50 is set.
