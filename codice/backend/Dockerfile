FROM python:3.12-slim-trixie
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY alembic.ini ./
COPY migrazioni ./migrazioni
COPY promptshield ./promptshield
RUN useradd --system --no-create-home promptshield && mkdir /dati && chown promptshield /dati
USER promptshield
EXPOSE 8000
# Un solo processo: il motore delle campagne vive nel backend
CMD ["sh", "-c", "alembic upgrade head && python -m promptshield.catalogo && exec uvicorn --factory promptshield.app:crea_app --host 0.0.0.0 --port 8000 --no-access-log"]
