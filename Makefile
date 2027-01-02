.PHONY: up down clean logs test collector collector-pull pack upload download analyse gtfs-load gtfs-upload gtfs-download trip-export trip-load trip-report forecast-report replay sink e2e py-test transfers baselines model calibration unseen fitting constraints repair uncertainty weekend sharpness recent live walk modes decision hold feed-table final-transfers final engine-model engine engine-image history draw rider rider-role rider-keys apk engine-day-riders engine-day engine-day-report engine-morning engine-morning-report server

up: .env
	docker compose up -d --wait

down:
	docker compose down

clean:
	docker compose down -v

logs:
	docker compose logs -f

test:
	./gradlew build
	node --test "services/rider/src/test/js/*.mjs"
	docker build -q -t umstieg-upload services/upload
	docker run --rm --entrypoint sh -v "$(CURDIR)/services/upload:/t:ro" umstieg-upload /t/test.sh
	$(MAKE) py-test

py-test: .env
	docker compose up -d --wait postgres
	cd python && uv run --locked ruff check .
	cd python && uv run --locked ruff format --check .
	set -a && . ./.env && set +a && cd python && uv run --locked pytest -q

transfers: .env
	test -n "$(DAYS)"
	docker compose up -d --wait postgres
	set -a && . ./.env && set +a && cd python && uv run --locked python -m umstieg.transfers $(DAYS)

baselines:
	mkdir -p docs/experiments/0007
	cd python && uv run --locked python -m umstieg.baselines 2026-11-25 2026-12-01 > ../docs/experiments/0007/output.txt

model:
	mkdir -p docs/experiments/0008
	cd python && uv run --locked python -m umstieg.model 2026-11-18 2026-11-24 2026-11-25 2026-12-01 > ../docs/experiments/0008/output.txt

calibration:
	mkdir -p docs/experiments/0009
	cd python && uv run --locked python -m umstieg.calibration 2026-11-18 2026-11-22 2026-11-24 2026-12-01 > ../docs/experiments/0009/output.txt

unseen:
	mkdir -p docs/experiments/0010
	cd python && uv run --locked python -m umstieg.unseen 2026-11-18 2026-11-24 > ../docs/experiments/0010/output.txt

fitting:
	mkdir -p docs/experiments/0011
	cd python && uv run --locked python -m umstieg.fitting 2026-11-18 2026-11-24 2026-11-25 2026-12-01 > ../docs/experiments/0011/output.txt

constraints:
	mkdir -p docs/experiments/0012
	cd python && uv run --locked python -m umstieg.constraints 2026-11-18 2026-11-24 2026-11-25 2026-12-01 > ../docs/experiments/0012/output.txt

repair:
	cd python && uv run --locked python -m umstieg.repair 2026-11-18 2026-11-24 2026-11-25 2026-12-01 > ../docs/experiments/0012/repair.txt

uncertainty:
	mkdir -p docs/experiments/0013
	cd python && uv run --locked python -m umstieg.uncertainty 2026-11-18 2026-11-24 2026-11-25 2026-12-01 --days-table ../docs/experiments/0013/days.csv > ../docs/experiments/0013/output.txt

weekend:
	mkdir -p docs/experiments/0014
	cd python && uv run --locked python -m umstieg.weekend 2026-11-18 2026-11-24 2026-11-14 2026-11-24 2026-11-25 2026-12-01 --days-table ../docs/experiments/0014/days.csv > ../docs/experiments/0014/output.txt

sharpness:
	mkdir -p docs/experiments/0015
	cd python && uv run --locked python -m umstieg.sharpness 2026-11-18 2026-11-24 2026-11-14..2026-11-17 2026-11-25..2026-12-02 --units ../docs/experiments/0015/units.csv > ../docs/experiments/0015/output.txt

recent:
	mkdir -p docs/experiments/0016
	cd python && uv run --locked python -m umstieg.recent 2026-11-18 2026-11-24 2026-11-14..2026-11-17 2026-11-25..2026-12-02 --days-table ../docs/experiments/0016/days.csv > ../docs/experiments/0016/output.txt

collector: .env
	mkdir -p data/raw
	docker compose --profile collector up -d --build collector

collector-pull: .env
	mkdir -p data/raw
	docker compose --profile collector pull collector
	docker compose --profile collector up -d --no-build collector

server: .env
	mkdir -p data/raw data/follow data/datasets/live
	docker compose pull
	docker compose up -d --no-build

pack: .env
	mkdir -p data/archive
	docker compose --profile pack run --rm pack

upload: .env
	docker compose --profile upload run --rm --build upload

download: .env
	test -n "$(DAY)"
	mkdir -p data/download
	docker compose --profile upload run --rm --build -v ./data/download:/data/download --entrypoint sh upload \
		-c 'hf download "$$HF_DATASET" --repo-type dataset --include "*/*-$(DAY).*" --local-dir /data/download'

