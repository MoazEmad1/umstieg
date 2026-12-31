# 0025: Does it fit the server now?

Status: done 2026-12-31. Predictions written 2026-12-27, before writing any code for it.

## Why

The full day in [0024](0024-engine-end-to-end.md) left two things to fix before I can deploy. The nightly build pushed the memory to 4.1 GB, when I have 3.3, and everything together used 24 to 28 CPU seconds a minute, when I want 10. I've fixed both on their own ([ADR 0020](../decisions/0020-alert-engine.md), 26 December). Now I want to know if the whole system fits, because the parts can still surprise me when they run together.

I also changed when the engine closes a connection, from 30 minutes after the end to 60. That should make the outcomes match the dataset, but it keeps more connections open, and each one costs a little work in every snapshot.

## What runs

The same system as in 0024, with the same snapshots, riders and memory settings, but only 15 December from 01:30 to 08:15 UTC:

- **01:30 to 03:05** in step: the next snapshot comes when the engine is done with the last one.
- **03:05** starts the nightly job for 14 December, at real speed until it's done.
- **Until 06:00** in step again.
- **06:00 to 07:00** at real speed. It's the same hour as in 0024.
- **Until 08:15** in step, so the connections from the peak hour get closed.

Three things are different on purpose:

- **Two cores.** All containers share the same two cores of my laptop. In 0024 they had ten. Java and the libraries in Python start fewer threads when they see fewer cores, so this is closer to the server.
- **A harder night.** In 0024 nobody was watching a connection while the build ran, and the engine used only 150 MB. Here about 290 connections are open. I start the job at 03:05 and not at 03:30, because on that night the feed was empty from 03:34 to 03:55.
- **A shortcut.** I don't send 14 December through the system again. I copy what my main database had for it at 01:30. That saves about two hours.

So if a number is different from 0024, it's not only because of the fixes. That's fine, because my question is whether it fits, not how much each fix brought.

## What I've already seen

Everything from 0024, including the scores and outcomes of these riders. And from testing the fixes on their own:

- The new nightly job took 143 seconds for 15 December on my main database, with all ten cores, and needed 96 MB. Its counts are the same as the dataset's.
- Kafka with no data used 3.1 CPU seconds in the first minute after it started, instead of 10.5.
- Today I timed one scoring step of the engine, for four connections, with some other programs open. With ten threads it took 1.8 to 7.1 seconds of CPU, with one thread on two cores 0.04.

## How I think it will come out

**CPU.** In the peak hour of 0024, without the minutes where another program was running, Kafka used about 11 seconds a minute, the engine 6, Postgres 4, and the sink and the publisher 1 each. Kafka should come down to about 3. The engine scores three times per snapshot, so its 6 seconds were almost only threads waiting for each other. What's left is reading the forecasts and preparing the rows, maybe 1 second. Postgres has more open connections to look up now, so a bit over 4. That makes about 10, right at my limit, and I can't say on which side it lands.

**Memory in the peak hour.** It was 2.42 GB at most. Fewer threads need less memory. More open connections, about 490 at 07:00 instead of 380, need a bit more, but they're small. Kafka's health check still starts a second Java program, only less often, so the highest moment barely changes there. I expect about 2.2 GB.

**Memory at night.** The job itself needs 0.1 GB now. Postgres does the work and got to 0.5 GB in the old build. The engine has its history loaded and connections open this time, so 0.5 to 0.6 GB instead of 0.15. With Kafka, the sink and the publisher that's about 2.4 GB, so the night and the peak hour should need about the same.

**Delay.** Most of it is waiting: up to 5 seconds until the publisher looks for a file and up to 10 until the engine looks for a snapshot. The work in between is 4 to 6 seconds. Two cores should be enough for it, because the sink and Postgres mostly work one after the other.

**Same answers.** One thread or ten, the model adds up the same trees. The only thing that can move a score is the history of 14 December. Here it comes from the job at 03:05, in 0024 it came from the finished dataset. After 04:30, a few connections could have one case more or less.

**Outcomes.** I've already recomputed the outcomes of 0024 with 60 minutes, and all 3,000 matched the dataset. So if the engine does the same live, almost nothing should differ.

## Predictions

**P1. The night fits.** While the nightly job runs, everything together takes between 1.9 and 2.7 GB at its highest moment. Confidence: 75%.

**P2. The peak hour fits.** From 06:00 to 07:00 it takes between 1.9 and 2.4 GB at its highest moment. Confidence: 70%.

**P3. Less than half the CPU.** In the peak hour all containers together use between 7 and 12 CPU seconds a minute. Confidence: 75%.

**P4. Postgres is the biggest user now.** It uses more CPU than any other service in the peak hour, and the engine uses less than 2 seconds a minute. Confidence: 70%.

**P5. Still fast enough.** In the peak hour, the median time from a new file to the engine being done with it is between 9 and 15 seconds, and no snapshot takes more than 25. Confidence: 70%.

**P6. The same scores as in 0024.** From 04:30 to 07:00, at least 99.5% of the scores come at the same snapshot as in 0024 and with the same probability to six decimals. A score that only one of the runs has counts as different. Confidence: 80%.

**P7. Better outcomes.** Of the connections from the dataset that are closed when the run ends, at least 99.5% have the same outcome as in the dataset. In 0024 it was 99.0%. Confidence: 80%.

