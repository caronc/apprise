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
from json import dumps, loads
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.arabybot import NotifyArabyBot

logging.disable(logging.CRITICAL)

# A key of the shape ArabyBot hands out
APIKEY = "abk_" + "0123456789abcdef" * 3

# Phone numbers reserved for examples
PHONE = "15555550100"
PHONE2 = "15555550101"

# What ArabyBot answers when it accepts a message
GOOD_RESPONSE = dumps(
    {
        "success": True,
        "id": 1024,
        "message_id": "wamid.HBgLMTU1NTU1NTAxMDAVAgARGBI",
        "status": "accepted",
        "to": PHONE,
    }
)

# What ArabyBot answers when it refuses one
BAD_RESPONSE = dumps(
    {
        "success": False,
        "error_code": "BAD_PHONE",
        "message": "\u062e\u0637\u0623",
        "message_en": "The recipient number is not valid.",
    }
)

# Our Testing URLs
apprise_url_tests = (
    (
        "arabybot://",
        {
            # No API Key specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "arabybot://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "arabybot://not-a-key/{}".format(PHONE),
        {
            # An invalid API Key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "arabybot://{}".format(APIKEY),
        {
            # A valid API Key but nobody to notify
            "instance": NotifyArabyBot,
            "response": False,
        },
    ),
    (
        "arabybot://{}/123/abc".format(APIKEY),
        {
            # Only invalid phone numbers
            "instance": NotifyArabyBot,
            "response": False,
        },
    ),
    (
        "arabybot://{}/{}".format(APIKEY, PHONE),
        {
            # Free text to one phone number
            "instance": NotifyArabyBot,
            "requests_response_text": GOOD_RESPONSE,
            "privacy_url": "arabybot://a...f/{}/".format(PHONE),
        },
    ),
    (
        "arabybot://{}/{}/{}/123".format(APIKEY, PHONE, PHONE2),
        {
            # Several phone numbers, one of them invalid
            "instance": NotifyArabyBot,
            "requests_response_text": GOOD_RESPONSE,
            "privacy_url": "arabybot://a...f/{}/{}/123/".format(PHONE, PHONE2),
        },
    ),
    (
        "arabybot://{}?to={},{}".format(APIKEY, PHONE, PHONE2),
        {
            # The phone numbers supplied as an argument
            "instance": NotifyArabyBot,
            "requests_response_text": GOOD_RESPONSE,
        },
    ),
    (
        "arabybot://{}/{}?key={}".format(PHONE, PHONE2, APIKEY),
        {
            # The API Key supplied as an argument
            "instance": NotifyArabyBot,
            "requests_response_text": GOOD_RESPONSE,
        },
    ),
    (
        "arabybot://?key={}&to={}".format(APIKEY, PHONE),
        {
            # Everything supplied as an argument
            "instance": NotifyArabyBot,
            "requests_response_text": GOOD_RESPONSE,
        },
    ),
    (
        "arabybot://{}/{}?from=%2B1 (555) 555-0199".format(APIKEY, PHONE),
        {
            # A number to send from
            "instance": NotifyArabyBot,
            "requests_response_text": GOOD_RESPONSE,
        },
    ),
    (
        "arabybot://{}/{}?from=123".format(APIKEY, PHONE),
        {
            # An invalid number to send from
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "arabybot://{}/{}?template=server_alert".format(APIKEY, PHONE),
        {
            # A template without variables
            "instance": NotifyArabyBot,
            "requests_response_text": GOOD_RESPONSE,
        },
    ),
    (
        "arabybot://{}/{}?template=server_alert&lang=en_US"
        "&:1=db01&:body=2&:type=3".format(APIKEY, PHONE),
        {
            # A template with every kind of variable
            "instance": NotifyArabyBot,
            "requests_response_text": GOOD_RESPONSE,
        },
    ),
    (
        "arabybot://{}/{}?template=not%20valid".format(APIKEY, PHONE),
        {
            # An invalid template name
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "arabybot://{}/{}?template=server_alert&lang=12".format(APIKEY, PHONE),
        {
            # An invalid template language
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "arabybot://{}/{}?template=server_alert&:not-valid=1".format(
            APIKEY, PHONE
        ),
        {
            # An invalid template variable
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "arabybot://{}/{}?template=server_alert&:body=not-valid".format(
            APIKEY, PHONE
        ),
        {
            # An invalid template variable for the message
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "arabybot://{}/{}?template=server_alert&:1=db01&:body=1".format(
            APIKEY, PHONE
        ),
        {
            # The same template variable assigned twice
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "arabybot://{}/{}".format(APIKEY, PHONE),
        {
            "instance": NotifyArabyBot,
            # A refusal that carries its reason
            "response": False,
            "requests_response_code": requests.codes.unprocessable_entity,
            "requests_response_text": BAD_RESPONSE,
        },
    ),
    (
        "arabybot://{}/{}".format(APIKEY, PHONE),
        {
            "instance": NotifyArabyBot,
            # A JSON response that is not an object
            "response": False,
            "requests_response_code": requests.codes.unauthorized,
            "requests_response_text": "[]",
        },
    ),
    (
        "arabybot://{}/{}".format(APIKEY, PHONE),
        {
            "instance": NotifyArabyBot,
            # A failure has been returned by the server
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
            # An error page instead of JSON
            "requests_response_text": "<html>Server Error</html>",
        },
    ),
    (
        "arabybot://{}/{}".format(APIKEY, PHONE),
        {
            "instance": NotifyArabyBot,
            # An unknown response code
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "arabybot://{}/{}".format(APIKEY, PHONE),
        {
            "instance": NotifyArabyBot,
            # Socket errors are handled
            "test_requests_exceptions": True,
        },
    ),
)


def response(code=requests.codes.ok, content=GOOD_RESPONSE):
    """Returns an answer from ArabyBot."""
    answer = mock.Mock()
    answer.status_code = code
    answer.content = content
    return answer


def test_plugin_arabybot_urls():
    """NotifyArabyBot() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_arabybot_text(mock_post):
    """NotifyArabyBot() sends free text."""

    mock_post.return_value = response()

    obj = Apprise.instantiate(
        "arabybot://{}/+{}/{}?from={}".format(
            APIKEY.upper(), PHONE, PHONE2, "15555550199"
        )
    )
    assert isinstance(obj, NotifyArabyBot)
    assert obj.apikey == APIKEY
    assert obj.targets == [PHONE, PHONE2]
    assert len(obj) == 2
    assert obj.body_maxlen == 4096

    assert obj.notify(title="Disk full", body="db01 is at 95%")
    assert mock_post.call_count == 2

    # One request for each phone number
    sent = [loads(c[1]["data"]) for c in mock_post.call_args_list]
    assert [p["to"] for p in sent] == [f"+{PHONE}", f"+{PHONE2}"]

    for call, payload in zip(mock_post.call_args_list, sent):
        assert call[0][0] == "https://app.arabybot.com/api/v1/messages/text"
        assert call[1]["headers"]["Authorization"] == f"Bearer {APIKEY}"
        assert payload["from"] == "+15555550199"

        # The title is placed into the message
        assert payload["text"] == "Disk full\r\ndb01 is at 95%"
        assert "template" not in payload
        assert "variables" not in payload

    # Every message has a reference of its own
    assert sent[0]["reference"] != sent[1]["reference"]
    assert all(len(p["reference"]) <= 100 for p in sent)


@mock.patch("requests.post")
def test_plugin_arabybot_template(mock_post):
    """NotifyArabyBot() sends approved templates."""

    mock_post.return_value = response()

    obj = Apprise.instantiate(
        "arabybot://{}/{}?template=server_alert&lang=en"
        "&:server=db01&:body=details&:type=level".format(APIKEY, PHONE)
    )
    assert isinstance(obj, NotifyArabyBot)
    assert obj.body_maxlen == 1024
    assert obj.notify(body="Disk full", notify_type=NotifyType.WARNING)

    assert mock_post.call_count == 1
    assert (
        mock_post.call_args[0][0]
        == "https://app.arabybot.com/api/v1/messages/template"
    )

    payload = loads(mock_post.call_args[1]["data"])
    del payload["reference"]
    assert payload == {
        "to": f"+{PHONE}",
        "template": "server_alert",
        "language": "en",
        "variables": {
            "server": "db01",
            "details": "Disk full",
            "level": "warning",
        },
    }

    # Nothing but the name is sent for a template without variables
    mock_post.reset_mock()
    obj = NotifyArabyBot(apikey=APIKEY, targets=PHONE, template="hello")
    assert obj.notify(body="ignored")
    payload = loads(mock_post.call_args[1]["data"])
    del payload["reference"]
    assert payload == {"to": f"+{PHONE}", "template": "hello"}


@mock.patch("requests.post")
def test_plugin_arabybot_template_one_line(mock_post):
    """NotifyArabyBot() places the message on one line in a template."""

    mock_post.return_value = response()
    body = "db01 is at 95%\nCheck\tit      now"

    # The title is joined to the message with a line break, which ArabyBot
    # refuses inside of a template value
    obj = NotifyArabyBot(
        apikey=APIKEY,
        targets=PHONE,
        template="server_alert",
        template_mapping={"body": "1"},
    )
    assert obj.notify(title="Disk full", body=body)
    payload = loads(mock_post.call_args[1]["data"])
    assert payload["variables"] == {
        "1": "Disk full db01 is at 95% Check it now"
    }

    # Free text keeps its layout
    obj = NotifyArabyBot(apikey=APIKEY, targets=PHONE)
    assert obj.notify(title="Disk full", body=body)
    payload = loads(mock_post.call_args[1]["data"])
    assert payload["text"] == f"Disk full\r\n{body}"


@mock.patch("requests.post")
def test_plugin_arabybot_uncertain(mock_post):
    """NotifyArabyBot() does not send an uncertain message again."""

    # ArabyBot answers 202 when WhatsApp took the message but its answer
    # was lost; sending it again could deliver it twice
    mock_post.return_value = response(
        code=requests.codes.accepted,
        content=dumps({"success": False, "error_code": "UNCERTAIN"}),
    )

    obj = NotifyArabyBot(apikey=APIKEY, targets=PHONE)
    assert obj.notify(body="Disk full")
    assert mock_post.call_count == 1


@mock.patch("requests.post")
def test_plugin_arabybot_retry(mock_post):
    """NotifyArabyBot() keeps its reference across retries."""

    # The first number is accepted, the second one fails once
    mock_post.side_effect = [
        response(),
        requests.ConnectionError(0, "lost"),
        response(),
    ]

    aobj = Apprise()
    assert aobj.add(
        "arabybot://{}/{}/{}?retry=1&wait=0".format(APIKEY, PHONE, PHONE2)
    )
    with mock.patch("apprise.apprise.time.sleep"):
        assert aobj.notify(body="Disk full")

    # The accepted number is not sent to again
    assert mock_post.call_count == 3
    sent = [loads(c[1]["data"]) for c in mock_post.call_args_list]
    assert [p["to"] for p in sent] == [
        f"+{PHONE}",
        f"+{PHONE2}",
        f"+{PHONE2}",
    ]

    # The retry is recognized by ArabyBot as the same message
    assert sent[1]["reference"] == sent[2]["reference"]
    assert sent[0]["reference"] != sent[1]["reference"]


def test_plugin_arabybot_init():
    """NotifyArabyBot() init and url round trip."""

    obj = NotifyArabyBot(
        apikey=APIKEY,
        targets=[PHONE, "invalid"],
        source="+1 555 555 0199",
        template="server_alert",
        language="ar",
        template_mapping={"1": "a & b", "body": "2"},
    )
    assert obj.targets == [PHONE]
    assert obj.invalid_targets == ["invalid"]
    assert obj.source == "15555550199"

    # The URL survives a round trip
    obj2 = NotifyArabyBot(**NotifyArabyBot.parse_url(obj.url()))
    assert obj2.url() == obj.url()
    assert obj2.url_identifier == obj.url_identifier
    assert obj2.template == "server_alert"
    assert obj2.language == "ar"
    assert obj2.variables == {"1": "a & b"}
    assert obj2.body_variable == "2"
    assert obj2.invalid_targets == ["invalid"]

    # The API Key is hidden in a privacy URL
    assert APIKEY not in obj.url(privacy=True)

    # Blank options are treated as unset
    blank = NotifyArabyBot(
        apikey=APIKEY, targets=PHONE, source=" ", template=" ", language=" "
    )
    assert blank.source is None
    assert blank.template is None
    assert blank.language is None

    # Another number to send from is a different connection
    assert blank.url_identifier != obj.url_identifier

    # A missing or blank API Key is refused
    for apikey in (None, "", "  ", "abk_123"):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyArabyBot(apikey=apikey, targets=PHONE)
