# The `php83` toolchain of sk-run's tool_run: php:8.3-cli plus composer and the extensions the applications' own
# images have, so that one image both INSTALLS a PHP package's dependencies (`install --in=<key>`) and runs its tests.
#
# Why it exists: the plain php:8.3-cli has no composer and no zip/pdo_pgsql/gd/intl/bcmath, so a package room had
# no way to install its own vendor/ (a branch that changed composer.lock was tested against the canonical
# checkout's packages). The extension list is kontrl's and vicus's (/opt/stacks/<app>/Dockerfile) - the code the
# package serves runs there - minus what only a web server needs; composer is the same major they use.
#
# The key of the installed-vendor cache is the toolchain's NAME (`php83`), never this image's tag: an edit here
# is a new image (sk-run tags it with the hash of this file) and does not invalidate a vendor/ already made.
# The base is the digest this host already ran (php 8.3, Debian); the packages are the distribution's current ones.
#
# 2026-10-23: this is also the demo image. `rig-php-demo:8.3` (php:8.3-cli plus GD with FreeType, images/php-demo, 542 MB) was a second php
# image beside this one; GD is now configured with FreeType and JPEG too (a demo that calls imagettftext needs them), the dev packages stay
# installed on purpose (an earlier demo image purged them and apt took libpng16 along), and the stable tag rig-php-demo:8.3 that the demo
# stacks name is moved onto this build by rigpacks.py ensure (the pack's image.aliases).
# 2026-10-25 (toolchain packs s7, P1): composer is pinned by the digest of the composer:2 this host built the image from (2026-10-21), so
# a rebuild takes exactly that composer; the tag moved once with this edit, rig-php-demo:8.3 with it.
FROM php:8.3-cli@sha256:83024befab01665378619a348cee57009de2a4fa5e8513179e440369c2c036ab
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends git unzip libpq-dev libzip-dev libpng-dev libicu-dev libfreetype6-dev libjpeg62-turbo-dev; \
    docker-php-ext-configure gd --with-freetype --with-jpeg; \
    docker-php-ext-install pdo_pgsql pgsql zip gd bcmath intl pcntl; \
    rm -rf /var/lib/apt/lists/*
COPY --from=composer:2@sha256:b6dcd72ca98fa19d0e5b8476de179859704891fad06dd9e0b96833d4c430a5fc /usr/bin/composer /usr/local/bin/composer
