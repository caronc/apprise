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

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.one_signal import NotifyOneSignal

logging.disable(logging.CRITICAL)

# Our Testing URLs
apprise_url_tests = (
    (
        "onesignal://",
        {
            # We failed to identify any valid authentication
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "onesignal://:@/",
        {
            # We failed to identify any valid authentication
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "onesignal://apikey/",
        {
            # no app id specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "onesignal://appid@%20%20/",
        {
            # invalid apikey
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "onesignal://appid@apikey/playerid/?lang=X",
        {
            # invalid language id (must be 2 characters)
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "onesignal://appid@apikey/",
        {
            # No targets specified; we will initialize but not notify anything
            "instance": NotifyOneSignal,
            "notify_response": False,
        },
    ),
    (
        "onesignal://appid@apikey/playerid",
        {
            # Valid playerid
            "instance": NotifyOneSignal,
            "privacy_url": "onesignal://a...d@a...y/playerid",
        },
    ),
    (
        "onesignal://appid@apikey/player",
        {
            # Valid player id
            "instance": NotifyOneSignal,
            # don't include an image by default
            "include_image": False,
        },
    ),
    (
        "onesignal://appid@apikey/@user?image=no",
        {
            # Valid userid, no image
            "instance": NotifyOneSignal,
        },
    ),
    (
        "onesignal://appid@apikey/user@email.com/#seg/player/@user/%20/a",
        {
            # Valid email, valid playerid, valid user, invalid entry (%20),
            # and too short of an entry (a)
            "instance": NotifyOneSignal,
        },
    ),
    (
        "onesignal://appid@apikey?to=#segment,playerid",
        {
            # Test to=
            "instance": NotifyOneSignal,
        },
    ),
    (
        "onesignal://appid@apikey/#segment/@user/?batch=yes",
        {
            # Test batch=
            "instance": NotifyOneSignal,
        },
    ),
    (
        "onesignal://appid@apikey/#segment/@user/?batch=no",
        {
            # Test batch=
            "instance": NotifyOneSignal,
        },
    ),
    (
        "onesignal://templateid:appid@apikey/playerid",
        {
            # Test Template ID
            "instance": NotifyOneSignal,
        },
    ),
    (
        "onesignal://appid@apikey/playerid/?lang=es&subtitle=Sub",
        {
            # Test Language and Subtitle Over-ride (lang= alias)
            "instance": NotifyOneSignal,
        },
    ),
    (
        "onesignal://appid@apikey/playerid/?language=es&subtitle=Sub",
        {
            # Test Language and Subtitle Over-ride (language= as declared
            # in template_args)
            "instance": NotifyOneSignal,
        },
    ),
    (
        "onesignal://appid@apikey/playerid/?language=X",
        {
            # invalid language id (must be 2 characters)
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "onesignal://?apikey=abc&template=tp&app=123&to=playerid",
        {
            # Test Kwargs
            "instance": NotifyOneSignal,
        },
    ),
    (
        (
            "onesignal://?apikey=abc&template=tp&app=123&to=playerid&body=no"
            "&:key1=val1&:key2=val2"
        ),
        {
            # Test Kwargs
            "instance": NotifyOneSignal,
        },
    ),
    (
        (
            "onesignal://?apikey=abc&template=tp&app=123&to=playerid&body=no"
            "&+key1=val1&+key2=val2"
        ),
        {
            # Test Kwargs
            "instance": NotifyOneSignal,
        },
    ),
    (
        "onesignal://appid@apikey/#segment/playerid/",
        {
            "instance": NotifyOneSignal,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "onesignal://appid@apikey/#segment/playerid/",
        {
            "instance": NotifyOneSignal,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_onesignal_urls():
    """NotifyOneSignal() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_onesignal_edge_cases():
    """NotifyOneSignal() Batch Validation."""
    obj = Apprise.instantiate(
        "onesignal://appid@apikey/#segment/@user/playerid/user@email.com"
        "/?batch=yes"
    )
    # Validate that it loaded okay
    assert isinstance(obj, NotifyOneSignal)

    # all 4 types defined; but even in a batch mode, they can not be
    # sent in one submission
    assert len(obj) == 4

    #
    # Users
    #
    obj = Apprise.instantiate(
        "onesignal://appid@apikey/@user1/@user2/@user3/@user4/?batch=yes"
    )
    assert isinstance(obj, NotifyOneSignal)

    # We can lump these together - no problem
    assert len(obj) == 1

    # Same query, but no batch mode set
    obj = Apprise.instantiate(
        "onesignal://appid@apikey/@user1/@user2/@user3/@user4/?batch=no"
    )
    assert isinstance(obj, NotifyOneSignal)

    # Individual queries
    assert len(obj) == 4

    #
    # Segments
    #
    obj = Apprise.instantiate(
        "onesignal://appid@apikey/#segment1/#seg2/#seg3/#seg4/?batch=yes"
    )
    assert isinstance(obj, NotifyOneSignal)

    # We can lump these together - no problem
    assert len(obj) == 1

    # Same query, but no batch mode set
    obj = Apprise.instantiate(
        "onesignal://appid@apikey/#segment1/#seg2/#seg3/#seg4/?batch=no"
    )
    assert isinstance(obj, NotifyOneSignal)

    # Individual queries
    assert len(obj) == 4

    #
    # Player ID's
    #
    obj = Apprise.instantiate(
        "onesignal://appid@apikey/pid1/pid2/pid3/pid4/?batch=yes"
    )
    assert isinstance(obj, NotifyOneSignal)

    # We can lump these together - no problem
    assert len(obj) == 1

    # Same query, but no batch mode set
    obj = Apprise.instantiate(
        "onesignal://appid@apikey/pid1/pid2/pid3/pid4/?batch=no"
    )
    assert isinstance(obj, NotifyOneSignal)

    # Individual queries
    assert len(obj) == 4

    #
    # Emails
    #
    emails = ("abc@yahoo.ca", "def@yahoo.ca", "ghi@yahoo.ca", "jkl@yahoo.ca")
    obj = Apprise.instantiate(
        "onesignal://appid@apikey/{}/?batch=yes".format("/".join(emails))
    )
    assert isinstance(obj, NotifyOneSignal)

    # We can lump these together - no problem
    assert len(obj) == 1

    # Same query, but no batch mode set
    obj = Apprise.instantiate(
        "onesignal://appid@apikey/{}/?batch=no".format("/".join(emails))
    )
    assert isinstance(obj, NotifyOneSignal)

    # Individual queries
    assert len(obj) == 4

    #
    # Mixed
    #
    emails = ("abc@yahoo.ca", "def@yahoo.ca", "ghi@yahoo.ca", "jkl@yahoo.ca")
    users = ("@user1", "@user2", "@user3", "@user4")
    players = ("player1", "player2", "player3", "player4")
    segments = ("#seg1", "#seg2", "#seg3", "#seg4")

    path = "{}/{}/{}/{}".format(
        "/".join(emails),
        "/".join(users),
        "/".join(players),
        "/".join(segments),
    )

    obj = Apprise.instantiate(f"onesignal://appid@apikey/{path}/?batch=yes")
    assert isinstance(obj, NotifyOneSignal)

    # We can lump these together - no problem
    assert len(obj) == 4

    # Same query, but no batch mode set
    obj = Apprise.instantiate(f"onesignal://appid@apikey/{path}/?batch=no")
    assert isinstance(obj, NotifyOneSignal)

    # Individual queries
    assert len(obj) == 16

    # custom must be a dictionary
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyOneSignal(
            app="appid", apikey="key", targets=["@user"], custom="not-a-dict"
        )

    # postback must be a dictionary
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyOneSignal(
            app="appid",
            apikey="key",
            targets=["@user"],
            custom=[],
            postback="not-a-dict",
        )


def test_plugin_onesignal_url_round_trip():
    """NotifyOneSignal() url() is reloadable without mutating targets."""
    obj = Apprise.instantiate(
        "onesignal://appid@apikey/@user/#segment/player/user@email.com"
    )
    assert isinstance(obj, NotifyOneSignal)

    # The user and segment prefixes are stored as part of the target
    assert obj.targets["include_external_user_ids"] == ["@user"]
    assert obj.targets["included_segments"] == ["#segment"]

    # Reloading the url() must not double the @ / # prefixes, and the
    # generated url() must be stable (idempotent) across reloads.
    url = obj.url()
    reloaded = Apprise.instantiate(url)
    assert isinstance(reloaded, NotifyOneSignal)

    assert reloaded.targets["include_external_user_ids"] == ["@user"]
    assert reloaded.targets["included_segments"] == ["#segment"]
    assert reloaded.url() == url


@mock.patch("requests.post")
def test_plugin_onesignal_language_and_subtitle(mock_post):
    """NotifyOneSignal() language= and subtitle= handling."""
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    # language= is the argument declared in template_args; it must be honored
    obj = Apprise.instantiate("onesignal://appid@apikey/player/?language=fr")
    assert isinstance(obj, NotifyOneSignal)
    assert obj.language == "fr"

    # lang= remains supported as an alias
    obj = Apprise.instantiate("onesignal://appid@apikey/player/?lang=fr")
    assert isinstance(obj, NotifyOneSignal)
    assert obj.language == "fr"

    # When both are provided, the declared language= entry wins
    obj = Apprise.instantiate(
        "onesignal://appid@apikey/player/?language=fr&lang=de"
    )
    assert isinstance(obj, NotifyOneSignal)
    assert obj.language == "fr"

    # An invalid language= is rejected the same way lang= is
    with pytest.raises(AppriseImproperlyConfigured):
        Apprise.instantiate(
            "onesignal://appid@apikey/player/?language=X",
            suppress_exceptions=False,
        )

    # Both settings must survive a url() reload; previously neither was
    # emitted, so a saved configuration silently reverted to the 'en'
    # default and dropped the subtitle entirely.
    obj = Apprise.instantiate(
        "onesignal://appid@apikey/player/?language=fr&subtitle=Heads%20Up"
    )
    assert isinstance(obj, NotifyOneSignal)

    url = obj.url()
    assert "language=fr" in url
    assert "subtitle=Heads%20Up" in url

    reloaded = Apprise.instantiate(url)
    assert isinstance(reloaded, NotifyOneSignal)
    assert reloaded.language == "fr"
    assert reloaded.subtitle == "Heads Up"
    assert reloaded.url() == url

    # The default language is not emitted, and no subtitle means no entry
    obj = Apprise.instantiate("onesignal://appid@apikey/player")
    assert isinstance(obj, NotifyOneSignal)
    assert obj.language == "en"
    assert "language=" not in obj.url()
    assert "subtitle=" not in obj.url()

    # The language keys the payload OneSignal is sent, so losing it changed
    # what was actually delivered
    assert reloaded.notify(title="Title", body="Body") is True
    assert mock_post.call_count == 1
    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["headings"] == {"fr": "Title"}
    assert payload["contents"] == {"fr": "Body"}
    assert payload["subtitle"] == {"fr": "Heads Up"}


@mock.patch("requests.post")
def test_plugin_onesignal_notifications(mock_post):
    """OneSignal() Notifications Support."""
    # Prepare Mock
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    # Load URL with Template
    instance = Apprise.instantiate(
        "onesignal://templateid:appid@apikey/@user/?:key1=value1&+key3=value3"
    )

    # Validate that it loaded okay
    assert isinstance(instance, NotifyOneSignal)

    response = instance.notify("hello world")
    assert response is True
    assert mock_post.call_count == 1
    assert (
        mock_post.call_args_list[0][0][0]
        == "https://api.onesignal.com/notifications"
    )

    details = mock_post.call_args_list[0]
    payload = loads(details[1]["data"])

    assert payload == {
        "app_id": "appid",
        "contents": {"en": "hello world"},
        "content_available": True,
        "template_id": "templateid",
        "custom_data": {"key1": "value1"},
        "data": {"key3": "value3"},
        "large_icon": (
            "https://github.com/caronc/apprise"
            "/raw/master/apprise/assets/themes/default/apprise-info-72x72.png"
        ),
        "small_icon": (
            "https://github.com/caronc/apprise"
            "/raw/master/apprise/assets/themes/default/apprise-info-32x32.png"
        ),
        "include_external_user_ids": ["user"],
    }

    mock_post.reset_mock()

    # Load URL with Template and disable body
    instance = Apprise.instantiate(
        "onesignal://templateid:appid@apikey/@user/?contents=no"
    )

    # Validate that it loaded okay
    assert isinstance(instance, NotifyOneSignal)

    response = instance.notify("hello world")
    assert response is True
    assert mock_post.call_count == 1
    assert (
        mock_post.call_args_list[0][0][0]
        == "https://api.onesignal.com/notifications"
    )

    details = mock_post.call_args_list[0]
    payload = loads(details[1]["data"])

    assert payload == {
        "app_id": "appid",
        "content_available": True,
        "template_id": "templateid",
        "large_icon": (
            "https://github.com/caronc/apprise"
            "/raw/master/apprise/assets/themes/default/apprise-info-72x72.png"
        ),
        "small_icon": (
            "https://github.com/caronc/apprise"
            "/raw/master/apprise/assets/themes/default/apprise-info-32x32.png"
        ),
        "include_external_user_ids": ["user"],
    }

    # Now set a title
    mock_post.reset_mock()

    response = instance.notify("hello world", title="mytitle")

    assert response is True
    assert mock_post.call_count == 1
    assert (
        mock_post.call_args_list[0][0][0]
        == "https://api.onesignal.com/notifications"
    )

    details = mock_post.call_args_list[0]
    payload = loads(details[1]["data"])

    assert payload == {
        "app_id": "appid",
        "headings": {"en": "mytitle"},
        "content_available": True,
        "template_id": "templateid",
        "large_icon": (
            "https://github.com/caronc/apprise"
            "/raw/master/apprise/assets/themes/default/apprise-info-72x72.png"
        ),
        "small_icon": (
            "https://github.com/caronc/apprise"
            "/raw/master/apprise/assets/themes/default/apprise-info-32x32.png"
        ),
        "include_external_user_ids": ["user"],
    }

    # Test without decoding parameters
    instance = Apprise.instantiate(
        "onesignal://templateid:appid@apikey/@user/"
        "?:par=b64:eyJhIjoxLCJiIjoyfQ==&decode=no"
    )
    assert isinstance(instance, NotifyOneSignal) and instance.custom_data == {
        "par": "b64:eyJhIjoxLCJiIjoyfQ=="
    }

    # Now same with loading parameters
    instance = Apprise.instantiate(
        "onesignal://templateid:appid@apikey/@user/"
        "?:par=b64:eyJhIjoxLCJiIjoyfQ==&decode=yes"
    )
    assert isinstance(instance, NotifyOneSignal) and instance.custom_data == {
        "par": {"a": 1, "b": 2}
    }

    # Test bad data in general
    instance = Apprise.instantiate(
        "onesignal://templateid:appid@apikey/@user/?:par=garbage1&decode=yes"
    )
    assert isinstance(instance, NotifyOneSignal) and instance.custom_data == {
        "par": "garbage1"
    }

    instance = Apprise.instantiate(
        "onesignal://templateid:appid@apikey/@user/"
        "?:par=b64:garbage2&decode=yes"
    )
    assert isinstance(instance, NotifyOneSignal) and instance.custom_data == {
        "par": "b64:garbage2"
    }

    instance = Apprise.instantiate(
        "onesignal://templateid:appid@apikey/@user/"
        "?:par=b64:garbage3==&decode=yes"
    )
    assert isinstance(instance, NotifyOneSignal) and instance.custom_data == {
        "par": "b64:garbage3=="
    }

    # Now same with not-base64 parameters
    instance = Apprise.instantiate(
        "onesignal://templateid:appid@apikey/@user/"
        "?:par=eyJhIjoxLCJiIjoyfQ==&:par2=123&decode=yes"
    )
    assert isinstance(instance, NotifyOneSignal) and instance.custom_data == {
        "par": "eyJhIjoxLCJiIjoyfQ==",
        "par2": "123",
    }

    # Test incorrect base64 parameters. Second one has incorrect padding
    url = (
        "onesignal://templateid:appid@apikey/@user/"
        "?:par=b64:1234=&:par2=b64:eyJhIjoxLCJiIjoyfQ&"
        ":par3=b64:eyJhIjoxLCJiIjoyfQ==&decode=yes"
    )
    instance = Apprise.instantiate(url)
    assert isinstance(instance, NotifyOneSignal) and instance.custom_data == {
        "par": "b64:1234=",
        "par2": "b64:eyJhIjoxLCJiIjoyfQ",
        "par3": {"a": 1, "b": 2},
    }


@mock.patch("requests.post")
def test_plugin_onesignal_targets_sent_separately(mock_post):
    """OneSignal() sends each target category in its own clean request."""
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    instance = Apprise.instantiate(
        "onesignal://appid@apikey/player1/user@example.com/@user1/#segment1/"
    )
    assert isinstance(instance, NotifyOneSignal)

    assert instance.notify("hello world") is True
    assert mock_post.call_count == 4

    # Gather the targeting keys found in each request
    categories = (
        "include_player_ids",
        "include_email_tokens",
        "include_external_user_ids",
        "included_segments",
    )
    sent = []
    for call in mock_post.call_args_list:
        payload = loads(call[1]["data"])
        sent.append({k: payload[k] for k in categories if k in payload})

    # Only one targeting method is present per request and the
    # @ / # prefixes are not passed along to OneSignal
    assert sent == [
        {"include_player_ids": ["player1"]},
        {"include_email_tokens": ["user@example.com"]},
        {"include_external_user_ids": ["user1"]},
        {"included_segments": ["segment1"]},
    ]

    # The prefixes are still kept for our URL
    assert "/%40user1/" in instance.url()
    assert "/%23segment1" in instance.url()


@mock.patch("requests.post")
def test_plugin_onesignal_retry_skips_delivered(mock_post):
    """OneSignal() retries only the batch that failed."""

    def respond(*args, **kwargs):
        # The segment request always fails
        r = mock.Mock()
        payload = loads(kwargs["data"])
        r.status_code = (
            requests.codes.internal_server_error
            if "included_segments" in payload
            else requests.codes.ok
        )
        r.content = b""
        return r

    mock_post.side_effect = respond

    aobj = Apprise()
    assert aobj.add("onesignal://appid@apikey/@user1/#segment1?retry=1&wait=0")
    assert not aobj.notify(body="hello world")

    # The user batch went out once, the segment batch was retried
    sent = [loads(c[1]["data"]) for c in mock_post.call_args_list]
    assert sum("include_external_user_ids" in p for p in sent) == 1
    assert sum("included_segments" in p for p in sent) == 2


@pytest.mark.parametrize(
    "content,expected",
    [
        # Accepted
        (dumps({"id": "b98881cc-1e94-4366-bbd9-db8f3429292b"}).encode(), True),
        # Accepted, but some of the targets were skipped
        (
            dumps(
                {
                    "id": "b98881cc-1e94-4366-bbd9-db8f3429292b",
                    "errors": {"invalid_player_ids": ["player2"]},
                }
            ).encode(),
            True,
        ),
        # Nobody to send it to
        (
            dumps(
                {
                    "id": "",
                    "errors": ["All included players are not subscribed"],
                }
            ).encode(),
            False,
        ),
        (dumps({"id": None}).encode(), False),
        (
            dumps(
                {"errors": ["All included players are not subscribed"]}
            ).encode(),
            False,
        ),
        # Nothing to go on but the HTTP status
        (b"{}", True),
        (b"[]", True),
        (b"not json", True),
        (b"", True),
        (None, True),
    ],
)
@mock.patch("requests.post")
def test_plugin_onesignal_not_sent(mock_post, content, expected):
    """OneSignal() reports a message that was not sent with an HTTP 200."""
    mock_post.return_value = mock.Mock(
        content=content, status_code=requests.codes.ok
    )

    obj = Apprise.instantiate("onesignal://appid@apikey/player1/player2")
    assert isinstance(obj, NotifyOneSignal)
    assert obj.send(body="test") is expected


@mock.patch("requests.post")
def test_plugin_onesignal_not_sent_log(mock_post, caplog):
    """OneSignal() keeps the reply to an unsent message out of warnings."""
    mock_post.return_value = mock.Mock(
        content=b'{"id": "", "errors": ["my reason"]}',
        status_code=requests.codes.ok,
    )

    obj = Apprise.instantiate("onesignal://appid@apikey/player1")
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            assert obj.send(body="test") is False

    finally:
        logging.disable(logging.CRITICAL)

    warnings = [
        r.getMessage() for r in caplog.records if r.levelno == logging.WARNING
    ]
    assert len(warnings) == 1
    assert "my reason" not in warnings[0]

    # The reply is still there for those who need to debug
    assert "my reason" in caplog.text


@mock.patch("requests.post")
def test_plugin_onesignal_not_sent_retry(mock_post):
    """OneSignal() retries only the targets that nothing was sent to."""

    def respond(*args, **kwargs):
        # Nobody is subscribed in our segment
        sent = "included_segments" not in loads(kwargs["data"])
        return mock.Mock(
            content=dumps({"id": "abc" if sent else ""}).encode(),
            status_code=requests.codes.ok,
        )

    mock_post.side_effect = respond

    aobj = Apprise()
    assert aobj.add("onesignal://appid@apikey/@user1/#segment1?retry=1&wait=0")
    assert not aobj.notify(body="hello world")

    sent = [loads(c[1]["data"]) for c in mock_post.call_args_list]
    assert sum("include_external_user_ids" in p for p in sent) == 1
    assert sum("included_segments" in p for p in sent) == 2
