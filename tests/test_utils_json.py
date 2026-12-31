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

from unittest import mock

import pytest
import requests

from apprise.utils.json import requests_json_payload


def reply(content):
    """Return a real response holding ``content``."""
    response = requests.Response()
    response.status_code = requests.codes.ok
    response._content = content
    return response


@pytest.mark.parametrize(
    "content,expect,expected",
    [
        (b'{"code": 0}', dict, {"code": 0}),
        (b'[{"code": 0}]', list, [{"code": 0}]),
        (b"{}", dict, {}),
        # Not the type that was asked for
        (b"[1]", dict, {}),
        (b'{"code": 0}', list, []),
        (b"null", dict, {}),
        (b'"900"', dict, {}),
        # Not JSON
        (b"", dict, {}),
        (b"<html></html>", list, []),
        (b"\xff\xfe\xfd", dict, {}),
        (None, dict, {}),
        # Nested too deeply to read
        pytest.param(b"[" * 200000, list, [], id="deep"),
    ],
)
def test_requests_json_payload(content, expect, expected):
    """The reply is returned as the expected type, empty if unusable."""
    assert requests_json_payload(reply(content), expect) == expected


def test_requests_json_payload_default():
    """An object is expected unless told otherwise."""
    assert requests_json_payload(reply(b'{"a": 1}')) == {"a": 1}
    assert requests_json_payload(reply(b"[1]")) == {}


@pytest.mark.parametrize("response", [None, mock.Mock(spec=[])])
def test_requests_json_payload_no_content(response):
    """A missing response, or one without content, is treated as empty."""
    assert requests_json_payload(response) == {}


def test_requests_json_payload_not_shared():
    """Each empty result is a new object, so changing one is safe."""
    requests_json_payload(None)["a"] = 1
    assert requests_json_payload(None) == {}
