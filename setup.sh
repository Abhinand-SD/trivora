#!/bin/sh
# Builds the two image versions the stack and the bad-deploy scenario use. Run once before `docker compose up -d`.
set -e
docker build -q -t trivoora-app:v1 target-app
docker build -q --build-arg VERSION=bad -t trivoora-app:bad target-app
