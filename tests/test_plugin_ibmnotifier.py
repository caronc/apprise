# BSD 2-Clause License
#
# Apprise - Push Notification Library.
# Copyright (c) 2026, Chris Caron <lead2gold@gmail.com>
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
# 1. Redistributions of source code must retain the above copyright notice,
#    this list of conditions and the following disclaimer.
#
# 2. Redistributions in binary form must reproduce the above copyright notice,
#    this list of conditions and the following disclaimer in the documentation
#    and/or other materials provided with the distribution.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
# ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
# LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
# CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
# SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
# INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
# CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
# ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.

"""IBM Notifier tests without launching any apps."""

import signal
import subprocess
from unittest.mock import Mock, patch

import pytest

from apprise import Apprise
from apprise.plugins.ibmnotifier import NotifyIBMNotifier


@pytest.fixture
def run(monkeypatch):
    monkeypatch.setattr(NotifyIBMNotifier, "enabled", True)
    with (
        patch("apprise.plugins.ibmnotifier.os.access", return_value=True),
        patch("apprise.plugins.ibmnotifier.subprocess.run") as mock,
    ):
        mock.return_value.returncode = 0
        yield mock


def test_send_popup(run):
    mode = "popup"
    app = Apprise()
    assert app.add(f"ibmnotifier://?mode={mode}&timer=3")
    assert Apprise.instantiate(app[0].url()).url() == app[0].url()
    assert app.notify(title="Home IT", body="Ready")
    run.assert_called_once()
    args, kwargs = run.call_args
    assert args[0] == [
        NotifyIBMNotifier.notify_path,
        "-type",
        mode,
        "-title",
        "Home IT",
        "-subtitle",
        "Ready",
        "-timeout",
        "3",
    ]
    assert kwargs["timeout"] == 8
    assert not kwargs.get("shell")


@pytest.mark.parametrize(
    "suffix",
    [
        "server",
        "host/path",
        "user:pass@host",
        "?mode=other",
        "?timer=46",
        "?timer=0",
        "?timer=-2",
        "?timer=NaN",
    ],
)
def test_invalid(run, suffix):
    assert not Apprise().add("ibmnotifier://" + suffix)
    run.assert_not_called()


@pytest.mark.parametrize("status", [0, 1, 4, 200, 201, 239, 250, 255, -9])
def test_result(run, status):
    run.return_value.returncode = status
    assert NotifyIBMNotifier(mode="popup").send("Ready") == (
        status in (0, 4, 200, 239)
    )


def test_literal(run):
    assert NotifyIBMNotifier(mode="popup").send(
        "-main_button_cta_type", title="-type"
    )
    cmd = run.call_args.args[0]
    assert cmd[4] == "\u200b-type"
    assert cmd[6] == "\u200b-main_button_cta_type"


@pytest.mark.parametrize(
    "error", [OSError(), subprocess.TimeoutExpired("IBM", 5), ValueError()]
)
def test_error(run, error):
    run.side_effect = error
    assert not NotifyIBMNotifier(mode="popup").send("Ready")


def test_missing(run):
    with patch("apprise.plugins.ibmnotifier.os.access", return_value=False):
        assert not NotifyIBMNotifier(mode="popup").send("Ready")
    run.assert_not_called()


@pytest.fixture
def banner(run):
    monkey_signal = patch.object(signal, "SIGKILL", 9, create=True)
    with (
        monkey_signal,
        patch("apprise.plugins.ibmnotifier.subprocess.Popen") as launch,
        patch("apprise.plugins.ibmnotifier.os.killpg", create=True) as stop,
    ):
        proc = launch.return_value.__enter__.return_value
        proc.pid = 12345
        proc.poll.return_value = None
        proc.wait.side_effect = [subprocess.TimeoutExpired("IBM", 2), 201]
        run.side_effect = [
            Mock(returncode=0, stdout=b"67890\n"),
            Mock(
                returncode=0, stdout=b"Rich notification center sent request:"
            ),
        ]
        yield launch, proc, stop


