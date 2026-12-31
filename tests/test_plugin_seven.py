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

# Disable logging for a cleaner testing output
from json import loads
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.seven import NotifySeven

logging.disable(logging.CRITICAL)

# What seven answers to a message that it accepted
GOOD_RESPONSE = {"success": "100"}

# Our Testing URLs
apprise_url_tests = (
    (
        "seven://",
        {
            # No hostname/apikey specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "seven://{}/15551232000".format("a" * 25),
        {
            # target phone number becomes who we text too; all is good
            "instance": NotifySeven,
            "requests_response_text": GOOD_RESPONSE,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "seven://a...a/15551232000",
        },
    ),
    (
        "seven://{}/15551232000".format("a" * 25),
        {
            "instance": NotifySeven,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "seven://{}/15551232000".format("a" * 25),
        {
            "instance": NotifySeven,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "seven://{}/15551232000".format("a" * 25),
        {
            "instance": NotifySeven,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
    (
        "seven://{}/?to=15551232000".format("a" * 25),
        {
            # target phone number using to=
            "instance": NotifySeven,
            "requests_response_text": GOOD_RESPONSE,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "seven://a...a/15551232000",
        },
    ),
    (
        "seven://{}/15551".format("a" * 25),
        {
            # target phone number invalid
            "instance": NotifySeven,
            # Our call to notify() under the hood will fail
            "notify_response": False,
        },
    ),
    (
        "seven://{}/15551232000?from=apprise".format("3" * 14),
        {
            # valid number, utilizing the optional from= variable
            "instance": NotifySeven,
            "requests_response_text": GOOD_RESPONSE,
        },
    ),
    (
        "seven://{}/15551232000?source=apprise".format("3" * 14),
        {
            # valid number, utilizing the optional source= variable (same as
            # from)
            "instance": NotifySeven,
            "requests_response_text": GOOD_RESPONSE,
        },
    ),
    (
        "seven://{}/15551232000?from=apprise&flash=true".format("3" * 14),
        {
            # valid number, utilizing the optional from= variable
            "instance": NotifySeven,
            "requests_response_text": GOOD_RESPONSE,
        },
    ),
    (
        "seven://{}/15551232000?source=apprise&flash=true".format("3" * 14),
        {
            # valid number, utilizing the optional source= variable (same as
            # from)
            "instance": NotifySeven,
            "requests_response_text": GOOD_RESPONSE,
        },
    ),
    (
        "seven://{}/15551232000?source=AR&flash=1&label=123".format("3" * 14),
        {
            # valid number, utilizing the optional source= variable (same as
            # from)
            "instance": NotifySeven,
            "requests_response_text": GOOD_RESPONSE,
        },
    ),
)


def test_plugin_seven_urls():
    """NotifyTemplate() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_seven_url_round_trip():
    """NotifySeven() url() keeps the optional parameters."""

    obj = Apprise.instantiate(
        "seven://{}/15551232000?from=AR&flash=yes&label=123&verify=no".format(
            "3" * 14
        )
    )
    assert isinstance(obj, NotifySeven)

    # from= is an alias, so url() writes the value back as source=
    url = obj.url()
    assert "source=AR" in url
    assert "from=" not in url
    assert "flash=yes" in url
    assert "label=123" in url
    assert "verify=no" in url

    # Reloading our URL produces the same configuration
    obj2 = Apprise.instantiate(url)
    assert isinstance(obj2, NotifySeven)
    assert obj2.source == "AR"
    assert obj2.flash is True
    assert obj2.label == "123"
    assert obj2.verify_certificate is False
    assert obj2.url() == url


@mock.patch("requests.post")
def test_plugin_seven_edge_cases(mock_post):
    """NotifySeven() Edge Cases."""

    # Prepare our response
    response = requests.Request()
    response.status_code = requests.codes.ok
    # Prepare Mock
    mock_post.return_value = response
    source = "+1 (555) 123-3456"
    # No apikey specified
    with pytest.raises(AppriseImproperlyConfigured):
        NotifySeven(apikey=None, source=source)


@pytest.mark.parametrize(
    "content,expected",
    [
        (b'{"success": "100", "messages": []}', True),
        (b'"100"', True),
        (b"100", True),
        # Nothing that confirms the delivery
        (b"", False),
        (b"{}", False),
        (b"[]", False),
        (b"not json", False),
        (b'{"success": null}', False),
        # Nested too deeply to read
        pytest.param(b"[" * 200000, False, id="deep"),
        # The answer to an invalid API key
        (b'"900"', False),
        (b"900", False),
        # Too little credit
        (b'{"success": "500", "messages": []}', False),
        # Sending to at least one recipient failed
        (b'{"success": "101", "messages": []}', False),
        # Not a number, but not a success either
        (b'{"success": "refused"}', False),
        (b'{"success": [1]}', False),
        (b'{"success": Infinity}', False),
        (b"900.0", False),
    ],
)
@mock.patch("requests.post")
def test_plugin_seven_refused(mock_post, content, expected):
    """NotifySeven() reports messages refused with an HTTP 200."""

    mock_post.return_value = mock.Mock(
        content=content, status_code=requests.codes.ok
    )

    obj = Apprise.instantiate("seven://{}/15551232000".format("a" * 25))
    assert isinstance(obj, NotifySeven)
    assert obj.send(body="test") is expected


@mock.patch("requests.post")
def test_plugin_seven_refused_target(mock_post):
    """NotifySeven() carries on with the next number after a refused one."""

    mock_post.side_effect = [
        mock.Mock(content=b'"202"', status_code=requests.codes.ok),
        mock.Mock(
            content=b'{"success": "100"}', status_code=requests.codes.ok
        ),
    ]

    obj = Apprise.instantiate(
        "seven://{}/15551232000/15551232001".format("a" * 25)
    )
    assert isinstance(obj, NotifySeven)
    assert obj.send(body="test") is False
    assert mock_post.call_count == 2


@mock.patch("requests.post")
def test_plugin_seven_refused_retry(mock_post):
    """NotifySeven() only retries the number that was refused."""

    accepted = mock.Mock(
        content=b'{"success": "100"}', status_code=requests.codes.ok
    )
    mock_post.side_effect = [
        mock.Mock(content=b'"600"', status_code=requests.codes.ok),
        accepted,
        accepted,
    ]

    aobj = Apprise()
    assert aobj.add(
        "seven://{}/15551232000/15551232001?retry=1".format("a" * 25)
    )
    assert aobj.notify(body="test")

    # The accepted number was not contacted a second time
    assert [
        loads(call[1]["data"])["to"] for call in mock_post.call_args_list
    ] == ["+15551232000", "+15551232001", "+15551232000"]


@pytest.mark.parametrize(
    "status_code,content",
    [
        # Refused with an HTTP error
        (requests.codes.internal_server_error, b"my-secret-key"),
        # Refused with a reply that repeats our key and tries to start a new
        # log line
        (requests.codes.ok, b'{"success": "my-secret-key\\nfake"}'),
    ],
)
@mock.patch("requests.post")
def test_plugin_seven_refused_log(mock_post, status_code, content, caplog):
    """NotifySeven() warns with the phone number, but not with the reply."""

    mock_post.return_value = mock.Mock(
        content=content, status_code=status_code
    )

    obj = Apprise.instantiate("seven://my-secret-key/15551232000")
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            assert obj.send(body="test") is False

    finally:
        logging.disable(logging.CRITICAL)

    # One warning, holding nothing that came from the service
    warnings = [
        r.getMessage() for r in caplog.records if r.levelno == logging.WARNING
    ]
    assert len(warnings) == 1
    assert "15551232000" in warnings[0]
    assert "my-secret-key" not in warnings[0]
    assert "fake" not in warnings[0]

    # The reply is still there for those who need to debug
    assert "Response Details" in caplog.text
