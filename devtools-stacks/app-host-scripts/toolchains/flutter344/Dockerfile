# The flutter344 pack's image: Flutter 3.44.6 (the commit releases_linux.json names) on Debian bookworm, web only.
#
# Not a published image: ghcr.io/cirruslabs/flutter is 2.28 GB compressed because it carries the Android SDK, and the release archive is
# 1.54 GB. A shallow clone of the release tag plus `precache --web` is the smallest thing that runs analyze, test and build web.
# The warm-up project at the end downloads every artefact those three need, so a suite can run with no network (the pack's `run.network`
# is none; only `deps` reaches pub.dev, into the rigcache_flutter344_pub volume). `chmod a+rwX` lets a suite run as the tree's owner
# (uid 10001 in a room's tree, root in a slot) on a Flutter that writes its own stamps under bin/cache; safe.directory lets that user's
# git read the root-owned checkout Flutter asks for its version.
# The Flutter tool's OWN packages stay in the image, in /opt/flutter-pub: before every command the tool checks that each package root its
# packages/flutter_tools/.dart_tool/package_config.json names exists (absolute paths into the pub cache it was set up with), and runs
# `pub get` for itself when one is missing - with no network that is exit 69, "Failed to update packages.". A suite's PUB_CACHE (the
# rigcache volume) holds the project's packages only; the tool's must be where its package_config says, readable by any uid.
FROM debian:bookworm-slim@sha256:7ff6ba31527b9e336162fa061746c366c4b2032f4d2cff2078bea43f78efe3f8
ARG FLUTTER_VERSION
ARG FLUTTER_COMMIT
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends ca-certificates curl git unzip xz-utils zip; \
    rm -rf /var/lib/apt/lists/*
RUN git clone --depth 1 --branch "$FLUTTER_VERSION" https://github.com/flutter/flutter.git /opt/flutter \
 && test "$(git -C /opt/flutter rev-parse HEAD)" = "$FLUTTER_COMMIT"
ENV PATH=/opt/flutter/bin:/opt/flutter/bin/cache/dart-sdk/bin:$PATH FLUTTER_SUPPRESS_ANALYTICS=true CI=true PUB_CACHE=/opt/flutter-pub
RUN set -eux; \
    flutter config --no-analytics --no-cli-animations --no-enable-android --no-enable-ios --no-enable-linux-desktop \
        --no-enable-windows-desktop --no-enable-macos-desktop; \
    dart --disable-analytics; \
    flutter precache --web --no-android --no-ios --no-linux --no-windows --no-macos --no-fuchsia; \
    flutter create --platforms=web /tmp/warm; \
    (cd /tmp/warm && flutter test && flutter analyze && flutter build web); \
    rm -rf /tmp/warm; \
    git config --system --add safe.directory '*'; \
    chmod -R a+rwX /opt/flutter; \
    chmod -R a+rX /opt/flutter-pub
