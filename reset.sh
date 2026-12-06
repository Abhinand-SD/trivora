#!/bin/sh
# Clean restart of the whole stack. Needed after an automatic rollback: Compose can't manage a container
# the ops brain recreated through the Docker API, so remove everything in the project by label first.
# The Postgres volume is kept, so incident history survives.
cd "$(dirname "$0")"
docker ps -aq --filter label=com.docker.compose.project=trivoora | xargs -r docker rm -f >/dev/null
docker compose up -d --build
