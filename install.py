import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent


def main():
	print("Configuring the private data backup repository...")
	subprocess.run(
		[sys.executable, "setup_data_backup.py"],
		check=True,
		cwd=PROJECT_ROOT,
	)
	print("Setup complete. Start the dashboard with ./run.sh -y")


if __name__ == "__main__":
	try:
		main()
	except (OSError, ValueError, subprocess.CalledProcessError) as error:
		print(f"Installation failed: {error}", file=sys.stderr)
		sys.exit(1)
