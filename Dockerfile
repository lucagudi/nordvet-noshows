FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml ./
COPY nordvet ./nordvet
COPY sql ./sql
COPY templates ./templates
COPY config ./config
# Editable install so the package finds sql/, templates/ and config/ next to it.
RUN pip install --no-cache-dir -e . \
    && useradd --create-home --uid 1000 nordvet \
    && mkdir -p /data && chown nordvet /data

USER nordvet
ENV NORDVET_DATA_DIR=/data \
    NORDVET_OUTPUT_DIR=/data/output \
    PYTHONUNBUFFERED=1

ENTRYPOINT ["python", "-m", "nordvet"]
CMD ["run"]
