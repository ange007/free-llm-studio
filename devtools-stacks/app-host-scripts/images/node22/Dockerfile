# The `node22` toolchain of sk-run's tool_run: node:22-slim plus the fonts a canvas test measures with.
#
# node:22-slim has no font at all, and `canvas` (cairo + pango, fontconfig bundled) then measures every
# string with a zero-metric fallback: `100px sans-serif` came back as wide as `10px sans-serif`, 190 px for
# "the quick brown fox". Measured 2026-09-24 on pie-js `future` 4994da4: four packages/plugin-text tests
# fail in the plain image (443 tests, 4 failed) and pass with this one, and no other test changes.
#
# Deterministic on purpose: the base is the digest this host already ran (node v22.23.2), the fonts are
# pinned Debian bookworm versions, and sk-run tags the image with the hash of this file, so an edit here
# is a new image and nothing else is. DejaVu is fontconfig-config's own first choice, which is what makes
# `sans-serif`, `serif` and `monospace` resolve to real faces; nothing else is added, because a runner
# that drifts into a development box is a second thing to maintain.
FROM node:22-slim@sha256:83f487e0a63425e5b4d146fb5e5be574bcbe1b7b843d3ebafdd95eaf7767a7e5
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends fontconfig-config=2.14.1-4 fonts-dejavu-core=2.37-6; \
    rm -rf /var/lib/apt/lists/*
