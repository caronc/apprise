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

from json import dumps, loads

# Disable logging for a cleaner testing output
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, NotifyFormat
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.dutify import NotifyDutify

logging.disable(logging.CRITICAL)

# A made up API key; never a real one
APIKEY = "dk_live_" + "a1B2c3D4" * 4

# Our Testing URLs
apprise_url_tests = (
    ("dutify://", {"instance": TypeError}),
    ("dutify://:@/", {"instance": TypeError}),
    # An API key that is too short
    ("dutify://abc/list1", {"instance": AppriseImproperlyConfigured}),
    # No list to create the task in
    (
        f"dutify://{APIKEY}",
        {"instance": NotifyDutify, "notify_response": False},
    ),
    # Only an invalid list
    (
        f"dutify://{APIKEY}/bad%21id",
        {"instance": NotifyDutify, "notify_response": False},
    ),
    (
        f"dutify://{APIKEY}/list1",
        {
            "instance": NotifyDutify,
            "requests_response_code": requests.codes.created,
            "privacy_url": "dutify://d...4/list1/",
        },
    ),
    (
        f"dutify://{APIKEY}/list1/list2?to=list3",
        {
            "instance": NotifyDutify,
            "requests_response_code": requests.codes.created,
            "privacy_url": "dutify://d...4/list1/list2/list3/",
        },
    ),
    (
        f"dutify://?apikey={APIKEY}&to=list1",
        {
            "instance": NotifyDutify,
            "requests_response_code": requests.codes.created,
            "privacy_url": "dutify://d...4/list1/",
        },
    ),
    (
        f"dutify://list1?apikey={APIKEY}",
        {
            "instance": NotifyDutify,
            "requests_response_code": requests.codes.created,
            "privacy_url": "dutify://d...4/list1/",
        },
    ),
    (
        f"dutify://{APIKEY}/list1",
        {
            "instance": NotifyDutify,
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        f"dutify://{APIKEY}/list1",
        {
            "instance": NotifyDutify,
            "response": False,
            "requests_response_code": requests.codes.not_found,
            "requests_response_text": {"message": "List not found"},
        },
    ),
    (
        f"dutify://{APIKEY}/list1",
        {
            "instance": NotifyDutify,
            "response": False,
            "requests_response_code": requests.codes.too_many_requests,
            "requests_response_text": "<html/>",
        },
    ),
    (
        f"dutify://{APIKEY}/list1",
        {"instance": NotifyDutify, "test_requests_exceptions": True},
    ),
)


def test_plugin_dutify_urls():
    """NotifyDutify() Apprise URLs."""
    AppriseURLTester(tests=apprise_url_tests).run_all()


def _response(status_code):
    """Return a mocked requests response."""
    response = mock.Mock()
    response.status_code = status_code
    response.content = dumps({}).encode("utf-8")
    return response


@mock.patch("requests.post")
def test_plugin_dutify_send(mock_post):
    """NotifyDutify() turns a notification into a task."""

    mock_post.return_value = _response(requests.codes.created)
    obj = Apprise.instantiate(f"dutify://{APIKEY}/list1")

    def payload():
        return loads(mock_post.call_args[1]["data"])

    # Plain text becomes HTML, as descriptions are rich text
    assert obj.notify(
        title="Backup failed",
        body="Disk <full>\nOn nas",
        body_format=NotifyFormat.TEXT,
    )
    assert mock_post.call_args[0][0] == NotifyDutify.notify_url
    assert mock_post.call_args[1]["headers"]["X-API-Key"] == APIKEY
    sent = payload()
    assert sent["title"] == "Backup failed"
    assert sent["list"] == "list1"
    assert "&lt;full&gt;" in sent["description"]
    assert "<br/>" in sent["description"]

    # HTML is sent as it is
    assert obj.notify(
        title="Title", body="<p>Hi</p>", body_format=NotifyFormat.HTML
    )
    assert payload()["description"] == "<p>Hi</p>"

    # Without a title, the first line of the body is the title
    assert obj.notify(
        body="\nBackup failed\nDisk full.", body_format=NotifyFormat.TEXT
    )
    assert payload()["title"] == "Backup failed"

    # A long title is cut to what Dutify allows
    assert obj.send(body="body", title="a" * 600)
    assert payload()["title"] == "a" * NotifyDutify.title_maxlen

    # Nothing in the body: no description, and a default title
    assert obj.send(body="", title="")
    assert "description" not in payload()
    assert payload()["title"] == obj.app_desc


@mock.patch("requests.post")
def test_plugin_dutify_retry_skips_delivered(mock_post):
    """NotifyDutify() does not create a task twice on a retry."""

    mock_post.side_effect = (
        _response(requests.codes.created),
        _response(requests.codes.service_unavailable),
        _response(requests.codes.created),
    )

    with mock.patch("apprise.plugins.base.time.sleep"):
        aobj = Apprise()
        assert aobj.add(f"dutify://{APIKEY}/list1/list2?retry=1&wait=0")
        assert aobj.notify(title="Title", body="Body")

    assert [loads(c[1]["data"])["list"] for c in mock_post.call_args_list] == [
        "list1",
        "list2",
        "list2",
    ]


def test_plugin_dutify_init():
    """NotifyDutify() targets and round trips."""

    with pytest.raises(AppriseImproperlyConfigured):
        NotifyDutify(apikey=None)

    # Invalid lists are dropped, but kept in the URL
    obj = NotifyDutify(apikey=APIKEY, targets=["list1", "bad!id"])
    assert obj.targets == ["list1"]
    assert obj.invalid_targets == ["bad!id"]
    assert obj.url_identifier == ("dutify", APIKEY)

    obj2 = Apprise.instantiate(obj.url())
    assert obj2.apikey == APIKEY
    assert obj2.targets == obj.targets
    assert obj2.invalid_targets == obj.invalid_targets
    assert APIKEY not in obj.url(privacy=True)
    assert len(NotifyDutify(apikey=APIKEY)) == 1
    assert len(obj) == 1
