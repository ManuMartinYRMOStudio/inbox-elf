# Sandbox image for the Inbox Elf demo (meets the OpenClaw/OpenShell "custom image contract":
# /bin/sh, sleep, python3, GNU stat/readlink/find, mkdir/mv/rm/rmdir).
FROM nvcr.io/nvidia/base/ubuntu:24.04
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends python3 curl ca-certificates netcat-openbsd findutils coreutils \
 && rm -rf /var/lib/apt/lists/*
# Ubuntu 24.04 ships user "ubuntu" (uid 1000); replace it with "sandbox".
RUN (userdel -r ubuntu 2>/dev/null || true) \
 && groupadd -g 1000 sandbox && useradd -m -u 1000 -g 1000 -d /sandbox -s /bin/bash sandbox \
 && chmod 700 /sandbox
USER sandbox
WORKDIR /sandbox
