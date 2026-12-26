FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PATH="/usr/games:${PATH}"

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        fortune-mod \
        fortunes-min \
        cowsay \
        netcat-openbsd && \
    rm -rf /var/lib/apt/lists/* && \
    groupadd --system --gid 10001 wisecow && \
    useradd --system --uid 10001 --gid wisecow --home-dir /app --shell /usr/sbin/nologin wisecow

WORKDIR /app

COPY wisecow.sh /app/wisecow.sh

# Normalize line endings in case the repo was checked out on Windows.
RUN sed -i 's/\r$//' /app/wisecow.sh && \
    chmod 0755 /app/wisecow.sh && \
    chown -R wisecow:wisecow /app

USER 10001:10001

EXPOSE 4499

CMD ["./wisecow.sh"]