**P8. The nightly job is quick and right.** On two cores, with the feed running next to it, it takes less than 5 minutes. The number of connections it counts for 14 December is within 0.1% of the dataset. Confidence: 80%.

## What I'll do with the answer

- If the night and the peak hour both stay under 3.3 GB, the 4 GB server is the plan, and I start preparing it. If one doesn't, I fix that first.
- If the CPU time is at most 10 seconds a minute, I leave it. If it's more, I look at the biggest user once more before I deploy.
- A score that differs from 0024 for any reason other than the history of 14 December is a bug, and I look for it.
- If another program on the laptop uses more than one core for more than two minutes of the peak hour, I run everything once more and report both runs. In 0024 I had to decide that during the run.

## How I'll check

I use the scripts from 0024, with the changes above. They first run on a short stretch of 18 November, only to see that they work. Then the run happens once, which takes about an hour and a half. Memory and CPU are recorded the same way as in 0024, and I log how busy the rest of the laptop is. My script asks Postgres 20 times a second whether a snapshot is done, as it did in 0024, so Postgres looks a little busier than it will be on the server.

Without a prediction, I also report how long snapshots take while the nightly job runs, and memory and CPU per service.

## What this doesn't show

- How fast the server's cores and its disk are.
- How it runs with only 4 GB. My laptop gives Postgres more file cache than the server will have, so the nightly job could be slower there.
- A database with 14 days in it. This one has less than two.
- The collector, which runs on the same server. I count it in the 0.7 GB that I keep free for it and the system.

## Results

The full run was on 31 December, from commit cbf6685, and took 1 hour and 25 minutes. It was the third try, because two earlier ones stopped halfway. The comparison is in [0025/output.txt](0025/output.txt), the checks I did afterwards in [0025/followup.txt](0025/followup.txt).

It fits. In the peak hour everything together needs 2.0 GB and 7 CPU seconds a minute. In 0024 that was 2.4 GB and 24 to 28 seconds, and 4.1 GB with the nightly build. The answers are still the same.

**P1. Wrong.** With the nightly job running, everything together took 1.68 GB at most, less than I expected. The job itself needed 61 MB. But this number is too friendly. My script restarts the engine and the publisher when it switches to real speed, so they were a minute old. The engine used 0.27 GB then and 0.47 later in the run. So I also added up the highest moment of every service, whenever it was. That gives 2.38 GB, and it still fits.

**P2. Right.** 2.00 GB at most.

**P3. Right.** 7.2 CPU seconds a minute, close to the lower end.

**P4. Right.** Postgres used 4.0 seconds a minute, Kafka 1.7, the sink 0.8, and the engine and the publisher 0.4 each.

**P5. Right.** The median was 13.0 seconds and the slowest snapshot took 18.3.

**P6. Right.** All 1,283 scores are the same.

**P7. Right.** All 730 outcomes are the same. The prediction was too easy, though. I compared it with the 99.0% of all riders in 0024, but of these 730, 729 were already right there. So this run says little about the longer wait. The better evidence is the check from before, where all 3,000 matched after 60 minutes.

**P8. Right.** The job took 77 seconds and counted 2,202,384 connections, 28 fewer than the dataset. I don't know why those are missing.

Seven of eight right, at confidences from 70% to 80%, where I'd expect six.

## The two stopped tries

| | 27 December | 31 December, first | 31 December, full |
| --- | --- | --- | --- |
| Minutes at real speed | 35 | 39 | 59 |
| Nightly job | 89 s | 76 s | 77 s |
| Memory with the job | 1.94 GB | 1.77 GB | 1.68 GB |
| Memory in the peak hour | 2.05 GB | 2.01 GB | 2.00 GB |
| CPU seconds a minute | 9.6 | 7.7 | 7.2 |
| Another program over one core | 126 s | 365 s | 10 s |

The first one ended when the session I had started it from was closed. In the second one a music player used 1.4 cores for six minutes. By my rule I had to run everything once more and report both. I stopped it right there instead of letting it finish, so it has no times per snapshot. I looked at the memory and CPU of both only after the full run.

They say the same, except that P1 would have been right on 27 December, just barely. The CPU time was higher when the laptop was busy, although the work was the same. So the server's number can be different too.

## The first hours

Before 04:30, 517 of 1,006 scores differ from 0024. For all of them the only input that changed is the history. Here 14 December was there at 03:06, in 0024 at 03:50. Two riders got their alert 5 and 10 minutes later because of it. The other 201 alerts came at the same snapshot. From 07:00 on, all 715 scores are the same again.

## Tests before the run

I ran the scripts once on two hours of 18 November. The nightly job counted all 2,588,188 connections right, and 912 of 918 scores were the same as in the test for 0024. The other six belong to two riders whose walking time is different in the newer timetable, which I hadn't loaded. I saw 2.0 GB of memory, and 14 CPU seconds a minute over only five minutes, with another build running. The predictions were already committed, and I didn't change them.

My first report of that test said that only 76% of the outcomes were the same. I had compared them with the rows of another build of that day. With the right rows it was 220 of 220, and the report now stops if the rows don't belong together.

## What follows

By the rules I wrote before the run:

- The night and the peak hour stay under 3.3 GB, so the 4 GB server is the plan, and I start preparing it.
- The CPU time is under 10 seconds a minute, so I leave it.
- The only scores that differ from 0024 do so because of the history of 14 December, so there's no bug to look for.
