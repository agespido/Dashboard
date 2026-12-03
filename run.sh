#!/bin/sh
set -eu

if [ "${1:-}" = "-y" ]; then
	# Remove any previous container called "dashboard" and build a new one
	if docker container inspect dashboard >/dev/null 2>&1; then
		docker rm -f dashboard
	fi

	# Build the new container and run it
	docker build -t dashboard .
fi

# Run the container
docker run \
	-it \
	--rm \
	--name dashboard \
	-p 8501:8501 \
	-e GITHUB_REPO \
	-e GITHUB_BRANCH \
	-e GITHUB_TOKEN \
	-v "$(pwd)/app:/app" \
	-v "$(pwd)/.git/modules/app/database:/.git/modules/app/database" \
	dashboard
