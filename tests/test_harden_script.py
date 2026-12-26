"""deploy/harden-server.sh: password login over SSH is switched off only if the person can come back with a key.

The commands of Ubuntu are replaced by small stand-ins. Needs bash, like test_update_script.py.
"""
import os
import subprocess

import pytest
from test_update_script import BASH, DEPLOY

SCRIPT = DEPLOY / "harden-server.sh"
pytestmark = pytest.mark.skipif(not (BASH and SCRIPT.is_file()), reason="needs bash and the deploy folder")

KEY = "ssh-ed25519 AAAA ada@laptop\n"


@pytest.fixture
def harden(tmp_path):
    etc, home, tools = tmp_path / "etc", tmp_path / "home", tmp_path / "tools"
    for folder in (etc / "apt" / "apt.conf.d", etc / "ssh" / "sshd_config.d", home / ".ssh", tools):
        folder.mkdir(parents=True)
    script = tmp_path / "harden-server.sh"
    script.write_bytes(SCRIPT.read_bytes().replace(b"\r\n", b"\n"))

    def run(keys: str | None, sshd_works: bool = True):
        if keys is not None:
            (home / ".ssh" / "authorized_keys").write_bytes(keys.encode())
        commands = {"apt-get": "exit 0", "systemctl": "exit 0", "sshd": f"exit {0 if sshd_works else 1}",
                    "getent": 'echo "ada:x:1000:1000::$LOGIN_HOME:/bin/bash"'}
        for name, action in commands.items():
            (tools / name).write_bytes(f'#!/bin/bash\necho "{name} $*" >> "$CALLS"\n{action}\n'.encode())
            (tools / name).chmod(0o755)
        # A Windows path has a colon, which separates the columns of getent, so bash writes the folder in its own form
        command = ('PATH="$(cd "$TOOLS" && pwd):$PATH"; LOGIN_HOME="$(cd "$TEST_HOME" && pwd)"; export LOGIN_HOME; '
                   'bash "$SCRIPT"')
        environment = {**os.environ, "ETC": etc.as_posix(), "TEST_HOME": home.as_posix(), "TOOLS": tools.as_posix(),
                       "SCRIPT": script.as_posix(), "CALLS": (tmp_path / "calls").as_posix(), "SUDO_USER": "ada"}
        return subprocess.run([BASH, "-c", command], env=environment, capture_output=True, text=True, timeout=60)

    run.ssh = etc / "ssh" / "sshd_config.d" / "00-ev-charging.conf"
    run.updates = etc / "apt" / "apt.conf.d" / "20auto-upgrades"
    run.calls = tmp_path / "calls"
    return run


def test_with_a_key_password_login_is_off_and_updates_are_on(harden):
    for _ in range(2):  # it can be repeated
        result = harden("# my keys\n" + KEY)
        assert result.returncode == 0, result.stderr
    assert "PasswordAuthentication no" in harden.ssh.read_text()
    assert 'Unattended-Upgrade "1"' in harden.updates.read_text()
    assert "systemctl try-reload-or-restart ssh" in harden.calls.read_text()


@pytest.mark.parametrize("keys", [None, "", "# " + KEY, 'command="echo no" ' + KEY])
def test_without_a_usable_key_nobody_is_locked_out(harden, keys):
    result = harden(keys)
    assert result.returncode == 0 and "password login stays on" in result.stdout
    assert not harden.ssh.exists()
    assert harden.updates.exists()  # the updates do not depend on the key


def test_settings_that_do_not_work_are_taken_back(harden):
    result = harden(KEY, sshd_works=False)
    assert result.returncode == 1 and "nothing was changed there" in result.stderr
    assert not harden.ssh.exists()
    assert "systemctl" not in harden.calls.read_text()
