# Final test set

Status: locked 2026-12-07, before any of these days were collected. Evaluated once, on 2026-12-24, in [0021](experiments/0021-final-evaluation.md).

## Why

Every model result so far was measured on 25 November to 1 December. I've looked at that week in five experiments and made choices after each one, so it isn't a clean test any more. Before the model and the alert rule are final, they need days I've never looked at.

## The days

Tuesday 8 to Monday 21 December 2026, two full weeks, all day types. Their history comes from the seven days before each one, as in every experiment so far. Building the last day needs 22 December loaded too.

## Rules

- The collector keeps collecting these days and the nightly upload keeps archiving them. I only check that the files are there and how big they are.
- I don't replay them into Kafka or Postgres, build transfer rows for them or look at any delay, forecast or label from them until the final evaluation.
- Before the final evaluation I commit everything it depends on: the dataset definition, the model, its settings, the calibration, the alert rule and the script that scores them. The evaluation runs once, from that commit.
- All 14 days count. If the feed has gaps, I report them, but I don't drop days.
- Whatever the result, it goes in the write-up as it comes out. If I change anything afterwards, the changed version needs new days that I haven't looked at either.

Days from 2 to 7 December can be used for training, calibration and history.
