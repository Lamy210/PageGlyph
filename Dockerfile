FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PAGEGLYPH_HOME=/data \
    PAGEGLYPH_SERVER__HOST=0.0.0.0

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       fonts-noto-cjk fonts-dejavu-core libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md LICENSE NOTICE docker-entrypoint.sh ./
COPY server ./server
RUN pip install . && chmod +x docker-entrypoint.sh

RUN useradd --create-home --uid 10001 pageglyph \
    && mkdir -p /data \
    && chown -R pageglyph:pageglyph /data /app
USER pageglyph

EXPOSE 51042
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:51042/healthz', timeout=3)"

ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD ["pageglyph", "serve", "--host", "0.0.0.0", "--port", "51042"]
