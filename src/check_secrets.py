"""Stops passwords, keys and private data files before they reach GitHub (the repository is public).

    python src/check_secrets.py --install   once per computer: run this check before every `git push`
    python src/check_secrets.py             check every file and the whole history (GitHub Actions does this too)

Before a push only the new commits are checked, but every one of them: a password that a later commit removes is still
visible in the history. A finding names the file and the kind of secret, never the secret itself. Needs only Python.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path, PurePosixPath

PATTERNS = {
    "signal address of Healthchecks.io": r"hc-ping\.com/[0-9A-Za-z_-]{20,}",
    "Neon database password": r"\bnpg_[A-Za-z0-9]{8,}",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})",
    "Amazon access key": r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",
    "Google key": r"\bAIza[A-Za-z0-9_-]{35}",
    "key of an artificial intelligence service": r"\bsk-[A-Za-z0-9_-]{24,}",
    "chat webhook": r"hooks\.slack\.com/services/\w+/\w+|discord(?:app)?\.com/api/webhooks/\d+/[\w-]+|\bxox[abprs]-[\w-]{10,}",
}
PATTERNS = {kind: re.compile(pattern) for kind, pattern in PATTERNS.items()}
DATABASE_ADDRESS = re.compile(r"\bpostgres(?:ql)?://[^\s:/@]+:([^\s@/]+)@([^\s:/?\"'`]+)")
ASSIGNMENT = re.compile(r"(?i)[\w-]*(?:password|passwd|secret|token|api[_-]?key)[\w-]*[\"']?\s*[:=]\s*[\"']?([A-Za-z0-9+/_=.-]{16,})")
LOCAL_HOSTS = ("localhost", "127.0.0.1", "db", "test-db")
PRIVATE_FILES = ("*.env", ".env.*", "*.pem", "*.key", "*.p12", "id_rsa*", "id_ed25519*", "*.dump", "*.parquet", "*.joblib")
PRIVATE_FOLDERS = ("data", "seed")  # team data and trained model: shared on the team drive, not here
ALLOWED_FILES = (".env.example",)


def find_in_line(line: str) -> str | None:
    """Kind of secret in a line of text, or None."""
    for kind, pattern in PATTERNS.items():
        if pattern.search(line):
            return kind
    for password, host in DATABASE_ADDRESS.findall(line):
        if host not in LOCAL_HOSTS and not re.match(r"[<{$]", password) and not re.match(r"[<{$]", host):
            return "database address with password"
    for value in ASSIGNMENT.findall(line):
        # Random keys mix letters and digits; names of variables, functions and files do not look like that
        if len(re.findall(r"\d", value)) >= 3 and re.search(r"[A-Za-z]", value) and "." not in value:
            return "password or key"
    return None


def private_file(path: str) -> bool:
    file = PurePosixPath(path)
    if file.name in ALLOWED_FILES:
        return False
    return file.parts[0] in PRIVATE_FOLDERS or any(file.match(pattern) for pattern in PRIVATE_FILES)


def git(*arguments: str, stdin: str | None = None) -> str:
    return subprocess.run(["git", "-c", "core.quotePath=false", *arguments], input=stdin, check=True, text=True,
                          stdout=subprocess.PIPE, encoding="utf-8", errors="replace").stdout


def check_commits(commits: list[str]) -> list[str]:
    """Findings in everything these commits add."""
    if not commits:
        return []
    # -m: also what a merge itself changes; --no-ext-diff, --no-textconv: the text exactly as stored
    text = git("log", "--stdin", "--no-walk=unsorted", "-p", "-m", "--first-parent", "--unified=0", "--no-color",
               "--no-ext-diff", "--no-textconv", "--no-renames", "--format=%x00%h", stdin="\n".join(commits))
    found, commit, path, in_text = {}, "", "", False
    for line in text.split("\n"):
        if line.startswith("\0"):
            commit, path, in_text = line[1:], "", False
        elif line.startswith("diff --git "):
            path, in_text, deleted = line.rpartition(" b/")[2], False, False
            if private_file(path):
                found[(path, "private file")] = commit
        elif line.startswith("deleted file") and not in_text:
            if found.get((path, "private file")) == commit:
                del found[(path, "private file")]  # removing such a file is fine
        elif line.startswith("@@"):
            in_text = True
        elif in_text and line.startswith("+") and (kind := find_in_line(line[1:])):
            found.setdefault((path, kind), commit)
    return [f"{path}: {kind} (commit {commit})" for (path, kind), commit in found.items()]


def commits_to_push(remote: str, lines: str) -> tuple[list[str], list[str]]:
    """git passes one line per branch: local name, local commit, remote name, remote commit."""
    commits, problems = [], []
    for line in filter(None, lines.splitlines()):
        _, local, target, _ = line.split()
        if target in ("refs/heads/main", "refs/heads/master"):
            problems.append("direct push to main: push a branch and open a pull request")
        if set(local) != {"0"}:  # zeros = the branch is deleted
            commits += git("rev-list", local, "--not", f"--remotes={remote}").split()
    return list(dict.fromkeys(commits)), problems


HOOK = """#!/bin/sh
# Installed by src/check_secrets.py --install: stops a push that contains passwords, keys or private data files
folder="$(dirname "$0")"
for python in python3 python py; do
  if "$python" -c "" >/dev/null 2>&1; then exec "$python" "$folder/check_secrets.py" --push "$1"; fi
done
echo "Push stopped: Python was not found, so the check for passwords could not run." >&2
exit 1
"""


def install() -> None:
    # The script is copied next to the hook, so the check also works on branches that do not have it yet
    folder = Path(git("rev-parse", "--path-format=absolute", "--git-path", "hooks").strip())
    hook = folder / "pre-push"
    if hook.exists() and "check_secrets.py" not in hook.read_text(encoding="utf-8", errors="replace"):
        raise SystemExit(f"{hook} already exists and does something else; add the check there by hand.")
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(__file__, folder / "check_secrets.py")
    hook.write_text(HOOK, encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    print("Installed: every push from this computer is now checked first.")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Find passwords, keys and private files before they reach GitHub.")
    parser.add_argument("--install", action="store_true", help="check before every push from this computer")
    parser.add_argument("--push", metavar="REMOTE", help="used by git: check the commits that are about to be pushed")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    if args.install:
        install()
        return 0
    if args.push:
        commits, problems = commits_to_push(args.push, sys.stdin.read())
    else:
        commits, problems = git("rev-list", "--all").split(), []
    problems += check_commits(commits)
    if problems:
        print(f"{'Push stopped' if args.push else 'Found'}:", *problems, sep="\n  - ", file=sys.stderr)
        print("Remove it from the commits (deleting it in a new commit is not enough). If it was ever pushed, create a "
              "new password or key.", file=sys.stderr)
        return 1
    print(f"Check for passwords and private files: {len(commits)} commit(s), nothing found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
