# The `node22` toolchain, the rig's ONE node image: node:22-slim plus the fonts a canvas test measures with plus what a Playwright Chromium needs to start.
# sk-run's unit, build, typecheck and npm verbs, sk-run's `e2e <component>` and proj-test's unit and e2e suites all run on it (rig-images.conf: ROLE_NODE).
#
# node:22-slim has no font at all, and `canvas` (cairo + pango, fontconfig bundled) then measures every
# string with a zero-metric fallback: `100px sans-serif` came back as wide as `10px sans-serif`, 190 px for
# "the quick brown fox". Measured 2026-09-24 on pie-js `future` 4994da4: four packages/plugin-text tests
# fail in the plain image (443 tests, 4 failed) and pass with this one, and no other test changes.
#
# The browser is not here: it is the one the project's own @playwright/test version pins, downloaded once per version into the
# `sk_pw_browsers` volume (PLAYWRIGHT_BROWSERS_PATH), so an image rebuild never costs a re-download and a version bump is free. Only the
# system libraries Playwright lists for Chromium on Debian bookworm are here, and CA certificates for that download. 2026-10-23: this was
# two images (node22 and node22-e2e) beside two Playwright images of 2.3 and 2.5 GB that proj-test pulled for the same suites; one
# image of ~270 MB replaces all four.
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
    apt-get install -y --no-install-recommends ca-certificates fonts-liberation \
        libasound2 libatk-bridge2.0-0 libatk1.0-0 libatspi2.0-0 libcairo2 libcups2 libdbus-1-3 libdrm2 libgbm1 libglib2.0-0 \
        libnspr4 libnss3 libpango-1.0-0 libx11-6 libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxkbcommon0 libxrandr2; \
    rm -rf /var/lib/apt/lists/*
