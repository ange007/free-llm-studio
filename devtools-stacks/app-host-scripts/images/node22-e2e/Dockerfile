# The `node22` toolchain plus what a Playwright Chromium needs to start: sk-run's `e2e <component>` runs in this image.
#
# Same base digest and the same pinned fonts as images/node22 (a canvas measure must read the same in a unit test and in a browser
# test), then the system libraries Playwright lists for Chromium on Debian bookworm, and CA certificates for the browser download.
# The browser itself is not here: it is the one the component's own @playwright/test version pins, downloaded once per version into
# the `sk_pw_browsers` volume (PLAYWRIGHT_BROWSERS_PATH), so an image rebuild never costs a re-download and a version bump is free.
# sk-run tags the image with the hash of this file, so an edit is a new image and nothing else is.
FROM node:22-slim@sha256:83f487e0a63425e5b4d146fb5e5be574bcbe1b7b843d3ebafdd95eaf7767a7e5
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends fontconfig-config=2.14.1-4 fonts-dejavu-core=2.37-6; \
    apt-get install -y --no-install-recommends ca-certificates fonts-liberation \
        libasound2 libatk-bridge2.0-0 libatk1.0-0 libatspi2.0-0 libcairo2 libcups2 libdbus-1-3 libdrm2 libgbm1 libglib2.0-0 \
        libnspr4 libnss3 libpango-1.0-0 libx11-6 libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxkbcommon0 libxrandr2; \
    rm -rf /var/lib/apt/lists/*
