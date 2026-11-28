#!/bin/sh
# The shared credential proxy was started once by public_runner, matching
# v0.1.23. Each session still uses the pinned nobody sandbox and recovery path.
set -eu
cd /PeTTa
PYTHONPATH="${OMEGA_DIR}:${OMEGA_DIR}/src" su --group nogroup nobody -s /bin/sh \
  -c 'exec python3 /poc/omega/public_recover.py "$@"' sh "$@"
exec su --group nogroup nobody -s /bin/sh \
  -c 'exec sh run.sh run.metta "$@"' sh "$@"
