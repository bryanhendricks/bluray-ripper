# bdrip with MakeMKV and the libbluray tools.
#
# Build from the repository root:
#   docker build -f docker/Dockerfile -t bdrip .
# Run with scripts/docker-bdrip.sh, which passes in the drive and output folder.
#
# MakeMKV is built from makemkv.com when the image is built (the latest version
# unless --build-arg MAKEMKV_VERSION=X.Y.Z). Each container start fetches the
# current beta key; see docker/entrypoint.sh.

ARG DEBIAN=trixie

FROM debian:${DEBIAN}-slim AS makemkv
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
COPY scripts/install-makemkv.sh /usr/local/bin/install-makemkv.sh
ARG MAKEMKV_VERSION=
RUN install-makemkv.sh ${MAKEMKV_VERSION:+--version "$MAKEMKV_VERSION"} \
        --build-dir /tmp/makemkv-build --destdir /staging

FROM debian:${DEBIAN}-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates python3 python3-venv \
        ffmpeg libbluray-bin libaacs0 libbdplus0 eject \
        libssl3t64 libexpat1 zlib1g \
    && rm -rf /var/lib/apt/lists/*

COPY --from=makemkv /staging/ /
# makemkvcon links against MakeMKV's own libraries and the system's ffmpeg;
# fail the build now if anything is missing rather than at the first rip.
RUN ldconfig && ! ldd /usr/bin/makemkvcon | grep 'not found'

COPY pyproject.toml README.md LICENSE /src/
COPY bdrip /src/bdrip
RUN python3 -m venv /opt/bdrip \
    && /opt/bdrip/bin/pip install --no-cache-dir /src \
    && ln -s /opt/bdrip/bin/bdrip /usr/local/bin/bdrip \
    && rm -rf /src

COPY docker/makemkv_beta_key.py /opt/bdrip-docker/makemkv_beta_key.py
COPY docker/entrypoint.sh /opt/bdrip-docker/entrypoint.sh
RUN chmod 755 /opt/bdrip-docker/entrypoint.sh

ENV MAKEMKV_KEY=BETA \
    PYTHONUNBUFFERED=1
VOLUME /output
WORKDIR /output
ENTRYPOINT ["/opt/bdrip-docker/entrypoint.sh"]
CMD ["doctor"]
