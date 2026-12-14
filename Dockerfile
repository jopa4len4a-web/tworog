FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# System fonts guarantee Cyrillic rendering without a writable runtime font cache.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates fonts-dejavu-core fonts-noto-core \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY . ./

RUN useradd --system --uid 10001 --create-home bot \
    && mkdir -p /app/data \
    && chown -R bot:bot /app/data

VOLUME ["/app/data"]
USER bot

CMD ["python", "-m", "bot"]