analyse: .env
	test -n "$(ARCHIVE)"
	ARCHIVE=$(ARCHIVE) docker compose --profile analyse run --rm analyse

trip-export: .env
	test -n "$(ARCHIVE)"
	ARCHIVE=$(ARCHIVE) docker compose --profile trip-export run --rm trip-export

trip-load: .env
	test -n "$(DAY)"
	docker compose up -d --wait postgres
	docker compose run --rm --no-deps \
		-v ./data/export/production-$(DAY)-trips.csv:/export/trips.csv:ro \
		-v ./data/export/production-$(DAY)-stops.csv:/export/stops.csv:ro \
		-v ./docs/experiments/0003:/sql:ro --entrypoint sh postgres \
		-c 'PGPASSWORD="$$POSTGRES_PASSWORD" psql -q -v ON_ERROR_STOP=1 -h postgres -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -v day=$(DAY) -f /sql/load.sql'

trip-report: .env
	docker compose up -d --wait postgres
	docker compose run --rm --no-deps -v ./docs/experiments/0003:/sql:ro --entrypoint sh postgres \
		-c 'PGPASSWORD="$$POSTGRES_PASSWORD" psql -q -v ON_ERROR_STOP=1 -h postgres -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -f /sql/queries.sql' > docs/experiments/0003/output.txt

forecast-report: .env
	test -n "$(DAYS)"
	docker compose up -d --wait postgres
	docker compose run --rm --no-deps -v ./docs/experiments/0006:/sql:ro --entrypoint sh postgres \
		-c 'PGPASSWORD="$$POSTGRES_PASSWORD" psql -q -v ON_ERROR_STOP=1 -h postgres -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -v days=$(DAYS) -f /sql/report.sql' > docs/experiments/0006/output.txt

replay: .env
	test -n "$(REPLAY)"
	REPLAY=$(REPLAY) docker compose --profile replay run --rm --build rt-publisher

sink: .env
	docker compose --profile sink up -d --build rt-sink

e2e: .env
	./e2e/run.sh

gtfs-load: .env
	mkdir -p data/gtfs/inbox
	docker compose --profile gtfs-load run --rm --build gtfs-loader

gtfs-upload: .env
	docker compose --profile upload run --rm --build -v ./data/gtfs:/data/gtfs:ro --entrypoint sh upload /opt/upload/timetables.sh

gtfs-download: .env
	mkdir -p data/download
	docker compose --profile upload run --rm --build -v ./data/download:/data/download --entrypoint sh upload \
		-c 'hf download "$$HF_DATASET" --repo-type dataset --include "timetables/*" --local-dir /data/download'

.env:
	cp .env.example .env
	@echo "Created .env"

live:
	mkdir -p docs/experiments/0017
	cd python && uv run --locked python -m umstieg.live 2026-11-18 2026-11-24 2026-11-14..2026-11-17 2026-11-25..2026-12-02 --days-table ../docs/experiments/0017/days.csv > ../docs/experiments/0017/output.txt

walk:
	mkdir -p docs/experiments/0018
	cd python && uv run --locked python -m umstieg.walk 2026-11-18 2026-11-24 2026-11-14..2026-11-17 2026-11-25..2026-12-02 --days-table ../docs/experiments/0018/days.csv > ../docs/experiments/0018/output.txt

modes:
	mkdir -p docs/experiments/0019
	cd python && uv run --locked python -m umstieg.modes 2026-11-18 2026-11-24 2026-11-14..2026-11-17 2026-11-25..2026-12-02 --days-table ../docs/experiments/0019/days.csv > ../docs/experiments/0019/output.txt

decision:
	mkdir -p docs/experiments/0020
	cd python && uv run --locked python -m umstieg.decision 2026-11-18 2026-11-24 2026-11-14..2026-11-17 2026-11-25..2026-12-02 --days-table ../docs/experiments/0020/days.csv > ../docs/experiments/0020/output.txt

hold:
	mkdir -p docs/experiments/0022
	cd python && uv run --locked python -m umstieg.hold 2026-11-18 2026-11-24 2026-11-14..2026-11-17 2026-11-25..2026-12-02 --days-table ../docs/experiments/0022/days.csv > ../docs/experiments/0022/output.txt

feed-table:
	mkdir -p docs/experiments/0023
	cd python && uv run --locked python -m umstieg.feedtable 2026-11-18..2026-11-24 2026-11-14..2026-11-17 2026-11-25..2026-12-02 --days-table ../docs/experiments/0023/days.csv > ../docs/experiments/0023/output.txt

final-transfers: .env
	docker compose up -d --wait postgres
	set -a && . ./.env && set +a && cd python && uv run --locked python -m umstieg.transfers 2026-12-01..2026-12-21 --out ../data/datasets/final

