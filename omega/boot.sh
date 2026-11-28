#!/bin/sh
set -eu
cd /PeTTa
case "${OMEGA_PROVIDER:-OpenAI}" in OpenAI|Anthropic) ;; *) exit 64 ;; esac
case "${OMEGA_MODEL:-}" in ''|*[!a-zA-Z0-9_./:+-]*) exit 64 ;; esac
target=/PeTTa/repos/Omega
mkdir -p "$target/plugins/kiduna" "$target/memory/chroma_db"
export CHROMA_DB_PATH="$target/memory/chroma_db"
cp /poc/omega/kiduna_plugin.py /poc/omega/kiduna_skill.metta "$target/plugins/kiduna/"
cp /poc/omega/plugins.yaml "$target/config/plugins.yaml"
cp /poc/omega/config.yaml "$target/config/kiduna.yaml"
cp /run/secrets/bridge_key "$target/config/bridge.key"
chmod 0444 "$target/config/bridge.key"
# The fresh repository uses its own volume, never the legacy Telegram memory.
cp /poc/omega/prompt.txt "$target/memory/prompt.txt"
chown -R 65534:65534 "$target/memory"
if [ "${TG_PUBLIC:-off}" = on ]; then
  exec python3 /poc/omega/public_runner.py
fi
exec "$target/entrypoint.sh" commchannel=KidunaTelegram provider=KidunaBounded \
  "kidunaProvider=$OMEGA_PROVIDER" "model=$OMEGA_MODEL" embeddingprovider=Local \
  config=/PeTTa/repos/Omega/config/kiduna.yaml \
  securityPolicyPath=/PeTTa/repos/Omega/profile/policy.yaml
