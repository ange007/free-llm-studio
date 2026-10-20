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
FROM php:8.3-cli@sha256:83024befab01665378619a348cee57009de2a4fa5e8513179e440369c2c036ab
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends git unzip libpq-dev libzip-dev libpng-dev libicu-dev; \
    docker-php-ext-install pdo_pgsql pgsql zip gd bcmath intl pcntl; \
    rm -rf /var/lib/apt/lists/*
COPY --from=composer:2 /usr/bin/composer /usr/local/bin/composer