def test_banner_accepted(run, banner):
    launch, proc, stop = banner
    app = Apprise()
    assert app.add("ibmnotifier://?mode=banner&timer=30")
    assert Apprise.instantiate(app[0].url()).url() == app[0].url()
    assert app.notify(title="Home IT", body="Ready")
    assert launch.call_args.args[0] == [
        NotifyIBMNotifier.notify_path,
        "-type",
        "banner",
        "-title",
        "Home IT",
        "-subtitle",
        "Ready",
    ]
    assert launch.call_args.kwargs["start_new_session"]
    assert run.call_args_list[0].args[0][1:] == [
        "-P",
        str(proc.pid),
        "-x",
        "IBM Notifier Banner",
    ]
    assert "processIdentifier == 67890 " in run.call_args_list[1].args[0][-1]
    stop.assert_called_once_with(proc.pid, signal.SIGINT)


@pytest.mark.parametrize("code", [0, 1, 4, 200, 239, 255])
def test_banner_immediate_result(run, banner, code):
    _, proc, stop = banner
    proc.wait.side_effect = [code]
    proc.poll.return_value = code
    assert NotifyIBMNotifier().send("Ready") == (code in (0, 200, 239))
    run.assert_not_called()
    stop.assert_not_called()


def test_permission_denied(run, banner):
    run.side_effect = [
        Mock(returncode=0, stdout=b"67890"),
        Mock(
            returncode=0, stdout=b"Rich notification authorization not granted"
        ),
    ]
    plugin = NotifyIBMNotifier()
    with patch.object(plugin.logger, "warning") as warning:
        assert not plugin.send("Ready")
        warning.assert_called_once_with(
            "IBM Notifier banner permission denied."
        )
    banner[2].assert_called_once()


@pytest.mark.parametrize("output", [b"", b"1\n2", b"bad"])
def test_unidentified_helper(run, banner, output):
    run.side_effect = [Mock(returncode=0, stdout=output)]
    assert NotifyIBMNotifier._banner_status(12345) is None
    run.assert_called_once()


@pytest.mark.parametrize(
    "rc,output", [(0, b""), (1, b"Rich notification center sent request:")]
)
def test_unconfirmed(run, banner, rc, output):
    run.side_effect = [
        Mock(returncode=0, stdout=b"67890"),
        Mock(returncode=rc, stdout=output),
    ]
    with patch(
        "apprise.plugins.ibmnotifier.time.monotonic", side_effect=[0, 1, 20]
    ):
        assert not NotifyIBMNotifier().send("Ready")
    banner[2].assert_called_once()


def test_stuck_process(run, banner):
    _, proc, stop = banner
    proc.wait.side_effect = subprocess.TimeoutExpired("IBM", 2)
    run.side_effect = OSError()
    assert not NotifyIBMNotifier().send("Ready")
    assert [c.args for c in stop.call_args_list] == [
        (proc.pid, signal.SIGINT),
        (proc.pid, signal.SIGKILL),
    ]


def test_banner_launch_error(run, banner):
    banner[0].side_effect = OSError()
    assert not NotifyIBMNotifier().send("Ready")
    banner[2].assert_not_called()


def test_wait_window_ends(run, banner):
    with patch(
        "apprise.plugins.ibmnotifier.time.monotonic", side_effect=[0, 14]
    ):
        assert not NotifyIBMNotifier().send("Ready")
    run.assert_not_called()


def test_exit_during_cleanup(banner):
    banner[2].side_effect = ProcessLookupError()
    assert NotifyIBMNotifier().send("Ready")


def test_disabled_platform(run, monkeypatch):
    monkeypatch.setattr(NotifyIBMNotifier, "enabled", False)
    assert not NotifyIBMNotifier().send("Ready")
    run.assert_not_called()
