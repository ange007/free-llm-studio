# The platformio6 pack's image: PlatformIO Core 6.2.0 on the official python 3.12 slim image (the digest python312 pins), plus the host
# compiler `pio test -e native` needs (gcc, g++, make) and git (a project's `lib_deps` may be a git URL).
#
# What is NOT here: the platform toolchains (espressif32's xtensa/riscv compilers, the Arduino frameworks, Unity). They are gigabytes and
# differ per project, so the deps suite (`pio pkg install`, the only suite with network) downloads them into the rigcache_platformio6_pio
# volume (PLATFORMIO_CORE_DIR) and a project's own libraries into its .pio overlay; build and unit run from there with no network.
# PlatformIO Core itself is pinned by version (pip resolves its dependencies at build time; no PyPI hash set is kept).
FROM python:3.12-slim@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends gcc g++ make libc6-dev git ca-certificates; \
    rm -rf /var/lib/apt/lists/*; \
    pip install --no-cache-dir platformio==6.2.0; \
    pio --version
