# opencode serve: the OpenCode 2.x API and web server, on the rig's own gateway, with the fl-orchestrate plugin. No official image exists, so this one is built here.
# OpenCode 2.x is not on npm (`opencode-ai` stops at 1.x): it is a release binary of github.com/anomalyco/opencode, fetched here at a pinned version and checked
# against a pinned sha256 (the per-architecture lines of that release's SHA256SUMS). Moving it is a deliberate act: change OPENCODE_VERSION and both sums,
# ship, the ship rebuilds the image. 2.x has no `opencode web`: `opencode serve` is its server, the browser front is served from `/`, the API under `/api` asks
# for the login (user `opencode`, the password of OPENCODE_SERVER_PASSWORD, which rig-stack-env fixes to the literal `opencode`: traefik sends it for the browser, so
# opencode.local is open on the LAN by the owner's decision).

# --- stage 1: build and pack the fl-orchestrate plugin (OpenCode 2.x only) -------------------------------------------------------------------------------
# The plugin is installed as the prebuilt package the core produces (`npm run build`, `npm pack`), not as loose source files. Its build context is laid into
# ./fl-orchestrate by `rig-opencode up` (sync_plugin) before this build: the scripts, the .tsx GUI source, vite*.config.js, package.json, its lock, the README.
FROM node:22-slim AS plugin-build
WORKDIR /build
COPY fl-orchestrate/ ./
RUN npm ci --legacy-peer-deps --ignore-scripts --no-audit --no-fund
# `npm run build` when the plugin has one (the new layout: server bundle + GUI bundle into dist/). Else the old layout (main index.js; its GUI bundle is its only
# build): `npm run build:gui`. /out then holds what the final stage installs. New layout (main dist/index.js): `npm pack`'s own contents (package.json, dist/,
# README.md). Old layout: its runtime sources (top-level scripts but the vite configs, package.json and lock) plus the GUI bundle.
RUN if node -e "process.exit(require('./package.json').scripts?.build ? 0 : 1)"; then npm run build; else npm run build:gui; fi \
 && mkdir -p /out /tmp/pack \
 && if [ "$(node -p "require('./package.json').main")" = "dist/index.js" ]; then \
      npm pack --ignore-scripts --pack-destination /tmp/pack >/dev/null \
      && tar -xzf /tmp/pack/*.tgz -C /out --strip-components=1; \
    else \
      for f in *.js; do case "$f" in vite*.config.js) ;; *) cp "$f" /out/ ;; esac; done \
      && cp package.json package-lock.json /out/ && cp -R dist /out/dist; \
    fi \
 && ls -R /out | head -n 60

# --- stage 2: the image ----------------------------------------------------------------------------------------------------------------------------------
FROM node:22-slim
ARG OPENCODE_VERSION=2.3.2
ARG OPENCODE_SHA256_AMD64=563b5d663637226b6e3bb4bb6803281bc39b0d2cd88db06d674b6420aab009b0
ARG OPENCODE_SHA256_ARM64=9d10185acdb72336e086e699ca363a6065f410fd3c1caed0dc8046e95ac06ccb
RUN apt-get update \
 && apt-get install -y --no-install-recommends git openssh-client ripgrep ca-certificates curl \
 && rm -rf /var/lib/apt/lists/* \
 && case "$(dpkg --print-architecture)" in \
      amd64) arch=x64; sum="${OPENCODE_SHA256_AMD64}" ;; \
      arm64) arch=arm64; sum="${OPENCODE_SHA256_ARM64}" ;; \
      *) echo "no OpenCode build for $(dpkg --print-architecture)" >&2; exit 1 ;; \
    esac \
 && curl -fsSL -o /tmp/opencode.tar.gz "https://github.com/anomalyco/opencode/releases/download/v${OPENCODE_VERSION}/opencode-linux-${arch}.tar.gz" \
 && echo "${sum}  /tmp/opencode.tar.gz" | sha256sum -c - \
 && tar -xzf /tmp/opencode.tar.gz -C /usr/local/bin opencode \
 && rm -f /tmp/opencode.tar.gz \
 && opencode --version
# The fl-orchestrate plugin: ONLY what the builder packed (package.json, dist/, README.md), no node_modules and no npm install: the OpenCode host resolves
# @opencode/plugin and effect to its own instances. The new layout (main dist/index.js) is checked here to hold the server and the GUI bundle.
# TRANSITION: the old layout (main index.js, a pin at or before core 079bd9b) keeps today's behaviour, its source files plus `npm install --omit=dev` for
# its one runtime dependency. This branch goes once the pin is past core d4a5aa5 (package.json 0.2.0, main dist/index.js).
COPY --from=plugin-build /out /opt/fl-orchestrate
RUN cd /opt/fl-orchestrate \
 && if [ "$(node -p "require('./package.json').main")" = "dist/index.js" ]; then \
      test -f dist/index.js && test -f dist/gui-experimental.cjs && test ! -e node_modules; \
    else \
      npm install --omit=dev --legacy-peer-deps --ignore-scripts --no-audit --no-fund && npm cache clean --force; \
    fi
# The same uid as the canvas's rooms (10001): it writes where a room writes and nowhere a room cannot. The projects belong to another
# uid, so git is told every tree is safe.
RUN useradd --uid 10001 --create-home --home-dir /home/opencode --shell /bin/bash opencode \
 && git config --system --add safe.directory "*" \
 && mkdir -p /etc/opencode
COPY opencode.json /etc/opencode/opencode.json
# The owner's own setup (the same as OpenCode Desktop on the PC): home-config/ holds the plugin's settings profile, the global AGENTS.md, commands/ and the
# superpowers skills the profile's stageSkills name. `rig-opencode up` fills it from this folder (sync_home_config); entrypoint.sh lays it into
# ~/.config/opencode of the volume at every start (a bind mount into the volume would make that directory root's, and the plugin writes there).
COPY home-config /opt/opencode-home
COPY entrypoint.sh /usr/local/bin/opencode-entrypoint
RUN chmod 0755 /usr/local/bin/opencode-entrypoint
ENV HOME=/home/opencode OPENCODE_CONFIG=/etc/opencode/opencode.json OPENCODE_DISABLE_AUTOUPDATE=true
USER opencode
WORKDIR /workspace
EXPOSE 4096
# Any HTTP answer is "up": an unauthenticated request to the API is a 401, which is the server working.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 CMD curl -s -o /dev/null http://127.0.0.1:4096/api/agent || exit 1
ENTRYPOINT ["/usr/local/bin/opencode-entrypoint"]
CMD ["opencode", "serve", "--hostname", "0.0.0.0", "--port", "4096"]
