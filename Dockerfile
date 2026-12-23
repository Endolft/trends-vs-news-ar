FROM apache/airflow:3.4.1-python3.12

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /bin/uv

USER root
RUN mkdir /opt/project && chown airflow:0 /opt/project
USER airflow

WORKDIR /opt/project
ENV UV_PYTHON=/usr/local/bin/python3 UV_PYTHON_DOWNLOADS=never

COPY --chown=airflow:0 pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY --chown=airflow:0 README.md ./
COPY --chown=airflow:0 src ./src
COPY --chown=airflow:0 sql ./sql
RUN uv sync --locked --no-dev

WORKDIR /opt/airflow
