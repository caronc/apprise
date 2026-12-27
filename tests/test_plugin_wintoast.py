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

"""Offline Windows app notification tests."""

from importlib.util import module_from_spec, spec_from_file_location
import sys
from unittest.mock import Mock
from xml.etree import ElementTree as ET

import pytest

import apprise
from apprise.plugins import wintoast


def test_winrt_available(monkeypatch):
    """Load an isolated plugin with the optional Windows modules present."""
    dom = Mock()
    notifications = Mock()
    monkeypatch.setitem(sys.modules, "winrt.windows.data.xml.dom", dom)
    monkeypatch.setitem(
        sys.modules, "winrt.windows.ui.notifications", notifications
    )
    spec = spec_from_file_location(wintoast.__name__, wintoast.__file__)
    plugin = module_from_spec(spec)
    spec.loader.exec_module(plugin)
    assert plugin.NotifyWinToast.enabled
    assert plugin.XmlDocument is dom.XmlDocument
    assert plugin.ToastNotification is notifications.ToastNotification
    assert (
        plugin.ToastNotificationManager
        is notifications.ToastNotificationManager
    )


def test_invalid_url():
    """Propagate a failed base URL parse without reading query fields."""
    assert wintoast.NotifyWinToast.parse_url(None) is None


def test_missing_image(backend, tmp_path, monkeypatch):
    """A missing icon must not prevent delivery of the message."""
    obj = wintoast.NotifyWinToast()
    missing = tmp_path / "missing.png"
    monkeypatch.setattr(obj, "image_path", lambda *a, **kw: str(missing))
    assert obj.send(body="Without an icon")
    root = ET.fromstring(
        wintoast.XmlDocument.return_value.load_xml.call_args.args[0]
    )
    assert root.find(".//image") is None
    assert root.findtext(".//text") == "Without an icon"
    backend.return_value.show.assert_called_once()


@pytest.fixture
def backend(monkeypatch):
    """Exercise the real URL and rendering code with a mock desktop."""
    for name in (
        "ToastNotificationManager",
        "ToastNotification",
        "XmlDocument",
    ):
        monkeypatch.setattr(wintoast, name, Mock(), raising=False)
    monkeypatch.setattr(wintoast.NotifyWinToast, "enabled", True)
    monkeypatch.setattr(wintoast.ctypes, "windll", Mock(), raising=False)
    wintoast.ctypes.windll.kernel32.GetCurrentPackageFullName.return_value = (
        15700
    )
    return wintoast.ToastNotificationManager.create_toast_notifier


def test_send(backend, tmp_path, monkeypatch):
    """Images, progress, replacement and links survive URL round trips."""
    obj = apprise.Apprise.instantiate(
        "wintoast://?group=home&replace=job&sound=silent&progress=0"
        "&link=https%3A%2F%2Fexample.org%2F%3Fa%3D1%26b%3D2",
        suppress_exceptions=False,
    )
    assert "example.org" not in obj.url(privacy=True)
    obj = apprise.Apprise.instantiate(obj.url(), suppress_exceptions=False)
    image = tmp_path / "sample icon.png"
    image.touch()
    monkeypatch.setattr(obj, "image_path", lambda *a, **kw: str(image))
    assert obj.notify(title="A & B", body="<test>")
    backend.assert_called_once_with("Apprise.WinToast")
    toast = backend.return_value.show.call_args.args[0]
    assert (toast.tag, toast.group) == ("job", "home")
    root = ET.fromstring(
        wintoast.XmlDocument.return_value.load_xml.call_args.args[0]
    )
    assert [t.text for t in root.iter("text")] == ["A & B", "<test>"]
    assert root.find(".//image").get("src") == image.resolve().as_uri()
    assert root.find(".//progress").get("value") == "0.0"
    assert root.find("audio").get("silent") == "true"
    assert (
        root.find(".//action").get("arguments")
        == "https://example.org/?a=1&b=2"
    )


@pytest.mark.parametrize("sound", ["default", "alarm"])
def test_sound(backend, sound):
    obj = wintoast.NotifyWinToast(
        sound=sound, include_image=False, progress=100
    )
    root = ET.fromstring(obj._xml("", "body", apprise.NotifyType.INFO))
    assert root.find(".//image") is None
    assert root.find(".//progress").get("value") == "1.0"
    assert "%" not in root.find(".//progress").get("status")
    if sound == "alarm":
        assert root.find("audio").get("src").endswith(".Alarm")
    else:
        assert root.find("audio") is None


@pytest.mark.parametrize(
    "fields",
    [
        {"sound": "other"},
        {"replace": "x" * 17},
        {"group": "bad group"},
        {"link": "file:///example"},
        {"link": "https://user:pass@example.org"},
        {"link": "https://"},
        {"link": "https://example.org/\n"},
        {"progress": -1},
        {"progress": 101},
        {"progress": "nan"},
    ],
)
def test_invalid(fields):
    with pytest.raises(ValueError):
        wintoast.NotifyWinToast(**fields)


def test_failure(backend, monkeypatch):
    obj = apprise.Apprise.instantiate("wintoast://")
    backend.return_value.show.side_effect = OSError("unavailable")
    assert not obj.send(body="test")
    monkeypatch.setattr(obj, "enabled", False)
    assert not obj.send(body="test")
    assert backend.call_count == 1


def test_store_python(backend):
    """Custom IDs are not declared in Store Python's package manifest."""
    query = wintoast.ctypes.windll.kernel32.GetCurrentPackageFullName
    query.return_value = 122
    obj = apprise.Apprise.instantiate("wintoast://?image=no")
    assert obj.send(body="Packaged")
    backend.assert_called_once_with()
    query.return_value = 5
    assert not obj.send(body="Unknown identity")
    assert backend.call_count == 1
    assert obj.runtime_deps() == ("winrt",)
