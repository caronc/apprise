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

# Every request in this file is mocked; activitysmith.com is never contacted

import json
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

import apprise
from apprise import NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.activitysmith import NotifyActivitySmith

# Disable logging for a cleaner testing output
logging.disable(logging.CRITICAL)

APIKEY = "ask_k3Yq7Rw9-Tz_4LmNpQ2sVbXc8DfGh5JkWa"

SENT = json.dumps({"success": True, "devices_notified": 1})
REFUSED = json.dumps(
    {"error": "No paired devices", "message": "No devices are paired yet."}
)

apprise_url_tests = (
    (
        "activitysmith://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "activitysmith://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        # Too short
        "activitysmith://ask_short",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        # Not an API key
        "activitysmith://{}".format("a" * 47),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "activitysmith://{}?level=invalid".format(APIKEY),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "activitysmith://{}".format(APIKEY),
        {
            "instance": NotifyActivitySmith,
            "requests_response_text": SENT,
            "privacy_url": "activitysmith://a...a/",
        },
    ),
    (
        "activitysmith://{}/ops/devs".format(APIKEY),
        {
            "instance": NotifyActivitySmith,
            "requests_response_text": SENT,
            "privacy_url": "activitysmith://a...a/ops/devs/",
        },
    ),
    (
        "activitysmith://{}?to=ops,devs".format(APIKEY),
        {
            "instance": NotifyActivitySmith,
            "requests_response_text": SENT,
            "privacy_url": "activitysmith://a...a/ops/devs/",
        },
    ),
    (
        # The host is a channel when the key is an argument
        "activitysmith://ops/devs?key={}".format(APIKEY),
        {
            "instance": NotifyActivitySmith,
            "requests_response_text": SENT,
            "privacy_url": "activitysmith://a...a/ops/devs/",
        },
    ),
    (
        "activitysmith://?key={}".format(APIKEY),
        {
            "instance": NotifyActivitySmith,
            "requests_response_text": SENT,
            "privacy_url": "activitysmith://a...a/",
        },
    ),
    (
        "activitysmith://{}?level=PASSIVE&sound=chime&xtags=nas,backup"
        "&click=https://example.com&icon=https://example.com/a.png".format(
            APIKEY
        ),
        {
            "instance": NotifyActivitySmith,
            "requests_response_text": SENT,
        },
    ),
    (
        "activitysmith://{}?image=yes".format(APIKEY),
        {
            "instance": NotifyActivitySmith,
            "requests_response_text": SENT,
        },
    ),
    (
        # There is no image to include
        "activitysmith://{}?image=yes".format(APIKEY),
        {
            "instance": NotifyActivitySmith,
            "requests_response_text": SENT,
            "include_image": False,
        },
    ),
    (
        # A reply that can not be read is still a success
        "activitysmith://{}".format(APIKEY),
        {
            "instance": NotifyActivitySmith,
            "requests_response_text": "not json",
        },
    ),
    (
        # Apple refused every device
        "activitysmith://{}".format(APIKEY),
        {
            "instance": NotifyActivitySmith,
            "response": False,
            "requests_response_text": json.dumps({"success": False}),
        },
    ),
    (
        "activitysmith://{}".format(APIKEY),
        {
            "instance": NotifyActivitySmith,
            "response": False,
            "requests_response_code": requests.codes.unprocessable_entity,
            "requests_response_text": REFUSED,
        },
    ),
    (
        "activitysmith://{}".format(APIKEY),
        {
            "instance": NotifyActivitySmith,
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
            "requests_response_text": "not json",
        },
    ),
    (
        "activitysmith://{}".format(APIKEY),
        {
            "instance": NotifyActivitySmith,
            "response": False,
            "requests_response_code": 999,
            "requests_response_text": json.dumps(["not", "an", "object"]),
        },
    ),
    (
        "activitysmith://{}".format(APIKEY),
        {
            "instance": NotifyActivitySmith,
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_activitysmith_urls():
    """NotifyActivitySmith() Apprise URLs."""
    AppriseURLTester(tests=apprise_url_tests).run_all()


def mock_response(status_code=requests.codes.ok, content=SENT):
    response = mock.Mock()
    response.status_code = status_code
    response.content = content.encode("utf-8")
    return response


def test_plugin_activitysmith_url_round_trip():
    """NotifyActivitySmith() keeps the key's case and every option."""
    obj = apprise.Apprise.instantiate(
        "activitysmith://{}/Ops/devs/ops?level=time-sensitive&sound=Chime"
        "&click=https%3A%2F%2Fexample.com%2F%3Fa%3Db%2526c%26d%3D1"
        "&icon=https://example.com/a.png&image=yes&xtags=nas,host:nas01".format(
            APIKEY
        )
    )
    assert isinstance(obj, NotifyActivitySmith)
    assert obj.apikey == APIKEY
    assert obj.targets == ["ops", "devs"]
    assert obj.level == "time-sensitive"
    assert obj.sound == "chime"
    assert obj.click == "https://example.com/?a=b%26c&d=1"
    assert obj.icon == "https://example.com/a.png"
    assert obj.include_image is True
    assert obj.xtags == ["nas", "host:nas01"]

    # Apprise's own tags are left alone
    assert not obj.tags

    again = apprise.Apprise.instantiate(obj.url())
    assert isinstance(again, NotifyActivitySmith)
    for name in (
        "apikey",
        "targets",
        "level",
        "sound",
        "click",
        "icon",
        "include_image",
        "xtags",
    ):
        assert getattr(again, name) == getattr(obj, name)


@mock.patch("requests.post")
def test_plugin_activitysmith_payload(mock_post):
    """NotifyActivitySmith() only sends what was asked for."""
    mock_post.return_value = mock_response()

    obj = NotifyActivitySmith(apikey=APIKEY)
    assert obj.notify(title="Größe 🎉", body="line 1\nZeile 2 ü") is True

    assert mock_post.call_count == 1
    args, kwargs = mock_post.call_args
    assert args[0] == "https://activitysmith.com/api/push-notification"
    assert kwargs["headers"]["Authorization"] == "Bearer " + APIKEY
    assert json.loads(kwargs["data"]) == {
        "title": "Größe 🎉",
        "message": "line 1\nZeile 2 ü",
        "interruption_level": "active",
    }

    # A title is required, so one is added when there is none
    mock_post.reset_mock()
    assert obj.notify(body="test") is True
    payload = json.loads(mock_post.call_args.kwargs["data"])
    assert payload["title"] == "Apprise"
    assert payload["message"] == "test"


@mock.patch("requests.post")
def test_plugin_activitysmith_options(mock_post):
    """NotifyActivitySmith() sends every option in a single request."""
    mock_post.return_value = mock_response()

    obj = NotifyActivitySmith(
        apikey=APIKEY,
        targets=["ops", "devs"],
        level="passive",
        sound="chime",
        click="shortcuts://run-shortcut?name=Restart",
        icon="https://example.com/a.png",
        include_image=True,
        xtags="nas, host:nas01",
    )
    assert obj.notify(title="title", body="body") is True

    # All channels are part of one request
    assert mock_post.call_count == 1
    assert json.loads(mock_post.call_args.kwargs["data"]) == {
        "title": "title",
        "message": "body",
        "interruption_level": "passive",
        "target": {"channels": ["ops", "devs"]},
        "sound": "chime",
        "redirection": "shortcuts://run-shortcut?name=Restart",
        # An icon of your own is used over the one for the type
        "icon": "https://example.com/a.png",
        "tags": ["nas", "host:nas01"],
    }


@pytest.mark.parametrize("notify_type", list(NotifyType))
@mock.patch("requests.post")
def test_plugin_activitysmith_image(mock_post, notify_type):
    """NotifyActivitySmith() can show an icon for the notification type."""
    mock_post.return_value = mock_response()

    obj = apprise.Apprise.instantiate(
        "activitysmith://{}?image=yes".format(APIKEY)
    )
    assert obj.notify(body="test", notify_type=notify_type) is True

    icon = json.loads(mock_post.call_args.kwargs["data"])["icon"]
    assert icon.startswith("https://")
    assert notify_type.value in icon


@mock.patch("requests.post")
def test_plugin_activitysmith_html(mock_post):
    """NotifyActivitySmith() never shows HTML tags."""
    mock_post.return_value = mock_response()

    for url in ("activitysmith://{}", "activitysmith://{}?format=html"):
        obj = apprise.Apprise()
        assert obj.add(url.format(APIKEY))
        assert bool(
            obj.notify(body="<b>Price</b><br/>&euro;5", body_format="html")
        )
        payload = json.loads(mock_post.call_args.kwargs["data"])
        assert payload["message"] == "Price\n€5"


@mock.patch("requests.post")
def test_plugin_activitysmith_not_delivered(mock_post):
    """NotifyActivitySmith() fails when no device accepted it."""
    mock_post.return_value = mock_response(
        content=json.dumps({"success": False, "devices_notified": 0})
    )

    obj = NotifyActivitySmith(apikey=APIKEY)
    assert obj.notify(body="test") is False
    assert mock_post.call_count == 1


@mock.patch("requests.post")
def test_plugin_activitysmith_tags(mock_post):
    """NotifyActivitySmith() tags do not decide if it is notified."""
    mock_post.return_value = mock_response()

    aobj = apprise.Apprise()
    assert aobj.add("activitysmith://{}?xtags=nas".format(APIKEY))

    # No Apprise tag is asked for, so the service is notified
    assert bool(aobj.notify(body="test")) is True
    assert mock_post.call_count == 1
    payload = json.loads(mock_post.call_args.kwargs["data"])
    assert payload["tags"] == ["nas"]
