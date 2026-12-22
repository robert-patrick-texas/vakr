# Builder image for the vakr .deb (PKG-001, PKG-004).
#
# The package is assembled inside a clean Ubuntu 26.04 container so the result
# depends only on pinned inputs: uv (which pins and checksum-verifies the
# python-build-standalone interpreter), nfpm, Node.js for the web UI build,
# and the hashed lockfiles (uv.lock, web/package-lock.json). Tools
# that only inspect the result (lintian, systemd-analyze) come from the Ubuntu
# archive and do not affect package contents.
#
# Build it with no context: docker build -t vakr-deb-builder - < packaging/Dockerfile

ARG BASE_IMAGE=ubuntu:26.04

# nfpm v2.49.2, built statically. `go install` verifies every module against
# the Go checksum database, so a tampered module fails the build.
FROM golang:1.27.5@sha256:3e9fdd830830e9c6005d172aefd8a14aa1fd193c9975c6cb244b7810173f6d1a AS nfpm
RUN CGO_ENABLED=0 GOBIN=/out go install github.com/goreleaser/nfpm/v2/cmd/nfpm@v2.49.2

# uv, pinned by image digest; the tag names its release.
FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv

# Node.js 26.15.0 and its npm 11.21.3, pinned by image digest: the LTS line of
# web/.node-version. They only build the web UI (ADR-035); the package ships
# the built files and never Node. Change with web/.node-version and engines.
FROM node:26.15.1-trixie-slim@sha256:a74d637856659a6f5bb7e8e815a0c9c0be1901711ae0d0279c1e8a53e8d0c27e AS node

FROM ${BASE_IMAGE}
# binutils provides readelf for the glibc symbol-version gate in build.sh.
# tzdata lets `vakr config defaults` check the default time zone (ADR-039).
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        binutils ca-certificates lintian systemd tzdata \
    && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /uvx /usr/local/bin/
COPY --from=nfpm /out/nfpm /usr/local/bin/nfpm
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && node --version && npm --version
