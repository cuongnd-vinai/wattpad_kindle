FROM python:3.12-slim AS builder

WORKDIR /build

COPY app /build/app

ENV PYTHONUNBUFFERED=1

# Validate the application tree during build so image problems fail early.
RUN python -m compileall /build/app

FROM python:3.12-slim AS runtime

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY --from=builder /build/app /app/app

CMD ["python", "-m", "app.main"]
