# Evidence Engine: deterministic AI interviewer (IICPC PS3).
#
#     docker build -t submission .
#
# Pinning: the base image is pinned by full tag and digest (same pin as the kit example).
# git comes from the Debian release of that base image without an exact package version,
# because Debian removes old versions from its mirrors. Python packages and model files
# are added at later gates and must be pinned exactly (pip install name==1.2.3).
FROM python:3.11.18-slim-trixie@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system --add safe.directory '*'

# Non-root user: the candidate data is mounted read-only at /data.
RUN useradd --create-home --uid 10001 engine
WORKDIR /app
COPY evidence_engine /app/evidence_engine
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
USER engine

# The harness writes requests to standard input and reads replies from standard output.
# There is no network at run time.
ENTRYPOINT ["python", "-m", "evidence_engine"]
