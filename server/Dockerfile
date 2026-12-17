# The PULSE account server.
#
# Built to be boring: one process, one SQLite file on a mounted volume, no
# build step and no compiled assets. The things worth noticing are all about
# not losing people's accounts.

FROM python:3.12-slim AS base

# Python that behaves in a container: no .pyc files to write into a layer, and
# unbuffered output so logs appear while something is wrong rather than after.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# curl is here for the HEALTHCHECK below and nothing else. Everything the
# server itself needs is pure Python.
RUN apt-get update \
 && apt-get install --no-install-recommends -y curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /srv

# Requirements first, so a code change does not reinstall the dependencies.
COPY requirements.txt /srv/requirements.txt
RUN python -m pip install --no-cache-dir -r /srv/requirements.txt

COPY pulse_server /srv/pulse_server

# Not root. The server writes to one directory and reads its own code; if
# something ever goes wrong in it, it should not be going wrong as root.
RUN useradd --create-home --uid 10001 pulse \
 && mkdir -p /data \
 && chown -R pulse:pulse /data /srv
USER pulse

# Where the database goes. This MUST be a mounted volume: without one the
# directory belongs to the container, and every account on this server
# disappears on the next deploy. The server refuses to start in production
# unless PULSE_SERVER_DATA is set, which is the check that catches this.
VOLUME ["/data"]
ENV PULSE_SERVER_DATA=/data \
    PULSE_HOST=0.0.0.0 \
    PULSE_PORT=8000

EXPOSE 8000

# Asks the server the same question a student's computer asks first. A
# container that answers this is one that can at least read its own
# configuration and open its database.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl --fail --silent "http://127.0.0.1:${PULSE_PORT}/api/v1/health" || exit 1

CMD ["python", "-m", "pulse_server"]
