#!/bin/bash
# Start Omega's model-key proxy once (the key stays inside it), then the runner.
set -euo pipefail
: "${OMEGA_RUNNER_KEY:?OMEGA_RUNNER_KEY is required}"
: "${OMEGA_MODEL:?OMEGA_MODEL is required}"
export EMBEDDING_PROVIDER="${EMBEDDING_PROVIDER:-OpenAI}" EMBEDDING_MODEL="${EMBEDDING_MODEL:-}"
export OPENAIAPI_URL=http://localhost:8080/ MM_URL=http://localhost:8080/ OPENCLAW_URL=http://localhost:8080/
# The proxy logs to /dev/stderr, which www-data can open only on a TTY; without
# one (docker run -d) it gets its own log file instead.
install -o www-data -g www-data -m 0640 /dev/null /var/log/nginx/kimega-proxy.log
su www-data -s /bin/sh -c "sh /opt/nginx/nginx.sh" >>/var/log/nginx/kimega-proxy.log 2>&1
# From here on no process holds a model key; jobs reach the model through the proxy.
unset OPENAI_API_KEY ANTHROPIC_API_KEY ASI_API_KEY ASIONE_API_KEY OPENAIAPI_API_KEY OPENROUTER_API_KEY \
      OMEGA_OPENCLAW_TOKEN MM_BOT_TOKEN SL_BOT_TOKEN TG_BOT_TOKEN
cd /opt/kimega/runner
exec python3 server.py
