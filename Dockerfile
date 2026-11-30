# Kimega's Omega runner: one bounded Omega task per request, called by Ki.
# The first bot's Telegram bridge and Ki callbacks are not here (main keeps them).
FROM singularitynet/omega:v0.1.23
COPY runner /opt/kimega/runner
COPY config/job.yaml /opt/kimega/job.yaml
COPY plugin /PeTTa/repos/Omega/plugins/kiduna
COPY config/plugins.yaml /PeTTa/repos/Omega/config/plugins.yaml
RUN python3 /opt/kimega/runner/memory_scope.py \
 && chmod -R a+rX /opt/kimega /PeTTa/repos/Omega/plugins/kiduna /PeTTa/repos/Omega/config/plugins.yaml \
 && mkdir -p /data && chmod 0711 /data
VOLUME ["/data"]
EXPOSE 8030
ENTRYPOINT ["/bin/bash", "/opt/kimega/runner/start.sh"]
