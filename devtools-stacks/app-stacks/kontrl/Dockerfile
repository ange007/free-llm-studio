FROM php:8.3-fpm
RUN apt-get update && apt-get install -y libpq-dev libzip-dev unzip libpng-dev libonig-dev libxml2-dev libicu-dev curl git nodejs npm && docker-php-ext-install pdo_pgsql pgsql zip gd mbstring xml bcmath intl pcntl && curl -sS https://getcomposer.org/installer | php -- --install-dir=/usr/local/bin --filename=composer
# System libraries Chromium needs (fonts, nss, gtk, etc.). Not tied to the projects own
# playwright version -- kontrl pins 1.59.1, vicus pins 1.61.1 -- so this installs them via a
# recent standalone playwright CLI rather than the repos own node_modules, which do not exist
# at image-build time (the repo is bind-mounted at runtime, not copied into the image).
# The actual browser binary is installed at test-run time, matching whichever version the
# mounted repo pins, and cached in a named volume so repeat runs do not redownload it.
RUN npx --yes playwright@1.61.1 install-deps chromium
WORKDIR /app
