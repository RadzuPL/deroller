# syntax=docker/dockerfile:1
ARG PYTHON_IMAGE=python:3.13-slim
ARG DENO_VERSION=2.9.9
ARG FFMPEG_VERSION=8.0.1

# Static ffmpeg/ffprobe build: no apt, smaller image, faster CI builds.
FROM mwader/static-ffmpeg:${FFMPEG_VERSION} AS ffmpeg

# Deno is the JavaScript runtime yt-dlp uses for YouTube's player challenges.
FROM denoland/deno:bin-${DENO_VERSION} AS deno

FROM ${PYTHON_IMAGE}

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    HOME=/tmp

COPY --from=ffmpeg /ffmpeg /ffprobe /usr/local/bin/
COPY --from=deno /deno /usr/local/bin/deno

COPY requirements.txt /app/requirements.txt
# The venv belongs to the runtime user so yt-dlp can update itself without root.
RUN python -m venv /opt/venv \
 && pip install --disable-pip-version-check -r /app/requirements.txt \
 && chown -R 99:100 /opt/venv

COPY deroller /app/deroller
WORKDIR /app

# 99:100 = nobody:users on Unraid
USER 99:100
VOLUME ["/config"]

HEALTHCHECK --interval=60s --timeout=10s --start-period=180s --retries=3 \
  CMD python -c "import sys,time; sys.exit(time.time() - int(open('/tmp/deroller/heartbeat').read()) > 180)"

CMD ["python", "-m", "deroller"]
