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

import json
import subprocess

import pytest

from apprise import Apprise, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.swiftdialog import NotifySwiftDialog


@pytest.fixture
def dialog(mocker):
    """Exercise the real plugin on any platform without opening a window."""
    mocker.patch.object(NotifySwiftDialog, "enabled", True)
    mocker.patch("apprise.plugins.swiftdialog.os.access", return_value=True)
    run = mocker.patch("apprise.plugins.swiftdialog.subprocess.run")
    run.return_value.returncode = 0
    return run


def test_swiftdialog_default(dialog):
    """Load the short URL and keep option-like text inside the JSON payload."""
    obj = Apprise.instantiate("swiftdialog://", suppress_exceptions=False)
    assert isinstance(obj, NotifySwiftDialog)
    assert obj.url_id() is None
    body = '--button1action "test"\n$HOME 🚀'
    assert obj.notify(
        body=body, title="--quit", notify_type=NotifyType.WARNING
    )
    args, kwargs = dialog.call_args
    (cmd,) = args
    assert cmd[:2] == ["/usr/local/bin/dialog", "--jsonstring"]
    assert json.loads(cmd[2]) == {"title": "--quit", "message": body}
    # The short URL posts to Notification Center without waiting
    assert cmd[3:] == ["--notification"]
    assert not kwargs.get("shell")
    assert kwargs["timeout"] == 30

    # A dialog has to be asked for
    obj = Apprise.instantiate(
        "swiftdialog://?mode=dialog", suppress_exceptions=False
    )
    assert obj.notify(
        body=body, title="--quit", notify_type=NotifyType.WARNING
    )
    args, kwargs = dialog.call_args
    (cmd,) = args
    assert json.loads(cmd[2]) == {"title": "--quit", "message": body}
    assert cmd[cmd.index("--timer") + 1] == "15"
    assert cmd[cmd.index("--icon") + 1] == "SF=exclamationmark.triangle"
    assert "--button1action" not in cmd
    # swiftDialog already labels its button in the Mac's own language
    assert "--button1text" not in cmd
    assert not kwargs.get("shell")
    assert kwargs["timeout"] == 45


@pytest.mark.parametrize("mode", ["dialog", "notification"])
@pytest.mark.parametrize("timer", [1, 45])
def test_swiftdialog_roundtrip(dialog, mode, timer):
    """Retain settings and distinguish automatic dismissal from failure."""
    url = f"swiftdialog://?mode={mode}&timer={timer}"
    obj = Apprise.instantiate(Apprise.instantiate(url).url())
    assert obj.mode == mode
    assert obj.timer == timer
    dialog.return_value.returncode = 4
    assert obj.send(body="https://example.org/README.MD") is (mode == "dialog")
    cmd = dialog.call_args[0][0]
    payload = json.loads(cmd[2])
    assert payload["message"] == "https://example.org/README.MD\u200b"
    assert payload["title"] == obj.app_desc
    if mode == "notification":
        assert cmd[3:] == ["--notification"]
        dialog.return_value.returncode = 0
        assert obj.send(body="hello")
    else:
        assert cmd[cmd.index("--timer") + 1] == str(timer)
        assert dialog.call_args[1]["timeout"] == timer + 30


@pytest.mark.parametrize(
    "query",
    [
        "mode=other",
        "timer=-1",
        "timer=0",
        "timer=46",
        "timer=1.5",
        "timer=no",
    ],
)
def test_swiftdialog_invalid(dialog, query):
    """Reject unknown modes and invalid timeouts before invoking the CLI."""
    with pytest.raises(AppriseImproperlyConfigured):
        Apprise.instantiate(
            f"swiftdialog://?{query}", suppress_exceptions=False
        )
    dialog.assert_not_called()


def test_swiftdialog_blank_options(dialog):
    """Blank options keep their defaults and a short mode name matches."""
    obj = Apprise.instantiate(
        "swiftdialog://?mode=&timer=", suppress_exceptions=False
    )
    assert obj.mode == "notification"
    assert obj.timer == 15

    obj = Apprise.instantiate(
        "swiftdialog://?mode=DIA", suppress_exceptions=False
    )
    assert obj.mode == "dialog"


def test_swiftdialog_read_timeout(dialog):
    """The ?rto= option sets how long Apprise waits beyond the timer."""
    obj = Apprise.instantiate(
        "swiftdialog://?mode=notification&rto=5", suppress_exceptions=False
    )
    assert obj.notify(body="test")
    assert dialog.call_args[1]["timeout"] == 5

    # A dialog adds its own timer to the wait
    obj = Apprise.instantiate(
        "swiftdialog://?mode=dialog&timer=10&rto=5",
        suppress_exceptions=False,
    )
    assert obj.notify(body="test")
    assert dialog.call_args[1]["timeout"] == 15

    # The setting survives a round trip through url()
    assert Apprise.instantiate(obj.url()).socket_read_timeout == 5


def test_swiftdialog_unavailable(dialog, mocker):
    """No subprocess is started without platform support and an executable."""
    obj = NotifySwiftDialog()
    mocker.patch.object(obj, "enabled", False)
    assert not obj.send(body="test")
    mocker.patch.object(obj, "enabled", True)
    mocker.patch("apprise.plugins.swiftdialog.os.access", return_value=False)
    assert not obj.send(body="test")
    dialog.assert_not_called()


def test_swiftdialog_errors(dialog):
    """Report an unsuccessful exit, a missing executable or a hung process."""
    obj = NotifySwiftDialog()
    dialog.return_value.returncode = 1
    assert not obj.send(body="test")
    dialog.side_effect = [OSError(), subprocess.TimeoutExpired("dialog", 30)]
    assert not obj.send(body="test")
    assert not obj.send(body="test")


@pytest.mark.parametrize("target", ["remote", "_/path", "user@_", "_:1234"])
def test_swiftdialog_local_only(target):
    """Do not silently redirect remote-looking destinations to this Mac."""
    assert NotifySwiftDialog.parse_url(f"swiftdialog://{target}") is None


def test_swiftdialog_underscore_optional(dialog):
    """The URL needs no host, and an underscore in its place still works."""
    obj = Apprise.instantiate(
        "swiftdialog://?mode=dialog&timer=10", suppress_exceptions=False
    )
    assert obj.url().startswith("swiftdialog://?")

    # The older style used by desktop services loads the same way
    for url in ("swiftdialog://_/?mode=dialog&timer=10", obj.url()):
        loaded = Apprise.instantiate(url, suppress_exceptions=False)
        assert (loaded.mode, loaded.timer) == ("dialog", 10)
