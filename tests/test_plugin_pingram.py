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

from apprise import Apprise, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.pingram import NotifyPingram

logging.disable(logging.CRITICAL)

PINGRAM_GOOD_RESPONSE = dumps({"trackingId": "abc123"})

PINGRAM_BAD_RESPONSE = "{"

# Our Testing URLs
apprise_url_tests = (
    (
        "pingram://",
        {
            # No API Key at all
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pingram://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pingram://abcd",
        {
            # Doesn't match the pingram_(sk|pk)_ prefix
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pingram://pingram_sk_key/+15551235553/?mode=invalid",
        {
            # Invalid mode
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pingram://pingram_sk_key/+15551235553/?region=invalid",
        {
            # Invalid region
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pingram://pingram_sk_key/+15551235553/?type=*(",
        {
            # Invalid type
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pingram://pingram_sk_key/+15551235553/?channels=bad",
        {
            # Invalid channel
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "pingram://pingram_sk_abc123/g@rb@ge/+15551235553/",
        {
            # g@rb@ge entry ignored (invalid target, dropped with a
            # warning, preserved for round-trip only)
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_abc123/g@rb@ge/",
        {
            # Only an invalid target specified; nothing to notify
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
            "notify_response": False,
        },
    ),
    (
        "pingram://pingram_sk_abc123/user1@example.com/user2@example.com",
        {
            # Two emails back to back with no id between them each
            # become their own recipient
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_abc123/+15551235553",
        {
            # A bare phone number with no id is valid
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_pk_abc123/user@example.ca",
        {
            # A bare email with no id is valid; public key prefix works
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_aaaa.bbbb.cccc/+15551235553",
        {
            # Newer keys embed a JWT after the prefix, so the key itself
            # contains periods
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_pk_aaaa.bbbb.cccc-dd_ee/user@example.ca",
        {
            # JWTs are base64url encoded, so - and _ show up alongside the
            # period delimiters
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_abc123/+15551235553/+15551235554",
        {
            # Multiple id-less phone numbers become separate targets
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_abc123/id/+15551235553",
        {
            # An id can still optionally be supplied
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_abc123/id/id2/user1@example.com",
        {
            # two ids in a row; first is dropped in favor of the second
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        (
            "pingram://type@pingram_sk_abc123/id10/user2@example.com/"
            "id5/+15551235555/id8/+15551235534"
            "?reply=Chris<chris@example.com>"
        ),
        {
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        (
            "pingram://type@pingram_sk_abc123/abc1/user1@example.com/"
            "id5/+15551235555/?from=Chris&reply=Christopher"
        ),
        {
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        (
            "pingram://type@pingram_sk_abc123/user3@example.com/"
            "?from=joe@example.ca&reply=user@abc.com"
        ),
        {
            # Set from/source
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        (
            "pingram://type@pingram_sk_abc123/user4@example.com/"
            "?from=joe@example.ca&bcc=user1@yahoo.ca&cc=user2@yahoo.ca"
        ),
        {
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "pingram://type@p...3/",
        },
    ),
    (
        "pingram://?apikey=pingram_sk_abc123&to=id,user5@example.com"
        "&type=typec",
        {
            # use just kwargs
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
            "privacy_url": "pingram://typec@p...3/",
        },
    ),
    (
        "pingram://pingram_sk_abc123?to=id,user5@example.com&type=typeb",
        {
            # apikey is pulled from the host
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
            "privacy_url": "pingram://typeb@p...3/",
        },
    ),
    (
        "pingram://?apikey=pingram_sk_abc123&type=test-type&region=eu",
        {
            # No targets specified
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
            "notify_response": False,
        },
    ),
    (
        "pingram://?apikey=pingram_sk_abc123&to=id,user5@example.com"
        "&type=typec",
        {
            # bad response
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_BAD_RESPONSE,
            "notify_response": False,
        },
    ),
    (
        "pingram://pingram_sk_abc123/id/user6@example.ca?bcc=invalid",
        {
            # A good email with a bad Blind Carbon Copy
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_abc123/id/user8@example.ca?cc=l2g@nuxref.com",
        {
            # A good email with Carbon Copy
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_abc123/id/user8@example.ca"
        "?channels=email,sms,slack,mobile_push,web_push,inapp,call",
        {
            # All channels forced at once
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_abc123/id/user9@example.ca"
        "?cc=Chris<l2g@nuxref.com>",
        {
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_abc123/id/user10@example.ca?cc=invalid",
        {
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_abc123/id/user11@example.ca?to=invalid",
        {
            # an invalid to email
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_abc123/id1/user12@example.ca"
        "?to=id,Chris<chris2@example.com>",
        {
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_abc123/id2/user13@example.ca/"
        "id/kris@example.com/id/chris2@example.com/id/+15552341234"
        "?:token=value",
        {
            # Several targets to notify
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_abc123/id/user14@example.ca"
        "?bcc=Chris<chris14@example.com>",
        {
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_abc123/id/user@example.ca"
        "?:sub=value&:sub2=value2",
        {
            # A good email with template substitutions
            "instance": NotifyPingram,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
            "privacy_url": "pingram://p...3/",
        },
    ),
    (
        "pingram://pingram_sk_abc123/id/user@example.ca",
        {
            "instance": NotifyPingram,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_abc123/id/user@example.ca",
        {
            "instance": NotifyPingram,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
    (
        "pingram://pingram_sk_abc123/id/user@example.ca",
        {
            "instance": NotifyPingram,
            # Throws connection and transfer exceptions when this
            # flag is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
            "requests_response_text": PINGRAM_GOOD_RESPONSE,
        },
    ),
)


def test_plugin_pingram_urls():
    """NotifyPingram() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_pingram_url_from_round_trip():
    """NotifyPingram() url() keeps the from= sender address."""

    # No from= given; nothing is written
    obj = Apprise.instantiate("pingram://pingram_sk_abc123/id5/")
    assert isinstance(obj, NotifyPingram)
    assert obj.from_addr is None
    assert "from=" not in obj.url()

    # A bare address (no name) is written back as the address
    obj = Apprise.instantiate(
        "pingram://pingram_sk_abc123/id5/?from=joe@example.ca"
    )
    assert isinstance(obj, NotifyPingram)
    assert obj.from_addr == "joe@example.ca"
    assert "from=joe%40example.ca" in obj.url()
    reloaded = Apprise.instantiate(obj.url())
    assert isinstance(reloaded, NotifyPingram)
    assert reloaded.from_addr == obj.from_addr
    assert reloaded.names[reloaded.from_addr] == obj.names[obj.from_addr]

    # A named address keeps both the name and the address
    for sender in ("Chris<chris@example.eu>", "Chris Caron<chris@example.eu>"):
        obj = Apprise.instantiate(
            f"pingram://pingram_sk_abc123/id5/?from={sender}"
        )
        assert isinstance(obj, NotifyPingram)
        assert obj.from_addr == "chris@example.eu"
        reloaded = Apprise.instantiate(obj.url())
        assert isinstance(reloaded, NotifyPingram)
        assert reloaded.from_addr == obj.from_addr
        assert reloaded.names[reloaded.from_addr] == obj.names[obj.from_addr]


@mock.patch("requests.post")
def test_plugin_pingram_from_name_only(mock_post):
    """NotifyPingram() from= can be a name without an address."""
    mock_post.return_value = mock.Mock(
        status_code=200, content=PINGRAM_GOOD_RESPONSE
    )

    # Straight to an email address
    obj = Apprise.instantiate(
        "pingram://pingram_sk_abc123/user@example.ca/?from=Chris%20Caron"
    )
    assert obj.notify(title="title", body="body")
    payload = loads(mock_post.call_args.kwargs["data"])
    assert payload["fromName"] == "Chris Caron"
    assert "fromAddress" not in payload

    # The URL round trips
    assert "from=Chris%20Caron" in obj.url()
    reloaded = Apprise.instantiate(obj.url())
    assert reloaded.from_addr == obj.from_addr
    assert reloaded.names == obj.names

    # The other endpoint has the sender in two places
    obj = Apprise.instantiate(
        "pingram://pingram_sk_abc123/id5/user@example.ca/?from=Chris"
        "&channels=email&mode=message"
    )
    assert obj.notify(title="title", body="body")
    payload = loads(mock_post.call_args.kwargs["data"])
    assert payload["options"]["email"] == {"fromName": "Chris"}
    assert payload["email"]["senderName"] == "Chris"
    assert "senderEmail" not in payload["email"]

    # Nothing to use in from=
    obj = NotifyPingram(
        apikey="pingram_sk_abc123", targets="user@example.ca", from_addr=" , "
    )
    assert obj.from_addr is None
    assert "from=" not in obj.url()


@mock.patch("requests.post")
def test_plugin_pingram_template_sms_payloads(mock_post):
    """NotifyPingram() Testing Template SMS Payloads."""

    okay_response = requests.Request()
    okay_response.status_code = requests.codes.ok
    okay_response.content = PINGRAM_GOOD_RESPONSE

    # Assign our mock object our return value
    mock_post.return_value = okay_response

    # Details
    apikey = "pingram_sk_my_key"
    message_type = "apprise-post"
    targets = "userid/+1-555-123-4567"

    obj = Apprise.instantiate(
        f"pingram://{message_type}@{apikey}/{targets}?mode=template"
    )
    assert isinstance(obj, NotifyPingram)
    assert isinstance(obj.url(), str)

    # No calls made yet
    assert mock_post.call_count == 0

    # Send our notification
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # delivery of message
    assert mock_post.call_count == 1
    assert mock_post.call_args_list[0][0][0] == "https://api.pingram.io/send"

    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload == {
        "type": "apprise-post",
        "to": {
            "id": "userid",
            "number": "+15551234567",
        },
        "parameters": {
            "appBody": "body",
            "appTitle": "title",
            "appType": "info",
            "appId": "Apprise",
            "appDescription": "Apprise Notifications",
            "appColor": "#3AA3E3",
            "appImageUrl": (
                "https://github.com/caronc/apprise/raw/master/apprise"
                "/assets/themes/default/apprise-info-72x72.png"
            ),
            "appUrl": "https://github.com/caronc/apprise",
        },
    }
    headers = mock_post.call_args_list[0][1]["headers"]
    assert headers == {
        "User-Agent": "Apprise",
        "Content-Type": "application/json",
        "Authorization": f"Bearer {apikey}",
    }

    # Reset our mock object
    mock_post.reset_mock()


@mock.patch("requests.post")
def test_plugin_pingram_template_email_payloads(mock_post):
    """NotifyPingram() Testing Template Email Payloads."""

    okay_response = requests.Request()
    okay_response.status_code = requests.codes.ok
    okay_response.content = PINGRAM_GOOD_RESPONSE

    # Assign our mock object our return value
    mock_post.return_value = okay_response

    # Details
    apikey = "pingram_sk_my_key_abc"
    message_type = "apprise-post"
    targets = "userid/test@example.ca"

    obj = Apprise.instantiate(
        f"pingram://{message_type}@{apikey}/{targets}"
        f"?from=Chris<chris@example.eu>&bcc=joe@hidden.com&"
        f"cc=jason@hidden.com&:customToken=customValue&mode=template"
    )
    assert isinstance(obj, NotifyPingram)
    assert isinstance(obj.url(), str)

    # No calls made yet
    assert mock_post.call_count == 0

    # Send our notification
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # delivery of message
    assert mock_post.call_count == 1
    assert mock_post.call_args_list[0][0][0] == "https://api.pingram.io/send"

    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload == {
        "type": "apprise-post",
        "to": {
            "id": "userid",
            "email": "test@example.ca",
        },
        "options": {
            "email": {
                "fromAddress": "chris@example.eu",
                "fromName": "Chris",
                "ccAddresses": ["jason@hidden.com"],
                "bccAddresses": ["joe@hidden.com"],
            }
        },
        "parameters": {
            "customToken": "customValue",
            "appBody": "body",
            "appTitle": "title",
            "appType": "info",
            "appId": "Apprise",
            "appDescription": "Apprise Notifications",
            "appColor": "#3AA3E3",
            "appImageUrl": (
                "https://github.com/caronc/apprise/raw/master/apprise/"
                "assets/themes/default/apprise-info-72x72.png"
            ),
            "appUrl": "https://github.com/caronc/apprise",
        },
    }
    headers = mock_post.call_args_list[0][1]["headers"]
    assert headers == {
        "User-Agent": "Apprise",
        "Content-Type": "application/json",
        "Authorization": f"Bearer {apikey}",
    }

    # Reset our mock object
    mock_post.reset_mock()


@mock.patch("requests.post")
def test_plugin_pingram_message_payloads(mock_post):
    """NotifyPingram() Testing Message Payloads."""

    okay_response = requests.Request()
    okay_response.status_code = requests.codes.ok
    okay_response.content = PINGRAM_GOOD_RESPONSE

    # Assign our mock object our return value
    mock_post.return_value = okay_response

    # Details
    apikey = "pingram_sk_my_key_abc"
    message_type = "apprise-post"
    targets = "userid/test@example.ca/+15551239876"

    obj = Apprise.instantiate(
        f"pingram://{message_type}@{apikey}/{targets}"
        f"?from=Chris<chris@example.eu>&bcc=joe@hidden.com"
        f"&mode=message"
    )
    assert isinstance(obj, NotifyPingram)
    assert isinstance(obj.url(), str)

    # Send our notification
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # delivery of message
    assert mock_post.call_count == 1
    assert mock_post.call_args_list[0][0][0] == "https://api.pingram.io/send"

    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload == {
        "type": "apprise-post",
        "to": {
            "id": "userid",
            "email": "test@example.ca",
            "number": "+15551239876",
        },
        "email": {
            "subject": "title",
            "html": "body",
            "senderName": "Chris",
            "senderEmail": "chris@example.eu",
        },
        "options": {
            "email": {
                "fromAddress": "chris@example.eu",
                "fromName": "Chris",
                "bccAddresses": ["joe@hidden.com"],
            },
        },
    }
    headers = mock_post.call_args_list[0][1]["headers"]
    assert headers == {
        "User-Agent": "Apprise",
        "Content-Type": "application/json",
        "Authorization": f"Bearer {apikey}",
    }

    # Reset our mock object
    mock_post.reset_mock()

    # Reversing the sms with email causes auto-detection channel to
    # be sms instead of email
    targets = "userid/+15551239876/test@example.ca"

    obj = Apprise.instantiate(
        f"pingram://{apikey}/{targets}"
        f"?from=Chris<chris@example.eu>&bcc=joe@hidden.com"
    )
    assert isinstance(obj, NotifyPingram)
    assert isinstance(obj.url(), str)

    # Send our notification
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # delivery of message
    assert mock_post.call_count == 1
    assert mock_post.call_args_list[0][0][0] == "https://api.pingram.io/send"

    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload == {
        "type": "apprise",
        "to": {
            "id": "userid",
            "number": "+15551239876",
            "email": "test@example.ca",
        },
        "sms": {"message": "title\nbody"},
        "options": {
            "email": {
                "fromAddress": "chris@example.eu",
                "fromName": "Chris",
                "bccAddresses": ["joe@hidden.com"],
            },
        },
    }

    headers = mock_post.call_args_list[0][1]["headers"]
    assert headers == {
        "User-Agent": "Apprise",
        "Content-Type": "application/json",
        "Authorization": f"Bearer {apikey}",
    }

    # Reset our mock object
    mock_post.reset_mock()

    # Experiment with fixed channels (including the call/TTS channel)
    obj = Apprise.instantiate(
        f"pingram://{message_type}@{apikey}/{targets}"
        f"?from=Chris<chris@example.eu>&bcc=joe@hidden.com"
        f"&mode=message&channels=sms,slack,call"
    )
    assert isinstance(obj, NotifyPingram)
    assert isinstance(obj.url(), str)

    # Send our notification
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # delivery of message
    assert mock_post.call_count == 1
    assert mock_post.call_args_list[0][0][0] == "https://api.pingram.io/send"

    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload == {
        "type": "apprise-post",
        "to": {
            "id": "userid",
            "email": "test@example.ca",
            "number": "+15551239876",
        },
        "slack": {"text": "title\nbody"},
        "sms": {"message": "title\nbody"},
        "call": {"message": "title\nbody"},
        "options": {
            "email": {
                "fromAddress": "chris@example.eu",
                "fromName": "Chris",
                "bccAddresses": ["joe@hidden.com"],
            },
        },
    }

    headers = mock_post.call_args_list[0][1]["headers"]
    assert headers == {
        "User-Agent": "Apprise",
        "Content-Type": "application/json",
        "Authorization": f"Bearer {apikey}",
    }


@mock.patch("requests.post")
def test_plugin_pingram_targets(mock_post):
    """NotifyPingram() Testing Target Parsing."""

    okay_response = requests.Request()
    okay_response.status_code = requests.codes.ok
    okay_response.content = PINGRAM_GOOD_RESPONSE

    # Assign our mock object our return value
    mock_post.return_value = okay_response

    apikey = "pingram_sk_abc123"

    # A bare phone number with no id is valid
    obj = Apprise.instantiate(f"pingram://{apikey}/+15551234567")
    assert isinstance(obj, NotifyPingram)
    assert isinstance(obj.url(), str)

    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    assert mock_post.call_count == 1
    assert mock_post.call_args_list[0][0][0] == "https://api.pingram.io/send"

    # No "id" present since none was supplied in the URL
    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload == {
        "type": "apprise",
        "to": {
            "number": "+15551234567",
        },
        "sms": {"message": "title\nbody"},
    }

    headers = mock_post.call_args_list[0][1]["headers"]
    assert headers == {
        "User-Agent": "Apprise",
        "Content-Type": "application/json",
        "Authorization": f"Bearer {apikey}",
    }

    mock_post.reset_mock()

    # Multiple id-less phone targets each become their own recipient
    obj = Apprise.instantiate(f"pingram://{apikey}/+15551234567/+15551234568")
    assert isinstance(obj, NotifyPingram)
    assert len(obj.targets) == 2

    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )
    assert mock_post.call_count == 2

    # The leading + is kept for every number, not only the first
    expected = [{"number": "+15551234567"}, {"number": "+15551234568"}]
    assert [
        loads(call[1]["data"])["to"] for call in mock_post.call_args_list
    ] == expected
    assert Apprise.instantiate(obj.url()).targets == expected

    # A number without a leading + is still sent as it was entered
    obj = Apprise.instantiate(f"pingram://{apikey}/+15551234567/15551234568")
    assert obj.targets == [
        {"number": "+15551234567"},
        {"number": "15551234568"},
    ]

    mock_post.reset_mock()

    # Region support carries over to the Pingram endpoints too
    obj = Apprise.instantiate(f"pingram://{apikey}/+15551234567?region=eu")
    assert isinstance(obj, NotifyPingram)
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )
    assert mock_post.call_count == 1
    assert (
        mock_post.call_args_list[0][0][0] == "https://api.eu.pingram.io/send"
    )

    mock_post.reset_mock()

    # An id can still optionally be supplied alongside the number
    obj = Apprise.instantiate(f"pingram://{apikey}/myid/+15551234567")
    assert isinstance(obj, NotifyPingram)
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )
    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["to"] == {"id": "myid", "number": "+15551234567"}


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        # An id given after the second number
        (
            "+15551234567/+15551234568/@user2",
            [
                {"number": "+15551234567"},
                {"number": "+15551234568", "id": "user2"},
            ],
        ),
        # A number given after the second email
        (
            "a@example.com/b@example.com/+15551234568",
            [
                {"email": "a@example.com"},
                {"email": "b@example.com", "number": "+15551234568"},
            ],
        ),
        # Ids given ahead of their number and email
        (
            "@user1/+15551234567/@user2/b@example.com",
            [
                {"id": "user1", "number": "+15551234567"},
                {"id": "user2", "email": "b@example.com"},
            ],
        ),
    ],
)
def test_plugin_pingram_target_pairing(path, expected):
    """NotifyPingram() url() keeps each recipient's details together."""
    obj = Apprise.instantiate(f"pingram://pingram_sk_abc123/{path}")
    assert obj.targets == expected

    # Loading the generated URL gives the very same recipients
    assert Apprise.instantiate(obj.url()).targets == expected


@mock.patch("requests.post")
def test_plugin_pingram_invalid_targets_kept(mock_post):
    """NotifyPingram() url() keeps the targets that were refused."""
    apikey = "pingram_sk_abc123"

    # Refused targets are written back after the valid ones
    obj = Apprise.instantiate(f"pingram://{apikey}/+123/+15551234567/!!")
    assert obj.targets == [{"number": "+15551234567"}]
    assert "/+15551234567/+123/!!/?" in obj.url()

    # They are refused again when the URL is loaded
    obj2 = Apprise.instantiate(obj.url())
    assert obj2.targets == obj.targets
    assert obj2.url() == obj.url()

    # With nobody left to notify, the send fails without a request
    obj = Apprise.instantiate(f"pingram://{apikey}/+123")
    assert obj.targets == []
    assert "/+123/?" in obj.url()
    assert obj.notify(body="body") is False
    assert mock_post.call_count == 0


def test_plugin_pingram_edge_cases():
    """NotifyPingram() Edge Cases."""

    # An API key is required.
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyPingram(apikey=None, targets=["+15551239876"])

    # An API key with the wrong prefix is invalid.
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyPingram(apikey="not-a-pingram-key", targets=["+15551239876"])

    # Tests case where tokens is == None
    obj = NotifyPingram(apikey="pingram_sk_my_key", targets=["+15551239876"])
    assert isinstance(obj, NotifyPingram)
    assert isinstance(obj.url(), str)
    assert obj.tokens == {}


def test_plugin_pingram_mode_case():
    """NotifyPingram() accepts mode= in any case."""
    obj = Apprise.instantiate(
        "pingram://pingram_sk_key/+15551235553/?mode=Message"
    )
    assert isinstance(obj, NotifyPingram)
    assert obj.mode == "message"

    # Surrounding whitespace is accepted too
    obj = NotifyPingram(
        apikey="pingram_sk_key", targets=["+15551235553"], mode=" MESSAGE "
    )
    assert obj.mode == "message"

    # The normalized value is written back by url()
    obj2 = Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyPingram)
    assert obj2.mode == "message"


@pytest.mark.parametrize(
    ("url", "host", "kind", "options"),
    [
        (
            "pingram://pingram_sk_demo/user@example.org",
            "api.pingram.io",
            "apprise",
            {},
        ),
        (
            "pingram://alerts@pingram_sk_demo/user@example.org"
            "?mode=message&channels=email&region=ca"
            "&from=Sender<sender@example.org>&cc=copy@example.org"
            "&bcc=hidden@example.org&reply=help@example.org",
            "api.ca.pingram.io",
            "alerts",
            {
                "fromAddress": "sender@example.org",
                "fromName": "Sender",
                "ccAddresses": ["copy@example.org"],
                "bccAddresses": ["hidden@example.org"],
                "replyToAddresses": ["help@example.org"],
            },
        ),
    ],
)
@mock.patch("requests.post")
def test_pingram_direct_email(mock_post, url, host, kind, options):
    """Direct email uses the regional email endpoint and a flat body."""
    mock_post.return_value = mock.Mock(
        status_code=200, content=PINGRAM_GOOD_RESPONSE
    )
    obj = Apprise.instantiate(url)
    assert obj.notify(title="Status", body="Ready")
    mock_post.assert_called_once()
    assert mock_post.call_args.args[0] == f"https://{host}/email"
    assert loads(mock_post.call_args.kwargs["data"]) == {
        "type": kind,
        "to": "user@example.org",
        "subject": "Status",
        "html": "Ready",
        **options,
    }


@mock.patch("requests.post")
def test_pingram_email_copies_per_recipient(mock_post):
    """Do not carry a previous recipient's CC into its own delivery."""
    mock_post.return_value = mock.Mock(
        status_code=202, content=PINGRAM_GOOD_RESPONSE
    )
    obj = Apprise.instantiate(
        "pingram://pingram_sk_demo/a@example.org/b@example.org?cc=b@example.org"
    )
    assert obj.notify(title="Status", body="Ready")
    assert mock_post.call_count == 2
    first, second = [
        loads(call.kwargs["data"]) for call in mock_post.call_args_list
    ]
    assert first["to"] == "a@example.org"
    assert first["ccAddresses"] == ["b@example.org"]
    assert second["to"] == "b@example.org"
    assert "ccAddresses" not in second


@pytest.mark.parametrize("target", ("@user1", "+15551234567", "a@b.ca"))
@mock.patch("requests.post")
def test_pingram_bcc_is_never_in_cc(mock_post, target):
    """A blind copy stays hidden for every type of recipient."""
    mock_post.return_value = mock.Mock(
        status_code=200, content=PINGRAM_GOOD_RESPONSE
    )
    obj = Apprise.instantiate(
        f"pingram://pingram_sk_demo/{target}?channels=email,inapp"
        "&cc=copy@c.ca,both@c.ca&bcc=both@c.ca"
    )
    assert obj.notify(title="Status", body="Ready")
    mock_post.assert_called_once()

    payload = loads(mock_post.call_args.kwargs["data"])
    assert payload["options"]["email"]["ccAddresses"] == ["copy@c.ca"]
    assert payload["options"]["email"]["bccAddresses"] == ["both@c.ca"]


@mock.patch("requests.post")
def test_pingram_mixed_channels_keep_send(mock_post):
    """A second channel must not be discarded by the email shortcut."""
    mock_post.return_value = mock.Mock(
        status_code=200, content=PINGRAM_GOOD_RESPONSE
    )
    obj = Apprise.instantiate(
        "pingram://pingram_sk_demo/user@example.org?channels=email,inapp"
    )
    assert obj.notify(title="Status", body="Ready")
    mock_post.assert_called_once()
    assert mock_post.call_args.args[0] == "https://api.pingram.io/send"
    payload = loads(mock_post.call_args.kwargs["data"])
    assert payload["to"] == {"email": "user@example.org"}
    assert "email" in payload and "inapp" in payload


@mock.patch("requests.post")
def test_pingram_reply_to(mock_post):
    """The reply address is sent when it is the only email option."""
    mock_post.return_value = mock.Mock(
        status_code=200, content=PINGRAM_GOOD_RESPONSE
    )

    # A direct email carries it at the top level
    obj = Apprise.instantiate(
        "pingram://pingram_sk_demo/user@example.org?reply=help@example.org"
    )
    assert obj.notify(title="Status", body="Ready")
    payload = loads(mock_post.call_args.kwargs["data"])
    assert payload["replyToAddresses"] == ["help@example.org"]

    # A recipient id uses /send, which keeps it in the email options
    obj = Apprise.instantiate(
        "pingram://pingram_sk_demo/@joe/user@example.org"
        "?reply=help@example.org"
    )
    assert obj.notify(title="Status", body="Ready")
    assert mock_post.call_args.args[0] == "https://api.pingram.io/send"
    payload = loads(mock_post.call_args.kwargs["data"])
    assert payload["to"] == {"id": "joe", "email": "user@example.org"}
    assert payload["options"] == {
        "email": {"replyToAddresses": ["help@example.org"]}
    }


@mock.patch("requests.post")
def test_pingram_error_in_ok_response(mock_post):
    """An error inside a 200 response is a failed delivery."""
    obj = Apprise.instantiate("pingram://pingram_sk_demo/user@example.org")

    # Pingram answered the request but did not send the email
    mock_post.return_value = mock.Mock(
        status_code=200,
        content=dumps(
            {
                "trackingId": "abc123",
                "error": {"code": "NO_ADDRESS", "message": "Refused"},
            }
        ),
    )
    assert not obj.notify(title="Status", body="Ready")

    # A response that is not a dictionary has no error to report
    mock_post.return_value = mock.Mock(status_code=200, content="[]")
    assert obj.notify(title="Status", body="Ready")
