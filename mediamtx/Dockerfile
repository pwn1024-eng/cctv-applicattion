# Keep MediaMTX pinned, and add the runtime needed by the Accuvision P6S path worker.
FROM bluenviron/mediamtx:1.11.3-ffmpeg AS mediamtx

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --user-group mediamtx

COPY --from=mediamtx /mediamtx /mediamtx
# p6s.stream_cmd() in the backend gives MediaMTX this exact script path.
COPY backend/app/adapters/vendors/accuvision/p6s.py /srv/app/adapters/vendors/accuvision/p6s.py
COPY backend/app/adapters/cloud/hpnet_remote.py /srv/app/adapters/cloud/hpnet_remote.py

USER 10001:10001
ENTRYPOINT ["/mediamtx"]
