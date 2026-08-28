FROM python:3.12-slim AS builder

WORKDIR /build
COPY pyproject.toml ./
COPY app ./app
RUN pip install --no-cache-dir --prefix=/install .

FROM python:3.12-slim

RUN groupadd --system app && useradd --system --gid app --home /app app

WORKDIR /app
# The `app` Python package itself comes from the regular (non-editable)
# install above, landing in site-packages under /usr/local — NOT copied
# again here as a source tree, since that would be ambiguous with the
# installed copy and isn't on Python's import path anyway for a directly
# executed console script. Only the non-package files Alembic needs
# (alembic.ini + migrations, resolved relative to this WORKDIR) are copied.
COPY --from=builder /install /usr/local
COPY alembic.ini ./
COPY alembic ./alembic
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh \
    && mkdir -p /app/data && chown -R app:app /app

ENV PYTHONUNBUFFERED=1 \
    ALEMBIC_INI_PATH=/app/alembic.ini \
    DATA_DIR=/app/data

USER app
EXPOSE 8000

# Secrets (MASTER_KEY, JWT_SECRET) are injected at container runtime via
# the orchestrator (docker-compose `environment:`/`env_file:`, or a k8s
# Secret) — never baked into this image or written into it during build.
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
