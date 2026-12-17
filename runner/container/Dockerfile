# The closed room for the coding agent and for the runner's test runs.
# Build from the repository root: docker build -t software-factory-agent:1 runner/container
# No secrets go into this image. The Claude token is given at run time, to the agent only.
FROM node:24-bookworm-slim AS node

FROM python:3.12-slim-bookworm
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
# git is only for the runner's own tests. The real .git is hidden from the container.
RUN apt-get update && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/* \
 && ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && npm install -g @anthropic-ai/claude-code@2.1.258 \
 && npm cache clean --force \
 && pip install --no-cache-dir pytest==9.2.0 \
 && useradd --uid 1000 --create-home agent

ENV PYTHONDONTWRITEBYTECODE=1 \
    DISABLE_AUTOUPDATER=1 \
    DISABLE_TELEMETRY=1 \
    DISABLE_ERROR_REPORTING=1
USER agent
WORKDIR /work
