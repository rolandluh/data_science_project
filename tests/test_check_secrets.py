"""Check for passwords and private files before a push (src/check_secrets.py).

The fake secrets are put together from pieces, so that the check does not find them in this file.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import check_secrets as CS

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed (server image)")
SIGNAL = "https://hc-ping" + ".com/0a1b2c3d-1111-2222-3333-444455556666"
SECRETS = [
    "HEALTHCHECK_URL=" + SIGNAL,
    "DATABASE_URL=postgresql" + "://owner:Xy12Ab34@ep-cool-name.aws.neon.tech/neondb?sslmode=require",
    "x = 'np" + "g_A1b2C3d4E5f6'",
    "-----BEGIN OPENSSH " + "PRIVATE KEY-----",
    "gh" + "p_" + "a1B2" * 9,
    "AK" + "IA" + "ABCD1234EFGH5678",
    '"api_key": "' + "a1b2c3d4e5f6" * 2 + '"',
    "POSTGRES_PASSWORD=" + "9f8e7d6c5b4a" * 2,
]
HARMLESS = [
    "HEALTHCHECK_URL=",
    "HEALTHCHECK_URL=https://hc-ping.com/...",
    "DATABASE_URL: ${DATABASE_URL:-postgresql://ev:${POSTGRES_PASSWORD}@db:5432/ev}",
    "postgresql://ev:<POSTGRES_PASSWORD from .env>@localhost:5432/ev",
    "postgresql://postgres:test@test-db:5432/postgres",
    "DEPLOY_SSH_KEY: ${{ secrets.DEPLOY_SSH_KEY }}",
    "POSTGRES_PASSWORD=change-me",
    "token = secrets.token_urlsafe(32)",
]


@pytest.mark.parametrize("line", SECRETS)
def test_secrets_are_found(line):
    assert CS.find_in_line(line)


@pytest.mark.parametrize("line", HARMLESS)
def test_placeholders_are_not_reported(line):
    assert CS.find_in_line(line) is None


@pytest.mark.parametrize("path, private", [
    (".env", True), (".env.local", True), ("vercel-database/.env.local", True), ("server.pem", True),
    ("data/processed/ladesaeulen.json", True), ("seed/data/x.json", True), ("rf_ac.joblib", True),
    ("deploy/.env.example", False), ("app/data/x.js", False), ("src/load_database.py", False)])
def test_private_files(path, private):
    assert CS.private_file(path) is private


@pytest.fixture
def repository(tmp_path, monkeypatch):
    """A project folder with the check installed, and an empty stand-in for GitHub."""
    for name in [n for n in os.environ if n.startswith("GIT_")]:
        monkeypatch.delenv(name)
    for key, value in {"NAME": "test", "EMAIL": "test@localhost"}.items():
        monkeypatch.setenv(f"GIT_AUTHOR_{key}", value)
        monkeypatch.setenv(f"GIT_COMMITTER_{key}", value)
    project = tmp_path / "project"
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / "github")], check=True)
    subprocess.run(["git", "init", "-q", "-b", "feature/x", str(project)], check=True)
    monkeypatch.chdir(project)
    subprocess.run(["git", "remote", "add", "origin", str(tmp_path / "github")], check=True)
    subprocess.run([sys.executable, CS.__file__, "--install"], check=True)
    return project


def commit(project: Path, name: str, text: str | None) -> None:
    file = project / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.unlink() if text is None else file.write_text(text, encoding="utf-8")
    subprocess.run(["git", "add", "-A", "-f"], check=True)
    subprocess.run(["git", "commit", "-q", "-m", "change"], check=True)


def push(target="feature/x"):
    return subprocess.run(["git", "push", "origin", f"HEAD:refs/heads/{target}"], capture_output=True, text=True)


@needs_git
def test_push_is_stopped_even_if_a_later_commit_removes_the_secret(repository):
    commit(repository, "notes.md", "hello\n")
    assert push().returncode == 0
    commit(repository, "settings.txt", SECRETS[0] + "\n")
    commit(repository, "settings.txt", "nothing\n")
    result = push()
    assert result.returncode != 0 and "settings.txt: signal address of Healthchecks.io" in result.stderr
    assert SIGNAL not in result.stderr + result.stdout


@needs_git
def test_private_file_and_main_are_stopped(repository):
    commit(repository, "notes.md", "hello\n")
    assert "direct push to main" in push("main").stderr
    assert push().returncode == 0
    commit(repository, "vercel-database/.env.local", "A=1\n")
    result = push()
    assert result.returncode != 0 and "private file" in result.stderr


@needs_git
def test_whole_history_is_checked(repository):
    commit(repository, "notes.md", "hello\n")
    assert CS.main([]) == 0
    commit(repository, "notes.md", SECRETS[1] + "\n")
    commit(repository, "notes.md", None)
    assert CS.main([]) == 1


@needs_git
def test_other_hooks_are_not_overwritten(repository):
    hook = repository / ".git" / "hooks" / "pre-push"
    hook.write_text("#!/bin/sh\necho mine\n")
    with pytest.raises(SystemExit):
        CS.main(["--install"])
    assert "mine" in hook.read_text()
