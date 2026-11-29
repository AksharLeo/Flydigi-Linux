# SPDX-License-Identifier: GPL-3.0-only
FROM debian:bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends file python3 rpm \
    && rm -rf /var/lib/apt/lists/*

ENTRYPOINT ["/usr/bin/python3", "/src/packaging/native/build.py", "/src", "/out"]
