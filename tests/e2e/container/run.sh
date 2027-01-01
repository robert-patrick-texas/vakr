#!/bin/sh
# Run the Playwright suite (WEB-T01 to WEB-T12) in a container with no network.
#
#     tests/e2e/container/run.sh [arguments for `playwright test`]
#
# `make web-e2e` runs this after it builds web/build-e2e. On a shared host, each
# container that starts or stops on a Docker bridge network changes the host's
# network, and the host's Chromium then fails the requests it has in flight
# (net::ERR_NETWORK_CHANGED). A container with --network=none has only its own
# loopback: it adds no interface to the host, and no other container upsets it.
#
# The image (Containerfile beside this script) holds the tools; the checkout is
# mounted at /work. The tests run as the caller's user, so web/test-results and
# web/playwright-report belong to the caller, as after a run on the host.
set -eu

cd "$(dirname "$0")/../../.."
if ! command -v docker >/dev/null; then
    echo "web-e2e: no docker here; install Docker, or run with VAKR_E2E_CONTAINER=0" >&2
    exit 1
fi
image=vakr-e2e
# A tag of this run's own, removed when it ends; the shared tag stays as the
# next build's cache. A build that moves a shared tag deletes the old image.
tag="$image:run-$$"
playwright=$(node -p "require('./web/package-lock.json').packages['node_modules/playwright-core'].version")

trap 'docker image rm "$tag" >/dev/null 2>&1 || true' EXIT

echo "web-e2e: building $image (the first build takes a few minutes)"
# The build context is only the files the image copies, not the whole checkout.
tar -cf - tests/e2e/container/Containerfile .python-version pyproject.toml uv.lock VERSION \
    README.md LICENSE NOTICE src/vakr/__init__.py \
    | docker build --quiet --build-arg "PLAYWRIGHT=$playwright" \
        --file tests/e2e/container/Containerfile --tag "$image" --tag "$tag" - >/dev/null

# Playwright itself is the child of the container's init, which hands it a stop;
# npx would not pass the stop on.
docker run --rm --init --network=none --shm-size=1g --name "vakr-e2e-$$" \
    --user "$(id -u):$(id -g)" --env CI --env VAKR_E2E_SERVER_LOG \
    --volume "$PWD:/work" --workdir /work/web "$tag" ./node_modules/.bin/playwright test "$@" &
pid=$!
# The shell runs a trap only when `wait` returns, so the client runs in the
# background. A stop goes on to the client, which hands it to the container;
# then the script waits again, until the tests have stopped.
trap 'kill -INT "$pid" 2>/dev/null || true' INT
trap 'kill -TERM "$pid" 2>/dev/null || true' TERM
while :; do
    if wait "$pid"; then status=0; else status=$?; fi
    kill -0 "$pid" 2>/dev/null || break
done
exit "$status"
