# techwright web: the page and the techwright commands, in a small image. The tools themselves run in the
# techwright tool image, which this container starts through the host's Docker socket.
# Built from the repository root: docker compose -f deploy/web/docker-compose.yml build

FROM docker:27.5.1-cli AS docker-cli

FROM python:3.12.8-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# git: the py-logkit dependency installs from Git, generators read project history, and the web page commits,
# pushes and pulls its spaces. git-lfs: attachments over 5 MB.
# The Docker CLI and its buildx plugin: techwright starts tool containers and builds the tool image with them.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git git-lfs ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker-cli /usr/local/libexec/docker/cli-plugins/docker-buildx /usr/local/libexec/docker/cli-plugins/docker-buildx

WORKDIR /opt/techwright
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install ".[web]" \
 && python -c "import uuid; print(uuid.uuid4().hex[:12])" > /opt/techwright/build-id
# The example projects the page offers: techwright's own documentation, the examples and their posters
COPY techwright.yml /opt/techwright/samples/techwright.yml
COPY c4-images.lock /opt/techwright/samples/c4-images.lock
COPY docs /opt/techwright/samples/docs
COPY examples /opt/techwright/samples/examples
ENV TECHWRIGHT_WEB_SAMPLES=/opt/techwright/samples
COPY deploy/web/entrypoint.sh /usr/local/bin/techwright-entrypoint
RUN chmod 755 /usr/local/bin/techwright-entrypoint

EXPOSE 8888
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request,os; urllib.request.urlopen('http://127.0.0.1:%s/healthz' % os.environ.get('TECHWRIGHT_WEB_PORT','8888'), timeout=4)"
ENTRYPOINT ["techwright-entrypoint"]
CMD ["techwright", "web"]
