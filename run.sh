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
	-e GITHUB_TOKEN \
	-v "$(pwd)/app:/app" \
	dashboard
exit 0
