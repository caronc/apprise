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

"""Exercise the AppleScript plugin without posting desktop notifications."""

import json
import subprocess
from unittest.mock import Mock

import pytest

import apprise
from apprise.plugins import applescript


@pytest.fixture
def run(monkeypatch):
    """Simulate an enabled Mac and capture every call to osascript."""
    runner = Mock()
    monkeypatch.setattr(applescript.NotifyAppleScript, "enabled", True)
    monkeypatch.setattr(applescript.subprocess, "run", runner)
    return runner


def test_roundtrip(run):
    """All four fields travel as JSON data, never as executable code."""
    plugin = apprise.Apprise.instantiate(
        "applescript://?subtitle=A%20%26%20B&sound=Glass&rto=3",
        suppress_exceptions=False,
    )
    assert "Glass" not in plugin.url(privacy=True)
    assert "A%20" not in plugin.url(privacy=True)
    obj = apprise.Apprise.instantiate(plugin.url(), suppress_exceptions=False)
    title = '--help "example"'
    body = 'A "quote" & a backslash \\ \nSecond line 🔔'
    assert obj.notify(title=title, body=body)
    run.assert_called_once_with(
        ["/usr/bin/osascript", "-e", applescript._SCRIPT],
        input=json.dumps([title, "A & B", body, "Glass"]).encode("utf-8"),
        check=True,
        timeout=3,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    assert "Glass" not in run.call_args.args[0][-1]


@pytest.mark.parametrize("url", ["applescript://", "applescript://_/"])
def test_defaults(run, url):
    obj = apprise.Apprise.instantiate(url, suppress_exceptions=False)
    assert obj.send(body="Example")
    assert json.loads(run.call_args.kwargs["input"]) == [
        obj.app_desc,
        "",
        "Example",
        "",
    ]
    assert "sound=" not in obj.url()
    assert run.call_args.kwargs["timeout"] == 10


@pytest.mark.parametrize(
    "url",
    [
        None,
        "applescript://remote",
        "applescript://_/folder",
        "applescript://login@_",
        "applescript://_:123",
        "applescript://?host=remote",
        "applescript://?password=example",
    ],
)
def test_local_only(url):
    assert applescript.NotifyAppleScript.parse_url(url) is None


def test_disabled(run, monkeypatch):
    obj = applescript.NotifyAppleScript()
    monkeypatch.setattr(obj, "enabled", False)
    assert not obj.send(body="Example")
    run.assert_not_called()


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError("private text"),
        subprocess.TimeoutExpired("private text", 3),
        subprocess.CalledProcessError(1, "private text"),
        ValueError("private text"),
    ],
)
def test_failure(run, error, monkeypatch):
    run.side_effect = error
    obj = applescript.NotifyAppleScript()
    warn = Mock()
    monkeypatch.setattr(obj.logger, "warning", warn)
    assert not obj.send(body="private text")
    warn.assert_called_once()
    assert "private text" not in str(warn.call_args)