final:
	mkdir -p docs/experiments/0021
	cd python && uv run --locked python -m umstieg.final 2026-11-18 2026-11-24 2026-12-08..2026-12-21 --reference 2026-11-09..2026-11-29 --test-data ../data/datasets/final --days-table ../docs/experiments/0021/days.csv > ../docs/experiments/0021/output.txt

engine-model:
	cd python && uv run --locked python -m umstieg.engine.model 2026-11-18 2026-11-24 --out ../data/engine

engine: .env
	docker compose up -d --wait postgres
	set -a && . ./.env && set +a && cd python && uv run --locked python -m umstieg.engine.run

engine-image:
	COMMIT=$$(git rev-parse HEAD) docker compose --profile engine build engine

history: .env
	mkdir -p data/datasets/live
	docker compose up -d --wait postgres
	docker compose --profile history run --rm -T history

draw: .env
	docker compose up -d --wait postgres
	docker compose --profile draw run --rm -T draw

rider: .env
	docker compose --profile rider up -d --build rider

rider-role: .env
	set -a && . ./.env && set +a && test -n "$$RIDER_DB_PASSWORD" && docker compose exec -T -e RIDER_DB_PASSWORD postgres \
		sh -c 'psql -q -v ON_ERROR_STOP=1 -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"' < deploy/rider-role.sql

rider-keys: .env
	docker compose --profile rider run --rm --no-deps --build rider keys

apk: .env
	set -a && . ./.env && set +a && ./gradlew -p android assembleRelease
	mkdir -p data && cp android/build/outputs/apk/release/umstieg-android-release.apk data/umstieg.apk

engine-day-riders: .env
	mkdir -p data/0024/run
	docker compose up -d --wait postgres
	set -a && . ./.env && set +a && cd python && uv run --locked python ../docs/experiments/0024/riders.py ../data/datasets/final/2026-12-15.parquet --start 2026-12-14T23:00+00:00 --end 2026-12-16T00:00+00:00 --night-until 2026-12-15T04:00+00:00 --out ../data/0024/run/riders.parquet

engine-day: .env
	docker compose stop
	set -a && . ./.env && set +a && cd python && uv run --locked python -u ../docs/experiments/0024/day.py run $(foreach d,14 15 16,../data/download/production/2026/production-2026-12-$(d).tar.zst) \
		--start 2026-12-14T22:00+00:00 --end 2026-12-16T04:00+00:00 \
		--timetables ../data/gtfs/2026-11-08_d962592456cd.zip ../data/gtfs/2026-12-16_ecb2dad49a1e.zip \
		--datasets ../data/datasets/final --history $(foreach d,08 09 10 11 12 13 14,2026-12-$(d)) \
		--held-back 2026-12-14 --held-back-until 2026-12-15T03:50+00:00 \
		--real 2026-12-15T06:00+00:00/2026-12-15T07:00+00:00 \
		--interrupt 2026-12-15T14:00+00:00/2026-12-15T20:00+00:00 \
		--nightly 2026-12-16T03:30+00:00 --nightly-until 2026-12-16

engine-day-report:
	cd python && uv run --locked python ../docs/experiments/0024/compare.py ../data/0024/run ../data/datasets/final/2026-12-15.parquet --model ../data/engine --live ../data/0024/live \
		--compare-from 2026-12-15T04:30+00:00 --history-at 2026-12-15T03:50+00:00 \
		--interrupt 2026-12-15T14:00+00:00 2026-12-15T20:00+00:00 --tables ../docs/experiments/0024 > ../docs/experiments/0024/output.txt

engine-morning: .env
	docker compose stop
	set -a && . ./.env && set +a && cd python && PYTHONPATH=../docs/experiments/0024 uv run --locked python -u ../docs/experiments/0025/morning.py run ../data/download/production/2026/production-2026-12-15.tar.zst \
		--start 2026-12-15T01:30+00:00 --end 2026-12-15T08:15+00:00 \
		--timetables ../data/gtfs/2026-11-08_d962592456cd.zip ../data/gtfs/2026-12-16_ecb2dad49a1e.zip \
		--datasets ../data/datasets/final --history $(foreach d,07 08 09 10 11 12 13,2026-12-$(d)) \
		--riders ../data/0024/run/riders.parquet --riders-from 2026-12-15T01:30+00:00 \
		--nightly 2026-12-15T03:05+00:00 --nightly-until 2026-12-15 \
		--real 2026-12-15T06:00+00:00/2026-12-15T07:00+00:00

engine-morning-report:
	cd python && PYTHONPATH=../docs/experiments/0024 uv run --locked python ../docs/experiments/0025/report.py ../data/0025/run --earlier ../data/0024/run \
		--dataset ../data/datasets/final/2026-12-15.parquet --night-dataset ../data/datasets/final/2026-12-14.parquet \
		--live ../data/0025/live --window 2026-12-15T04:30+00:00 2026-12-15T07:00+00:00 \
		--tables ../docs/experiments/0025 > ../docs/experiments/0025/output.txt
