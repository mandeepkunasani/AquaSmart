#!/bin/sh
# Start the app. On hosts that set START_CMD (such as Render), run that command;
# otherwise run the image's normal CMD.

# A host's PostgreSQL address (for example from Neon) in DATABASE_URL becomes
# AQUASMART_DATABASE_URL, using the psycopg driver this app ships with.
case "$DATABASE_URL" in
  postgres://*|postgresql://*)
    export AQUASMART_DATABASE_URL="postgresql+psycopg://${DATABASE_URL#*://}" ;;
esac

if [ -n "$START_CMD" ]; then
  exec sh -c "$START_CMD"
fi
exec "$@"
