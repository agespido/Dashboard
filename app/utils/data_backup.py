import base64
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlparse


DATA_BACKUP_FILES = ("account_list.json", "data.csv", "data_record.json")
BACKUP_CONFIG_FILE = "github_cfg.json"
SUBMODULE_PATH = "app/database"


def _git_environment():
	environment = os.environ.copy()
	token = environment.get("GITHUB_TOKEN", "").strip()
	if not token:
		return environment

	try:
		config_count = int(environment.get("GIT_CONFIG_COUNT", "0"))
	except ValueError as error:
		raise ValueError("GIT_CONFIG_COUNT must be an integer.") from error
	environment["GIT_CONFIG_COUNT"] = str(config_count + 1)
	environment[f"GIT_CONFIG_KEY_{config_count}"] = (
		"http.https://github.com/.extraheader"
	)
	authorization = base64.b64encode(f"x-access-token:{token}".encode()).decode("ascii")
	environment[f"GIT_CONFIG_VALUE_{config_count}"] = (
		f"AUTHORIZATION: basic {authorization}"
	)
	return environment


def _run_git(database_path, *arguments, core_worktree=False):
	database_path = Path(database_path).resolve()
	command = [
		"git",
		"-C",
		str(database_path),
		"-c",
		f"safe.directory={database_path}",
		*arguments,
	]
	if core_worktree:
		command[5:5] = ["-c", f"core.worktree={database_path}"]
	try:
		return subprocess.run(
			command,
			check=True,
			capture_output=True,
			text=True,
			env=_git_environment(),
		)
	except subprocess.CalledProcessError as error:
		details = error.stderr.strip() or error.stdout.strip()
		raise OSError(f"Git {' '.join(arguments[:2])} failed: {details}") from error


def _load_backup_config(database_path):
	config_path = Path(database_path).resolve().parent / BACKUP_CONFIG_FILE
	try:
		with config_path.open(encoding="utf-8") as config_file:
			config = json.load(config_file)
	except FileNotFoundError as error:
		raise ValueError(
			f"Create {config_path} from github_cfg.example.json and set your backup repository."
		) from error
	except json.JSONDecodeError as error:
		raise ValueError(f"{config_path} must contain valid JSON.") from error

	if not isinstance(config, dict):
		raise ValueError(f"{config_path} must contain a JSON object.")
	if "token" in config:
		raise ValueError(
			"Do not store a token in github_cfg.json; set GITHUB_TOKEN in the environment."
		)
	repository_url = config.get("repository_url")
	branch = config.get("branch", "main")
	return _validate_backup_settings(repository_url, branch)


def _validate_backup_settings(repository_url, branch):
	if not isinstance(repository_url, str):
		raise ValueError("repository_url must be a string.")
	repository_url = repository_url.strip()
	parsed_url = urlparse(repository_url)
	if (
		parsed_url.scheme != "https"
		or parsed_url.hostname != "github.com"
		or parsed_url.username
		or parsed_url.password
		or parsed_url.query
		or parsed_url.fragment
		or not re.fullmatch(r"/[^/]+/[^/]+(?:\.git)?", parsed_url.path)
	):
		raise ValueError(
			"repository_url must be an HTTPS GitHub URL, such as "
			"https://github.com/OWNER/REPOSITORY.git."
		)

	if (
		not isinstance(branch, str)
		or not branch
		or branch.startswith("-")
		or subprocess.run(
			["git", "check-ref-format", "--branch", branch],
			capture_output=True,
			check=False,
		).returncode
	):
		raise ValueError("branch must be a valid Git branch name.")
	return repository_url, branch


def write_backup_config(project_root, repository_url, branch):
	project_root = Path(project_root).resolve()
	repository_url, branch = _validate_backup_settings(repository_url, branch)
	config_path = project_root / "app" / BACKUP_CONFIG_FILE
	config_path.parent.mkdir(parents=True, exist_ok=True)
	temporary_path = config_path.with_suffix(".json.tmp")
	try:
		with temporary_path.open("w", encoding="utf-8") as config_file:
			json.dump(
				{"repository_url": repository_url, "branch": branch},
				config_file,
				indent=2,
			)
			config_file.write("\n")
		temporary_path.chmod(0o600)
		os.replace(temporary_path, config_path)
	except OSError:
		temporary_path.unlink(missing_ok=True)
		raise
	return config_path


def configure_backup_submodule(project_root=None):
	project_root = Path(project_root or Path(__file__).resolve().parents[2])
	database_path = project_root / SUBMODULE_PATH
	repository_url, branch = _load_backup_config(database_path)

	_run_git(
		project_root,
		"config",
		f"submodule.{SUBMODULE_PATH}.url",
		repository_url,
	)
	_run_git(
		project_root,
		"config",
		f"submodule.{SUBMODULE_PATH}.branch",
		branch,
	)
	if (database_path / ".git").exists():
		_run_git(
			database_path,
			"remote",
			"set-url",
			"origin",
			repository_url,
			core_worktree=True,
		)
	_run_git(
		project_root,
		"submodule",
		"update",
		"--init",
		"--remote",
		"--",
		SUBMODULE_PATH,
	)


def commit_and_push_database(database_path, message):
	database_path = Path(database_path)
	repository_url, branch = _load_backup_config(database_path)
	_run_git(
		database_path,
		"remote",
		"set-url",
		"origin",
		repository_url,
		core_worktree=True,
	)
	paths = ["--", *DATA_BACKUP_FILES]
	result = subprocess.run(
		[
			"git",
			"-C",
			str(database_path),
			"-c",
			f"safe.directory={database_path.resolve()}",
			"-c",
			f"core.worktree={database_path.resolve()}",
			"diff",
			"--quiet",
			"HEAD",
			*paths,
		],
		capture_output=True,
		text=True,
		check=False,
		env=_git_environment(),
	)
	if result.returncode not in (0, 1):
		details = result.stderr.strip() or result.stdout.strip()
		raise OSError(f"Could not check data backup changes: {details}")
	if result.returncode == 1:
		_run_git(database_path, "add", *paths, core_worktree=True)
		_run_git(
			database_path,
			"commit",
			"--only",
			"-m",
			message,
			"-m",
			"Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>",
			*paths,
			core_worktree=True,
		)
	_run_git(
		database_path,
		"push",
		"origin",
		f"HEAD:{branch}",
		core_worktree=True,
	)
