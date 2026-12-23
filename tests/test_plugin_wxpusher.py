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
import os
from unittest import mock

from helpers import AppriseURLTester
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.wxpusher import NotifyWxPusher

logging.disable(logging.CRITICAL)

WXPUSHER_GOOD_RESPONSE = dumps({"code": 1000})
WXPUSHER_BAD_RESPONSE = dumps({"code": 99})

# Simple Push answers with one row per SPT it accepted
WXPUSHER_SPT_RESPONSE = dumps({"code": 1000, "data": [{"code": 1000}]})


# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# Our Testing URLs
apprise_url_tests = (
    (
        "wxpusher://",
        {
            # No token specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "wxpusher://:@/",
        {
            # invalid url
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "wxpusher://invalid",
        {
            # invalid app token
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "wxpusher://AT_appid/123/",
        {
            # invalid 'to' phone number
            "instance": NotifyWxPusher,
            # Notify will fail because it couldn't send to anyone
            "response": False,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "wxpusher://****/123/",
            # Our response expected server response
            "requests_response_text": WXPUSHER_GOOD_RESPONSE,
        },
    ),
    (
        "wxpusher://AT_appid/%20/%20/",
        {
            # invalid 'to' phone number
            "instance": NotifyWxPusher,
            # Notify will fail because it couldn't send to anyone
            "response": False,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "wxpusher://****/",
            # Our response expected server response
            "requests_response_text": WXPUSHER_GOOD_RESPONSE,
        },
    ),
    (
        "wxpusher://AT_appid/123/",
        {
            # one phone number will notify ourselves
            "instance": NotifyWxPusher,
            # Our response expected server response
            "requests_response_text": WXPUSHER_GOOD_RESPONSE,
        },
    ),
    (
        "wxpusher://123?token=AT_abc1234",
        {
            # pass our token in as an argument and our host actually becomes a
            # target
            "instance": NotifyWxPusher,
            # Our response expected server response
            "requests_response_text": WXPUSHER_GOOD_RESPONSE,
        },
    ),
    (
        "wxpusher://?token=AT_abc1234",
        {
            # slightly different then test above; a token is defined, but
            # there are no targets
            "instance": NotifyWxPusher,
            # Notify will fail because it couldn't send to anyone
            "response": False,
            # Our response expected server response
            "requests_response_text": WXPUSHER_GOOD_RESPONSE,
        },
    ),
    (
        "wxpusher://?token=AT_abc1234&to=UID_abc",
        {
            # all kwargs to load url with
            "instance": NotifyWxPusher,
            # Our response expected server response
            "requests_response_text": WXPUSHER_GOOD_RESPONSE,
        },
    ),
    (
        "wxpusher://AT_appid/UID_abcd/",
        {
            # a valid contact
            "instance": NotifyWxPusher,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "wxpusher://****/UID_abcd",
            # Our response expected server response
            "requests_response_text": WXPUSHER_GOOD_RESPONSE,
        },
    ),
    (
        "wxpusher://AT_appid/@/#/,/",
        {
            # Test case where we provide bad data
            "instance": NotifyWxPusher,
            # Our failed response
            "requests_response_text": WXPUSHER_GOOD_RESPONSE,
            # as a result, we expect a failed notification
            "response": False,
        },
    ),
    (
        "wxpusher://AT_appid/123/",
        {
            # Test case where we get a bad response
            "instance": NotifyWxPusher,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "wxpusher://****/123",
            # Our failed response
            "requests_response_text": WXPUSHER_BAD_RESPONSE,
            # as a result, we expect a failed notification
            "response": False,
        },
    ),
    (
        "wxpusher://AT_appid/UID_345/",
        {
            # Test case where we get a bad response
            "instance": NotifyWxPusher,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "wxpusher://****/UID_345",
            # Our failed response
            "requests_response_text": None,
            # as a result, we expect a failed notification
            "response": False,
        },
    ),
    (
        "wxpusher://AT_appid/UID_345/",
        {
            # Test case where we get a bad response
            "instance": NotifyWxPusher,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "wxpusher://****/UID_345",
            # Our failed response (bad json)
            "requests_response_text": "{",
            # as a result, we expect a failed notification
            "response": False,
        },
    ),
    (
        "wxpusher://AT_appid/?to={},{}".format("2" * 11, "3" * 11),
        {
            # use get args to acomplish the same thing
            "instance": NotifyWxPusher,
            # Our response expected server response
            "requests_response_text": WXPUSHER_GOOD_RESPONSE,
        },
    ),
    (
        "wxpusher://AT_appid/?to={},{},{}".format("2" * 11, "3" * 11, "5" * 3),
        {
            # 2 good targets and one invalid one
            "instance": NotifyWxPusher,
            # Our response expected server response
            "requests_response_text": WXPUSHER_GOOD_RESPONSE,
        },
    ),
    (
        "wxpusher://AT_appid/{}/{}/".format("2" * 11, "3" * 11),
        {
            # If we have from= specified, then all elements take on the
            # to= value
            "instance": NotifyWxPusher,
            # Our response expected server response
            "requests_response_text": WXPUSHER_GOOD_RESPONSE,
        },
    ),
    (
        "wxpusher://AT_appid/{}".format("3" * 11),
        {
            # use get args to acomplish the same thing (use source instead
            # of from)
            "instance": NotifyWxPusher,
            # Our response expected server response
            "requests_response_text": WXPUSHER_GOOD_RESPONSE,
        },
    ),
    (
        "wxpusher://AT_appid/{}".format("4" * 11),
        {
            "instance": NotifyWxPusher,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
            # Our response expected server response
            "requests_response_text": WXPUSHER_GOOD_RESPONSE,
        },
    ),
    (
        "wxpusher://AT_appid/{}".format("4" * 11),
        {
            "instance": NotifyWxPusher,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
    (
        "wxpusher://SPT_abc123",
        {
            # A Simple Push Token needs no other target
            "instance": NotifyWxPusher,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "wxpusher://****/",
            # Our response expected server response
            "requests_response_text": WXPUSHER_SPT_RESPONSE,
        },
    ),
    (
        "wxpusher://?token=SPT_abc123",
        {
            # The token can also be given as an argument
            "instance": NotifyWxPusher,
            "privacy_url": "wxpusher://****/",
            "requests_response_text": WXPUSHER_SPT_RESPONSE,
        },
    ),
    (
        "wxpusher://SPT_abc123/SPT_def456",
        {
            # More SPTs can follow in the path
            "instance": NotifyWxPusher,
            "privacy_url": "wxpusher://****/****/",
            # One row only came back for two SPTs
            "requests_response_text": WXPUSHER_SPT_RESPONSE,
            "response": False,
        },
    ),
    (
        "wxpusher://SPT_abc123/UID_abc/123",
        {
            # Users and topics need an App Token, so they are dropped
            "instance": NotifyWxPusher,
            "privacy_url": "wxpusher://****/****/****/",
            "requests_response_text": WXPUSHER_SPT_RESPONSE,
        },
    ),
    (
        "wxpusher://AT_demo@SPT_abc123",
        {
            # A Simple Push Token has no use for a user
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "wxpusher://SPT_abc123",
        {
            "instance": NotifyWxPusher,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
            "requests_response_text": WXPUSHER_SPT_RESPONSE,
        },
    ),
    (
        "wxpusher://SPT_abc123",
        {
            "instance": NotifyWxPusher,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_wxpusher_urls():
    """NotifyWxPusher() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_wxpusher_edge_cases(mock_post):
    """NotifyWxPusher() Edge Cases."""

    # Prepare our response
    response = requests.Request()
    response.status_code = requests.codes.ok
    response.content = WXPUSHER_GOOD_RESPONSE

    # Prepare Mock
    mock_post.return_value = response

    # Initialize some generic (but valid) tokens
    target = "UID_abcd"
    body = "test body"
    title = "My Title"

    aobj = Apprise()
    assert aobj.add(f"wxpusher://AT_appid/{target}")
    assert len(aobj) == 1
    assert aobj.notify(title=title, body=body)
    assert mock_post.call_count == 1

    details = mock_post.call_args_list[0]
    assert details[0][0] == "https://wxpusher.zjiecode.com/api/send/message"
    payload = loads(details[1]["data"])
    assert payload == {
        "appToken": "AT_appid",
        "content": "test body",
        "summary": "My Title",
        "contentType": 1,
        "topicIds": [],
        "uids": ["UID_abcd"],
        "url": None,
    }

    # Reset our mock object
    mock_post.reset_mock()


@mock.patch("requests.post")
def test_plugin_wxpusher_result_set(mock_post):
    """NotifyWxPusher() Result Sets."""

    # Prepare our response
    response = requests.Request()
    response.status_code = requests.codes.ok
    response.content = WXPUSHER_GOOD_RESPONSE

    # Prepare Mock
    mock_post.return_value = response

    body = "test body"
    title = "My Title"

    aobj = Apprise()
    aobj.add("wxpusher://AT_appid/123/abc/UID_456")
    # One bad entry and 2 good
    assert len(aobj[0]) == 1

    assert aobj.notify(title=title, body=body)

    # 2 posts made
    assert mock_post.call_count == 1

    details = mock_post.call_args_list[0]
    assert details[0][0] == "https://wxpusher.zjiecode.com/api/send/message"
    payload = loads(details[1]["data"])
    assert payload == {
        "appToken": "AT_appid",
        "content": "test body",
        "summary": "My Title",
        "contentType": 1,
        "topicIds": [123],
        "uids": ["UID_456"],
        "url": None,
    }

    # Validate our information is also placed back into the assembled URL
    assert "/123" in aobj[0].url()
    assert "/UID_456" in aobj[0].url()
    assert "/abc" in aobj[0].url()

    mock_post.reset_mock()

    aobj = Apprise()
    aobj.add("wxpusher://AT_appid//UID_123/UID_abc/123456789")
    assert len(aobj[0]) == 1

    assert aobj.notify(title=title, body=body)

    # If batch is off then there is a post per entry
    assert mock_post.call_count == 1

    details = mock_post.call_args_list[0]
    assert details[0][0] == "https://wxpusher.zjiecode.com/api/send/message"
    payload = loads(details[1]["data"])

    assert payload == {
        "appToken": "AT_appid",
        "content": "test body",
        "summary": "My Title",
        "contentType": 1,
        "topicIds": [123456789],
        "uids": ["UID_123", "UID_abc"],
        "url": None,
    }

    assert "/123456789" in aobj[0].url()
    assert "/UID_123" in aobj[0].url()
    assert "/UID_abc" in aobj[0].url()


@mock.patch("requests.post")
def test_notify_wxpusher_plugin_result_list(mock_post):
    """NotifyWxPusher() Result List Response."""

    okay_response = requests.Request()
    okay_response.status_code = requests.codes.ok
    # We want to test the case where the `result` set returned is a list

    # Invalid JSON response
    okay_response.content = "{"

    # Assign our mock object our return value
    mock_post.return_value = okay_response

    obj = Apprise.instantiate("wxpusher://AT_apptoken/UID_abcd/")
    assert isinstance(obj, NotifyWxPusher)

    # We should now fail
    assert bool(obj.notify("test")) is False


@mock.patch("requests.post")
def test_plugin_wxpusher_simple_push(mock_post):
    """An SPT is private and needs no additional target."""
    token = "SPT_MixedCaseExample"
    url = f"wxpusher://{token}"
    obj = Apprise.instantiate(url)
    assert isinstance(obj, NotifyWxPusher)
    assert len(obj) == 1
    assert obj.url(privacy=True).startswith("wxpusher://****/")
    assert token not in obj.url(privacy=True)
    assert Apprise.instantiate(obj.url()).token == token
    assert Apprise.instantiate(f"wxpusher://?token={token}").token == token

    response = mock_post.return_value
    response.status_code = 200
    response.content = WXPUSHER_SPT_RESPONSE
    assert obj.notify(body="备份完成", title="NAS")
    mock_post.assert_called_once()
    assert mock_post.call_args.args == (
        "https://wxpusher.zjiecode.com/api/send/message/simple-push",
    )
    assert loads(mock_post.call_args.kwargs["data"]) == {
        "sptList": [token],
        "content": "备份完成",
        "summary": "NAS",
        "contentType": 1,
    }
    assert mock_post.call_args.kwargs["timeout"] == obj.request_timeout


@mock.patch("requests.post")
def test_plugin_wxpusher_spt_batches(mock_post):
    """Many SPTs are sent 10 per request and survive a round trip."""

    # One host SPT, eleven more, a repeat and a user that needs an App Token
    spts = [f"SPT_{n:02d}" for n in range(12)]
    url = "wxpusher://{}/SPT_00/UID_abc".format("/".join(spts))
    obj = Apprise.instantiate(url)
    assert isinstance(obj, NotifyWxPusher)
    assert obj._spts == spts
    assert obj._invalid_targets == ["UID_abc"]
    assert len(obj) == 2

    # The round trip keeps every SPT and the refused user
    obj2 = Apprise.instantiate(obj.url())
    assert obj2._spts == spts
    assert obj2._invalid_targets == ["UID_abc"]
    assert obj2.url_identifier == obj.url_identifier

    # Nothing secret shows in the private URL
    assert "SPT_" not in obj.url(privacy=True)

    def _mk_resp(rows):
        response = requests.Request()
        response.status_code = requests.codes.ok
        response.content = dumps(
            {"code": 1000, "data": [{"code": 1000}] * rows}
        )
        return response

    mock_post.side_effect = [_mk_resp(10), _mk_resp(2)]
    assert obj.notify(body="body")
    assert mock_post.call_count == 2
    assert (
        loads(mock_post.call_args_list[0][1]["data"])["sptList"] == (spts[:10])
    )
    assert (
        loads(mock_post.call_args_list[1][1]["data"])["sptList"] == (spts[10:])
    )

    # A second batch that is only partly accepted fails the notification
    mock_post.reset_mock()
    mock_post.side_effect = [_mk_resp(10), _mk_resp(1)]
    assert not obj.notify(body="body")
    assert mock_post.call_count == 2


@mock.patch("requests.post")
def test_plugin_wxpusher_spt_errors(mock_post):
    """Reject bad SPTs and fail closed on incomplete responses."""
    for suffix in (
        "SPT_",
        "AT_demo@SPT_other",
        "SPT_bad%2Ftoken",
    ):
        assert not Apprise().add(f"wxpusher://{suffix}")
    mock_post.assert_not_called()

    obj = Apprise.instantiate("wxpusher://SPT_demo")
    response = mock_post.return_value
    response.status_code = 200
    for content in (
        [],
        {"code": 1001, "data": [{"code": 1000}]},
        {"code": [1001], "data": [{"code": 1000}]},
        {"code": 1000, "success": False, "data": [{"code": 1000}]},
        {"code": 1000},
        {"code": 1000, "data": {}},
        {"code": 1000, "data": []},
        {"code": 1000, "data": [None]},
        {"code": 1000, "data": [{"code": 1000}, {"code": 1000}]},
        {"code": 1000, "data": [{"code": 1001}]},
    ):
        response.content = dumps(content)
        assert not obj.send("test")

    response.status_code = 503
    response.content = WXPUSHER_SPT_RESPONSE
    assert not obj.send("test")
    mock_post.side_effect = requests.Timeout()
    assert not obj.send("test")


@mock.patch("requests.post")
def test_plugin_wxpusher_spt_not_logged(mock_post, caplog):
    """SPTs never reach the log, even mistyped or echoed by the service."""

    # Let our log messages through for this test only
    logging.disable(logging.NOTSET)
    try:
        response = mock_post.return_value
        response.status_code = 200
        response.content = dumps(
            {"code": 1002, "msg": "SPT_secret01 is not valid"}
        )

        with caplog.at_level(logging.DEBUG, logger="apprise"):
            obj = Apprise.instantiate(
                "wxpusher://SPT_secret01/SPT_bad!secret02"
            )
            assert isinstance(obj, NotifyWxPusher)
            assert not obj.notify(body="body")

    finally:
        logging.disable(logging.CRITICAL)

    # The mistyped SPT was dropped without being repeated
    assert "Dropped invalid WxPusher target (****)" in caplog.text

    # The service's own message is shown with the token hidden
    assert "**** is not valid" in caplog.text
    assert "SPT_secret01" not in caplog.text
    assert "secret02" not in caplog.text
