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

from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.splunk import NotifySplunk

logging.disable(logging.CRITICAL)

# Our Testing URLs
apprise_url_tests = (
    (
        "splunk://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "splunk://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "splunk://routekey@%badapi%",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "splunk://abc123",
        {
            # No route key provided
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "splunk://%badroute%@apikey",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "splunk://?apikey=abc123&routing_key=db",
        {
            # We're good
            "instance": NotifySplunk,
        },
    ),
    (
        "splunk://route@abc123/entity_id",
        {
            # We're good
            "instance": NotifySplunk,
        },
    ),
    (
        "splunk://route@abc123/?entity_id=my_entity",
        {
            # We're good
            "instance": NotifySplunk,
        },
    ),
    (
        # An entity_id containing characters that are reserved in a URL
        # (?, #, %, /) must survive a url() round-trip without being
        # truncated or corrupted.
        "splunk://route@abc123/?entity_id=a%3Fb%23c%25d%2Fe",
        {
            # We're good
            "instance": NotifySplunk,
            # Our privacy url confirms the entity_id was quoted (not
            # dropped) when the url() was re-assembled
            "privacy_url": "splunk://route@a...3/a%3Fb%23c%25d/e",
        },
    ),
    (
        # An entity_id that equals the routing key is kept too
        "splunk://db@abc123/db",
        {
            "instance": NotifySplunk,
            "privacy_url": "splunk://db@a...3/db?",
        },
    ),
    # Support legacy URL
    (
        (
            "https://alert.victorops.com/integrations/generic/20131114/"
            "alert/apikey/routing_key"
        ),
        {
            # We're good
            "instance": NotifySplunk,
        },
    ),
    # Support legacy URL (with entity id provided)
    (
        (
            "https://alert.victorops.com/integrations/generic/20131114/"
            "alert/apikey/routing_key/entity_id"
        ),
        {
            # We're good
            "instance": NotifySplunk,
        },
    ),
    # support victorops:// too!
    (
        "victorops://?apikey=abc123&route=db",
        {
            # We're good
            "instance": NotifySplunk,
        },
    ),
    (
        "splunk://?apikey=abc123&route=db",
        {
            # We're good
            "instance": NotifySplunk,
        },
    ),
    (
        "splunk://db@apikey?action=recovery",
        {
            # Always Recovery Alias
            "instance": NotifySplunk,
        },
    ),
    (
        "splunk://db@apikey?action=resolve",
        {
            # Always Recovery Alias
            "instance": NotifySplunk,
        },
    ),
    (
        "splunk://db@apikey?action=r",
        {
            # Always Recovery (short form)
            "instance": NotifySplunk,
        },
    ),
    (
        "splunk://db@apikey?action=acknowledgement",
        {
            # Always Acknowledgement
            "instance": NotifySplunk,
        },
    ),
    (
        "splunk://db@apikey?action=ack",
        {
            # Always Acknowledgement (short form)
            "instance": NotifySplunk,
        },
    ),
    (
        "splunk://db@apikey?action=critical",
        {
            # Always Critical
            "instance": NotifySplunk,
        },
    ),
    (
        "splunk://db@apikey?action=crit",
        {
            # Always Critical (short form)
            "instance": NotifySplunk,
        },
    ),
    (
        "splunk://db@apikey?action=warning",
        {
            # Always Warning
            "instance": NotifySplunk,
        },
    ),
    (
        "splunk://db@apikey?action=warn",
        {
            # Always Warning (short form)
            "instance": NotifySplunk,
        },
    ),
    (
        "splunk://db@apikey?action=info",
        {
            # Always INFO
            "instance": NotifySplunk,
        },
    ),
    (
        "splunk://db@apikey?action=i",
        {
            # Always INFO (short form)
            "instance": NotifySplunk,
        },
    ),
    (
        "splunk://db@apikey?action=invalid",
        {
            # Invalid Action
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "splunk://db@apikey?:warning=critical",
        {
            # Map warnings to CRITICAL
            "instance": NotifySplunk,
        },
    ),
    (
        "splunk://db@apikey?:invalid=critical",
        {
            # A bad Apprise Notification Type was provided
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "splunk://db@apikey?:warning=invalid",
        {
            # A bad Splunk Notification Type was provided
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "splunk://db@apikey",
        {
            "instance": NotifySplunk,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "splunk://db@apikey",
        {
            "instance": NotifySplunk,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "splunk://db@token",
        {
            "instance": NotifySplunk,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_splunk_urls():
    """NotifySplunk() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_splunk_blank_action():
    """NotifySplunk() treats a blank action as unset."""

    obj = NotifySplunk(apikey="abc123", routing_key="db", action="  ")
    assert obj.action == NotifySplunk.template_args["action"]["default"]


def test_plugin_splunk_action_case():
    """NotifySplunk() accepts action= and :key= mapping keys in any case."""
    obj = NotifySplunk(
        **NotifySplunk.parse_url("splunk://db@token?action=Res")
    )
    assert obj.action == "resolve"

    obj = NotifySplunk(
        **NotifySplunk.parse_url(
            "splunk://db@token?action=MAP&:Failure=critical"
        )
    )
    assert obj.action == "map"
    assert obj.mapping["failure"] == "CRITICAL"

    # The normalized values are written back by url()
    obj2 = NotifySplunk(**NotifySplunk.parse_url(obj.url()))
    assert obj2.action == "map"
    assert obj2.mapping == obj.mapping


@pytest.mark.parametrize(
    ("url", "entity_id"),
    [
        ("splunk://db@abc123/db", "db"),
        ("splunk://db@abc123/disk/db01", "disk/db01"),
        # The default is used when there is none
        ("splunk://db@abc123", "Apprise/db"),
    ],
)
@mock.patch("requests.post")
def test_plugin_splunk_entity_id_round_trip(mock_post, url, entity_id):
    """A URL rebuilt with url() notifies the same entity_id."""
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok, content=b""
    )

    obj = NotifySplunk(**NotifySplunk.parse_url(url))
    rebuilt = NotifySplunk(**NotifySplunk.parse_url(obj.url()))
    assert rebuilt.url_id() == obj.url_id()

    for service in (obj, rebuilt):
        assert service.notify(body="body")
        payload = loads(mock_post.call_args[1]["data"])
        assert payload["entity_id"] == entity_id
