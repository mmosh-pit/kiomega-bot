FROM singularitynet/omega:v0.1.23 AS omega
COPY omega /poc/omega
ENTRYPOINT ["/bin/sh", "/poc/omega/boot.sh"]

FROM python:3.12-slim AS bridge
WORKDIR /app
COPY bot_bridge /app/bot_bridge
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python3", "-m", "bot_bridge.server"]
