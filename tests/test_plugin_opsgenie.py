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

import apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.opsgenie import (
    NotifyOpsgenie,
    NotifyType,
    OpsgenieAlertAction,
    OpsgeniePriority,
)

logging.disable(logging.CRITICAL)

# a test UUID we can use
UUID4 = "8b799edf-6f98-4d3a-9be7-2862fb4e5752"

# Targets as they are sent to the service
ALICE = {"type": "user", "username": "alice"}
BOB = {"type": "user", "username": "bob"}
OPS_TEAM = {"type": "team", "name": "Ops Team"}

OPSGENIE_GOOD_RESPONSE = dumps(
    {
        "result": "Request will be processed",
        "took": 0.204,
        "requestId": "43a29c5c-3dbf-4fa4-9c26-f4f71023e120",
    }
)

# Our Testing URLs
apprise_url_tests = (
    (
        "opsgenie://",
        {
            # We failed to identify any valid authentication
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "opsgenie://:@/",
        {
            # We failed to identify any valid authentication
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "opsgenie://%20%20/",
        {
            # invalid apikey specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "opsgenie://apikey/user/?region=xx",
        {
            # invalid region id
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "opsgenie://user@apikey/",
        {
            # No targets specified; this is allowed
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.WARNING,
            # Bad response returned
            "requests_response_text": "{",
            # We will not be successful sending the notice
            "notify_response": False,
        },
    ),
    (
        "opsgenie://apikey/",
        {
            # No targets specified; this is allowed
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    (
        "opsgenie://apikey/user",
        {
            # Valid user
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
            "privacy_url": "opsgenie://a...y/%40user",
        },
    ),
    (
        "opsgenie://apikey/@user?region=eu",
        {
            # European Region
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    (
        "opsgenie://apikey/@user?entity=A%20Entity",
        {
            # Assign an entity
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    (
        "opsgenie://apikey/@user?alias=An%20Alias",
        {
            # Assign an alias
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    # Bad Action
    (
        "opsgenie://apikey/@user?action=invalid",
        {
            # Assign an entity
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "opsgenie://from@apikey/@user?:invalid=note",
        {
            # Assign an entity
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "opsgenie://apikey/@user?:warning=invalid",
        {
            # Assign an entity
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Creates an index entry
    (
        "opsgenie://apikey/@user?entity=index&action=new",
        {
            # Assign an entity
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    # Now action it
    (
        "opsgenie://apikey/@user?entity=index&action=acknowledge",
        {
            # Assign an entity
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.SUCCESS,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    (
        "opsgenie://from@apikey/@user?entity=index&action=note",
        {
            # Assign an entity
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.SUCCESS,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    (
        "opsgenie://from@apikey/@user?entity=index&action=note",
        {
            # Assign an entity
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.SUCCESS,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
            "response": False,
            "requests_response_code": 500,
        },
    ),
    (
        "opsgenie://apikey/@user?entity=index&action=close",
        {
            # Assign an entity
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.SUCCESS,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    (
        "opsgenie://apikey/@user?entity=index&action=delete",
        {
            # Assign an entity
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.SUCCESS,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    # map info messages to generate a new message
    (
        "opsgenie://apikey/@user?entity=index2&:info=new",
        {
            # Assign an entity
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.INFO,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    (
        "opsgenie://joe@apikey/@user?priority=p3",
        {
            # Assign our priority
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    (
        "opsgenie://apikey/?tags=comma,separated",
        {
            # Test our our 'tags' (tag is reserved in Apprise) but not 'tags'
            # Also test the fact we do not need to define a target
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    (
        "opsgenie://apikey/@user?priority=invalid",
        {
            # Invalid priority (loads using default)
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    (
        "opsgenie://apikey/user@email.com/#team/*sche/^esc/%20/a",
        {
            # Valid user (email), valid schedule, Escalated ID,
            # an invalid entry (%20), and too short of an entry (a)
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    (
        f"opsgenie://apikey/@{UUID4}/#{UUID4}/*{UUID4}/^{UUID4}/",
        {
            # similar to the above, except we use the UUID's
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    # Same link as before but @ missing at the front causing an ambigious
    # lookup however the entry is treated a though a @ was in front (user)
    (
        f"opsgenie://apikey/{UUID4}/#{UUID4}/*{UUID4}/^{UUID4}/",
        {
            # similar to the above, except we use the UUID's
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    (
        "opsgenie://apikey?to=#team,user&+key=value&+type=override",
        {
            # Test to= and details (key/value pair) also override 'type'
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    (
        "opsgenie://apikey/#team/@user/?batch=yes",
        {
            # Test batch=
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    (
        "opsgenie://apikey/#team/@user/?batch=no",
        {
            # Test batch=
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    (
        "opsgenie://?apikey=abc&to=user",
        {
            # Test Kwargs
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
        },
    ),
    (
        "opsgenie://apikey/#team/user/",
        {
            "instance": NotifyOpsgenie,
            # throw a bizarre code forcing us to fail to look it up
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "opsgenie://apikey/#topic1/device/",
        {
            "instance": NotifyOpsgenie,
            "notify_type": NotifyType.FAILURE,
            # Our response expected server response
            "requests_response_text": OPSGENIE_GOOD_RESPONSE,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_opsgenie_urls(tmpdir):
    """NotifyOpsgenie() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all(str(tmpdir))


@mock.patch("requests.post")
def test_plugin_opsgenie_config_files(mock_post):
    """NotifyOpsgenie() Config File Cases."""
    content = """
    urls:
      - opsgenie://apikey/user:
          - priority: 5
            tag: opsgenie_int low
          - priority: "5"
            tag: opsgenie_str_int low
          - priority: "p5"
            tag: opsgenie_pstr_int low
          - priority: low
            tag: opsgenie_str low

          # This will take on moderate (default) priority
          - priority: invalid
            tag: opsgenie_invalid

      - opsgenie://apikey2/user2:
          - priority: 1
            tag: opsgenie_int emerg
          - priority: "1"
            tag: opsgenie_str_int emerg
          - priority: "p1"
            tag: opsgenie_pstr_int emerg
          - priority: emergency
            tag: opsgenie_str emerg
    """

    # Prepare Mock
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok
    mock_post.return_value.content = OPSGENIE_GOOD_RESPONSE

    # Create ourselves a config object
    ac = apprise.AppriseConfig()
    assert ac.add_config(content=content) is True

    aobj = apprise.Apprise()

    # Add our configuration
    aobj.add(ac)

    # We should be able to read our 9 services from that
    # 4x low
    # 4x emerg
    # 1x invalid (so takes on normal priority)
    assert len(ac.services()) == 9
    assert len(aobj) == 9
    assert len(list(aobj.find(tag="low"))) == 4
    for s in aobj.find(tag="low"):
        assert s.priority == OpsgeniePriority.LOW

    assert len(list(aobj.find(tag="emerg"))) == 4
    for s in aobj.find(tag="emerg"):
        assert s.priority == OpsgeniePriority.EMERGENCY

    assert len(list(aobj.find(tag="opsgenie_str"))) == 2
    assert len(list(aobj.find(tag="opsgenie_str_int"))) == 2
    assert len(list(aobj.find(tag="opsgenie_pstr_int"))) == 2
    assert len(list(aobj.find(tag="opsgenie_int"))) == 2

    assert len(list(aobj.find(tag="opsgenie_invalid"))) == 1
    assert (
        next(aobj.find(tag="opsgenie_invalid")).priority
        == OpsgeniePriority.NORMAL
    )


@mock.patch("requests.post")
def test_plugin_opsgenie_edge_case(mock_post):
    """NotifyOpsgenie() Edge Cases."""
    # Prepare Mock
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok
    mock_post.return_value.content = OPSGENIE_GOOD_RESPONSE

    instance = apprise.Apprise.instantiate("opsgenie://apikey")
    assert isinstance(instance, NotifyOpsgenie)

    assert len(instance.store.keys()) == 0
    assert bool(instance.notify("test", "key", NotifyType.FAILURE)) is True
    assert len(instance.store.keys()) == 1

    # Again just causes same index to get over-written
    assert bool(instance.notify("test", "key", NotifyType.FAILURE)) is True
    assert len(instance.store.keys()) == 1
    assert "a62f2225bf" in instance.store

    # Assign it garbage
    instance.store["a62f2225bf"] = "garbage"
    # This causes an internal check to fail where the keys are expected to be
    # as a list (this one is now a string)
    # content self corrects and things are fine
    assert bool(instance.notify("test", "key", NotifyType.FAILURE)) is True
    assert len(instance.store.keys()) == 1

    # new key is new index
    assert bool(instance.notify("test", "key2", NotifyType.FAILURE)) is True
    assert len(instance.store.keys()) == 2


def test_plugin_opsgenie_non_string_region():
    """Verify a region that isn't a string is rejected cleanly."""

    # Reject non-string regions with the plugin's configuration error.
    for region in (42, 4.2, True, b"us", ["us"], {"region": "us"}, object()):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyOpsgenie(
                apikey="a" * 32, targets=["user"], region_name=region
            )


def test_plugin_opsgenie_blank_action():
    """NotifyOpsgenie() treats a blank action as unset."""

    obj = NotifyOpsgenie(apikey="a" * 32, targets=["user"], action="  ")
    assert obj.action == NotifyOpsgenie.template_args["action"]["default"]


@mock.patch("requests.post")
def test_plugin_opsgenie_action_case(mock_post, tmpdir):
    """NotifyOpsgenie() accepts action= in any case."""
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok
    mock_post.return_value.content = OPSGENIE_GOOD_RESPONSE

    # Share a store so the close call can find the alert it opened
    asset = apprise.AppriseAsset(
        storage_mode=apprise.PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir),
    )

    obj = apprise.Apprise.instantiate(
        "opsgenie://apikey/@user?entity=case&action=NEW", asset=asset
    )
    assert isinstance(obj, NotifyOpsgenie)
    assert obj.action == OpsgenieAlertAction.NEW
    assert obj.notify("test", "key", NotifyType.FAILURE)

    obj = apprise.Apprise.instantiate(
        "opsgenie://apikey/@user?entity=case&action=Close", asset=asset
    )
    assert isinstance(obj, NotifyOpsgenie)
    assert obj.action == OpsgenieAlertAction.CLOSE
    assert obj.notify("test", "key", NotifyType.SUCCESS)
    assert mock_post.call_args[0][0].endswith("/close")

    # Abbreviations and surrounding whitespace are accepted too
    obj = NotifyOpsgenie(apikey="a" * 32, targets=["user"], action=" ACK ")
    assert obj.action == OpsgenieAlertAction.ACKNOWLEDGE

    # The normalized value is written back by url()
    result = NotifyOpsgenie.parse_url(obj.url())
    obj2 = NotifyOpsgenie(**result)
    assert obj2.action == OpsgenieAlertAction.ACKNOWLEDGE


def test_plugin_opsgenie_mapping_case():
    """NotifyOpsgenie() accepts :key= mapping keys in any case."""
    obj = apprise.Apprise.instantiate(
        "opsgenie://apikey/@user?action=map&:Failure=Close&:WARN=ack"
    )
    assert isinstance(obj, NotifyOpsgenie)
    assert obj.mapping[NotifyType.FAILURE] == OpsgenieAlertAction.CLOSE
    assert obj.mapping[NotifyType.WARNING] == OpsgenieAlertAction.ACKNOWLEDGE

    # The normalized keys are written back by url()
    obj2 = apprise.Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyOpsgenie)
    assert obj2.mapping == obj.mapping


def test_plugin_opsgenie_target_slash_round_trip():
    """NotifyOpsgenie() keeps a slash inside of a target name in its URL."""
    obj = apprise.Apprise.instantiate(
        "opsgenie://apikey/%23Ops%2FInfra/%2ANights%2FWeekends/%5ETier1%2F2"
    )
    assert isinstance(obj, NotifyOpsgenie)
    assert obj.targets == [
        {"type": "team", "name": "Ops/Infra"},
        {"type": "schedule", "name": "Nights/Weekends"},
        {"type": "escalation", "name": "Tier1/2"},
    ]

    # The slash must not split a target into two when the URL is loaded again
    obj2 = apprise.Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyOpsgenie)
    assert obj2.targets == obj.targets


@mock.patch("requests.post")
def test_plugin_opsgenie_target_spaces(mock_post):
    """NotifyOpsgenie() keeps the spaces inside of a target name."""
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok, content=OPSGENIE_GOOD_RESPONSE
    )

    # Both the path and to= accept names with spaces; a comma still separates
    obj = apprise.Apprise.instantiate(
        "opsgenie://apikey/%2AFirst%20Responders%20Schedule"
        "?to=%23Ops%20Team,%20%5ENight%20Watch&batch=yes"
    )
    assert isinstance(obj, NotifyOpsgenie)
    expected = [
        {"type": "team", "name": "Ops Team"},
        {"type": "schedule", "name": "First Responders Schedule"},
        {"type": "escalation", "name": "Night Watch"},
    ]
    assert obj.targets == expected

    # The names are unchanged when the URL is loaded again
    obj2 = apprise.Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyOpsgenie)
    assert obj2.targets == expected

    # The alert is addressed to the full names
    assert obj2.notify(body="body", notify_type=NotifyType.WARNING) is True
    assert loads(mock_post.call_args[1]["data"])["responders"] == expected


def test_plugin_opsgenie_space_separated():
    """NotifyOpsgenie() accepts several targets separated by spaces."""
    targets = (
        "#Ops Team  @alice bob@example.com *Night Watch ^Tier 1 #Ops Team"
    )
    expected = [
        {"type": "team", "name": "Ops Team"},
        {"type": "schedule", "name": "Night Watch"},
        {"type": "user", "username": "alice"},
        {"type": "escalation", "name": "Tier 1"},
        {"type": "user", "username": "bob@example.com"},
    ]

    # Each target is found once, however the list is provided
    assert NotifyOpsgenie(apikey="abc", targets=targets).targets == expected
    obj = apprise.Apprise.instantiate(
        "opsgenie://apikey/?to=" + NotifyOpsgenie.quote(targets)
    )
    assert obj.targets == expected


@pytest.mark.parametrize(
    "targets,expected",
    [
        # Users never contain spaces, with or without their prefix
        ("alice bob", [ALICE, BOB]),
        ("@alice bob", [ALICE, BOB]),
        (f"{UUID4} bob", [{"type": "user", "id": UUID4}, BOB]),
        # A line break, tab or comma always separates, even after a name
        ("alice\r\nbob", [ALICE, BOB]),
        ("#Ops Team\nbob", [OPS_TEAM, BOB]),
        ("#Ops Team\tbob", [OPS_TEAM, BOB]),
        ("#Ops Team, bob", [OPS_TEAM, BOB]),
        # A UUID is never part of a name
        (f"#{UUID4} bob", [{"type": "team", "id": UUID4}, BOB]),
        (f"#Ops Team {UUID4}", [OPS_TEAM, {"type": "user", "id": UUID4}]),
    ],
)
def test_plugin_opsgenie_bare_users(targets, expected):
    """NotifyOpsgenie() separates users that have no prefix."""
    for obj in (
        NotifyOpsgenie(apikey="abc", targets=targets),
        apprise.Apprise.instantiate(
            "opsgenie://apikey/?to=" + NotifyOpsgenie.quote(targets)
        ),
    ):
        assert obj.targets == expected


@mock.patch("requests.post")
def test_plugin_opsgenie_priority_levels(mock_post):
    """NotifyOpsgenie() sends Opsgenie's P1 (critical) to P5 levels."""
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok
    mock_post.return_value.content = OPSGENIE_GOOD_RESPONSE

    # P1 is the most critical level and P5 the least
    for priority, expected in (
        ("emergency", "P1"),
        ("high", "P2"),
        ("normal", "P3"),
        ("moderate", "P4"),
        ("low", "P5"),
        ("1", "P1"),
        ("p1", "P1"),
        ("2", "P2"),
        ("p2", "P2"),
        ("3", "P3"),
        ("p3", "P3"),
        ("4", "P4"),
        ("p4", "P4"),
        ("5", "P5"),
        ("p5", "P5"),
    ):
        mock_post.reset_mock()
        obj = apprise.Apprise.instantiate(
            f"opsgenie://apikey/@user?priority={priority}"
        )
        assert isinstance(obj, NotifyOpsgenie)
        assert obj.notify("body", "title", NotifyType.FAILURE) is True
        assert mock_post.call_count == 1
        payload = loads(mock_post.call_args[1]["data"])
        assert payload["priority"] == expected

        # The level survives a url() round trip
        obj2 = apprise.Apprise.instantiate(obj.url())
        assert obj2.priority == obj.priority


def test_plugin_opsgenie_user_round_trip():
    """NotifyOpsgenie() keeps an email address as the user in its URL."""
    obj = apprise.Apprise.instantiate(
        "opsgenie://joe%40example.com@apikey/@user"
    )
    assert isinstance(obj, NotifyOpsgenie)
    assert obj.user == "joe@example.com"
    assert obj.apikey == "apikey"

    # The @ in the user must not be taken as the end of the credentials
    obj2 = apprise.Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyOpsgenie)
    assert obj2.user == "joe@example.com"
    assert obj2.apikey == "apikey"
    assert obj2.url_identifier == obj.url_identifier


@mock.patch("requests.post")
def test_plugin_opsgenie_list_reply(mock_post):
    """A reply that is a list holds no request id, so the send fails."""
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.accepted
    mock_post.return_value.content = b"[]"

    obj = apprise.Apprise.instantiate(f"opsgenie://{UUID4}")
    assert obj.notify(body="test", notify_type=NotifyType.FAILURE) is False
