#!/bin/sh
# techwright hands tool containers some files of its own package (the diagram scripts) by their path, and the
# host's Docker must find them there. So the package is copied to the shared data folder, which has the
# same path on the host and in here, and run from that copy. One copy per image build; old ones are removed.
set -e
if [ -n "${TECHWRIGHT_DATA:-}" ]; then
  build=$(cat /opt/techwright/build-id)
  app="$TECHWRIGHT_DATA/app/$build"
  if [ ! -d "$app/techwright" ]; then
    source=$(python -c "import os, techwright; print(os.path.dirname(techwright.__file__))")
    mkdir -p "$TECHWRIGHT_DATA/app"
    rm -rf "$app.partial"
    mkdir -p "$app.partial"
    cp -R "$source" "$app.partial/techwright"
    mv "$app.partial" "$app"
  fi
  find "$TECHWRIGHT_DATA/app" -mindepth 1 -maxdepth 1 -type d ! -name "$build" -mtime +1 -exec rm -rf {} + 2>/dev/null || true
  export PYTHONPATH="$app${PYTHONPATH:+:$PYTHONPATH}"
fi
exec "$@"
