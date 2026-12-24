#!/bin/sh
# The app runs as `node`, not root. The container still starts as root for one
# step: volumes created by earlier images hold a root-owned database, which
# `node` could read but not write.
set -e
if [ "$(id -u)" = "0" ]; then
  chown -R node:node /data
  export HOME=/home/node
  exec setpriv --reuid=node --regid=node --init-groups "$@"
fi
exec "$@"
