#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
exec "${ATLANTIS_PYTHON:-python}" -m atlantis.api
