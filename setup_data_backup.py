import importlib.util
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
BACKUP_MODULE_PATH = PROJECT_ROOT / "app" / "utils" / "data_backup.py"
SPEC = importlib.util.spec_from_file_location("dashboard_data_backup", BACKUP_MODULE_PATH)
DATA_BACKUP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DATA_BACKUP)


def main():
	DATA_BACKUP.configure_backup_submodule(PROJECT_ROOT)
	print("Backup submodule configured.")


if __name__ == "__main__":
	main()
