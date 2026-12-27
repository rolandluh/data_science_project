"""deploy/update.sh and deploy/check-site.sh: a version that does not work must not stay online.

Docker and the website are replaced by small stand-ins, git is real. Needs bash and git; the server image has neither
the scripts nor git, so there these tests are skipped (GitHub runs them outside the image).
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"


def _bash() -> str | None:
    if os.name != "nt":
        return shutil.which("bash")
    git = shutil.which("git")  # not the bash of the Windows Subsystem for Linux
    found = [p / "bin" / "bash.exe" for p in Path(git).resolve().parents] if git else []
    return next((str(p) for p in found if p.is_file()), None)


BASH = _bash()
pytestmark = pytest.mark.skipif(not (BASH and shutil.which("git") and (DEPLOY / "update.sh").is_file()),
                                reason="needs bash, git and the deploy folder")

# The version that "runs" is the content of version.txt when the containers were started
DOCKER = r"""#!/bin/bash
echo "docker $*" >> "$CALLS"
case "$*" in
  "compose build") grep -q broken-build version.txt && exit 1; exit 0 ;;
  "compose up"*) cp version.txt "$STATE/running" ;;
  "compose config --services") printf 'web\nscheduler\n' ;;
  "compose ps --status running --services") echo web; grep -q crash "$STATE/running" || echo scheduler ;;
  "compose exec -T web test"*) exit 1 ;;
esac
exit 0
"""
CURL = r"""#!/bin/bash
echo "curl $*" >> "$CALLS"
! grep -q broken-page "$STATE/running"
"""


def git(folder: Path, *arguments: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false",
                           "-c", "core.autocrlf=false", *arguments],
                          cwd=folder, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def server(tmp_path):
    """A project folder on the "server" and the repository it gets its code from."""
    source, folder, tools = tmp_path / "source", tmp_path / "server", tmp_path / "tools"
    (source / "deploy").mkdir(parents=True)
    tools.mkdir()
    for name in ("update.sh", "check-site.sh", "ensure-secrets.sh"):
        (source / "deploy" / name).write_bytes((DEPLOY / name).read_bytes().replace(b"\r\n", b"\n"))
    (source / "version.txt").write_text("first\n")
    (source / ".gitignore").write_text(".env\n")
    git(source, "init", "-q", "-b", "main")
    git(source, "add", ".")
    git(source, "commit", "-qm", "first")
    git(tmp_path, "-c", "core.autocrlf=false", "clone", "-q", str(source), str(folder))
    (folder / ".env").write_text("SITE_ADDRESS=\n")
    for name, text in {"docker": DOCKER, "curl": CURL, "flock": "#!/bin/bash\nexit 0\n"}.items():
        (tools / name).write_bytes(text.encode())
        (tools / name).chmod(0o755)

    def update(version: str):
        (source / "version.txt").write_text(version + "\n")
        git(source, "commit", "-qam", version)
        environment = {**os.environ, "CALLS": (tmp_path / "calls").as_posix(), "STATE": tmp_path.as_posix(),
                       "WAIT_SECONDS": "0", "PAUSE_SECONDS": "0", "TOOLS": tools.as_posix()}
        command = 'PATH="$(cd "$TOOLS" && pwd):$PATH"; bash deploy/update.sh'
        return subprocess.run([BASH, "-c", command], cwd=folder, env=environment, capture_output=True, text=True,
                              timeout=60)

    update.folder, update.running, update.calls = folder, tmp_path / "running", tmp_path / "calls"
    return update


def test_good_version_goes_online_and_the_web_server_is_restarted(server):
    result = server("second")
    assert result.returncode == 0, result.stderr
    assert server.running.read_text() == "second\n"
    assert "--force-recreate web" in server.calls.read_text()  # otherwise a new Caddyfile has no effect
    assert "\nJWT_SECRET=" in (server.folder / ".env").read_text()  # the login server does not start without it


@pytest.mark.parametrize("version, problem", [("broken-page", "the page /app/ does not open"),
                                              ("crash", "container scheduler is not running"),
                                              ("broken-build", "does not work")])
def test_version_that_does_not_work_is_undone_and_reported(server, version, problem):
    result = server(version)
    assert result.returncode == 1 and problem in result.stderr
    assert "The previous version is online again" in result.stderr
    assert server.running.read_text() == "first\n"
    assert (server.folder / "version.txt").read_text() == "first\n"
    for image in ("ev-charging-app", "ev-charging-auth"):
        assert f"docker tag {image}:previous {image}:latest" in server.calls.read_text()
    assert server("repaired").returncode == 0  # the next merge is deployed normally
    assert server.running.read_text() == "repaired\n"


def test_domain_is_checked_on_this_server(server):
    (server.folder / ".env").write_text("SITE_ADDRESS=ev.example.org\n")
    assert server("second").returncode == 0
    assert "--resolve ev.example.org:443:127.0.0.1 https://ev.example.org/app/" in server.calls.read_text()
