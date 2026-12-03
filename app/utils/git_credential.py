import os
import sys


def main():
	if len(sys.argv) != 2 or sys.argv[1] != "get":
		return

	credentials = {}
	for line in sys.stdin:
		key, separator, value = line.rstrip("\n").partition("=")
		if separator:
			credentials[key] = value
	if credentials.get("host") != "github.com":
		return

	token = os.environ.get("GITHUB_TOKEN", "").strip()
	if not token:
		print("GITHUB_TOKEN is not set.", file=sys.stderr)
		return

	print("username=x-access-token")
	sys.stdout.write("password=")
	sys.stdout.write(token)
	sys.stdout.write("\n\n")


if __name__ == "__main__":
	main()
