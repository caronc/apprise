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

"""Notily plugin contract and retry tests."""

from json import dumps, loads
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.notily import NotifyNotily

TOKEN = "notily_api_" + "Ab1_-XyZ" * 5 + "xyz"
ENDPOINT = "11111111-1111-4111-8111-111111111111"
TOPIC = "topic:22222222-2222-4222-8222-222222222222"
ACCEPTED = {
    "id": "0" * 32,
    "status": "accepted",
    "to": [{"id": ENDPOINT, "status": "accepted"}],
}
PARTIAL = {
    "id": "0" * 32,
    "status": "delivery_errors",
    "to": [
        {"id": ENDPOINT, "status": "accepted"},
        {"id": "33333333-3333-4333-8333-333333333333", "status": "failed"},
    ],
}


def response(code, body):
    """Build a response with a JSON body or malformed text."""
    r = requests.Response()
    r.status_code = code
    r._content = (dumps(body) if not isinstance(body, str) else body).encode()
    return r


def test_plugin_notily_urls():
    """Test Apprise URL parsing, serialization, and transport errors."""
    cases = (
        (
            f"notily://{TOKEN}/{ENDPOINT}",
            {
                "instance": NotifyNotily,
                "requests_response_code": 202,
                "requests_response_text": ACCEPTED,
            },
        ),
        (
            f"notily://{TOKEN}/{TOPIC}",
            {
                "instance": NotifyNotily,
                "requests_response_code": 202,
                "requests_response_text": ACCEPTED,
            },
        ),
        (
            f"notily://{TOKEN}/{ENDPOINT}?retry=2",
            {
                "instance": NotifyNotily,
                "requests_response_code": 202,
                "requests_response_text": ACCEPTED,
            },
        ),
        (f"notily://{TOKEN}", {"instance": AppriseImproperlyConfigured}),
        (
            f"notily://{TOKEN}/garbage",
            {"instance": AppriseImproperlyConfigured},
        ),
        (
            f"notily://{TOKEN}/{ENDPOINT}/{ENDPOINT}",
            {"instance": AppriseImproperlyConfigured},
        ),
        (
            f"notily://notily_mcp_{'x' * 43}/{ENDPOINT}",
            {"instance": AppriseImproperlyConfigured},
        ),
    )
    tester = AppriseURLTester(tests=cases)
    # The helper also checks overflow=upstream; use valid service lengths.
    tester.title = "Build complete"
    tester.body = "All checks passed."
    tester.run_all()


@pytest.mark.parametrize("target", [ENDPOINT, TOPIC])
def test_plugin_notily_send(target):
    """Check the fixed HTTPS API destination and bearer token."""
    obj = Apprise.instantiate(f"notily://{TOKEN}/{target}")
    assert isinstance(obj, NotifyNotily)
    assert TOKEN not in obj.url(privacy=True)
    assert Apprise.instantiate(obj.url()).token == TOKEN
    assert Apprise.instantiate(obj.url()).target == target

    with mock.patch(
        "requests.post", return_value=response(202, ACCEPTED)
    ) as post:
        assert obj.notify(title="Build done", body="Unicode: \U0001f680")
        assert post.call_count == 1
        assert (
            post.call_args.args[0] == "https://api.notily.app/api/v1/messages"
        )
        args = post.call_args.kwargs
        assert args["headers"]["Authorization"] == f"Bearer {TOKEN}"
        assert args["headers"]["Idempotency-Key"]
        assert args["allow_redirects"] is False
        assert args["verify"] is True
        assert loads(args["data"]) == {
            "to": [target],
            "title": "Build done",
            "content": "Unicode: \U0001f680",
        }


@pytest.mark.parametrize(
    ("code", "body"),
    [
        (202, PARTIAL),
        (202, "not JSON"),
        (202, {"status": "accepted", "id": "id", "to": []}),
        (
            202,
            {"status": "accepted", "id": "id", "to": [{"status": "failed"}]},
        ),
        (200, ACCEPTED),
        (302, ACCEPTED),
        (400, {}),
        (401, {}),
        (403, {}),
        (404, {}),
        (409, {}),
        (429, {}),
        (502, PARTIAL),
        (503, PARTIAL),
    ],
)
def test_plugin_notily_rejects(code, body):
    """Only a complete 202 dispatch receipt is considered success."""
    obj = Apprise.instantiate(f"notily://{TOKEN}/{TOPIC}")
    with mock.patch(
        "requests.post", return_value=response(code, body)
    ) as post:
        assert obj.notify(title="Build", body="Failed") is False
        assert post.call_count == 1


def test_plugin_notily_limits():
    """Reject invalid sends and support title-only notifications."""
    obj = Apprise.instantiate(f"notily://{TOKEN}/{ENDPOINT}")
    with mock.patch(
        "requests.post", return_value=response(202, ACCEPTED)
    ) as post:
        assert not obj.send("", " ")
        assert not obj.send("x" * 1001)
        assert not obj.send("body", "x" * 201)
        post.assert_not_called()
        assert obj.send("", "x" * 200)
        assert obj.send("x" * 1000)


def test_plugin_notily_retry_idempotency():
    """An ambiguous transport retry reuses the key, but a new send does not."""
    app = Apprise()
    assert app.add(f"notily://{TOKEN}/{ENDPOINT}?retry=1&wait=0")
    with mock.patch(
        "requests.post",
        side_effect=[
            requests.ConnectionError("lost response"),
            response(202, ACCEPTED),
            response(202, ACCEPTED),
        ],
    ) as post:
        assert app.notify(title="Test", body="Body")
        assert app.notify(title="Test", body="Body")
        keys = [
            call.kwargs["headers"]["Idempotency-Key"]
            for call in post.call_args_list
        ]
        assert len(keys) == 3
        assert keys[0] == keys[1]
        assert keys[2] != keys[0]


def test_plugin_notily_partial_is_not_retried():
    """Partial Topic dispatch fails without a second POST."""
    app = Apprise()
    assert app.add(f"notily://{TOKEN}/{TOPIC}?retry=2&wait=0")
    with mock.patch(
        "requests.post", return_value=response(202, PARTIAL)
    ) as post:
        assert not app.notify(title="Test", body="Body")
        assert post.call_count == 1
