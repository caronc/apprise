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

from datetime import datetime, timezone
import json
import logging
import os
from unittest.mock import Mock, patch

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, AppriseAttachment, NotifyType
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.base import _delivery_tracker
from apprise.plugins.twitter import NotifyTwitter

# Disable logging for a cleaner testing output
logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

TWITTER_SCREEN_NAME = "apprise"


# Our Testing URLs
apprise_url_tests = (
    ##################################
    # NotifyTwitter
    ##################################
    (
        "twitter://",
        {
            # Missing Consumer API Key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "twitter://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "twitter://consumer_key",
        {
            # Missing Keys
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "twitter://consumer_key/consumer_secret/",
        {
            # Missing Keys
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "twitter://consumer_key/consumer_secret/atoken1/",
        {
            # Missing Access Secret
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "twitter://consumer_key/consumer_secret/atoken2/access_secret",
        {
            # No user mean's we message ourselves
            "instance": NotifyTwitter,
            # Expected notify() response False (because we won't be able
            # to detect our user); default mock has no v2 data key
            "notify_response": False,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "x://c...y/****/a...2/****",
        },
    ),
    (
        (
            "twitter://consumer_key/consumer_secret/atoken3/access_secret"
            "?cache=no"
        ),
        {
            # No user mean's we message ourselves
            "instance": NotifyTwitter,
            # v2 whoami format: {"data": {"id": "...", "username": "..."}}
            "requests_response_text": {
                "data": {"id": "12345", "username": "test"},
                "media_id": 123,
            },
        },
    ),
    (
        "twitter://consumer_key/consumer_secret/atoken4/access_secret",
        {
            # No user mean's we message ourselves
            "instance": NotifyTwitter,
            # v2 whoami format
            "requests_response_text": {
                "data": {"id": "12345", "username": "test"},
                "media_id": 123,
            },
        },
    ),
    # A duplicate of the entry above, this will cause cache to be referenced
    (
        "twitter://consumer_key/consumer_secret/atoken5/access_secret",
        {
            # No user mean's we message ourselves
            "instance": NotifyTwitter,
            # v2 whoami format
            "requests_response_text": {
                "data": {"id": "12345", "username": "test"},
                "media_id": 123,
            },
        },
    ),
    # handle cases where the screen_name is missing from the response causing
    # an exception during parsing
    (
        "twitter://consumer_key/consumer_secret2/atoken6/access_secret",
        {
            # No user mean's we message ourselves
            "instance": NotifyTwitter,
            # v1.1-format response (missing "data" key) causes _whoami to fail
            "requests_response_text": {
                "id": 12345,
                "media_id": 123,
            },
            # due to a mangled response_text we'll fail
            "notify_response": False,
        },
    ),
    (
        "twitter://user@consumer_key/csecret2/atoken7/access_secret/-/%/",
        {
            # One Invalid User
            "instance": NotifyTwitter,
            # Expected notify() response False (because we won't be able
            # to detect our user)
            "notify_response": False,
        },
    ),
    (
        (
            "twitter://user@consumer_key/csecret/atoken8/access_secret"
            "?cache=No&batch=No"
        ),
        {
            # No Cache & No Batch
            "instance": NotifyTwitter,
            # v2 user lookup format
            "requests_response_text": {
                "data": [{"id": "12345", "username": "user"}]
            },
        },
    ),
    (
        "twitter://user@consumer_key/csecret/atoken9/access_secret",
        {
            # We're good!
            "instance": NotifyTwitter,
            # v2 user lookup format
            "requests_response_text": {
                "data": [{"id": "12345", "username": "user"}]
            },
        },
    ),
    (
        "twitter://user@consumer_key/csecret/atoken11/access_secret",
        {
            # We're identifying the same user we already sent to
            "instance": NotifyTwitter,
            "notify_response": False,
        },
    ),
    (
        "tweet://ckey/csecret/atoken12/access_secret",
        {
            # A Public Tweet
            "instance": NotifyTwitter,
        },
    ),
    (
        "twitter://user@ckey/csecret/atoken13/access_secret?mode=invalid",
        {
            # An invalid mode
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        (
            "twitter://usera@consumer_key/consumer_secret/atoken14/"
            "access_secret/user/?to=userb"
        ),
        {
            # We're good!
            "instance": NotifyTwitter,
            # v2 user lookup format with multiple entries and a garbage entry
            # to test exception handling
            "requests_response_text": {
                "data": [
                    {"id": "12345", "username": "usera"},
                    {"id": "12346", "username": "userb"},
                    {"id": "12347", "username": "user"},
                    {
                        # A garbage entry we can test exception handling on
                    },
                ]
            },
        },
    ),
    (
        "twitter://ckey/csecret/atoken15/access_secret",
        {
            "instance": NotifyTwitter,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "twitter://ckey/csecret/atoken16/access_secret",
        {
            "instance": NotifyTwitter,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
    (
        "twitter://ckey/csecret/atoken17/access_secret?mode=tweet",
        {
            "instance": NotifyTwitter,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def good_response(data):
    """Prepare a good response."""
    response = Mock()
    response.content = json.dumps(data)
    response.status_code = requests.codes.ok
    return response


def bad_response(data):
    """Prepare a bad response."""
    response = Mock()
    response.content = json.dumps(data)
    response.status_code = requests.codes.internal_server_error
    return response


@pytest.fixture
def twitter_url():
    ckey = "ckey"
    csecret = "csecret"
    akey = "akey"
    asecret = "asecret"
    url = f"twitter://{ckey}/{csecret}/{akey}/{asecret}"
    return url


@pytest.fixture
def good_message_response():
    """Prepare a good v2 whoami response."""
    # v2 /users/me format: {"data": {"id": "...", "username": "..."}}
    response = good_response(
        {
            "data": {
                "id": "9876",
                "username": TWITTER_SCREEN_NAME,
            }
        }
    )
    return response


@pytest.fixture
def bad_message_response():
    """Prepare a bad message response."""
    response = bad_response(
        {
            "errors": [
                {
                    "code": 999,
                    "message": "Something failed",
                }
            ]
        }
    )
    return response


@pytest.fixture
def good_media_response():
    """Prepare a good v2 media upload response."""
    # v2 /2/media/upload format: {"data": {"id": "...", ...}}
    response = Mock()
    response.content = json.dumps(
        {
            "data": {
                "id": "710511363345354753",
                "media_key": "3_710511363345354753",
                "expires_after_secs": 86400,
                "size": 11065,
            }
        }
    )
    response.status_code = requests.codes.ok
    return response


@pytest.fixture
def bad_media_response():
    """Prepare a bad media response."""
    response = bad_response(
        {
            "errors": [
                {
                    "code": 93,
                    "message": (
                        "This application is not allowed to access or "
                        "delete your direct messages."
                    ),
                }
            ]
        }
    )
    return response


@pytest.fixture(autouse=True)
def ensure_whoami_is_mocked(mocker, good_message_response):
    """
    Make sure requests to https://api.twitter.com/2/users/me
    do not escape the test harness, for all test case functions.
    """
    mock_get = mocker.patch("requests.get")
    mock_get.return_value = good_message_response


def test_plugin_twitter_urls():
    """NotifyTwitter() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_twitter_general(mocker):
    """NotifyTwitter() General Tests."""

    mock_get = mocker.patch("requests.get")
    mock_post = mocker.patch("requests.post")

    ckey = "ckey"
    csecret = "csecret"
    akey = "akey"
    asecret = "asecret"

    # v2 user lookup response: {"data": [{"id": "...", "username": "..."}]}
    user_lookup_obj = {
        "data": [
            {
                "username": TWITTER_SCREEN_NAME,
                "id": "9876",
            }
        ]
    }

    # Epoch time:
    epoch = datetime.fromtimestamp(0, timezone.utc)

    request = Mock()
    request.content = json.dumps(user_lookup_obj)
    request.status_code = requests.codes.ok
    request.headers = {
        "x-rate-limit-reset": (
            (datetime.now(timezone.utc) - epoch).total_seconds()
        ),
        "x-rate-limit-remaining": 1,
    }

    # Prepare Mock
    mock_get.return_value = request
    mock_post.return_value = request

    # Variation Initializations
    obj = NotifyTwitter(
        ckey=ckey,
        csecret=csecret,
        akey=akey,
        asecret=asecret,
        targets=TWITTER_SCREEN_NAME,
    )

    assert isinstance(obj, NotifyTwitter) is True
    assert isinstance(obj.url(), str) is True

    # apprise room was found
    assert obj.send(body="test") is True

    # Change our status code and try again
    request.status_code = 403
    assert obj.send(body="test") is False
    assert obj.ratelimit_remaining == 1

    # Return the status
    request.status_code = requests.codes.ok
    # Force a reset
    request.headers["x-rate-limit-remaining"] = 0
    # behind the scenes, it should cause us to update our rate limit
    assert obj.send(body="test") is True
    assert obj.ratelimit_remaining == 0

    # This should cause us to block
    request.headers["x-rate-limit-remaining"] = 10
    assert obj.send(body="test") is True
    assert obj.ratelimit_remaining == 10

    # Handle cases where we simply couldn't get this field
    del request.headers["x-rate-limit-remaining"]
    assert obj.send(body="test") is True
    # It remains set to the last value
    assert obj.ratelimit_remaining == 10

    # Reset our variable back to 1
    request.headers["x-rate-limit-remaining"] = 1

    # Handle cases where our epoch time is wrong
    del request.headers["x-rate-limit-reset"]
    assert obj.send(body="test") is True

    # Return our object, but place it in the future forcing us to block
    request.headers["x-rate-limit-reset"] = (
        datetime.now(timezone.utc) - epoch
    ).total_seconds() + 1
    request.headers["x-rate-limit-remaining"] = 0
    obj.ratelimit_remaining = 0
    assert obj.send(body="test") is True

    # Return our object, but place it in the future forcing us to block
    request.headers["x-rate-limit-reset"] = (
        datetime.now(timezone.utc) - epoch
    ).total_seconds() - 1
    request.headers["x-rate-limit-remaining"] = 0
    obj.ratelimit_remaining = 0
    assert obj.send(body="test") is True

    # Return our limits to always work
    request.headers["x-rate-limit-reset"] = (
        datetime.now(timezone.utc) - epoch
    ).total_seconds()
    request.headers["x-rate-limit-remaining"] = 1
    obj.ratelimit_remaining = 1

    # Alter pending targets
    obj.targets.append("usera")
    user_lookup_obj["data"].append({"username": "usera", "id": "9877"})
    # Response still in v2 user_lookup format from above
    request.content = json.dumps(user_lookup_obj)

    assert obj.send(body="test") is True

    # Flush our cache forcing it is re-creating
    obj._user_cache = {}
    assert obj.send(body="test") is True

    # Cause content response to be None
    request.content = None
    assert obj.send(body="test") is True

    # Invalid JSON
    request.content = "{"
    assert obj.send(body="test") is True

    # Return it to a parseable string
    request.content = "{}"

    results = NotifyTwitter.parse_url(
        f"twitter://{ckey}/{csecret}/{akey}/{asecret}?to={TWITTER_SCREEN_NAME}"
    )
    assert isinstance(results, dict) is True
    assert TWITTER_SCREEN_NAME in results["targets"]

    # Valid JSON response; send succeeds
    assert obj.send(body="test") is True

    # Set ourselves up to handle whoami calls

    # Flush out our cache
    obj._user_cache = {}

    # v2 whoami response: {"data": {"id": "...", "username": "..."}}
    whoami_obj = {
        "data": {
            "username": TWITTER_SCREEN_NAME,
            "id": "9876",
        }
    }
    request.content = json.dumps(whoami_obj)

    obj = NotifyTwitter(ckey=ckey, csecret=csecret, akey=akey, asecret=asecret)

    assert obj.send(body="test") is True

    # Alter the key forcing us to look up a new value of ourselves again
    obj._user_cache = {}
    obj._whoami_cache = None
    obj.ckey = "different.then.it.was"
    assert obj.send(body="test") is True

    obj._whoami_cache = None
    obj.ckey = "different.again"
    assert obj.send(body="test") is True


def test_plugin_twitter_garbage_responses(mocker):
    """Verify garbage/invalid server responses are handled gracefully."""

    mock_get = mocker.patch("requests.get")
    mock_post = mocker.patch("requests.post")

    ckey = "ckey"
    csecret = "csecret"
    akey = "akey"
    asecret = "asecret"

    # Base request mock returning HTTP 200
    request = Mock()
    request.status_code = requests.codes.ok
    request.headers = {}

    mock_get.return_value = request
    mock_post.return_value = request

    # No targets -> _send_dm calls _whoami
    obj = NotifyTwitter(ckey=ckey, csecret=csecret, akey=akey, asecret=asecret)

    # _whoami: None content -> TypeError in loads() -> content = {}
    # -> no "data" key in {} -> KeyError caught -> _whoami returns {}
    request.content = None
    assert obj.send(body="test") is False

    # _whoami: malformed JSON -> ValueError in loads() -> content = {}
    # -> same path as above
    obj._whoami_cache = None
    request.content = "{"
    assert obj.send(body="test") is False

    # _whoami: valid JSON but v1.1-style response (missing "data" key)
    # -> KeyError in _whoami -> caught -> returns {}
    obj._whoami_cache = None
    request.content = json.dumps({"screen_name": "apprise", "id": 9876})
    assert obj.send(body="test") is False

    # Has targets -> _send_dm calls _user_lookup
    obj2 = NotifyTwitter(
        ckey=ckey,
        csecret=csecret,
        akey=akey,
        asecret=asecret,
        targets=TWITTER_SCREEN_NAME,
    )

    # _user_lookup: response is a list, not a dict
    # -> treated as an empty reply -> no results
    request.content = json.dumps(
        [{"id": "9876", "username": TWITTER_SCREEN_NAME}]
    )
    assert obj2.send(body="test") is False

    # _user_lookup: the request was refused -> continue -> no results
    request.status_code = requests.codes.internal_server_error
    assert obj2.send(body="test") is False
    request.status_code = requests.codes.ok

    # _fetch: json=False with a non-None payload -> raw body path
    request.content = json.dumps({})
    postokay, _ = obj._fetch(
        "https://api.twitter.com/2/tweets",
        payload="raw=data",
        json=False,
    )
    assert postokay is True

    # _fetch: HTTP 201 Created is treated as success (v2 POST endpoints)
    request.status_code = requests.codes.created
    request.content = json.dumps({"data": {"id": "1"}})
    postokay, _response = obj._fetch(
        "https://api.twitter.com/2/tweets",
        payload={"text": "hi"},
    )
    assert postokay is True


def test_plugin_twitter_edge_cases():
    """NotifyTwitter() Edge Cases."""

    with pytest.raises(AppriseImproperlyConfigured):
        NotifyTwitter(ckey=None, csecret=None, akey=None, asecret=None)

    with pytest.raises(AppriseImproperlyConfigured):
        NotifyTwitter(ckey="value", csecret=None, akey=None, asecret=None)

    with pytest.raises(AppriseImproperlyConfigured):
        NotifyTwitter(ckey="value", csecret="value", akey=None, asecret=None)

    with pytest.raises(AppriseImproperlyConfigured):
        NotifyTwitter(
            ckey="value", csecret="value", akey="value", asecret=None
        )

    assert isinstance(
        NotifyTwitter(
            ckey="value", csecret="value", akey="value", asecret="value"
        ),
        NotifyTwitter,
    )

    assert isinstance(
        NotifyTwitter(
            ckey="value",
            csecret="value",
            akey="value",
            asecret="value",
            user="l2gnux",
        ),
        NotifyTwitter,
    )

    # Invalid Target User
    obj = NotifyTwitter(
        ckey="value",
        csecret="value",
        akey="value",
        asecret="value",
        targets="%G@rB@g3",
    )

    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is False
    )


def test_plugin_twitter_dm_caching(
    mocker, twitter_url, good_message_response, good_media_response
):
    """Verify that the `NotifyTwitter.{_user_cache,_whoami_cache}` caches work
    as intended."""

    # This is the request to `https://api.twitter.com/2/users/me`.
    # Explicitly mock it here so the calls to it can be evaluated.
    mock_get = mocker.patch("requests.get")
    mock_get.return_value = good_message_response

    # This test case submits two notifications, so make sure to provide two
    # mocked responses.
    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = [good_message_response, good_message_response]

    # Make sure to start with empty caches.
    if hasattr(NotifyTwitter, "_user_cache"):
        NotifyTwitter._user_cache = {}
    if hasattr(NotifyTwitter, "_whoami_cache"):
        NotifyTwitter._whoami_cache = {}

    # Create application objects.
    obj = Apprise.instantiate(twitter_url)

    # Send the first notification.
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # Test call counts.
    assert mock_get.call_count == 1
    assert (
        # v2 current-user endpoint replaced v1.1 verify_credentials
        mock_get.call_args_list[0][0][0]
        == "https://api.twitter.com/2/users/me"
    )

    assert mock_post.call_count == 1
    # v2 DM endpoint; user id "9876" comes from good_message_response
    assert (
        mock_post.call_args_list[0][0][0]
        == "https://api.twitter.com/2/dm_conversations/with/9876/messages"
    )

    # Reset the mocks to start counting calls from scratch.
    mock_get.reset_mock()
    mock_post.reset_mock()

    # Send another notification.
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # Calls to `users/me` will get cached by `NotifyTwitter`.
    # So, the `GET` request to `users/me` should only have been
    # issued once.
    assert mock_get.call_count == 0
    assert mock_post.call_count == 1


def test_plugin_twitter_dm_attachments_basic(
    mocker, twitter_url, good_message_response, good_media_response
):
    """
    NotifyTwitter() DM Attachment Checks - Basic
    """

    mock_get = mocker.patch("requests.get")
    mock_post = mocker.patch("requests.post")

    # Epoch time:
    epoch = datetime.fromtimestamp(0, timezone.utc)
    mock_get.return_value = good_message_response
    mock_post.return_value.headers = {
        "x-rate-limit-reset": (
            (datetime.now(timezone.utc) - epoch).total_seconds()
        ),
        "x-rate-limit-remaining": 1,
    }

    # The first response is for uploading the attachment,
    # the second one for posting the actual message.
    mock_post.side_effect = [good_media_response, good_message_response]

    # Create application objects.
    obj = Apprise.instantiate(twitter_url)
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))

    # Send our notification.
    tracker_token = _delivery_tracker.set(set())
    try:
        assert (
            bool(
                obj.notify(
                    body="body",
                    title="title",
                    notify_type=NotifyType.INFO,
                    attach=attach,
                )
            )
            is True
        )
    finally:
        _delivery_tracker.reset(tracker_token)

    # Test call counts.
    assert mock_get.call_count == 1
    assert (
        # v2 whoami endpoint
        mock_get.call_args_list[0][0][0]
        == "https://api.twitter.com/2/users/me"
    )

    assert mock_post.call_count == 2
    assert (
        # v2 media upload endpoint (available on all access tiers)
        mock_post.call_args_list[0][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        # v2 DM endpoint; user id "9876" comes from good_message_response
        mock_post.call_args_list[1][0][0]
        == "https://api.twitter.com/2/dm_conversations/with/9876/messages"
    )


def test_plugin_twitter_dm_attachments_message_fails(
    mocker, twitter_url, good_media_response, bad_message_response
):
    """Test case with a bad media response."""

    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = [good_media_response, bad_message_response]

    # Create application objects.
    obj = Apprise.instantiate(twitter_url)
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))

    # Send our notification; it will fail because of the message response.
    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is False
    )

    assert mock_post.call_count == 2
    assert (
        # v2 media upload endpoint (available on all access tiers)
        mock_post.call_args_list[0][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        # v2 DM endpoint; user id "9876" comes from good_message_response
        mock_post.call_args_list[1][0][0]
        == "https://api.twitter.com/2/dm_conversations/with/9876/messages"
    )


def test_plugin_twitter_dm_attachments_upload_fails(
    mocker, twitter_url, good_message_response, bad_media_response
):
    """Test case where upload fails."""

    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = [bad_media_response, good_message_response]

    # Create application objects.
    obj = Apprise.instantiate(twitter_url)
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))

    # Send our notification; it will fail because of the media response.
    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is False
    )

    # Test call counts.
    assert mock_post.call_count == 1
    assert (
        mock_post.call_args_list[0][0][0] == "https://api.x.com/2/media/upload"
    )


def test_plugin_twitter_dm_attachments_invalid_attachment(
    mocker, twitter_url, good_message_response
):
    """Test case with an invalid attachment."""

    mock_post: Mock = mocker.patch("requests.post")
    mock_post.side_effect = [good_media_response, good_message_response]

    # Create application objects.
    # An invalid attachment will cause a failure.
    obj = Apprise.instantiate(twitter_url)
    attach = AppriseAttachment(
        os.path.join(TEST_VAR_DIR, "/invalid/path/to/an/invalid/file.jpg")
    )

    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is False
    )

    # Verify no post requests have been issued, because attachment is not good.
    assert mock_post.mock_calls == []


def test_plugin_twitter_dm_attachments_multiple(
    mocker, twitter_url, good_message_response, good_media_response
):
    """Verify multiple attachments are included with a direct message."""

    mock_post = mocker.patch("requests.post")

    mock_post.side_effect = [
        good_media_response,
        good_media_response,
        good_media_response,
        good_media_response,
        good_message_response,
        good_message_response,
        good_message_response,
        good_message_response,
    ]

    # 4 images are produced
    attach = [
        os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
        os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
        os.path.join(TEST_VAR_DIR, "apprise-test.jpeg"),
        os.path.join(TEST_VAR_DIR, "apprise-test.png"),
        # This one is not supported, so it's ignored gracefully
        os.path.join(TEST_VAR_DIR, "apprise-test.mp4"),
    ]

    # Create application objects.
    obj = Apprise.instantiate(twitter_url)

    tracker_token = _delivery_tracker.set(set())
    try:
        assert (
            bool(
                obj.notify(
                    body="body",
                    title="title",
                    notify_type=NotifyType.INFO,
                    attach=attach,
                )
            )
            is True
        )
    finally:
        _delivery_tracker.reset(tracker_token)

    assert mock_post.call_count == 8
    # First 4 calls are v2 media uploads
    assert (
        mock_post.call_args_list[0][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[1][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[2][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[3][0][0] == "https://api.x.com/2/media/upload"
    )
    # Last 4 calls are DM sends via v2 endpoint; user id "9876" from
    # good_message_response
    assert (
        mock_post.call_args_list[4][0][0]
        == "https://api.twitter.com/2/dm_conversations/with/9876/messages"
    )
    assert (
        mock_post.call_args_list[5][0][0]
        == "https://api.twitter.com/2/dm_conversations/with/9876/messages"
    )
    assert (
        mock_post.call_args_list[6][0][0]
        == "https://api.twitter.com/2/dm_conversations/with/9876/messages"
    )
    assert (
        mock_post.call_args_list[7][0][0]
        == "https://api.twitter.com/2/dm_conversations/with/9876/messages"
    )


def test_plugin_twitter_dm_attachments_multiple_oserror(
    mocker, twitter_url, good_message_response, good_media_response
):
    """Verify a file error during multi-attachment DM delivery is handled."""

    # Inject an `OSError` into the middle of the operation.
    mock_post = mocker.patch("requests.post")
    mock_post.side_effect = [good_media_response, OSError()]

    # 2 images are produced
    attach = [
        os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
        os.path.join(TEST_VAR_DIR, "apprise-test.png"),
        # This one is not supported, so it's ignored gracefully
        os.path.join(TEST_VAR_DIR, "apprise-test.mp4"),
    ]

    # Create application objects.
    obj = Apprise.instantiate(twitter_url)

    # We'll fail to send this time
    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is False
    )

    assert mock_post.call_count == 2
    assert (
        mock_post.call_args_list[0][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[1][0][0] == "https://api.x.com/2/media/upload"
    )


@patch("requests.post")
def test_plugin_twitter_tweet_attachments_basic(
    mock_post, twitter_url, good_message_response, good_media_response
):
    """
    NotifyTwitter() Tweet Attachment Checks - Basic
    """

    mock_post.side_effect = [good_media_response, good_message_response]

    # Create application objects.
    twitter_url += "?mode=tweet"
    obj = Apprise.instantiate(twitter_url)
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))

    # Send our notification
    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is True
    )

    # Verify API calls.
    assert mock_post.call_count == 2
    assert (
        # v2 media upload endpoint (available on all access tiers)
        mock_post.call_args_list[0][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        # v2 tweet endpoint
        mock_post.call_args_list[1][0][0] == "https://api.twitter.com/2/tweets"
    )


@patch("requests.post")
def test_plugin_twitter_tweet_attachments_more_logging(
    mock_post, twitter_url, good_media_response
):
    """
    NotifyTwitter() Tweet Attachment Checks - More logging
    """

    # v2 tweet response: {"data": {"id": "...", "text": "..."}}
    good_tweet_response = good_response(
        {
            "data": {
                "id": "12345",
                "text": "body",
            },
        }
    )

    mock_post.side_effect = [good_media_response, good_tweet_response]

    # Create application objects.
    twitter_url += "?mode=tweet"
    obj = Apprise.instantiate(twitter_url)
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))

    # Send our notification
    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is True
    )

    # Verify API calls.
    assert mock_post.call_count == 2
    assert (
        mock_post.call_args_list[0][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[1][0][0] == "https://api.twitter.com/2/tweets"
    )


@patch("requests.post")
def test_plugin_twitter_tweet_attachments_bad_message_response(
    mock_post, twitter_url, good_media_response, bad_message_response
):
    """Verify a failed tweet response fails attachment delivery."""

    mock_post.side_effect = [good_media_response, bad_message_response]

    # Create application objects.
    twitter_url += "?mode=tweet"
    obj = Apprise.instantiate(twitter_url)
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))

    # Our notification will fail now since our tweet will error out.
    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is False
    )

    # Verify API calls.
    assert mock_post.call_count == 2
    assert (
        mock_post.call_args_list[0][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[1][0][0] == "https://api.twitter.com/2/tweets"
    )


@patch("requests.post")
def test_plugin_twitter_unparseable_attachment_error(
    mock_post, twitter_url, good_media_response
):
    """Verify an unparseable tweet failure response is handled."""

    bad_message_response = bad_response("")
    mock_post.side_effect = [good_media_response, bad_message_response]

    # Create application objects.
    twitter_url += "?mode=tweet"
    obj = Apprise.instantiate(twitter_url)
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))

    # The notification will fail now since the tweet will error out.
    # This is the same test as above, except that the error response is not
    # parseable.
    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is False
    )

    # Verify API calls.
    assert mock_post.call_count == 2
    assert (
        mock_post.call_args_list[0][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[1][0][0] == "https://api.twitter.com/2/tweets"
    )


@patch("requests.post")
def test_plugin_twitter_tweet_attachments_upload_fails(
    mock_post, twitter_url, good_media_response
):
    """Verify a failed media upload prevents tweet delivery."""

    # Prepare a bad tweet response.
    bad_tweet_response = bad_response({})

    # Test case where upload fails.
    mock_post.side_effect = [good_media_response, bad_tweet_response]

    # Create application objects.
    twitter_url += "?mode=tweet"
    obj = Apprise.instantiate(twitter_url)
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))

    # Send our notification; it will fail because of the message response.
    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is False
    )

    # Verify API calls.
    assert mock_post.call_count == 2
    assert (
        mock_post.call_args_list[0][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[1][0][0] == "https://api.twitter.com/2/tweets"
    )


@patch("requests.post")
def test_plugin_twitter_tweet_attachments_invalid_attachment(
    mock_post, twitter_url, good_message_response, good_media_response
):
    """Verify an invalid tweet attachment is rejected cleanly."""

    mock_post.side_effect = [good_media_response, good_message_response]

    # Create application objects.
    twitter_url += "?mode=tweet"
    obj = Apprise.instantiate(twitter_url)
    attach = AppriseAttachment(
        os.path.join(TEST_VAR_DIR, "/invalid/path/to/an/invalid/file.jpg")
    )

    # An invalid attachment will cause a failure.
    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is False
    )

    # No post request as attachment is not good.
    assert mock_post.call_count == 0


@patch("requests.post")
def test_plugin_twitter_tweet_attachments_multiple_batch(
    mock_post, twitter_url, good_message_response, good_media_response
):
    """Verify multiple tweet attachments are sent in batch mode."""

    mock_post.side_effect = [
        good_media_response,
        good_media_response,
        good_media_response,
        good_media_response,
        good_message_response,
        good_message_response,
        good_message_response,
        good_message_response,
    ]

    # instantiate our object
    obj = Apprise.instantiate(twitter_url + "?mode=tweet")

    # 4 images are produced
    attach = [
        os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
        os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
        os.path.join(TEST_VAR_DIR, "apprise-test.jpeg"),
        os.path.join(TEST_VAR_DIR, "apprise-test.png"),
        # This one is not supported, so it's ignored gracefully
        os.path.join(TEST_VAR_DIR, "apprise-test.mp4"),
    ]

    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is True
    )

    assert mock_post.call_count == 7
    assert (
        mock_post.call_args_list[0][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[1][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[2][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[3][0][0] == "https://api.x.com/2/media/upload"
    )
    # v2 tweet endpoint
    assert (
        mock_post.call_args_list[4][0][0] == "https://api.twitter.com/2/tweets"
    )
    assert (
        mock_post.call_args_list[5][0][0] == "https://api.twitter.com/2/tweets"
    )
    # The 2 images are grouped together (batch mode)
    assert (
        mock_post.call_args_list[6][0][0] == "https://api.twitter.com/2/tweets"
    )


@patch("requests.post")
def test_plugin_twitter_tweet_attachments_multiple_nobatch(
    mock_post, twitter_url, good_message_response, good_media_response
):
    """Verify multiple tweet attachments are sent without batch mode."""

    mock_post.side_effect = [
        good_media_response,
        good_media_response,
        good_media_response,
        good_media_response,
        good_message_response,
        good_message_response,
        good_message_response,
        good_message_response,
    ]

    # instantiate our object (without a batch mode)
    obj = Apprise.instantiate(twitter_url + "?mode=tweet&batch=no")

    # 4 images are produced
    attach = [
        os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
        os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
        os.path.join(TEST_VAR_DIR, "apprise-test.jpeg"),
        os.path.join(TEST_VAR_DIR, "apprise-test.png"),
        # This one is not supported, so it's ignored gracefully
        os.path.join(TEST_VAR_DIR, "apprise-test.mp4"),
    ]

    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is True
    )

    assert mock_post.call_count == 8
    assert (
        mock_post.call_args_list[0][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[1][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[2][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[3][0][0] == "https://api.x.com/2/media/upload"
    )
    # v2 tweet endpoint (one per image, no batching)
    assert (
        mock_post.call_args_list[4][0][0] == "https://api.twitter.com/2/tweets"
    )
    assert (
        mock_post.call_args_list[5][0][0] == "https://api.twitter.com/2/tweets"
    )
    assert (
        mock_post.call_args_list[6][0][0] == "https://api.twitter.com/2/tweets"
    )
    assert (
        mock_post.call_args_list[7][0][0] == "https://api.twitter.com/2/tweets"
    )


@patch("requests.post")
def test_plugin_twitter_tweet_attachments_multiple_oserror(
    mock_post, twitter_url, good_media_response
):
    """Verify file errors during multi-attachment tweets are handled."""

    # We have an OSError thrown in the middle of our preparation
    mock_post.side_effect = [good_media_response, OSError()]

    # 2 images are produced
    attach = [
        os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
        os.path.join(TEST_VAR_DIR, "apprise-test.png"),
        # This one is not supported, so it's ignored gracefully
        os.path.join(TEST_VAR_DIR, "apprise-test.mp4"),
    ]

    # We'll fail to send this time
    obj = Apprise.instantiate(twitter_url + "?mode=tweet")
    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is False
    )

    assert mock_post.call_count == 2
    assert (
        mock_post.call_args_list[0][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[1][0][0] == "https://api.x.com/2/media/upload"
    )


@patch("requests.post")
def test_plugin_twitter_tweet_attachments_jpeg_before_gif(
    mock_post, twitter_url, good_media_response
):
    """
    Verify that when PNG/JPEG attachments precede a GIF in batch mode,
    the accumulated PNG/JPEG batch is flushed first, then the GIF is
    emitted alone.  This exercises the ``if batch:`` flush branch inside
    the non-batchable (GIF) path of _send_tweet.
    """

    # v2 tweet response
    good_tweet_response = good_response(
        {"data": {"id": "12345", "text": "body"}}
    )

    # 3 uploads (jpeg, png, gif) + 2 tweet sends = 5 post calls
    mock_post.side_effect = [
        good_media_response,
        good_media_response,
        good_media_response,
        good_tweet_response,
        good_tweet_response,
    ]

    # instantiate in tweet + batch mode
    obj = Apprise.instantiate(twitter_url + "?mode=tweet")

    # jpeg and png come first, then gif -- the gif triggers a flush of
    # the pending jpeg/png batch before being emitted in its own tweet
    attach = [
        os.path.join(TEST_VAR_DIR, "apprise-test.jpeg"),
        os.path.join(TEST_VAR_DIR, "apprise-test.png"),
        os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
    ]

    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is True
    )

    # 3 media uploads + 2 tweet sends
    assert mock_post.call_count == 5
    # First 3 are v2 media uploads
    assert (
        mock_post.call_args_list[0][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[1][0][0] == "https://api.x.com/2/media/upload"
    )
    assert (
        mock_post.call_args_list[2][0][0] == "https://api.x.com/2/media/upload"
    )
    # jpeg + png batched into one tweet
    assert (
        mock_post.call_args_list[3][0][0] == "https://api.twitter.com/2/tweets"
    )
    # gif emitted alone in its own tweet
    assert (
        mock_post.call_args_list[4][0][0] == "https://api.twitter.com/2/tweets"
    )


@patch("apprise.plugins.base.time.sleep")
@patch("requests.post")
def test_plugin_twitter_tweet_retry(
    mock_post,
    mock_sleep,
    twitter_url,
    good_message_response,
    bad_message_response,
    good_media_response,
):
    """A retry only re-posts the tweet that failed."""

    # Tweet 1 posts, tweet 2 fails, then the retry posts tweet 2 alone
    tweets = [
        good_message_response,
        bad_message_response,
        good_message_response,
    ]

    def _post(url, *args, **kwargs):
        return (
            good_media_response
            if url == "https://api.x.com/2/media/upload"
            else tweets.pop(0)
        )

    mock_post.side_effect = _post

    aobj = Apprise()
    assert aobj.add(twitter_url + "?mode=tweet&batch=no&retry=2&wait=0")

    # Each gif is its own tweet
    attach = [
        os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
        os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
    ]
    assert bool(aobj.notify(body="body", attach=attach)) is True

    texts = [
        json.loads(call[1]["data"])["text"]
        for call in mock_post.call_args_list
        if call[0][0] == "https://api.twitter.com/2/tweets"
    ]

    # The first tweet was never repeated
    assert texts == ["body", "02/02", "02/02"]
    assert not tweets


@patch("apprise.plugins.base.time.sleep")
@patch("requests.post")
def test_plugin_twitter_dm_retry(
    mock_post,
    mock_sleep,
    twitter_url,
    good_message_response,
    bad_message_response,
    good_media_response,
):
    """A retry only re-sends the direct message that failed."""

    # DM 1 is sent, DM 2 fails, then the retry sends DM 2 alone
    messages = [
        good_message_response,
        bad_message_response,
        good_message_response,
    ]

    def _post(url, *args, **kwargs):
        return (
            good_media_response
            if url == "https://api.x.com/2/media/upload"
            else messages.pop(0)
        )

    mock_post.side_effect = _post

    aobj = Apprise()
    assert aobj.add(twitter_url + "?mode=dm&retry=2&wait=0")

    attach = [
        os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
        os.path.join(TEST_VAR_DIR, "apprise-test.png"),
    ]
    assert bool(aobj.notify(body="body", attach=attach)) is True

    texts = [
        json.loads(call[1]["data"])["text"]
        for call in mock_post.call_args_list
        if call[0][0].endswith("/messages")
    ]

    # The first message was never repeated
    assert texts == ["body", "02/02", "02/02"]
    assert not messages


def test_plugin_twitter_mode_case():
    """NotifyTwitter() accepts mode= in any case."""
    obj = Apprise.instantiate("twitter://ckey/csecret/akey/asecret?mode=Tweet")
    assert isinstance(obj, NotifyTwitter)
    assert obj.mode == "tweet"

    # Surrounding whitespace is accepted too
    obj = NotifyTwitter(
        ckey="ckey",
        csecret="csecret",
        akey="akey",
        asecret="asecret",
        mode=" DM ",
    )
    assert obj.mode == "dm"

    # The normalized value is written back by url()
    obj2 = Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyTwitter)
    assert obj2.mode == "dm"


@patch("requests.post")
def test_plugin_twitter_invalid_recipients_kept(mock_post):
    """Invalid users never turn into a message to ourselves."""
    base = "twitter://ckey/csecret/akey/asecret"

    # No users given (or only separators); we notify ourselves
    for url in (base, base + "?to=,%20,"):
        obj = Apprise.instantiate(url)
        assert obj.targets == []
        assert obj.invalid_targets == []
        assert len(obj) == 1

    # Every user is invalid; nobody is notified, even after a round trip
    obj = Apprise.instantiate(base + "/-/%25?mode=dm")
    obj2 = Apprise.instantiate(obj.url(privacy=False))
    for o in (obj, obj2):
        assert o.targets == []
        assert o.invalid_targets == ["%", "-"]
        assert len(o) == 1
        assert o.notify(body="hello") is False

    assert mock_post.call_count == 0


@patch("requests.get")
def test_plugin_twitter_unusable_user_lookup(mock_get):
    """A lookup without a list of users finds nobody."""
    mock_get.return_value = Mock(
        status_code=requests.codes.ok,
        headers={},
        content=json.dumps({"data": None}),
    )

    obj = NotifyTwitter(ckey="a", csecret="b", akey="c", asecret="d")
    assert obj._user_lookup([TWITTER_SCREEN_NAME]) == {}


@patch("requests.post")
@patch("requests.get")
def test_plugin_twitter_dm_missing_user(mock_get, mock_post):
    """A user that isn't found fails the send, but others are notified."""

    def reply(name, user_id):
        """Build a user lookup reply."""
        return Mock(
            status_code=requests.codes.ok,
            headers={},
            content=json.dumps({"data": [{"id": user_id, "username": name}]}),
        )

    mock_post.return_value = Mock(
        status_code=requests.codes.created, headers={}, content=b"{}"
    )
    keys = {"ckey": "a", "csecret": "b", "akey": "c", "asecret": "d"}

    # One user is missing
    mock_get.side_effect = [reply("user1", "1")]
    obj = NotifyTwitter(targets=["user1", "user2"], **keys)
    assert obj.notify(body="test") is False
    assert mock_post.call_count == 1

    # The missing user is found when we try again
    mock_post.reset_mock()
    mock_get.side_effect = [reply("user1", "1"), reply("user2", "2")]
    obj = NotifyTwitter(targets=["user1", "user2"], retry=1, **keys)
    aobj = Apprise()
    aobj.add(obj)
    assert bool(aobj.notify(body="test")) is True

    # Each user was notified once
    urls = [call[0][0] for call in mock_post.call_args_list]
    assert [url.split("/")[-2] for url in urls] == ["1", "2"]


@patch("requests.post")
@patch("requests.get")
def test_plugin_twitter_dm_username_case(mock_get, mock_post):
    """A user is found no matter which letter case was used."""
    mock_get.return_value = Mock(
        status_code=requests.codes.ok,
        headers={},
        content=json.dumps({"data": [{"id": "1", "username": "UserOne"}]}),
    )
    mock_post.return_value = Mock(
        status_code=requests.codes.created, headers={}, content=b"{}"
    )

    obj = NotifyTwitter(
        ckey="a", csecret="b", akey="c", asecret="d", targets="userone"
    )
    assert obj.notify(body="test") is True
    assert mock_post.call_count == 1

    # The user is remembered, so a second message needs no lookup
    assert obj.notify(body="test") is True
    assert mock_post.call_count == 2
    assert mock_get.call_count == 1


@patch("requests.post")
@patch("requests.get")
def test_plugin_twitter_dm_retry_username_case(mock_get, mock_post):
    """A retry only looks up the missing user, whatever the letter case."""
    mock_get.side_effect = [
        Mock(
            status_code=requests.codes.ok,
            headers={},
            content=json.dumps({"data": [{"id": i, "username": name}]}),
        )
        for i, name in (("1", "UserOne"), ("2", "UserTwo"))
    ]
    mock_post.return_value = Mock(
        status_code=requests.codes.created, headers={}, content=b"{}"
    )

    obj = NotifyTwitter(
        ckey="a",
        csecret="b",
        akey="c",
        asecret="d",
        targets=["userone", "usertwo"],
        retry=1,
    )
    aobj = Apprise()
    aobj.add(obj)
    assert bool(aobj.notify(body="test")) is True

    # Only the missing user was asked for the second time
    assert mock_get.call_args_list[1][0][0].endswith("?usernames=usertwo")

    # Each user was notified once
    urls = [call[0][0] for call in mock_post.call_args_list]
    assert [url.split("/")[-2] for url in urls] == ["1", "2"]


@patch("requests.post")
@patch("requests.get")
def test_plugin_twitter_dm_unusable_username(mock_get, mock_post):
    """A user without a usable name is ignored, others are notified."""
    mock_post.return_value = Mock(
        status_code=requests.codes.created, headers={}, content=b"{}"
    )
    keys = {"ckey": "a", "csecret": "b", "akey": "c", "asecret": "d"}

    # One good user alongside bad ones
    mock_get.return_value = Mock(
        status_code=requests.codes.ok,
        headers={},
        content=json.dumps(
            {
                "data": [
                    {"id": "8", "username": None},
                    {"id": "9", "username": 42},
                    {"id": "1", "username": "user1"},
                ]
            }
        ),
    )
    obj = NotifyTwitter(targets="user1", **keys)
    assert obj.notify(body="test") is True

    # The remembered users are safe to use again
    assert obj.notify(body="test") is True
    urls = [call[0][0] for call in mock_post.call_args_list]
    assert [url.split("/")[-2] for url in urls] == ["1", "1"]

    # Our own account has no usable name
    mock_post.reset_mock()
    mock_get.return_value = Mock(
        status_code=requests.codes.ok,
        headers={},
        content=json.dumps({"data": {"id": "1", "username": None}}),
    )
    obj = NotifyTwitter(**keys)
    assert obj.notify(body="test") is False
    assert mock_post.call_count == 0
    assert obj._user_cache == {}
