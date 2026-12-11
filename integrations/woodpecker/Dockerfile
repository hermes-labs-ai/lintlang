FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

LABEL org.opencontainers.image.source="https://github.com/hermes-labs-ai/lintlang"
LABEL org.opencontainers.image.licenses="Apache-2.0"

COPY requirements.txt /tmp/lintlang-requirements.txt
RUN python -m pip install --no-cache-dir --require-hashes --only-binary=:all: \
    -r /tmp/lintlang-requirements.txt \
    && rm /tmp/lintlang-requirements.txt

WORKDIR /workspace
USER 65532:65532
ENTRYPOINT ["lintlang", "scan", "--discover", ".", "--fail-on", "review"]
