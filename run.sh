if [ "$1" == "-y" ]; then
	# Remove any previous container called "dashboard" and build a new one
	docker stop dashboard
	docker rm dashboard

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
exit 0
