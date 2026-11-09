# opencode web: the browser front of the opencode coding agent, on the rig's own gateway. No official image exists, so this one is built here.
# The version is pinned: opencode-ai moves its config schema between releases (`provider` became `providers`), and an unpinned build
# would change under a restart. Moving it is a deliberate act: change OPENCODE_VERSION, ship, the ship rebuilds the image.
FROM node:22-slim
ARG OPENCODE_VERSION=1.19.5
RUN apt-get update \
 && apt-get install -y --no-install-recommends git openssh-client ripgrep ca-certificates curl \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g "opencode-ai@${OPENCODE_VERSION}" \
 && npm cache clean --force
# The same uid as the canvas's rooms (10001): it writes where a room writes and nowhere a room cannot. The projects belong to another
# uid, so git is told every tree is safe.
RUN useradd --uid 10001 --create-home --home-dir /home/opencode --shell /bin/bash opencode \
 && git config --system --add safe.directory "*" \
 && mkdir -p /etc/opencode
COPY opencode.json /etc/opencode/opencode.json
ENV HOME=/home/opencode OPENCODE_CONFIG=/etc/opencode/opencode.json OPENCODE_DISABLE_AUTOUPDATE=true
USER opencode
WORKDIR /workspace
EXPOSE 4096
# Any HTTP answer is "up": an unauthenticated request is a 401, which is the server working.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 CMD curl -s -o /dev/null http://127.0.0.1:4096/ || exit 1
CMD ["opencode", "web", "--hostname", "0.0.0.0", "--port", "4096"]
