#!/bin/sh
# Lays the config the repo carries for the owner's own account into the OpenCode config directory of the volume, then runs the server.
# /opt/opencode-home is baked into the image (the Dockerfile copies the stack's home-config/, which `rig-opencode up` fills from this folder: the plugin's
# settings profile, the global AGENTS.md, commands/ and skills/). It is copied on every start, so the repository stays the source: a file edited in the
# volume is put back, a file only the volume holds (the plugin's capability snapshot, service.json) is left alone. The directory stays writable for the
# plugin, which keeps its own state there, so it cannot be a read-only bind mount.
set -e
dest="${HOME:-/home/opencode}/.config/opencode"
mkdir -p "$dest"
cp -R -f /opt/opencode-home/. "$dest/"
exec "$@"
