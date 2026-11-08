# 0012: Loading the static timetable

Status: Accepted · 2026-11-06

## Context
The loader from 0006 has to put a 650 MB unpacked timetable into Postgres twice a week, 5.85 million `stop_times` rows of it. VBB's CSV files quote some columns and not others, and the column set can change between versions. Postgres also needs a schema that rt-sink will share later, so I need a way to version it.

## Decision
- Flyway for schema migrations, in the version Spring Boot manages (12.4.0 with Spring Boot 4.1.2). Migrations are plain SQL files in the loader module for now.
- Apache Commons CSV 1.14.1 to read the files, matching columns by header name. Unknown columns are ignored and missing optional ones become NULL.
- Rows go into Postgres with `COPY` through the JDBC driver, one transaction per timetable version.
- `stop_time` is partitioned by feed version, so an old version's stop times can be dropped in one statement (0006).
- Times are stored as seconds after midnight, since GTFS allows values past 24:00.

## Alternatives
- Liquibase: does the same job with more setup. I don't need its XML or rollback features.
- Hand-written schema scripts run from compose: no record of which version a database is on.
- Splitting lines on commas myself: breaks on quoted names with commas.
- Batched `INSERT`s: much slower for millions of rows.

## Consequences
Two new libraries in the build. The schema now lives in migrations, and rt-sink will add its tables the same way. Loading a version should take about a minute, which I'll check on the real zip.

Update 2026-11-07: the 2026-11-06 zip loaded in 28 seconds on my laptop, and the database was 1 GB afterwards. At two versions a week that's too much to keep every version's stop times, so dropping old partitions (0006) will be needed soon.
