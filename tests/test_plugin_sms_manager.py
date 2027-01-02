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
import logging
from unittest import mock

from helpers import AppriseURLTester
import requests

from apprise import Apprise, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.smsmanager import NotifySMSManager

logging.disable(logging.CRITICAL)

# Our Testing URLs
apprise_url_tests = (
    (
        "smsmgr://",
        {
            # Instantiated but no auth, so no otification can happen
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "smsmgr://:@/",
        {
            # invalid auth
            "instance": AppriseImproperlyConfigured
        },
    ),
    (
        "smsmgr://{}@{}".format("b" * 10, "3" * 5),
        {
            # invalid nubmer provided
            "instance": NotifySMSManager,
            # Expected notify() response because we have no one to notify
            "notify_response": False,
        },
    ),
    (
        "smsmgr://{}@123/{}/abcd/+{}".format("z" * 10, "3" * 11, "4" * 11),
        {
            # includes a few invalid bits of info
            "instance": NotifySMSManager,
            "privacy_url": "smsmgr://z...z@33333333333/+44444444444",
        },
    ),
    (
        "smsmgr://{}@{}?batch=y".format("b" * 5, "4" * 11),
        {
            "instance": NotifySMSManager,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "smsmgr://b...b@44444444444",
        },
    ),
    # Test gateway group
    (
        "smsmgr://{}@{}?gateway=low".format("a" * 10, "1" * 11),
        {
            "instance": NotifySMSManager,
        },
    ),
    (
        "smsmgr://{}@{}?gateway=invalid".format("a" * 10, "1" * 11),
        {
            # invalid gatewwway
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "smsmgr://{}?key={}&from=user".format("1" * 11, "a" * 10),
        {
            # use get args to acomplish the same thing
            "instance": NotifySMSManager,
        },
    ),
    (
        "smsmgr://_?to={},{}&key={}&sender={}".format(
            "1" * 11, "2" * 11, "b" * 10, "5" * 13
        ),
        {
            # use get args to acomplish the same thing
            "instance": NotifySMSManager,
        },
    ),
    (
        "smsmgr://{}@{}".format("a" * 10, "1" * 11),
        {
            "instance": NotifySMSManager,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "smsmgr://{}@{}".format("a" * 10, "1" * 11),
        {
            "instance": NotifySMSManager,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_smsmgr_urls():
    """NotifyTemplate() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_smsmgr_url_from():
    """NotifySMSManager() url() writes the sender back as from=."""

    obj = Apprise.instantiate(
        "smsmgr://{}?key={}&sender=user".format("1" * 11, "a" * 10)
    )
    assert isinstance(obj, NotifySMSManager)

    # sender= is an alias, so url() writes the value back as from=
    url = obj.url()
    assert "from=user" in url
    assert "sender=" not in url

    # Reloading our URL keeps the sender
    obj2 = Apprise.instantiate(url)
    assert isinstance(obj2, NotifySMSManager)
    assert obj2.sender == "user"
    assert obj2.url() == url


@mock.patch("requests.get")
def test_plugin_smsmgr_edge_cases(mock_get):
    """NotifySMSManager() Edge Cases."""

    # Initialize some generic (but valid) tokens
    apikey = "my-api-key"
    targets = [
        "+1(555) 123-1234",
        "1555 5555555",
        # A garbage entry
        "12",
        # NOw a valid one because a group was implicit
        "@12",
    ]

    # Prepare our response
    response = requests.Request()
    response.status_code = requests.codes.ok
    response.text = "OK|932125742|15551231234"

    # Prepare Mock
    mock_get.return_value = response

    # Instantiate our object
    obj = Apprise.instantiate(
        "smsmgr://{}@{}?batch=n".format(apikey, "/".join(targets))
    )

    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # We know there are 2 (valid) targets
    assert len(obj) == 2

    # Test our call count
    assert mock_get.call_count == 2

    # Test
    details = mock_get.call_args_list[0]
    payload = details[1]["params"]
    assert payload["apikey"] == apikey
    assert payload["gateway"] == "high"
    assert payload["number"] == "+15551231234"
    assert payload["message"] == "title\r\nbody"

    details = mock_get.call_args_list[1]
    payload = details[1]["params"]
    assert payload["apikey"] == apikey
    assert payload["gateway"] == "high"
    assert payload["number"] == "15555555555"
    assert payload["message"] == "title\r\nbody"

    # Verify our URL looks good
    assert obj.url().startswith(
        "smsmgr://{}@{}".format(
            apikey, "/".join(["+15551231234", "15555555555"])
        )
    )

    assert "batch=no" in obj.url()

    # Reset our mock object
    mock_get.reset_mock()

    # With our batch in place, our calculations are different
    obj = Apprise.instantiate(
        "smsmgr://{}@{}?batch=y".format(apikey, "/".join(targets))
    )

    # 2 phones were loaded but counted as 1 due to batch flag
    assert len(obj) == 1

    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # Test our call count (batched into 1)
    assert mock_get.call_count == 1

    details = mock_get.call_args_list[0]
    payload = details[1]["params"]
    assert payload["apikey"] == apikey
    assert payload["gateway"] == "high"
    assert payload["number"] == "+15551231234;15555555555"
    assert payload["message"] == "title\r\nbody"


@mock.patch("requests.get")
def test_plugin_smsmgr_refused_message(mock_request):
    """NotifySMSManager() reports a message that SMS Manager refused."""

    response = mock.Mock()
    response.status_code = requests.codes.ok
    mock_request.return_value = response

    instance = Apprise.instantiate("smsmgr://{}@15551231234".format("a" * 23))
    assert isinstance(instance, NotifySMSManager)

    # SMS Manager answers HTTP 200 even when it refuses a message
    for content in (
        "ERROR|102",
        "ERROR|103|The username or password you entered is incorrect\n",
    ):
        response.content = content.encode()
        response.text = content
        assert instance.send(body="body") is False

    # An accepted message, or a reply we can't read, still counts as sent
    for content in (
        "OK|932125742|15551231234",
        "",
        "unknown",
        "[]",
    ):
        response.content = content.encode()
        response.text = content
        assert instance.send(body="body") is True

    # A refused target does not stop the ones after it
    instance = Apprise.instantiate(
        "smsmgr://{}@15551231234/15551231235".format("a" * 23)
    )
    mock_request.reset_mock()
    mock_request.side_effect = (
        mock.Mock(status_code=200, content=b"ERROR|102", text="ERROR|102"),
        mock.Mock(status_code=200, text="OK|932125742|15551231235"),
    )
    assert instance.send(body="body") is False
    assert mock_request.call_count == 2


@mock.patch("requests.get")
def test_plugin_smsmgr_refused_batch(mock_get):
    """NotifySMSManager() never sends twice to an accepted number."""

    def send(*replies):
        """Send to three numbers, and return the numbers of each request."""
        mock_get.reset_mock()
        mock_get.side_effect = [
            mock.Mock(status_code=200, content=r.encode(), text=r)
            for r in replies
        ]
        aobj = Apprise()
        assert aobj.add(
            "smsmgr://{}@+15551231234/777123456/15551231236"
            "?batch=yes&retry=2&wait=0".format("a" * 23)
        )
        result = bool(aobj.notify(body="body"))
        return result, [
            call[1]["params"]["number"] for call in mock_get.call_args_list
        ]

    everyone = "+15551231234;777123456;15551231236"

    # Only the refused number is tried again.  The reply names the others,
    # in any order; 420 is added to a number of 9 digits.
    mixed = "OK|2|420777123456\nERROR|201\nOK|1|15551231234\n"
    assert send(mixed, "ERROR|201", "OK|3|15551231236") == (
        True,
        [everyone, "15551231236", "15551231236"],
    )
    assert send(mixed, "ERROR|201", "ERROR|201|text") == (
        False,
        [everyone, "15551231236", "15551231236"],
    )

    # Nothing was accepted
    assert send("ERROR|103|text", "ERROR|103|text", "ERROR|") == (
        False,
        [everyone] * 3,
    )

    # We can't tell which numbers were accepted, so nothing is sent again
    for reply in (
        # a number we did not send to
        "OK|1|15551231234\nOK|2|15551239999\nERROR|201",
        # a number in another format
        "OK|1|0015551231234\nOK|2|420777123456\nERROR|201",
        # not a line for each number
        "OK|1|15551231234\nERROR|201",
        # a line we can't read
        "OK|1|15551231234\nunknown\nERROR|201",
    ):
        assert send(reply) == (True, [everyone])


@mock.patch("requests.get")
def test_plugin_smsmgr_refused_warning(mock_get, caplog):
    """NotifySMSManager() only shows a number in its warning."""
    mock_get.return_value = mock.Mock(
        status_code=200, content=b"ERROR|103|SECRET", text="ERROR|103|SECRET"
    )
    instance = Apprise.instantiate("smsmgr://{}@15551231234".format("a" * 23))

    # Our other tests run with logging turned off
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.WARNING, logger="apprise"):
            assert instance.send(body="body") is False

    finally:
        logging.disable(logging.CRITICAL)

    assert "refused the notification to 15551231234: error=103." in caplog.text

    # The reply itself is not repeated
    assert "SECRET" not in caplog.text
