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

import json

# Disable logging for a cleaner testing output
import logging
from unittest import mock
from urllib.parse import quote, unquote

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.home_assistant import (
    PERSISTENT_ENTRY,
    NotifyHomeAssistant,
)

logging.disable(logging.CRITICAL)

# Our Testing URLs
apprise_url_tests = (
    (
        "hassio://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "hassio://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "hassios://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # No Long Lived Access Token specified
    (
        "hassio://user@localhost",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "hassio://localhost/long.lived.token",
        {
            "instance": NotifyHomeAssistant,
        },
    ),
    (
        "hassio://localhost/prefix/path/long.lived.token",
        {
            "instance": NotifyHomeAssistant,
        },
    ),
    (
        "hassio://localhost/long.lived.token?prefix=/ha",
        {
            "instance": NotifyHomeAssistant,
        },
    ),
    (
        "hassio://localhost/service/?token=long.lived.token&prefix=/ha",
        {
            "instance": NotifyHomeAssistant,
        },
    ),
    (
        "hassio://localhost/?token=long.lived.token&prefix=/ha&to=service",
        {
            "instance": NotifyHomeAssistant,
            # Targets are split on a slash, so one inside a target is written
            # as %252F
            "encoded_lists": ("to",),
        },
    ),
    (
        "hassio://localhost/service/$%/?token=long.lived.token&prefix=/ha",
        {
            # Tests an invalid service entry
            "instance": NotifyHomeAssistant,
        },
    ),
    (
        "hassio://localhost/%only%/%invalid%/?token=lng.lived.token&prefix=/ha",
        {
            # Tests an invalid service entry
            "instance": NotifyHomeAssistant,
            # we'll have a notify response failure in this case
            "notify_response": False,
        },
    ),
    (
        "hassio://localhost/service/?accesstoken=long.lived.token",
        {
            # accesstoken via query string (?accesstoken=)
            "instance": NotifyHomeAssistant,
        },
    ),
    (
        "hassio://user:pass@localhost/long.lived.token/",
        {
            "instance": NotifyHomeAssistant,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "hassio://user:****@localhost:8123/l...n",
        },
    ),
    (
        "hassio://localhost:80/long.lived.token",
        {
            "instance": NotifyHomeAssistant,
        },
    ),
    (
        "hassio://user@localhost:8123/long.lived.token",
        {
            "instance": NotifyHomeAssistant,
            "privacy_url": "hassio://user@localhost:8123/l...n",
        },
    ),
    (
        "hassios://localhost/long.lived.token?nid=!%",
        {
            # Invalid notification_id
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "hassios://localhost/long.lived.token?nid=abcd",
        {
            # Valid notification_id
            "instance": NotifyHomeAssistant,
        },
    ),
    (
        "hassios://user:pass@localhost/long.lived.token",
        {
            "instance": NotifyHomeAssistant,
            "privacy_url": "hassios://user:****@localhost/l...n",
        },
    ),
    (
        "hassios://localhost:8443/path/long.lived.token/",
        {
            "instance": NotifyHomeAssistant,
            "privacy_url": "hassios://localhost:8443/l...n",
        },
    ),
    (
        "hassio://localhost:8123/a/path?token=long.lived.token",
        {
            "instance": NotifyHomeAssistant,
            # Default port; so it's stripped off
            # token was specified as kwarg
            "privacy_url": "hassio://localhost:8123/l...n",
        },
    ),
    (
        "hassios://user:password@localhost:80/long.lived.token/",
        {
            "instance": NotifyHomeAssistant,
            "privacy_url": "hassios://user:****@localhost:80",
        },
    ),
    (
        "hassio://user:pass@localhost:8123/long.lived.token",
        {
            "instance": NotifyHomeAssistant,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "hassio://user:pass@localhost/long.lived.token",
        {
            "instance": NotifyHomeAssistant,
            # throw a bizzare code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "hassio://user:pass@localhost/long.lived.token",
        {
            "instance": NotifyHomeAssistant,
            # Throws a series of connection and transfer exceptions
            # when this flag is set and tests that we gracfully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_homeassistant_urls():
    """NotifyHomeAssistant() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_homeassistant_general(mock_post):
    """NotifyHomeAssistant() General Checks."""

    response = mock.Mock()
    response.content = ""
    response.status_code = requests.codes.ok

    # Prepare Mock
    mock_post.return_value = response

    # Variation Initializations
    obj = Apprise.instantiate("hassio://localhost/accesstoken")
    assert isinstance(obj, NotifyHomeAssistant) is True
    assert isinstance(obj.url(), str) is True

    # Send Notification
    assert obj.send(body="test") is True

    assert mock_post.call_count == 1
    assert (
        mock_post.call_args_list[0][0][0]
        == "http://localhost:8123/api/services/persistent_notification/create"
    )

    # Reset our mock object
    mock_post.reset_mock()

    # Now let's notify an object
    obj = Apprise.instantiate("hassio://localhost/long.lived.token/service")
    assert isinstance(obj, NotifyHomeAssistant) is True
    assert isinstance(obj.url(), str) is True

    # Send Notification
    assert obj.send(body="test") is True

    assert (
        mock_post.call_args_list[0][0][0]
        == "http://localhost:8123/api/services/notify/service"
    )
    posted_json = json.loads(mock_post.call_args_list[0][1]["data"])
    assert "notification_id" not in posted_json
    assert "target" not in posted_json
    assert "message" in posted_json
    assert posted_json["message"] == "test"
    assert "title" in posted_json
    assert posted_json["title"] == ""

    # Reset our mock object
    mock_post.reset_mock()

    #
    # No Batch Processing
    #

    # Now let's notify an object
    obj = Apprise.instantiate(
        "hassio://localhost/long.lived.token/serviceA:target1,target2/"
        "service2/domain1.service3?batch=no"
    )
    assert isinstance(obj, NotifyHomeAssistant) is True
    assert isinstance(obj.url(), str) is True

    # Send Notification
    assert obj.send(body="test-body", title="title") is True

    # Entries are split apart
    assert len(obj) == 4
    assert mock_post.call_count == 4

    assert (
        mock_post.call_args_list[0][0][0]
        == "http://localhost:8123/api/services/domain1/service3"
    )
    posted_json = json.loads(mock_post.call_args_list[0][1]["data"])
    assert "notification_id" not in posted_json
    assert "target" not in posted_json
    assert "message" in posted_json
    assert posted_json["message"] == "test-body"
    assert "title" in posted_json
    assert posted_json["title"] == "title"

    assert (
        mock_post.call_args_list[1][0][0]
        == "http://localhost:8123/api/services/notify/service2"
    )
    posted_json = json.loads(mock_post.call_args_list[1][1]["data"])
    assert "notification_id" not in posted_json
    assert "target" not in posted_json
    assert "message" in posted_json
    assert posted_json["message"] == "test-body"
    assert "title" in posted_json
    assert posted_json["title"] == "title"

    assert (
        mock_post.call_args_list[2][0][0]
        == "http://localhost:8123/api/services/notify/serviceA"
    )
    posted_json = json.loads(mock_post.call_args_list[2][1]["data"])
    assert "notification_id" not in posted_json
    assert "target" in posted_json
    assert isinstance(posted_json["target"], list)
    assert len(posted_json["target"]) == 1
    assert "target1" in posted_json["target"]
    assert "message" in posted_json
    assert posted_json["message"] == "test-body"
    assert "title" in posted_json
    assert posted_json["title"] == "title"

    assert (
        mock_post.call_args_list[3][0][0]
        == "http://localhost:8123/api/services/notify/serviceA"
    )
    posted_json = json.loads(mock_post.call_args_list[3][1]["data"])
    assert "notification_id" not in posted_json
    assert "target" in posted_json
    assert isinstance(posted_json["target"], list)
    assert len(posted_json["target"]) == 1
    assert "target2" in posted_json["target"]
    assert "message" in posted_json
    assert posted_json["message"] == "test-body"
    assert "title" in posted_json
    assert posted_json["title"] == "title"

    # Reset our mock object
    mock_post.reset_mock()

    #
    # Batch Processing
    #

    # Now let's notify an object
    obj = Apprise.instantiate(
        "hassio://localhost/long.lived.token/serviceA:target1,target2/"
        "service2/domain1.service3?batch=yes"
    )
    assert isinstance(obj, NotifyHomeAssistant) is True
    assert isinstance(obj.url(), str) is True

    # Send Notification
    assert obj.send(body="test-body", title="title") is True

    # Entries targets can be grouped
    assert len(obj) == 3
    assert mock_post.call_count == 3

    assert (
        mock_post.call_args_list[0][0][0]
        == "http://localhost:8123/api/services/domain1/service3"
    )
    posted_json = json.loads(mock_post.call_args_list[0][1]["data"])
    assert "notification_id" not in posted_json
    assert "target" not in posted_json
    assert "message" in posted_json
    assert posted_json["message"] == "test-body"
    assert "title" in posted_json
    assert posted_json["title"] == "title"

    assert (
        mock_post.call_args_list[1][0][0]
        == "http://localhost:8123/api/services/notify/service2"
    )
    posted_json = json.loads(mock_post.call_args_list[1][1]["data"])
    assert "notification_id" not in posted_json
    assert "target" not in posted_json
    assert "message" in posted_json
    assert posted_json["message"] == "test-body"
    assert "title" in posted_json
    assert posted_json["title"] == "title"

    assert (
        mock_post.call_args_list[2][0][0]
        == "http://localhost:8123/api/services/notify/serviceA"
    )
    posted_json = json.loads(mock_post.call_args_list[2][1]["data"])
    assert "notification_id" not in posted_json
    assert "target" in posted_json
    assert isinstance(posted_json["target"], list)
    # Our batch groups our targets
    assert len(posted_json["target"]) == 2
    assert "target1" in posted_json["target"]
    assert "target2" in posted_json["target"]
    assert "message" in posted_json
    assert posted_json["message"] == "test-body"
    assert "title" in posted_json
    assert posted_json["title"] == "title"

    # Reset our mock object
    mock_post.reset_mock()

    #
    # Test error handling on multi-query request
    #

    # Now let's notify an object
    obj = Apprise.instantiate(
        "hassio://localhost/long.lived.token/serviceA:target1,target2/"
        "service2:target3,target4,target5,target6?batch=no"
    )

    assert isinstance(obj, NotifyHomeAssistant) is True
    assert isinstance(obj.url(), str) is True

    bad_response = mock.Mock()
    bad_response.content = ""
    bad_response.status_code = requests.codes.not_found

    mock_post.side_effect = (response, bad_response)

    # We will fail on our second message sent
    assert obj.send(body="test-body", title="title") is False


@mock.patch("requests.post")
def test_plugin_homeassistant_targets(mock_post):
    """A target stays with its service, and a mistyped entry is dropped."""
    mock_post.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok
    )

    # Our targets are kept with the service they were given to
    for entry, expected in (
        ("serviceA:t1", ("notify", "serviceA", ["t1"])),
        ("tts.say:t1,t2,t3", ("tts", "say", ["t1", "t2", "t3"])),
        # Targets are relayed as typed; Home Assistant has the final say
        ("sms:+15551234567", ("notify", "sms", ["+15551234567"])),
        (
            "notify.smtp:a@example.com,b@example.com",
            ("notify", "smtp", ["a@example.com", "b@example.com"]),
        ),
        ("notify.app:phone!!!", ("notify", "app", ["phone!!!"])),
        ("notify.app:one:two", ("notify", "app", ["one:two"])),
        # Only a comma separates targets; other punctuation is kept
        ("mail:team%5Bwest%5D", ("notify", "mail", ["team[west]"])),
        ("mail:one%3Btwo,three", ("notify", "mail", ["one;two", "three"])),
        # A target may look like a service, and is still a target
        (
            "alexa_media:media_player.den,media_player.attic",
            (
                "notify",
                "alexa_media",
                ["media_player.den", "media_player.attic"],
            ),
        ),
        (
            "mail:alice,bob,notify.backup",
            ("notify", "mail", ["alice", "bob", "notify.backup"]),
        ),
    ):
        obj = Apprise.instantiate(
            f"hassio://localhost/long.lived.token/{entry}?batch=yes"
        )
        assert obj.targets == [expected]

        # The same targets are read back from our generated URL
        assert Apprise.instantiate(obj.url()).targets == [expected]

        # One call is made, and only to the service that was named
        mock_post.reset_mock()
        assert obj.notify(body="test") is True
        assert mock_post.call_count == 1
        assert mock_post.call_args[0][0].endswith(
            f"/api/services/{expected[0]}/{expected[1]}"
        )

        # Only fields that Home Assistant accepts are sent
        assert json.loads(mock_post.call_args[1]["data"]) == {
            "title": "",
            "message": "test",
            "target": expected[2],
        }

    # A mistyped name never notifies a shortened version of itself
    for entry in (
        "a.b.c",
        "notify.my_phone!",
        "service!",
        "!service",
        "domain..service",
        # A Kelvin sign in place of the letter K
        "notify.%E2%84%AAitchen",
    ):
        obj = Apprise.instantiate(
            f"hassio://localhost/long.lived.token/{entry}"
        )
        assert obj.targets == []

        # Still refused after a round trip
        assert Apprise.instantiate(obj.url()).targets == []

        # There is nobody to notify
        mock_post.reset_mock()
        assert obj.notify(body="test") is False
        assert mock_post.call_count == 0


@mock.patch("requests.post")
def test_plugin_homeassistant_labels(mock_post):
    """A label such as notify: or service: may sit before a service."""
    mock_post.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok
    )

    for entry, service, target in (
        # All of these name the same service
        ("my_phone", "my_phone", None),
        ("notify.my_phone", "my_phone", None),
        ("notify:my_phone", "my_phone", None),
        ("Notify:my_phone", "my_phone", None),
        ("notify:notify.my_phone", "my_phone", None),
        ("service:my_phone", "my_phone", None),
        ("service:notify.my_phone", "my_phone", None),
        ("action:notify.my_phone", "my_phone", None),
        # A colon with nothing after it changes nothing
        ("notify.my_phone:", "my_phone", None),
        # The service named notify is still within reach
        ("notify", "notify", None),
        ("notify.notify", "notify", None),
        ("notify.notify:my_phone", "notify", ["my_phone"]),
        ("notify.service:my_phone", "service", ["my_phone"]),
        # What follows is not a service, so it is a target
        ("notify:a@example.com", "notify", ["a@example.com"]),
        # Several names are kept together as targets
        ("notify:phone1,phone2", "notify", ["phone1", "phone2"]),
        # ... even when the same one is repeated
        ("notify:phone,phone", "notify", ["phone"]),
        # The service after a label may have targets of its own
        ("service:notify.sms:one,two", "sms", ["one", "two"]),
        ("service:sms:one", "sms", ["one"]),
        # Any other name in front is the service itself
        ("notify.sms:one:two", "sms", ["one:two"]),
        ("sms:one:two", "sms", ["one:two"]),
    ):
        # Our payload only holds a target if one was given
        payload = {"title": "", "message": "test"}
        if target:
            payload["target"] = target

        obj = Apprise.instantiate(
            f"hassio://localhost/long.lived.token/{entry}?batch=yes"
        )

        # The result is the same after a round trip
        for instance in (obj, Apprise.instantiate(obj.url())):
            mock_post.reset_mock()
            assert instance.notify(body="test") is True
            assert mock_post.call_count == 1
            assert mock_post.call_args[0][0] == (
                f"http://localhost:8123/api/services/notify/{service}"
            )
            assert json.loads(mock_post.call_args[1]["data"]) == payload


@mock.patch.object(NotifyHomeAssistant.logger, "warning")
def test_plugin_homeassistant_token_privacy(mock_warning):
    """A refused access token is never shown in the log or the error."""
    # A stray space in front is enough for a token to be refused
    with pytest.raises(AppriseImproperlyConfigured) as error:
        NotifyHomeAssistant(host="localhost", accesstoken=" long.lived.token")

    assert mock_warning.call_count == 1
    assert "long.lived.token" not in str(mock_warning.call_args)
    assert "long.lived.token" not in str(error.value)


@mock.patch("requests.post")
def test_plugin_homeassistant_to(mock_post):
    """Targets given with ?to= stay with the service they belong to."""
    mock_post.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok
    )

    for to, expected in (
        ("mail:one,two", [("mail", ["one", "two"])]),
        ("mail:one%2Ctwo", [("mail", ["one", "two"])]),
        ("sms:+15551234567", [("sms", ["+15551234567"])]),
        # Services are split by a slash, a comma or a space
        ("one/two", [("one", None), ("two", None)]),
        ("one,two", [("one", None), ("two", None)]),
        ("one%20two", [("one", None), ("two", None)]),
        (
            "mail:one,two/sms:three",
            [("mail", ["one", "two"]), ("sms", ["three"])],
        ),
        # A slash within a target is escaped twice, as ?to= is decoded first
        ("mail:one%252Ftwo", [("mail", ["one/two"])]),
    ):
        obj = Apprise.instantiate(
            f"hassio://localhost/long.lived.token/?to={to}&batch=yes"
        )

        # The result is the same after a round trip
        for instance in (obj, Apprise.instantiate(obj.url())):
            mock_post.reset_mock()
            assert instance.notify(body="test") is True
            assert [
                (
                    call[0][0].rpartition("/api/services/notify/")[2],
                    json.loads(call[1]["data"]).get("target"),
                )
                for call in mock_post.call_args_list
            ] == expected


@mock.patch("requests.post")
def test_plugin_homeassistant_script(mock_post):
    """A script can read its targets as either target or targets."""
    mock_post.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok
    )
    obj = Apprise.instantiate(
        "hassio://localhost/long.lived.token/script.announce:one,two"
    )
    assert obj.notify(body="test") is True
    assert [
        json.loads(call[1]["data"]) for call in mock_post.call_args_list
    ] == [
        {"title": "", "message": "test", "target": [x], "targets": [x]}
        for x in ("one", "two")
    ]


def test_plugin_homeassistant_token_reload():
    """A token is never mistaken for a service when a URL is reloaded."""
    for token in ("opaque-token", "opaque+t/k?n", "long.lived.token"):
        for targets in ("a.b.c", "one/two:t1,t2/a.b.c/three", ""):
            obj = Apprise.instantiate(
                f"hassio://localhost/{targets}?token={quote(token, safe='')}"
            )
            assert obj.accesstoken == token

            reloaded = Apprise.instantiate(obj.url())
            assert reloaded.accesstoken == token
            assert reloaded.targets == obj.targets
            assert reloaded.url() == obj.url()

            # It stays hidden as well
            for url in (obj.url(privacy=True), reloaded.url(privacy=True)):
                assert token not in unquote(url)


def test_plugin_homeassistant_order():
    """Services keep their order each time a URL is saved and loaded."""
    obj = Apprise.instantiate(
        "hassio://localhost/long.lived.token/one/two:t1,t2/bad!/a.b.c/three"
    )
    assert [target[1] for target in obj.targets] == ["three", "two", "one"]

    for _ in range(2):
        reloaded = Apprise.instantiate(obj.url())
        assert reloaded.targets == obj.targets
        assert reloaded.url() == obj.url()
        obj = reloaded


def test_plugin_homeassistant_no_targets():
    """Only separators means no targets, before and after a round trip."""
    for targets in (None, [], ",", " , ,", ":"):
        obj = NotifyHomeAssistant(
            host="localhost", accesstoken="long.lived.token", targets=targets
        )
        assert obj.targets == [PERSISTENT_ENTRY]
        assert Apprise.instantiate(obj.url()).targets == [PERSISTENT_ENTRY]


@mock.patch("requests.post")
def test_plugin_homeassistant_prefix(mock_post):
    """A path prefix is part of every address we post to."""
    mock_post.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok
    )

    for target, service in (
        ("", "persistent_notification/create"),
        ("service", "notify/service"),
    ):
        for prefix, path in (
            ("/ha", "/ha"),
            ("/ha/", "/ha"),
            ("ha", "/ha"),
            ("/a/b", "/a/b"),
            ("/", ""),
        ):
            obj = Apprise.instantiate(
                f"hassios://localhost/long.lived.token/{target}"
                f"?prefix={prefix}"
            )

            # The same address is used after a round trip
            for entry in (obj, Apprise.instantiate(obj.url())):
                mock_post.reset_mock()
                assert entry.notify(body="test") is True
                assert mock_post.call_count == 1
                assert (
                    mock_post.call_args[0][0]
                    == f"https://localhost{path}/api/services/{service}"
                )
