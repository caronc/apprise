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
from html import escape
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.callmebot import CallMeBotMode, NotifyCallMeBot

logging.disable(logging.CRITICAL)

# A CallMeBot API key
APIKEY = "123456"

# A Signal account UUID
UUID = "0b7d2e1c-1234-4abc-8def-0123456789ab"

# What CallMeBot returns when a message was queued
OK_RESPONSE = "Message queued. You will receive it in a few seconds."

# Our Testing URLs
apprise_url_tests = (
    (
        "callmebot://",
        {
            # Nothing was specified; this is Telegram with nobody to notify
            "instance": NotifyCallMeBot,
            "notify_response": False,
        },
    ),
    (
        "callmebot://%20/+12125551234",
        {
            # An invalid API key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"callmebot://{APIKEY}/+12125551234?mode=invalid",
        {
            # An invalid mode
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "callmebot://@johndoe?repeat=0",
        {
            # A voice call must be read out at least once
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "callmebot://@johndoe?repeat=abc",
        {
            # An invalid repeat count
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "callmebot://@johndoe?mode=call&cc=invalid",
        {
            # An invalid text copy choice
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "callmebot://@johndoe?mode=call&timeout=0",
        {
            # A call must ring for at least a second
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "callmebot://@johndoe?mode=call&timeout=abc",
        {
            # An invalid timeout
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"callmebot://{APIKEY}/+12125551234",
        {
            # WhatsApp is the default when a phone number is given
            "instance": NotifyCallMeBot,
            "requests_response_text": OK_RESPONSE,
            "privacy_url": "callmebot://1...6/+12125551234/",
        },
    ),
    (
        f"callmebot://{APIKEY}/{UUID}",
        {
            # A UUID can only mean Signal
            "instance": NotifyCallMeBot,
            "requests_response_text": OK_RESPONSE,
            "privacy_url": f"callmebot://1...6/{UUID}/",
        },
    ),
    (
        f"callmebot://{APIKEY}/+12125551234?mode=sig",
        {
            # Signal to a phone number; a few letters pick the mode
            "instance": NotifyCallMeBot,
            "requests_response_text": OK_RESPONSE,
            "privacy_url": "callmebot://1...6/+12125551234/",
        },
    ),
    (
        f"callmebot://{APIKEY}",
        {
            # An API key alone is Facebook Messenger
            "instance": NotifyCallMeBot,
            "requests_response_text": OK_RESPONSE,
            "privacy_url": "callmebot://1...6/",
        },
    ),
    (
        "callmebot://@johndoe/@janedoe?preview=yes",
        {
            # Telegram users need no API key
            "instance": NotifyCallMeBot,
            "requests_response_text": OK_RESPONSE,
            "privacy_url": "callmebot://johndoe/janedoe/",
        },
    ),
    (
        "callmebot://@johndoe?mode=call&lang=en-GB&repeat=2",
        {
            # A Telegram voice call
            "instance": NotifyCallMeBot,
            "requests_response_text": OK_RESPONSE,
            "privacy_url": "callmebot://johndoe/",
        },
    ),
    (
        "callmebot://+12125551234?mode=call",
        {
            # A Telegram voice call to a phone number
            "instance": NotifyCallMeBot,
            "requests_response_text": OK_RESPONSE,
            "privacy_url": "callmebot://+12125551234/",
        },
    ),
    (
        f"callmebot://?apikey={APIKEY}&to=+12125551234",
        {
            # Everything given as arguments
            "instance": NotifyCallMeBot,
            "requests_response_text": OK_RESPONSE,
            "privacy_url": "callmebot://1...6/+12125551234/",
        },
    ),
    (
        f"callmebot://{APIKEY}/invalid",
        {
            # Nothing we can send to; we load but fail to notify
            "instance": NotifyCallMeBot,
            "notify_response": False,
            "privacy_url": "callmebot://1...6/invalid/",
        },
    ),
    (
        "callmebot://@johndoe",
        {
            "instance": NotifyCallMeBot,
            # CallMeBot reports most failures in the page it returns
            "requests_response_text": b"Error: Permission denied for "
            b"@johndoe. You need to authorize CallMeBot first.",
            "notify_response": False,
        },
    ),
    (
        f"callmebot://{APIKEY}/+12125551234",
        {
            "instance": NotifyCallMeBot,
            # Throw a bizzare code forcing us to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        f"callmebot://{APIKEY}/+12125551234",
        {
            "instance": NotifyCallMeBot,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracfully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_callmebot_urls():
    """NotifyCallMeBot() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_callmebot_modes():
    """The mode is picked from what the URL holds, or given outright."""

    # Phone numbers with a key are WhatsApp
    obj = Apprise.instantiate(f"callmebot://{APIKEY}/+12125551234")
    assert obj.mode == CallMeBotMode.WHATSAPP

    # A key with only UUIDs is Signal; mixing in a phone stays WhatsApp
    obj = Apprise.instantiate(f"callmebot://{APIKEY}/{UUID}")
    assert obj.mode == CallMeBotMode.SIGNAL
    obj = Apprise.instantiate(f"callmebot://{APIKEY}/{UUID}/+12125551234")
    assert obj.mode == CallMeBotMode.WHATSAPP
    assert obj.invalid_targets == [UUID]

    # A key alone is Messenger, and no key is Telegram
    obj = Apprise.instantiate(f"callmebot://{APIKEY}")
    assert obj.mode == CallMeBotMode.MESSENGER
    obj = Apprise.instantiate("callmebot://@johndoe")
    assert obj.mode == CallMeBotMode.TELEGRAM

    # Telegram modes never use an API key, even when one is given
    obj = NotifyCallMeBot(apikey=APIKEY, targets="@johndoe", mode=" TELEGRAM ")
    assert obj.mode == CallMeBotMode.TELEGRAM
    assert obj.apikey is None

    # A Telegram user can be given without its @
    obj = Apprise.instantiate("callmebot://johndoe?mode=tel")
    assert obj.mode == CallMeBotMode.TELEGRAM
    assert obj.targets == ["@johndoe"]

    # Key modes still need their key
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyCallMeBot(targets="+12125551234", mode="whatsapp")

    with pytest.raises(AppriseImproperlyConfigured):
        NotifyCallMeBot(mode="messenger")

    # An empty mode falls back to working it out
    obj = NotifyCallMeBot(apikey=APIKEY, mode="  ")
    assert obj.mode == CallMeBotMode.MESSENGER


def test_plugin_callmebot_targets():
    """Each mode keeps only the recipients it can reach."""

    # Signal takes phone numbers and UUIDs, but not Telegram users
    obj = NotifyCallMeBot(
        apikey=APIKEY,
        targets=["+1 (212) 555-1234", UUID.upper(), "@johndoe"],
        mode="signal",
    )
    assert obj.targets == ["+12125551234", UUID]
    assert obj.invalid_targets == ["@johndoe"]
    assert len(obj) == 2

    # Voice calls take phone numbers and Telegram users
    obj = NotifyCallMeBot(
        targets=["12125551234", "@johndoe", "@abc", UUID], mode="call"
    )
    assert obj.targets == ["+12125551234", "@johndoe"]
    assert obj.invalid_targets == ["@abc", UUID]

    # Telegram reaches every user in one request
    obj = NotifyCallMeBot(targets=["@johndoe", "janedoe", "+12125551234"])
    assert obj.targets == ["@johndoe", "@janedoe"]
    assert obj.invalid_targets == ["+12125551234"]
    assert len(obj) == 1

    # Messenger takes no recipients at all
    obj = NotifyCallMeBot(apikey=APIKEY, targets="+12125551234", mode="mes")
    assert obj.targets == []
    assert obj.invalid_targets == ["+12125551234"]
    assert len(obj) == 1

    # Invalid recipients are kept in the URL
    assert "/+12125551234/" in obj.url()

    # The digits inside a UUID or a username are never a phone number
    uuid = "25a7d32b-0c51-44d8-b11b-123456789012"
    obj = NotifyCallMeBot(apikey=APIKEY, targets=uuid)
    assert obj.mode == CallMeBotMode.SIGNAL
    assert obj.targets == [uuid]

    # A mistyped UUID is refused as written, never mined for a phone number
    for bad in (uuid + "1234567890", uuid + "-1234", uuid + "EXTRA"):
        obj = NotifyCallMeBot(apikey=APIKEY, targets=bad)
        assert obj.targets == []
        assert obj.invalid_targets == [bad]

    obj = NotifyCallMeBot(
        targets=["@johndoe12345678901", "john_12125551234 @janedoe"]
    )
    assert obj.targets == [
        "@johndoe12345678901",
        "@john_12125551234",
        "@janedoe",
    ]

    # Formatted phone numbers are still read whole
    obj = NotifyCallMeBot(
        apikey=APIKEY, targets=["+1 (212) 555-1234", "12125559999, 2125558888"]
    )
    assert obj.targets == ["+12125551234", "+12125559999", "+2125558888"]


def test_plugin_callmebot_round_trip():
    """Every mode reads back the same from its own URL."""

    for url in (
        f"callmebot://{APIKEY}/+12125551234",
        f"callmebot://{APIKEY}/{UUID}/+12125551234?mode=signal",
        f"callmebot://{APIKEY}",
        "callmebot://@johndoe/@janedoe?preview=yes",
        "callmebot://@johndoe/+12125551234?mode=call&lang=fr&repeat=3"
        "&cc=missed&timeout=45",
        "callmebot://+12125551234?mode=call",
    ):
        obj = Apprise.instantiate(url)
        assert isinstance(obj, NotifyCallMeBot)

        clone = Apprise.instantiate(obj.url())
        assert isinstance(clone, NotifyCallMeBot)
        assert clone.url() == obj.url()
        assert clone.url_id() == obj.url_id()
        assert clone.mode == obj.mode
        assert clone.targets == obj.targets

    # A rejected recipient stays rejected after a round trip
    obj = NotifyCallMeBot(targets=["@johndoe", "@@janedoe", "@abc"])
    clone = Apprise.instantiate(obj.url())
    assert clone.targets == obj.targets == ["@johndoe"]
    assert (
        clone.invalid_targets
        == obj.invalid_targets
        == [
            "@@janedoe",
            "@abc",
        ]
    )
    obj = NotifyCallMeBot(targets="@@janedoe", mode="call")
    clone = Apprise.instantiate(obj.url())
    assert clone.invalid_targets == ["@@janedoe"]

    # The mode and key decide who we send as; recipients do not
    a = Apprise.instantiate(f"callmebot://{APIKEY}/+12125551234")
    b = Apprise.instantiate(f"callmebot://{APIKEY}/+12125559999")
    c = Apprise.instantiate(f"callmebot://{APIKEY}/+12125551234?mode=sig")
    assert a.url_id() == b.url_id()
    assert a.url_id() != c.url_id()


@mock.patch("requests.get")
def test_plugin_callmebot_payloads(mock_get):
    """Each mode sends to its own address with its own fields."""

    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.text = OK_RESPONSE
    mock_get.return_value = response

    # WhatsApp sends one request per phone number
    obj = Apprise.instantiate(
        f"callmebot://{APIKEY}/+12125551234/+12125559999"
    )
    assert obj.notify(body="body", title="title") is True
    assert mock_get.call_count == 2
    url = mock_get.call_args_list[0][0][0]
    params = mock_get.call_args_list[0][1]["params"]
    assert url == "https://api.callmebot.com/whatsapp.php"
    assert params == {
        "phone": "+12125551234",
        "apikey": APIKEY,
        "text": "title\r\nbody",
    }
    assert mock_get.call_args_list[1][1]["params"]["phone"] == "+12125559999"

    # Signal
    mock_get.reset_mock()
    obj = Apprise.instantiate(f"callmebot://{APIKEY}/{UUID}")
    assert obj.notify(body="body") is True
    assert mock_get.call_count == 1
    assert (
        mock_get.call_args[0][0]
        == "https://signal.callmebot.com/signal/send.php"
    )
    assert mock_get.call_args[1]["params"] == {
        "phone": UUID,
        "apikey": APIKEY,
        "text": "body",
    }

    # Messenger
    mock_get.reset_mock()
    obj = Apprise.instantiate(f"callmebot://{APIKEY}")
    assert obj.notify(body="body") is True
    assert mock_get.call_count == 1
    assert (
        mock_get.call_args[0][0]
        == "https://api.callmebot.com/facebook/send.php"
    )
    assert mock_get.call_args[1]["params"] == {
        "apikey": APIKEY,
        "text": "body",
    }

    # Telegram sends to every user in one request
    mock_get.reset_mock()
    obj = Apprise.instantiate("callmebot://@johndoe/@janedoe")
    assert obj.notify(body="body") is True
    assert mock_get.call_count == 1
    assert mock_get.call_args[0][0] == "https://api.callmebot.com/text.php"
    assert mock_get.call_args[1]["params"] == {
        "user": "@johndoe|@janedoe",
        "text": "body",
        "links": "no",
    }

    # Link previews can be turned on
    mock_get.reset_mock()
    obj = Apprise.instantiate("callmebot://@johndoe?preview=yes")
    assert obj.notify(body="body") is True
    assert mock_get.call_args[1]["params"]["links"] == "yes"

    # A voice call, with and without its options
    mock_get.reset_mock()
    obj = Apprise.instantiate(
        "callmebot://@johndoe/+12125551234?mode=call&lang=fr-FR&repeat=2"
        "&cc=MISS&timeout=20"
    )
    assert obj.notify(body="body") is True
    assert mock_get.call_count == 2
    assert mock_get.call_args[0][0] == "https://api.callmebot.com/start.php"
    assert mock_get.call_args_list[0][1]["params"] == {
        "user": "@johndoe",
        "text": "body",
        "lang": "fr-FR",
        "rpt": "2",
        "cc": "missed",
        "timeout": "20",
    }
    assert mock_get.call_args_list[1][1]["params"] == {
        "user": "+12125551234",
        "text": "body",
        "lang": "fr-FR",
        "rpt": "2",
        "cc": "missed",
        "timeout": "20",
    }

    mock_get.reset_mock()
    obj = Apprise.instantiate("callmebot://@johndoe?mode=call")
    assert obj.notify(body="body") is True
    assert mock_get.call_args[1]["params"] == {
        "user": "@johndoe",
        "text": "body",
    }

    # Telegram with nobody to send to
    mock_get.reset_mock()
    obj = NotifyCallMeBot(targets="invalid!")
    assert obj.notify(body="body") is False
    assert mock_get.call_count == 0


@mock.patch("requests.get")
def test_plugin_callmebot_responses(mock_get):
    """Failures CallMeBot explains in its page are caught."""

    response = mock.Mock()
    response.status_code = requests.codes.ok
    mock_get.return_value = response

    obj = Apprise.instantiate(f"callmebot://{APIKEY}/+12125551234")

    for page in (
        "APIKey is invalid. You need to get a new one.",
        "There was an ERROR!!! Error Num: 2",
        "Error: Permission denied for +12125551234.",
        "Oops! Too many requests.",
        "Error: Calls disabled in the Telegram Security Settings",
        "Someone has reported CallMeBot as Spamer",
        "WhatsApp not activated",
        "Message to: +12125551234 Text to send: body "
        "Your Account is Paused. Send the word 'resume'",
    ):
        response.text = page
        assert obj.notify(body="body") is False

    # The page repeats our message; its words are never an error
    for body in ("too many requests", "<b>Permission Denied</b> & 'more'"):
        for echo in (body, escape(body, quote=False), escape(body)):
            response.text = f"Message queued: {echo}"
            assert obj.notify(body=body) is True

    # Nor can our words hide a real error, or pass for a confirmation
    for body, page in (
        ("invalid", "APIKey is invalid. Text to send: invalid"),
        ("apikey is invalid", "APIKey is invalid. apikey is invalid"),
        ("message queued", "Text to send: message queued"),
    ):
        response.text = page
        assert obj.notify(body=body) is False

    # WhatsApp always confirms a message it accepted
    response.text = "Something we have never seen before"
    assert obj.notify(body="body") is False

    # Other channels only fail when CallMeBot says so
    others = (
        Apprise.instantiate(f"callmebot://{APIKEY}/{UUID}"),
        Apprise.instantiate(f"callmebot://{APIKEY}"),
        Apprise.instantiate("callmebot://@johndoe"),
        Apprise.instantiate("callmebot://@johndoe?mode=call"),
    )
    for other in others:
        assert other.notify(body="body") is True

    # ... and every known error is caught on each of them
    for page in (
        "APIKey is invalid.",
        "There was an ERROR!!! Error Num: 2",
        "Error: Permission denied for @johndoe.",
        "Oops! Too many requests.",
        "Error: Calls disabled in the Telegram Security Settings",
        "Someone has reported CallMeBot as Spamer",
        "WhatsApp not activated",
        "Your Account is Paused",
    ):
        response.text = page
        for other in others:
            assert other.notify(body="body") is False

    # CallMeBot refuses some messages with a 2xx code of its own
    response.text = OK_RESPONSE
    for code in (203, 208):
        response.status_code = code
        assert obj.notify(body="body") is False

    # Too many voice calls are refused with a 503
    response.text = ""
    response.status_code = requests.codes.service_unavailable
    assert obj.notify(body="body") is False


def test_plugin_callmebot_secrets_not_logged(caplog):
    """A rejected API key is never written to the logs."""

    logging.disable(logging.NOTSET)
    try:
        with (
            caplog.at_level(logging.DEBUG, logger="apprise"),
            pytest.raises(AppriseImproperlyConfigured) as exc,
        ):
            NotifyCallMeBot(apikey="secret 123456", targets="+12125551234")

    finally:
        logging.disable(logging.CRITICAL)

    assert "secret" not in caplog.text
    assert "secret" not in str(exc.value)


def test_plugin_callmebot_key_hidden_on_failure(caplog):
    """The API key is masked when a failed request is logged."""

    obj = NotifyCallMeBot(apikey="Sec/ret", targets="+12125551234")

    # A connection error quotes the web address, key and all
    error = requests.ConnectionError(
        "Max retries exceeded with url: /whatsapp.php"
        "?phone=%2B12125551234&apikey=Sec%2Fret&text=x (Sec/ret)"
    )

    # A page that happens to repeat the key
    page = mock.Mock()
    page.status_code = requests.codes.ok
    page.text = "APIKey is invalid: Sec/ret"

    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            for effect in (error, page):
                with mock.patch("requests.get", side_effect=[effect]):
                    assert obj.notify(body="body") is False

    finally:
        logging.disable(logging.CRITICAL)

    assert "Sec/ret" not in caplog.text
    assert "Sec%2Fret" not in caplog.text
    assert "****" in caplog.text


def test_plugin_callmebot_bounds():
    """Voice call options stay within what CallMeBot supports."""

    # Repeat is between one and three
    for repeat in (1, 3, "2"):
        obj = NotifyCallMeBot(targets="@johndoe", mode="call", repeat=repeat)
        assert obj.repeat == int(repeat)

    for value in (0, 4, 10**9, float("inf"), float("nan"), "inf", None):
        if value is None:
            continue

        with pytest.raises(AppriseImproperlyConfigured):
            NotifyCallMeBot(targets="@johndoe", mode="call", repeat=value)

        if value in (4, 10**9):
            # Only the lower bound applies to the timeout
            continue

        with pytest.raises(AppriseImproperlyConfigured):
            NotifyCallMeBot(targets="@johndoe", mode="call", timeout=value)

    # An API key is one unbroken token of a sane length
    for apikey in ("abc def", "a" * 129):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyCallMeBot(apikey=apikey, targets="+12125551234")


@mock.patch("requests.get")
def test_plugin_callmebot_partial_failure(mock_get):
    """A retry only contacts the phone that failed."""

    ok = mock.Mock()
    ok.status_code = requests.codes.ok
    ok.text = OK_RESPONSE

    bad = mock.Mock()
    bad.status_code = requests.codes.ok
    bad.text = "APIKey is invalid"

    aobj = Apprise()
    assert aobj.add(
        f"callmebot://{APIKEY}/+12125551234/+12125559999?retry=1&wait=0"
    )

    # The second phone fails, then works when it is tried again
    mock_get.side_effect = [ok, bad, ok]
    assert bool(aobj.notify(body="body")) is True
    assert mock_get.call_count == 3
    phones = [c[1]["params"]["phone"] for c in mock_get.call_args_list]
    assert phones == ["+12125551234", "+12125559999", "+12125559999"]


def test_plugin_callmebot_limits(mocker):
    """Voice calls are shorter and slower than messages."""

    # Use the real throttle values rather than the test suite's zero
    mocker.stopall()

    obj = Apprise.instantiate("callmebot://@johndoe?mode=call")
    assert obj.body_maxlen == 256
    assert obj.request_rate_per_sec == 65.0

    obj = Apprise.instantiate("callmebot://@johndoe")
    assert obj.body_maxlen == 1000
    assert obj.request_rate_per_sec == 10.0


def test_plugin_callmebot_native_urls():
    """The web addresses CallMeBot hands out are understood."""

    obj = Apprise.instantiate(
        "https://api.callmebot.com/whatsapp.php"
        f"?phone=+12125551234&text=hello&apikey={APIKEY}"
    )
    assert isinstance(obj, NotifyCallMeBot)
    assert obj.mode == CallMeBotMode.WHATSAPP
    assert obj.apikey == APIKEY
    assert obj.targets == ["+12125551234"]

    obj = Apprise.instantiate(
        "https://signal.callmebot.com/signal/send.php"
        f"?phone={UUID}&apikey={APIKEY}&text=hello"
    )
    assert obj.mode == CallMeBotMode.SIGNAL
    assert obj.targets == [UUID]

    obj = Apprise.instantiate(
        f"https://api.callmebot.com/facebook/send.php?apikey={APIKEY}"
    )
    assert obj.mode == CallMeBotMode.MESSENGER
    assert obj.apikey == APIKEY

    obj = Apprise.instantiate(
        "https://api.callmebot.com/text.php"
        "?user=@johndoe|@janedoe&text=hello&links=yes"
    )
    assert obj.mode == CallMeBotMode.TELEGRAM
    assert obj.targets == ["@johndoe", "@janedoe"]
    assert obj.preview is True

    obj = Apprise.instantiate(
        "http://api.callmebot.com/start.php"
        "?user=@johndoe&text=hello&lang=de-DE&rpt=3&cc=no&timeout=60"
        "#ignored"
    )
    assert obj.mode == CallMeBotMode.CALL
    assert obj.targets == ["@johndoe"]
    assert obj.lang == "de-DE"
    assert obj.repeat == 3
    assert obj.cc == "no"
    assert obj.timeout == 60

    # A phone number written with spaces is read whole
    obj = Apprise.instantiate(
        "https://signal.callmebot.com/signal/send.php"
        f"?phone=+49 123 123 123&apikey={APIKEY}&text=hello"
    )
    assert obj.targets == ["+49123123123"]
    assert obj.apikey == APIKEY

    # A recipient is never taken for a missing API key
    assert (
        Apprise.instantiate(
            "https://api.callmebot.com/whatsapp.php?phone=+12125551234&text=x"
        )
        is None
    )

    # Other CallMeBot pages are not notification addresses
    assert (
        NotifyCallMeBot.parse_native_url(
            "https://api.callmebot.com/other.php?apikey=abc"
        )
        is None
    )
