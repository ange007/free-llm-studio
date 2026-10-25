# The go127 pack's image: the official golang 1.27.3 image on Alpine, pinned by digest. Nothing is added: CGO is off (the pack's
# run.env), so no C toolchain is needed for a native or a Windows build, and modules come from the proxy into a cache volume (deps), never
# from the image. A suite runs as the tree's owner with HOME=/tmp and its caches in the rigcache volumes.
FROM golang:1.27.3-alpine@sha256:b8c9b82affbbb82a020bbcf998dad2ba9516944ac7e883524642a481a9505e9c
ENV CGO_ENABLED=0 GOTOOLCHAIN=local
RUN go version
