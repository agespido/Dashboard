import importlib.util
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
BACKUP_MODULE_PATH = PROJECT_ROOT / "app" / "utils" / "data_backup.py"
SPEC = importlib.util.spec_from_file_location("dashboard_data_backup", BACKUP_MODULE_PATH)
DATA_BACKUP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DATA_BACKUP)


def main():
	config_path = PROJECT_ROOT / "app" / "github_cfg.json"
	default_url = ""
	default_branch = "main"
	if config_path.exists():
		with config_path.open(encoding="utf-8") as config_file:
			config = json.load(config_file)
		default_url = config.get("repository_url", "")
		default_branch = config.get("branch", default_branch)

	print("Configure the private GitHub repository used to back up app data.")
	repository_url = input(f"Repository HTTPS URL [{default_url}]: ").strip()
	branch = input(f"Branch [{default_branch}]: ").strip()
	config_path = DATA_BACKUP.write_backup_config(
		PROJECT_ROOT,
		repository_url or default_url,
		branch or default_branch,
	)
	print(f"Saved local backup configuration to {config_path}.")
	DATA_BACKUP.configure_backup_submodule(PROJECT_ROOT)
	print("Backup submodule configured.")


if __name__ == "__main__":
	main()
