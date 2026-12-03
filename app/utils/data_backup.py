import base64
import os
import re
import shlex
import subprocess
from pathlib import Path
from urllib.parse import urlparse


DATA_BACKUP_FILES = ("account_list.json", "data.csv", "data_record.json")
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


def _run_git(database_path, *arguments, core_worktree=False, commit_identity=False):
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
	if commit_identity:
		command[5:5] = [
			"-c",
			"user.name=Dashboard Backup",
			"-c",
			"user.email=dashboard-backup@users.noreply.github.com",
		]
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


def _backup_settings(default_repository=""):
	repository = os.environ.get("GITHUB_REPO", "").strip() or default_repository.strip()
	if not repository:
		raise ValueError(
			"Set GITHUB_REPO to OWNER/REPOSITORY or configure the backup "
			"repository URL in .gitmodules."
		)
	if re.fullmatch(r"[^/\s]+/[^/\s]+", repository):
		repository = f"https://github.com/{repository}.git"
	return _validate_backup_settings(
		repository,
		os.environ.get("GITHUB_BRANCH", "main").strip(),
	)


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


def configure_backup_submodule(project_root=None):
	project_root = Path(project_root or Path(__file__).resolve().parents[2])
	database_path = project_root / SUBMODULE_PATH
	default_repository = _run_git(
		project_root,
		"config",
		"-f",
		".gitmodules",
		"--get",
		f"submodule.{SUBMODULE_PATH}.url",
	).stdout.strip()
	repository_url, branch = _backup_settings(default_repository)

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
	_run_git(
		project_root,
		"submodule",
		"update",
		"--init",
		"--remote",
		"--",
		SUBMODULE_PATH,
	)
	credential_helper = (
		"!python3 "
		+ shlex.quote(str(Path(__file__).resolve().with_name("git_credential.py")))
	)
	_run_git(
		database_path,
		"config",
		"--local",
		"credential.helper",
		credential_helper,
		core_worktree=True,
	)


def commit_and_push_database(database_path, message):
	database_path = Path(database_path)
	default_repository = ""
	if not os.environ.get("GITHUB_REPO", "").strip():
		default_repository = _run_git(
			database_path,
			"remote",
			"get-url",
			"origin",
			core_worktree=True,
		).stdout.strip()
	repository_url, branch = _backup_settings(default_repository)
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
			*paths,
			core_worktree=True,
			commit_identity=True,
		)
	_run_git(
		database_path,
		"push",
		repository_url,
		f"HEAD:{branch}",
		core_worktree=True,
	)
