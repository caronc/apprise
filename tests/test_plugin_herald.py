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

from base64 import b64decode
from json import loads
import logging
import os
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import (
    Apprise,
    AppriseAttachment,
    NotifyType,
)
from apprise.attachment.memory import AttachMemory
from apprise.exception import AppriseDiskIOError, AppriseImproperlyConfigured
from apprise.fields import fields_to_url
from apprise.plugins.herald import (
    HeraldMode,
    HeraldPlacement,
    HeraldPriority,
    NotifyHerald,
)

# Disable logging for a cleaner testing output
logging.disable(logging.CRITICAL)

# Realistic 43-character base64url paired Herald token (32 random bytes)
TOKEN = "AbCdEf0123456789_-ZyXwVuTsRqPoNmLkJiHgFeDcB"

# Test attachment fixtures
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

apprise_url_tests = (
    (
        "herald://",
        {
            # Missing host
            "instance": None,
        },
    ),
    (
        "heralds://",
        {
            # Missing host
            "instance": None,
        },
    ),
    (
        "herald://:@/",
        {
            # Invalid host
            "instance": None,
        },
    ),
    (
        "heralds://192.0.2.10",
        {
            # Native HTTPS mode requires a paired token
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "herald://192.0.2.10/?mode=native",
        {
            # Explicit native mode without a token
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "heralds://192.0.2.10/?token=",
        {
            # Empty query token
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "heralds://%20secret@192.0.2.10",
        {
            # Leading whitespace invalidates the token
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?mode=invalid",
        {
            # Unknown mode
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?id=.bad",
        {
            # Card ID cannot start with a dot
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?category=bad-cat",
        {
            # Category IDs only allow lowercase letters, digits, underscores
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?priority=urgent",
        {
            # Unknown priority
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?duration=abc",
        {
            # Non-integer duration
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?duration=2",
        {
            # Herald native API rejects 1 and 2 seconds
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?duration=3601",
        {
            # Duration exceeds 3600 seconds
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?duration=-5",
        {
            # Negative duration
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?placement=nowhere",
        {
            # Unknown placement
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?look=-bad",
        {
            # Look ID must start with an alphanumeric character
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?icon=unknown-icon",
        {
            # Unknown icon name
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?icon=emoji:123456789",
        {
            # Emoji icon exceeds 8 code points
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?icon=emoji:a%20b",
        {
            # Emoji icon cannot contain whitespace
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?color=red",
        {
            # Color must be 6- or 8-digit hex
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?from={'a' * 41}",
        {
            # Sender exceeds 40 characters
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?sound=ding",
        {
            # Sound must be none, chime, or clip:<key>
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?image=ftp://cam.example/snap.jpg",
        {
            # Image URL must be http:// or https://
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10",
        {
            # Minimal native paired HTTPS URL
            "instance": NotifyHerald,
            "privacy_url": "heralds://****@192.0.2.10/",
            "force_debug": True,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10:7979/?verify=no",
        {
            # Explicit default port collapses cleanly on round-trip
            "instance": NotifyHerald,
            "privacy_url": "heralds://****@192.0.2.10/",
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10:8443/?verify=no",
        {
            # Custom HTTPS port preserved
            "instance": NotifyHerald,
            "privacy_url": "heralds://****@192.0.2.10:8443/",
        },
    ),
    (
        f"heralds://192.0.2.10/?token={TOKEN}&verify=no",
        {
            # Query string token alias
            "instance": NotifyHerald,
            "privacy_url": "heralds://****@192.0.2.10/",
        },
    ),
    (
        f"herald://{TOKEN}@192.0.2.10",
        {
            # Native mode over plain HTTP (e.g. behind a local reverse proxy)
            "instance": NotifyHerald,
            "privacy_url": "herald://****@192.0.2.10/",
        },
    ),
    (
        "herald://192.0.2.10",
        {
            # Tokenless plain HTTP defaults to TvOverlay compatibility mode
            "instance": NotifyHerald,
            "privacy_url": "herald://192.0.2.10/",
        },
    ),
    (
        "herald://192.0.2.10:5002/?placement=bottom_right&duration=15"
        "&icon=mdi:doorbell&color=FFB74D&from=Porch"
        "&image=https://cam.example/snap.jpg",
        {
            # TvOverlay compatibility mode with custom port and full options
            "instance": NotifyHerald,
            "privacy_url": "herald://192.0.2.10:5002/",
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?id=build-42&category=system"
        "&priority=high&duration=20&placement=bottom_left&look=paper-note"
        "&icon=mdi:server-network-off&color=E57373&from=Uptime%20Kuma"
        "&sound=chime&wake=yes&announce=yes"
        "&image=https://cam.example/snap.jpg&verify=no",
        {
            # Native mode with every supported option enabled
            "instance": NotifyHerald,
            "privacy_url": "heralds://****@192.0.2.10/",
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?duration=0&icon=emoji:🚨"
        "&color=%23804FC3F7&sound=clip:door_chime",
        {
            # Sticky card, emoji icon, 8-digit ARGB color, and cached clip
            "instance": NotifyHerald,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?icon=image:badge_1",
        {
            # Cached image key icon
            "instance": NotifyHerald,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10/?icon=bell&from=%20",
        {
            # Built-in icon and blank sender ignored cleanly
            "instance": NotifyHerald,
        },
    ),
    (
        f"heralds://{TOKEN}@[2001:db8::1]:8443/?verify=no",
        {
            # IPv6 host preserved
            "instance": NotifyHerald,
            "privacy_url": "heralds://****@[2001:db8::1]:8443/",
        },
    ),
    (
        f"herald://{TOKEN}@192.0.2.10/?mode=tvoverlay",
        {
            # Token supplied with explicit tvoverlay mode is ignored
            "instance": NotifyHerald,
            "privacy_url": "herald://192.0.2.10/",
            "fields_round_trip": True,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10",
        {
            # Documented Herald error code (401 Unauthorized)
            "instance": NotifyHerald,
            "response": False,
            "requests_response_code": requests.codes.unauthorized,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10",
        {
            # Pro feature rejected on Free TV (402 Payment Required)
            "instance": NotifyHerald,
            "response": False,
            "requests_response_code": 402,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10",
        {
            # Unknown HTTP status code
            "instance": NotifyHerald,
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        f"heralds://{TOKEN}@192.0.2.10",
        {
            # Network/socket exceptions handled gracefully
            "instance": NotifyHerald,
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_herald_urls():
    """NotifyHerald() Apprise URLs."""
    AppriseURLTester(tests=apprise_url_tests).run_all()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"host": "192.0.2.10", "token": TOKEN, "mode": 123},
        {"host": "192.0.2.10", "token": TOKEN, "priority": 5},
        {"host": "192.0.2.10", "token": TOKEN, "duration": True},
        {"host": "192.0.2.10", "token": TOKEN, "duration": 1},
        {"host": "192.0.2.10", "token": TOKEN, "placement": 42},
        {"host": "192.0.2.10", "token": TOKEN, "icon": 99},
        {"host": "192.0.2.10", "token": TOKEN, "icon": "emoji:"},
        {"host": "192.0.2.10", "token": TOKEN, "icon": "emoji:\x00"},
        {"host": "192.0.2.10", "token": TOKEN, "sender": 123},
    ],
)
def test_plugin_herald_invalid_constructor_args(kwargs):
    """Non-string and out-of-range constructor arguments are refused."""
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyHerald(**kwargs)


@mock.patch("requests.post")
def test_plugin_herald_native_payload(mock_post):
    """Native mode matches Herald's POST /v1/cards JSON contract."""
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        content=b'{"ok":true,"id":"backup","category":"system","state":"showing"}',
    )

    apobj = Apprise()
    assert apobj.add(
        f"heralds://{TOKEN}@192.0.2.10/?id=backup&category=System"
        "&duration=20&placement=bottom_right&look=Paper-Note"
        "&icon=mdi:backup-restore&color=4fc3f7&from=Restic"
        "&sound=chime&wake=yes&announce=yes"
        "&image=https://nas.example/chart.png&verify=no"
    )
    assert (
        bool(
            apobj.notify(
                title="Backup done",
                body="Uploaded 1.2 GB",
                notify_type=NotifyType.WARNING,
            )
        )
        is True
    )

    assert mock_post.call_count == 1
    url = mock_post.call_args[0][0]
    assert url == "https://192.0.2.10:7979/v1/cards"

    kwargs = mock_post.call_args[1]
    assert kwargs["verify"] is False
    assert kwargs["headers"]["Authorization"] == f"Bearer {TOKEN}"
    assert kwargs["headers"]["Content-Type"] == "application/json"
    assert loads(kwargs["data"]) == {
        "id": "backup",
        "category": "system",
        "priority": "high",
        "title": "Backup done",
        "message": "Uploaded 1.2 GB",
        "from": "Restic",
        "look": "paper-note",
        "icon": "mdi:backup-restore",
        "wake": True,
        "announce": True,
        "image": {"url": "https://nas.example/chart.png"},
        "style": {
            "duration": 20,
            "placement": "bottom_right",
            "accent": "#4FC3F7",
            "sound": "chime",
        },
    }


@pytest.mark.parametrize(
    "notify_type,expected_priority",
    [
        (NotifyType.INFO, HeraldPriority.NORMAL),
        (NotifyType.SUCCESS, HeraldPriority.NORMAL),
        (NotifyType.WARNING, HeraldPriority.HIGH),
        (NotifyType.FAILURE, HeraldPriority.CRITICAL),
    ],
)
@mock.patch("requests.post")
def test_plugin_herald_notify_type_priority_mapping(
    mock_post, notify_type, expected_priority
):
    """Unpinned priority maps cleanly from Apprise NotifyType."""
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        content=b'{"ok":true}',
    )

    obj = NotifyHerald(host="192.0.2.10", token=TOKEN, secure=True)
    assert obj.send(body="Status update", notify_type=notify_type) is True

    payload = loads(mock_post.call_args[1]["data"])
    assert payload == {
        "priority": expected_priority,
        "message": "Status update",
    }


@mock.patch("requests.post")
def test_plugin_herald_tvoverlay_payload(mock_post):
    """TvOverlay mode matches Herald's POST /notify compatibility contract."""
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        content=b'{"success":true,"message":"Notification received"}',
    )

    apobj = Apprise()
    assert apobj.add(
        "herald://192.0.2.10/?id=door-1&duration=12&placement=top_left"
        "&icon=mdi:doorbell&color=FFB74D&from=Front%20Door"
        "&image=https://cam.example/porch.jpg"
    )
    assert (
        bool(apobj.notify(title="Doorbell", body="Visitor at porch")) is True
    )

    assert mock_post.call_count == 1
    assert mock_post.call_args[0][0] == "http://192.0.2.10:5001/notify"
    assert "Authorization" not in mock_post.call_args[1]["headers"]
    assert loads(mock_post.call_args[1]["data"]) == {
        "id": "door-1",
        "title": "Doorbell",
        "message": "Visitor at porch",
        "source": "Front Door",
        "duration": 12,
        "corner": "top_start",
        "smallIcon": "mdi:doorbell",
        "smallIconColor": "#FFB74D",
        "image": "https://cam.example/porch.jpg",
    }

    # Center placement uses PiPup position 4; non-corner placements omit both
    mock_post.reset_mock()
    center_obj = NotifyHerald(
        host="192.0.2.10",
        secure=False,
        placement=HeraldPlacement.CENTER,
        icon="bell",
    )
    assert center_obj.send(title="Center", body="Alert") is True
    assert loads(mock_post.call_args[1]["data"]) == {
        "title": "Center",
        "message": "Alert",
        "position": 4,
    }

    mock_post.reset_mock()
    full_obj = NotifyHerald(
        host="192.0.2.10",
        secure=False,
        placement=HeraldPlacement.FULLSCREEN,
    )
    assert full_obj.send(body="Wide alert") is True
    assert loads(mock_post.call_args[1]["data"]) == {
        "message": "Wide alert",
    }


@mock.patch("requests.post")
def test_plugin_herald_empty_and_image_only_cards(mock_post):
    """Empty cards make no request; image-only cards suppress TTS."""
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        content=b'{"ok":true}',
    )

    obj = NotifyHerald(host="192.0.2.10", token=TOKEN, secure=True)
    assert obj.send(body="   ", title="  ") is False
    assert mock_post.call_count == 0

    # Image URL alone is a valid Herald card; announce is omitted without text
    img_obj = NotifyHerald(
        host="192.0.2.10",
        token=TOKEN,
        secure=True,
        announce=True,
        image_url="https://cam.example/snap.jpg",
    )
    assert img_obj.send(body="", title="") is True
    payload = loads(mock_post.call_args[1]["data"])
    assert payload == {
        "priority": "normal",
        "image": {"url": "https://cam.example/snap.jpg"},
    }
    assert "announce" not in payload


@mock.patch("requests.post")
def test_plugin_herald_attachments_and_retry(mock_post):
    """Image attachments encode inline as base64 and skip delivered items."""
    png_path = os.path.join(TEST_VAR_DIR, "apprise-test.png")
    jpeg_path = os.path.join(TEST_VAR_DIR, "apprise-test.jpeg")
    html_path = os.path.join(TEST_VAR_DIR, "01_test_example.html")

    # Non-image attachments are ignored while image attachments are sent
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        content=b'{"ok":true}',
    )
    apobj = Apprise()
    assert apobj.add(f"heralds://{TOKEN}@192.0.2.10/?id=cam-1&verify=no")
    attach = AppriseAttachment((html_path, png_path, jpeg_path))
    assert (
        bool(
            apobj.notify(
                title="Motion",
                body="Front yard",
                attach=attach,
            )
        )
        is True
    )
    assert mock_post.call_count == 2

    first_payload = loads(mock_post.call_args_list[0][1]["data"])
    second_payload = loads(mock_post.call_args_list[1][1]["data"])
    assert first_payload["id"] == "cam-1"
    assert first_payload["title"] == "Motion"
    assert first_payload["message"] == "Front yard"
    with open(png_path, "rb") as f:
        assert b64decode(first_payload["image"]["data"]) == f.read()

    # Second attachment omits id and body so it does not overwrite the first
    assert "id" not in second_payload
    assert second_payload["title"] == "Motion"
    assert "message" not in second_payload
    with open(jpeg_path, "rb") as f:
        assert b64decode(second_payload["image"]["data"]) == f.read()

    # TvOverlay mode sends inline base64 directly in "image"
    mock_post.reset_mock()
    compat_obj = NotifyHerald(host="192.0.2.10", secure=False)
    assert (
        compat_obj.notify(
            title="Snapshot",
            body="Porch",
            attach=png_path,
        )
        is True
    )
    compat_payload = loads(mock_post.call_args[1]["data"])
    with open(png_path, "rb") as f:
        assert b64decode(compat_payload["image"]) == f.read()

    # Retry skips the attachment that already succeeded
    mock_post.reset_mock()
    responses = [
        mock.Mock(status_code=requests.codes.ok, content=b'{"ok":true}'),
        mock.Mock(status_code=500, content=b'{"ok":false}'),
        mock.Mock(status_code=requests.codes.ok, content=b'{"ok":true}'),
    ]
    mock_post.side_effect = responses

    with (
        mock.patch("apprise.plugins.base.time.sleep"),
        mock.patch("apprise.apprise.time.sleep"),
    ):
        retry_ap = Apprise()
        assert retry_ap.add(f"heralds://{TOKEN}@192.0.2.10/?retry=1&wait=0")
        assert (
            bool(
                retry_ap.notify(
                    title="Motion",
                    body="Two shots",
                    attach=AppriseAttachment((png_path, jpeg_path)),
                )
            )
            is True
        )

    # First attempt: png (200) + jpeg (500); retry: only jpeg (200)
    assert mock_post.call_count == 3


@mock.patch("requests.post")
def test_plugin_herald_attachment_failures(mock_post):
    """Inaccessible, oversized, and unreadable attachments fail cleanly."""
    obj = NotifyHerald(host="192.0.2.10", token=TOKEN, secure=True)

    # Inaccessible attachment
    missing = mock.Mock()
    missing.__bool__ = lambda self: False
    missing.url.return_value = "file:///missing.png"
    assert obj.send(body="Alert", attach=[missing]) is False
    assert mock_post.call_count == 0

    # Oversized image (> 1 MiB decoded limit)
    huge = AttachMemory(
        content=b"\x89PNG" + b"\x00" * NotifyHerald.attach_max_size_bytes,
        name="huge.png",
        mimetype="image/png",
    )
    assert obj.send(body="Alert", attach=[huge]) is False
    assert mock_post.call_count == 0

    # Disk I/O error while encoding base64
    broken = AttachMemory(
        content=b"\x89PNG",
        name="broken.png",
        mimetype="image/png",
    )
    with mock.patch.object(
        broken, "base64", side_effect=AppriseDiskIOError("read failed")
    ):
        assert obj.send(body="Alert", attach=[broken]) is False
    assert mock_post.call_count == 0

    # Only a non-image attachment with no text sends nothing
    txt = AttachMemory(
        content=b"hello",
        name="note.txt",
        mimetype="text/plain",
    )
    assert obj.send(body="", title="", attach=[txt]) is False
    assert mock_post.call_count == 0


def test_plugin_herald_round_trip_and_privacy():
    """URL, url_fields, fields_to_url, and privacy masking stay consistent."""
    url = (
        f"heralds://{TOKEN}@192.0.2.10:8443/?category=doorbell&duration=30"
        "&priority=critical&placement=top_right&look=glass&icon=door"
        "&color=%23FFB74D&from=Porch&sound=chime&wake=yes&announce=yes"
        "&verify=no"
    )
    obj = Apprise.instantiate(url)
    assert isinstance(obj, NotifyHerald)
    assert obj.mode == HeraldMode.NATIVE

    for rebuilt in (obj.url(), fields_to_url(obj.url_fields())):
        obj2 = Apprise.instantiate(rebuilt)
        assert isinstance(obj2, NotifyHerald)
        assert obj2.url() == obj.url()
        assert obj2.url_identifier == obj.url_identifier

    # Paired token never leaks into privacy output or error messages
    for hidden in (obj.url(privacy=True), str(obj.url_fields(privacy=True))):
        assert TOKEN not in hidden

    secret = "real_secret_token_12345 bad"
    with pytest.raises(AppriseImproperlyConfigured) as exc:
        NotifyHerald(host="192.0.2.10", token=secret, secure=True)
    assert "real_secret_token" not in str(exc.value)

    # Whitespace-only sender resolves to None
    blank = NotifyHerald(
        host="192.0.2.10", token=TOKEN, secure=True, sender="   "
    )
    assert blank.sender is None


@mock.patch("requests.post")
def test_plugin_herald_token_hidden_in_logs(mock_post, caplog):
    """The paired token never appears in debug or warning logs."""
    mock_post.side_effect = requests.ConnectionError("connection refused")
    obj = Apprise.instantiate(f"heralds://{TOKEN}@192.0.2.10/?verify=no")

    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            assert obj.send(title="Alert", body="Test") is False
    finally:
        logging.disable(logging.CRITICAL)

    assert "Herald POST URL" in caplog.text
    assert "Socket Exception" in caplog.text
    assert TOKEN not in caplog.text
