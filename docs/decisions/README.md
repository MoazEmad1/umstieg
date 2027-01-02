# Decisions

Short records of why things are the way they are. I don't add a new tool or service without writing one first.

- [0001](0001-java-spring-boot-gradle.md) Java 21, Spring Boot and Gradle for ingestion; Python from Phase 2
- [0002](0002-official-vbb-gtfs-rt-feed.md) Use the official VBB GTFS-RT feed
- [0003](0003-raw-snapshot-collector-first.md) Build a raw snapshot collector first
- [0004](0004-kafka-one-record-per-trip-update.md) One Kafka record per TripUpdate
- [0005](0005-postgres-change-log-storage.md) Store changes, not every poll
- [0006](0006-archive-all-static-gtfs.md) Keep every static GTFS version
- [0007](0007-grafana-for-charts.md) Grafana for charts
- [0008](0008-staleness-alert.md) Alert when the feed goes stale
- [0009](0009-project-positioning.md) What umstieg is for
- [0010](0010-rclone-archive-sync.md) Copy raw files to object storage with rclone (superseded by 0011)
- [0011](0011-free-hosting-azure-hugging-face.md) Free hosting with Azure for Students and Hugging Face
- [0012](0012-loading-static-gtfs.md) Loading the static timetable
- [0013](0013-replay-archives-into-kafka.md) Replay archived snapshots into Kafka
- [0014](0014-how-the-sink-writes-changes.md) How the sink writes changes
- [0015](0015-quieter-alerts.md) Quieter alerts
- [0016](0016-python-with-uv.md) Python with uv for Phase 2
- [0017](0017-live-input-from-the-collector.md) Live input from the collector's files
- [0018](0018-alternatives-from-the-vbb-api.md) Alternatives from VBB's official API (superseded by 0023)
- [0019](0019-phase-3-on-a-larger-azure-vm.md) Phase 3 on a larger Azure VM
- [0020](0020-alert-engine.md) The alert engine
- [0021](0021-a-telegram-bot-for-riders.md) A Telegram bot for riders (superseded by 0022)
- [0022](0022-a-web-app-on-the-home-screen.md) A web app on the home screen
- [0023](0023-routes-from-transitous.md) Routes from Transitous
