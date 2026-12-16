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
