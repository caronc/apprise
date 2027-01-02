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

"""Offline tests for the macOS alerter plugin."""

import subprocess
from unittest.mock import Mock

import pytest

import apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins import alerter


@pytest.fixture
def desktop(monkeypatch, tmp_path):
    """Use an isolated executable path and never call Notification Center."""
    tool = tmp_path / "alerter"
    tool.touch(mode=0o700)
    tool.chmod(0o700)
    monkeypatch.setattr(alerter.NotifyAlerter, "enabled", True)
    monkeypatch.setattr(alerter.NotifyAlerter, "notify_paths", (str(tool),))
    run = Mock()
    monkeypatch.setattr(alerter.subprocess, "run", run)
    return run


def test_send(desktop, tmp_path, monkeypatch):
    """Check the real dispatcher, URL round trip and literal CLI arguments."""
    obj = apprise.Apprise.instantiate(
        "alerter://?group=build&timeout=10&image=yes&sound=Glass"
        "&subtitle=A%20%26%20B&close=Done&rto=3",
        suppress_exceptions=False,
    )
    assert "build" not in obj.url(privacy=True)
    obj = apprise.Apprise.instantiate(obj.url(), suppress_exceptions=False)
    icon = tmp_path / "icon file.png"
    icon.touch()
    monkeypatch.setattr(obj, "image_path", lambda *a, **kw: str(icon))
    assert obj.notify(title="--help", body="--remove ALL")
    desktop.assert_called_once_with(
        [
            str(tmp_path / "alerter"),
            "--title=--help",
            "--message=--remove ALL",
            "--timeout=10",
            "--subtitle=A & B",
            "--sound=Glass",
            "--group=build",
            "--close-label=Done",
            f"--app-icon={icon.resolve()}",
        ],
        check=True,
        timeout=13,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


@pytest.mark.parametrize("url", ["alerter://", "alerter://_/?image=no"])
def test_defaults(desktop, url, monkeypatch):
    obj = apprise.Apprise.instantiate(url, suppress_exceptions=False)
    image = Mock(return_value=None)
    monkeypatch.setattr(obj, "image_path", image)
    assert obj.send(body="Test")
    assert image.call_count == int("image=no" not in url)
    assert desktop.call_args.args[0][1:] == [
        f"--title={obj.app_desc}",
        "--message=Test",
        "--timeout=15",
    ]
    assert "group=" not in obj.url()
    assert "timeout=15" in obj.url()


@pytest.mark.parametrize("value", [0, -1, 61, "1.5", "nan", "999", True])
def test_bad_timer(value):
    with pytest.raises(AppriseImproperlyConfigured):
        alerter.NotifyAlerter(timeout=value)


@pytest.mark.parametrize("value", ["ALL", "all", " All "])
def test_reserved_group(value):
    with pytest.raises(AppriseImproperlyConfigured):
        alerter.NotifyAlerter(group=value)


@pytest.mark.parametrize(
    "url",
    [
        None,
        "alerter://host",
        "alerter://_/folder",
        "alerter://user@_",
        "alerter://_:123",
    ],
)
def test_reject_remote(url):
    assert alerter.NotifyAlerter.parse_url(url) is None


def test_unavailable(desktop, monkeypatch):
    obj = alerter.NotifyAlerter()
    monkeypatch.setattr(obj, "notify_paths", ())
    assert not obj.send(body="test")
    monkeypatch.setattr(obj, "enabled", False)
    assert not obj.send(body="test")
    desktop.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError("private text"),
        subprocess.TimeoutExpired("private text", 4),
        subprocess.CalledProcessError(1, "private text"),
        ValueError("private text"),
    ],
)
def test_failure(desktop, error, caplog):
    desktop.side_effect = error
    obj = alerter.NotifyAlerter(include_image=False)
    assert not obj.send(body="private text")
    assert "private text" not in caplog.text
