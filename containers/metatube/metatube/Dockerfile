ARG METATUBE_SERVER_IMAGE=ghcr.io/metatube-community/metatube-server:latest
FROM ${METATUBE_SERVER_IMAGE}

ENV PORT=8080
EXPOSE 8080

RUN mkdir -p /data && chmod 777 /data

ENV DSN=/data/metatube.db
ENTRYPOINT ["/metatube-server"]
