# PHP for demos, with the image extension a poster generator actually needs.
#
# php:8.3-cli ships without GD, so a demo calling imagettftext dies with a fatal error instead of drawing.
# Built once on the application host and reused by every "sk-run new-app <name> php"; nothing else is added,
# because a demo image that drifts into a runtime is a second thing to maintain.
#
# The dev packages are not purged afterwards on purpose: an earlier version did, and apt took libpng16 with
# them, so the extension loaded and then could not find its own shared library.
FROM php:8.3-cli
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends libfreetype6-dev libjpeg62-turbo-dev libpng-dev; \
    docker-php-ext-configure gd --with-freetype --with-jpeg; \
    docker-php-ext-install -j"$(nproc)" gd; \
    rm -rf /var/lib/apt/lists/*
