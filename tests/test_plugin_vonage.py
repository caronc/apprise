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

from json import dumps

# Disable logging for a cleaner testing output
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.vonage import NotifyVonage

logging.disable(logging.CRITICAL)

# Our Testing URLs
apprise_url_tests = (
    (
        "vonage://",
        {
            # No API Key specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "vonage://:@/",
        {
            # invalid Auth key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "vonage://AC{}@12345678".format("a" * 8),
        {
            # Just a key provided
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "vonage://AC{}:{}@{}".format("a" * 8, "b" * 16, "3" * 9),
        {
            # key and secret provided and from but invalid from no
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "vonage://AC{}:{}@{}/?ttl=0".format("b" * 8, "c" * 16, "3" * 11),
        {
            # Invalid ttl defined
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "vonage://AC{}:{}@{}".format("d" * 8, "e" * 16, "a" * 11),
        {
            # Invalid source number
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "vonage://AC{}:{}@{}/123/{}/abcd/".format(
            "f" * 8, "g" * 16, "3" * 11, "9" * 15
        ),
        {
            # valid everything but target numbers
            "instance": NotifyVonage,
            # Every target is refused, so there is nobody to notify
            "notify_response": False,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "vonage://A...f:****@",
        },
    ),
    (
        "vonage://AC{}:{}@{}".format("h" * 8, "i" * 16, "5" * 11),
        {
            # using phone no with no target - we text ourselves in
            # this case
            "instance": NotifyVonage,
        },
    ),
    (
        "vonage://_?key=AC{}&secret={}&from={}".format(
            "a" * 8, "b" * 16, "5" * 11
        ),
        {
            # use get args to acomplish the same thing
            "instance": NotifyVonage,
        },
    ),
    (
        "vonage://_?key=AC{}&secret={}&source={}".format(
            "a" * 8, "b" * 16, "5" * 11
        ),
        {
            # use get args to acomplish the same thing (use source instead
            # of from)
            "instance": NotifyVonage,
        },
    ),
    (
        "vonage://_?key=AC{}&secret={}&from={}&to={}".format(
            "a" * 8, "b" * 16, "5" * 11, "7" * 13
        ),
        {
            # use to=
            "instance": NotifyVonage,
        },
    ),
    (
        "vonage://AC{}:{}@{}".format("a" * 8, "b" * 16, "6" * 11),
        {
            "instance": NotifyVonage,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "vonage://AC{}:{}@{}".format("a" * 8, "b" * 16, "6" * 11),
        {
            "instance": NotifyVonage,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
    # Nexmo Backwards Support
    (
        "nexmo://",
        {
            # No API Key specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "nexmo://:@/",
        {
            # invalid Auth key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "nexmo://AC{}@12345678".format("a" * 8),
        {
            # Just a key provided
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "nexmo://AC{}:{}@{}".format("a" * 8, "b" * 16, "3" * 9),
        {
            # key and secret provided and from but invalid from no
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "nexmo://AC{}:{}@{}/?ttl=0".format("b" * 8, "c" * 16, "3" * 11),
        {
            # Invalid ttl defined
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "nexmo://AC{}:{}@{}".format("d" * 8, "e" * 16, "a" * 11),
        {
            # Invalid source number
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "nexmo://AC{}:{}@{}/123/{}/abcd/".format(
            "f" * 8, "g" * 16, "3" * 11, "9" * 15
        ),
        {
            # valid everything but target numbers
            "instance": NotifyVonage,
            # Every target is refused, so there is nobody to notify
            "notify_response": False,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "vonage://A...f:****@",
        },
    ),
    (
        "nexmo://AC{}:{}@{}".format("h" * 8, "i" * 16, "5" * 11),
        {
            # using phone no with no target - we text ourselves in
            # this case
            "instance": NotifyVonage,
        },
    ),
    (
        "nexmo://_?key=AC{}&secret={}&from={}".format(
            "a" * 8, "b" * 16, "5" * 11
        ),
        {
            # use get args to acomplish the same thing
            "instance": NotifyVonage,
        },
    ),
    (
        "nexmo://_?key=AC{}&secret={}&source={}".format(
            "a" * 8, "b" * 16, "5" * 11
        ),
        {
            # use get args to acomplish the same thing (use source instead of
            # from)
            "instance": NotifyVonage,
        },
    ),
    (
        "nexmo://_?key=AC{}&secret={}&from={}&to={}".format(
            "a" * 8, "b" * 16, "5" * 11, "7" * 13
        ),
        {
            # use to=
            "instance": NotifyVonage,
        },
    ),
    (
        "nexmo://AC{}:{}@{}".format("a" * 8, "b" * 16, "6" * 11),
        {
            "instance": NotifyVonage,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "nexmo://AC{}:{}@{}".format("a" * 8, "b" * 16, "6" * 11),
        {
            "instance": NotifyVonage,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_vonage_urls():
    """NotifyVonage() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_vonage_edge_cases(mock_post):
    """NotifyVonage() Edge Cases."""

    # Prepare our response
    response = requests.Request()
    response.status_code = requests.codes.ok

    # Prepare Mock
    mock_post.return_value = response

    # Initialize some generic (but valid) tokens
    apikey = "AC{}".format("b" * 8)
    secret = "{}".format("b" * 16)
    source = "+1 (555) 123-3456"

    # No apikey specified
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyVonage(apikey=None, secret=secret, source=source)

    with pytest.raises(AppriseImproperlyConfigured):
        NotifyVonage(apikey="  ", secret=secret, source=source)

    # No secret specified
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyVonage(apikey=apikey, secret=None, source=source)

    with pytest.raises(AppriseImproperlyConfigured):
        NotifyVonage(apikey=apikey, secret="  ", source=source)

    # a error response
    response.status_code = 400
    response.content = dumps(
        {
            "code": 21211,
            "message": "The 'To' number +1234567 is not a valid phone number.",
        }
    )
    mock_post.return_value = response

    # Initialize our object
    obj = NotifyVonage(apikey=apikey, secret=secret, source=source)

    # We will fail with the above error code
    assert bool(obj.notify("title", "body", "info")) is False


@mock.patch("requests.post")
def test_plugin_vonage_invalid_recipients_kept(mock_post):
    """Refused phone numbers never fall back to messaging ourselves."""

    # Prepare our response
    response = requests.Request()
    response.status_code = requests.codes.ok
    mock_post.return_value = response

    # Shared (but valid) credentials for every object below
    kwargs = {
        "apikey": "AC" + "a" * 8,
        "secret": "b" * 16,
        "source": "15551232000",
    }

    # No phone numbers given, so we message ourselves
    obj = NotifyVonage(targets=None, **kwargs)
    assert obj.notify("body") is True
    assert mock_post.call_count == 1
    assert mock_post.call_args[1]["data"]["to"] == "15551232000"

    # Only separators given is the same as giving no phone numbers
    mock_post.reset_mock()
    obj = NotifyVonage(targets=";, ,", **kwargs)
    obj = Apprise.instantiate(obj.url())
    assert obj.notify("body") is True
    assert mock_post.call_count == 1
    assert mock_post.call_args[1]["data"]["to"] == "15551232000"

    # Every phone number refused leaves nobody to notify
    mock_post.reset_mock()
    obj = NotifyVonage(targets=["abcd", "123"], **kwargs)
    assert obj.notify("body") is False

    # Loading our URL again still leaves nobody to notify
    obj = Apprise.instantiate(obj.url())
    assert obj.notify("body") is False
    assert mock_post.call_count == 0


# Vonage answers a refused message with HTTP 200 as well; the outcome is held
# in the status of each message, and only "0" means it was accepted
VONAGE_ACCEPTED = {"to": "15551232001", "message-id": "abc", "status": "0"}
VONAGE_NO_CREDIT = {"status": "9", "error-text": "Quota Exceeded - rejected"}


def _vonage_response(*messages):
    """Prepare the HTTP 200 response Vonage gives for these messages."""
    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = dumps(
        {"message-count": str(len(messages)), "messages": messages}
    ).encode("utf-8")
    return response


@pytest.mark.parametrize(
    "messages",
    [
        # Our account is out of credit
        (VONAGE_NO_CREDIT,),
        # The status is documented as a string, but accept a number too
        ({"status": 4, "error-text": "Bad Credentials"},),
        # There is not always a reason given
        ({"status": "5"},),
        # A long message is sent in parts; the last one was refused
        (VONAGE_ACCEPTED, {"status": "1", "error-text": "Throttled"}),
        # ... or the first one was
        ({"status": "1", "error-text": "Throttled"}, VONAGE_ACCEPTED),
    ],
)
@mock.patch("requests.post")
def test_plugin_vonage_refused(mock_post, messages):
    """A message refused with an HTTP 200 is a failure."""

    mock_post.return_value = _vonage_response(*messages)

    aobj = Apprise()
    assert aobj.add(f"vonage://AC{'a' * 8}:{'b' * 16}@15551232000/15551232001")
    assert bool(aobj.notify(title="Backup failed", body="disk full")) is False
    assert mock_post.call_count == 1


@pytest.mark.parametrize(
    "content",
    [
        # A message sent in one part, and one sent in two
        dumps({"message-count": "1", "messages": [VONAGE_ACCEPTED]}),
        dumps({"message-count": "2", "messages": [VONAGE_ACCEPTED] * 2}),
        dumps({"messages": [{"status": 0}]}),
        # Nothing to read a refusal from; the HTTP status is all we have
        None,
        "",
        "{",
        "<html>OK</html>",
        "null",
        "[]",
        "{}",
        dumps({"messages": None}),
        dumps({"messages": {"status": "9"}}),
        dumps({"messages": []}),
        dumps({"messages": [None, "9", {}]}),
        # Nested too deeply to be read
        pytest.param("[" * 200000, id="deep"),
    ],
)
@mock.patch("requests.post")
def test_plugin_vonage_accepted(mock_post, content):
    """An HTTP 200 without a refused message is a success."""

    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = content
    mock_post.return_value = response

    aobj = Apprise()
    assert aobj.add(f"vonage://AC{'a' * 8}:{'b' * 16}@15551232000/15551232001")
    assert bool(aobj.notify("body")) is True
    assert mock_post.call_count == 1


@mock.patch("requests.post")
def test_plugin_vonage_refused_target(mock_post):
    """A refused target is retried; those that accepted are left alone."""

    called = []

    def post(*args, **kwargs):
        # The payload is reused between targets; note each number as we go
        target = kwargs["data"]["to"]
        called.append(target)
        # Our second target is refused the first time only
        refused = target == "15551232002" and called.count(target) == 1
        return _vonage_response(
            VONAGE_NO_CREDIT if refused else VONAGE_ACCEPTED
        )

    mock_post.side_effect = post

    targets = ["15551232001", "15551232002", "15551232003"]
    url = f"vonage://AC{'a' * 8}:{'b' * 16}@15551232000/{'/'.join(targets)}"

    # Without a retry, the remaining targets are still notified
    aobj = Apprise()
    assert aobj.add(url)
    assert bool(aobj.notify("body")) is False
    assert called == targets

    # With one, only the refused target is notified again
    called.clear()
    aobj = Apprise()
    assert aobj.add(f"{url}?retry=1&wait=0")
    assert bool(aobj.notify("body")) is True
    assert called == [*targets, "15551232002"]


@pytest.mark.parametrize(
    "status, expected",
    [
        # A documented code is explained
        ("9", "The account does not have enough credit, error=9."),
        # A code we do not know is still shown
        ("99", "Unknown reason, error=99."),
        # Anything else is not repeated
        ("private", "Unknown reason, error=None."),
        (["private"], "Unknown reason, error=None."),
        (float("inf"), "Unknown reason, error=None."),
    ],
)
@mock.patch("requests.post")
def test_plugin_vonage_refused_warning(mock_post, status, expected):
    """The warning explains the refusal without repeating Vonage's text."""

    mock_post.return_value = _vonage_response(
        {"status": status, "error-text": "private"}
    )

    obj = Apprise.instantiate(
        f"vonage://AC{'a' * 8}:{'b' * 16}@15551232000/15551232001"
    )
    with mock.patch.object(obj.logger, "warning") as warning:
        assert obj.send("body") is False

    # Build the text the way the logger would
    assert warning.call_count == 1
    template, *args = warning.call_args[0]
    message = template % tuple(args)
    assert message.endswith(expected)
    assert "private" not in message
