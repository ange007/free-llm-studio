# The godot4 pack's image: Godot 4.7.2-stable, the official headless-capable Linux editor binary (no .NET build), on Debian bookworm.
#
# Version and checksum: GODOT_VERSION / GODOT_SHA256 are the pack.toml image.args. 4.7.2-stable is the newest 4.x stable (released
# 2026-08-18). The release's SHA512-SUMS.txt (github.com/godotengine/godot/releases/download/4.7.2-stable/SHA512-SUMS.txt) lists
# 9aa00f7a...4c65 for Godot_v4.7.2-stable_linux.x86_64.zip; the sha256 below was computed from that same file on 2026-11-25, after the
# sha512 matched. A new Godot is a new pack (or a new pin), built from this one.
#
# EXPORT TEMPLATES ARE NOT BAKED IN (about 1 GB, and the pack never exports): the pack imports, checks scripts and runs GUT / gdUnit4.
# libfontconfig1 is the one library the editor binary loads for system fonts; the rest it needs (libc, libstdc++) the base has.
FROM debian:bookworm-slim@sha256:7ff6ba31527b9e336162fa061746c366c4b2032f4d2cff2078bea43f78efe3f8 AS fetch
ARG GODOT_VERSION
ARG GODOT_SHA256
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates curl unzip; \
    curl -fsSL -o /tmp/godot.zip "https://github.com/godotengine/godot/releases/download/${GODOT_VERSION}-stable/Godot_v${GODOT_VERSION}-stable_linux.x86_64.zip" \
 && echo "${GODOT_SHA256}  /tmp/godot.zip" | sha256sum -c - \
 && unzip -q /tmp/godot.zip -d /tmp/godot \
 && install -m 0755 "/tmp/godot/Godot_v${GODOT_VERSION}-stable_linux.x86_64" /godot

FROM debian:bookworm-slim@sha256:7ff6ba31527b9e336162fa061746c366c4b2032f4d2cff2078bea43f78efe3f8
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends libfontconfig1; \
    rm -rf /var/lib/apt/lists/*
COPY --from=fetch /godot /usr/local/bin/godot
ENV TERM=dumb
RUN godot --headless --version
