FROM ghcr.io/astral-sh/uv:0.13.12 AS uv

FROM python:3.15.2-slim
COPY --from=uv /uv /usr/local/bin/uv
RUN useradd --uid 1000 --create-home app
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev
ARG COMMIT=unknown
ENV UMSTIEG_COMMIT=$COMMIT OMP_NUM_THREADS=1 _RJEM_MALLOC_CONF=dirty_decay_ms:0,muzzy_decay_ms:0
USER app
ENTRYPOINT ["/app/.venv/bin/python", "-m"]
CMD ["umstieg.engine.run"]
