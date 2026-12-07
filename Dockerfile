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

# Shipped Judge (docs/ablation.md): the sentence encoder. Libraries and the one pinned weight set are fetched at BUILD time (the only
# network use; the container has none at run time). Every weight file is verified against scripts/model_hashes.json (SHA-256) and the
# build fails on a mismatch. The experimental nli and llm arms are not baked in (2.7 GB, no accuracy gain / not usable on CPU); asking
# for them without their weights falls back to lexical with JUDGE_UNAVAILABLE.
WORKDIR /build
COPY requirements-models.txt scripts/fetch_models.py scripts/model_hashes.json /build/
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.14.0     && pip install --no-cache-dir -r requirements-models.txt     && python fetch_models.py --only encoder --dest /app/models     && rm -rf /build /root/.cache

ENV EVIDENCE_MODELS=/app/models HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
# The shipped Judge (docs/ablation.md). `JUDGE=lexical` selects the baseline; a missing weight file falls back to it with JUDGE_UNAVAILABLE.
ENV JUDGE=encoder

# Non-root user: the candidate data is mounted read-only at /data.
RUN useradd --create-home --uid 10001 engine
WORKDIR /app
COPY evidence_engine /app/evidence_engine
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
USER engine

# The harness writes requests to standard input and reads replies from standard output.
# There is no network at run time.
ENTRYPOINT ["python", "-m", "evidence_engine"]
