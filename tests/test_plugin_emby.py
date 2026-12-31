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

from json import dumps

# Disable logging for a cleaner testing output
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.emby import NotifyEmby

logging.disable(logging.CRITICAL)

# Our Testing URLs
apprise_url_tests = (
    # Insecure Request; no hostname specified
    (
        "emby://",
        {
            "instance": None,
        },
    ),
    # Secure Emby Request; no hostname specified
    (
        "embys://",
        {
            "instance": None,
        },
    ),
    # No user specified
    (
        "emby://localhost",
        {
            # Missing a username
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "emby://:@/",
        {
            "instance": None,
        },
    ),
    # Valid Authentication
    (
        "emby://l2g@localhost",
        {
            "instance": NotifyEmby,
            # our response will be False because our authentication can't be
            # tested very well using this matrix.
            "response": False,
        },
    ),
    (
        "embys://l2g:password@localhost",
        {
            "instance": NotifyEmby,
            # our response will be False because our authentication can't be
            # tested very well using this matrix.
            "response": False,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "embys://l2g:****@localhost",
        },
    ),
)


def test_plugin_template_urls():
    """NotifyTemplate() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("apprise.plugins.emby.NotifyEmby.sessions")
@mock.patch("apprise.plugins.emby.NotifyEmby.login")
@mock.patch("apprise.plugins.emby.NotifyEmby.logout")
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_emby_general(
    mock_post, mock_get, mock_logout, mock_login, mock_sessions
):
    """NotifyEmby General Tests."""

    req = requests.Request()
    req.status_code = requests.codes.ok
    req.content = ""
    mock_get.return_value = req
    mock_post.return_value = req

    # This is done so we don't obstruct our access_token and user_id values
    mock_login.return_value = True
    mock_logout.return_value = True
    mock_sessions.return_value = {"abcd": {}}

    obj = Apprise.instantiate("emby://l2g:l2gpass@localhost?modal=False")
    assert isinstance(obj, NotifyEmby)
    assert bool(obj.notify("title", "body", "info")) is True
    obj.access_token = "abc"
    obj.user_id = "123"

    # Test Modal support
    obj = Apprise.instantiate("emby://l2g:l2gpass@localhost?modal=True")
    assert isinstance(obj, NotifyEmby)
    assert bool(obj.notify("title", "body", "info")) is True
    obj.access_token = "abc"
    obj.user_id = "123"

    # Test our exception handling
    for exception in AppriseURLTester.req_exceptions:
        mock_post.side_effect = exception
        mock_get.side_effect = exception
        # We'll fail to log in each time
        assert bool(obj.notify("title", "body", "info")) is False

    # Disable Exceptions
    mock_post.side_effect = None
    mock_get.side_effect = None

    # Our login flat out fails if we don't have proper parseable content
    mock_post.return_value.content = ""
    mock_get.return_value.content = mock_post.return_value.content

    # KeyError handling
    mock_post.return_value.status_code = 999
    mock_get.return_value.status_code = 999
    assert bool(obj.notify("title", "body", "info")) is False

    # General Internal Server Error
    mock_post.return_value.status_code = requests.codes.internal_server_error
    mock_get.return_value.status_code = requests.codes.internal_server_error
    assert bool(obj.notify("title", "body", "info")) is False

    mock_post.return_value.status_code = requests.codes.ok
    mock_get.return_value.status_code = requests.codes.ok
    mock_get.return_value.content = mock_post.return_value.content

    # Disable the port completely
    obj.port = None
    assert bool(obj.notify("title", "body", "info")) is True

    # An Empty return set (no query is made, but notification will still
    # succeed
    mock_sessions.return_value = {}
    assert bool(obj.notify("title", "body", "info")) is True

    # Tidy our object
    del obj


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_emby_login(mock_post, mock_get):
    """NotifyEmby() login()"""

    # Prepare Mock
    mock_get.return_value = requests.Request()
    mock_post.return_value = requests.Request()

    obj = Apprise.instantiate("emby://l2g:l2gpass@localhost")
    assert isinstance(obj, NotifyEmby)

    # Test our exception handling
    for exception in AppriseURLTester.req_exceptions:
        mock_post.side_effect = exception
        mock_get.side_effect = exception
        # We'll fail to log in each time
        assert obj.login() is False

    # Disable Exceptions
    mock_post.side_effect = None
    mock_get.side_effect = None

    # Our login flat out fails if we don't have proper parseable content
    mock_post.return_value.content = ""
    mock_get.return_value.content = mock_post.return_value.content

    # KeyError handling
    mock_post.return_value.status_code = 999
    mock_get.return_value.status_code = 999
    assert obj.login() is False

    # General Internal Server Error
    mock_post.return_value.status_code = requests.codes.internal_server_error
    mock_get.return_value.status_code = requests.codes.internal_server_error
    assert obj.login() is False

    mock_post.return_value.status_code = requests.codes.ok
    mock_get.return_value.status_code = requests.codes.ok

    obj = Apprise.instantiate("emby://l2g:l2gpass@localhost:1234")
    # Set a different port (outside of default)
    assert isinstance(obj, NotifyEmby)
    assert obj.port == 1234

    # The login will fail because '' is not a parseable JSON response
    assert obj.login() is False

    # Disable the port completely
    obj.port = None
    assert obj.login() is False

    # Default port assignments
    obj = Apprise.instantiate("emby://l2g:l2gpass@localhost")
    assert isinstance(obj, NotifyEmby)
    assert obj.port == 8096

    # The login will (still) fail because '' is not a parseable JSON response
    assert obj.login() is False

    # Our login flat out fails if we don't have proper parseable content
    mock_post.return_value.content = dumps(
        {
            "AccessToken": "0000-0000-0000-0000",
        }
    )
    mock_get.return_value.content = mock_post.return_value.content

    obj = Apprise.instantiate("emby://l2g:l2gpass@localhost")
    assert isinstance(obj, NotifyEmby)

    # The login will fail because the 'User' or 'Id' field wasn't parsed
    assert obj.login() is False

    # Our text content (we intentionally reverse the 2 locations
    # that store the same thing; we do this so we can test which
    # one it defaults to if both are present
    mock_post.return_value.content = dumps(
        {
            "User": {
                "Id": "abcd123",
            },
            "Id": "123abc",
            "AccessToken": "0000-0000-0000-0000",
        }
    )
    mock_get.return_value.content = mock_post.return_value.content

    obj = Apprise.instantiate("emby://l2g:l2gpass@localhost")
    assert isinstance(obj, NotifyEmby)

    # Login
    assert obj.login() is True
    assert obj.user_id == "123abc"
    assert obj.access_token == "0000-0000-0000-0000"

    # We're going to log in a second time which checks that we logout
    # first before logging in again. But this time we'll scrap the
    # 'Id' area and use the one found in the User area if detected
    mock_post.return_value.content = dumps(
        {
            "User": {
                "Id": "abcd123",
            },
            "AccessToken": "0000-0000-0000-0000",
        }
    )
    mock_get.return_value.content = mock_post.return_value.content

    # Login
    assert obj.login() is True
    assert obj.user_id == "abcd123"
    assert obj.access_token == "0000-0000-0000-0000"


@mock.patch("apprise.plugins.emby.NotifyEmby.login")
@mock.patch("apprise.plugins.emby.NotifyEmby.logout")
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_emby_sessions(mock_post, mock_get, mock_logout, mock_login):
    """NotifyEmby() sessions()"""

    # Prepare Mock
    mock_get.return_value = requests.Request()
    mock_post.return_value = requests.Request()

    # This is done so we don't obstruct our access_token and user_id values
    mock_login.return_value = True
    mock_logout.return_value = True

    obj = Apprise.instantiate("emby://l2g:l2gpass@localhost")
    assert isinstance(obj, NotifyEmby)
    obj.access_token = "abc"
    obj.user_id = "123"

    # Test our exception handling
    for exception in AppriseURLTester.req_exceptions:
        mock_post.side_effect = exception
        mock_get.side_effect = exception
        # We'll fail to log in each time
        sessions = obj.sessions()
        assert isinstance(sessions, dict) is True
        assert len(sessions) == 0

    # Disable Exceptions
    mock_post.side_effect = None
    mock_get.side_effect = None

    # Our login flat out fails if we don't have proper parseable content
    mock_post.return_value.content = ""
    mock_get.return_value.content = mock_post.return_value.content

    # KeyError handling
    mock_post.return_value.status_code = 999
    mock_get.return_value.status_code = 999
    sessions = obj.sessions()
    assert isinstance(sessions, dict) is True
    assert len(sessions) == 0

    # General Internal Server Error
    mock_post.return_value.status_code = requests.codes.internal_server_error
    mock_get.return_value.status_code = requests.codes.internal_server_error
    sessions = obj.sessions()
    assert isinstance(sessions, dict) is True
    assert len(sessions) == 0

    mock_post.return_value.status_code = requests.codes.ok
    mock_get.return_value.status_code = requests.codes.ok
    mock_get.return_value.content = mock_post.return_value.content

    # Disable the port completely
    obj.port = None

    sessions = obj.sessions()
    assert isinstance(sessions, dict) is True
    assert len(sessions) == 0

    # Let's get some results
    mock_post.return_value.content = dumps(
        [
            {
                "Id": "abc123",
            },
            {
                "Id": "def456",
            },
            {
                "InvalidEntry": None,
            },
        ]
    )
    mock_get.return_value.content = mock_post.return_value.content

    sessions = obj.sessions(user_controlled=True)
    assert isinstance(sessions, dict) is True
    assert len(sessions) == 2

    # Test it without setting user-controlled sessions
    sessions = obj.sessions(user_controlled=False)
    assert isinstance(sessions, dict) is True
    assert len(sessions) == 2

    # Triggers an authentication failure
    obj.user_id = None
    mock_login.return_value = False
    sessions = obj.sessions()
    assert isinstance(sessions, dict) is True
    assert len(sessions) == 0


@mock.patch("apprise.plugins.emby.NotifyEmby.login")
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_emby_logout(mock_post, mock_get, mock_login):
    """NotifyEmby() logout()"""

    # Prepare Mock
    mock_get.return_value = requests.Request()
    mock_post.return_value = requests.Request()

    # This is done so we don't obstruct our access_token and user_id values
    mock_login.return_value = True

    obj = Apprise.instantiate("emby://l2g:l2gpass@localhost")
    assert isinstance(obj, NotifyEmby)
    obj.access_token = "abc"
    obj.user_id = "123"

    # Test our exception handling
    for exception in AppriseURLTester.req_exceptions:
        mock_post.side_effect = exception
        mock_get.side_effect = exception
        # We'll fail to log in each time
        obj.logout()
        obj.access_token = "abc"
        obj.user_id = "123"

    # Disable Exceptions
    mock_post.side_effect = None
    mock_get.side_effect = None

    # Our login flat out fails if we don't have proper parseable content
    mock_post.return_value.content = ""
    mock_get.return_value.content = mock_post.return_value.content

    # KeyError handling
    mock_post.return_value.status_code = 999
    mock_get.return_value.status_code = 999
    obj.logout()
    obj.access_token = "abc"
    obj.user_id = "123"

    # General Internal Server Error
    mock_post.return_value.status_code = requests.codes.internal_server_error
    mock_get.return_value.status_code = requests.codes.internal_server_error
    obj.logout()
    obj.access_token = "abc"
    obj.user_id = "123"

    mock_post.return_value.status_code = requests.codes.ok
    mock_get.return_value.status_code = requests.codes.ok
    mock_get.return_value.content = mock_post.return_value.content

    # Disable the port completely
    obj.port = None

    # Perform logout
    obj.logout()

    # Calling logout on an object already logged out
    obj.logout()

    # Test Python v3.5 LookupError Bug: https://bugs.python.org/issue29288
    mock_post.side_effect = LookupError()
    mock_get.side_effect = LookupError()
    obj.access_token = "abc"
    obj.user_id = "123"

    # Tidy object
    del obj


def test_plugin_emby_refused_setup_cleans_up_quietly():
    """A refused setup leaves nothing for __del__() to trip over."""
    import gc

    with mock.patch("sys.unraisablehook") as hook:
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyEmby(host="localhost", tz="/etc/passwd")

        gc.collect()

    assert hook.call_count == 0


@pytest.mark.parametrize(
    ("answer", "delivered"),
    [
        # The list of sessions could not be read
        (mock.Mock(status_code=500, content=b""), False),
        (mock.Mock(status_code=200, content=b"not json"), False),
        (requests.RequestException("boom"), False),
        # The reply is valid JSON, but it is not a list
        (mock.Mock(status_code=200, content=b"{}"), False),
        (mock.Mock(status_code=200, content=b"null"), False),
        # The list was read, but there is nobody to notify
        (mock.Mock(status_code=200, content=b"[]"), True),
        # The list was read and holds one session
        (mock.Mock(status_code=200, content=b'[{"Id": "abc"}]'), True),
    ],
)
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_emby_sessions_failure(mock_post, mock_get, answer, delivered):
    """A list of sessions that can not be read is reported as a failure."""
    # Every POST (login, message and logout) is accepted
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        content=dumps({"Id": "123", "AccessToken": "abc"}).encode(),
    )
    mock_get.side_effect = [answer]

    obj = Apprise.instantiate("emby://l2g:l2gpass@localhost")
    assert isinstance(obj, NotifyEmby)
    assert obj.notify(body="body") is delivered
    assert mock_get.call_count == 1


@mock.patch("apprise.apprise.time.sleep")
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_emby_expired_login(mock_post, mock_get, mock_sleep):
    """A retry logs in again when the server refuses our login."""
    # Every login hands out the next token
    tokens = iter(("old", "new"))

    def post(url, **kwargs):
        """Accept every request, and answer a login with a token."""
        content = (
            dumps({"Id": "123", "AccessToken": next(tokens)}).encode()
            if url.endswith("/Users/AuthenticateByName")
            else b""
        )
        return mock.Mock(status_code=requests.codes.ok, content=content)

    def get(url, headers, **kwargs):
        """List one session, but only for the newest token."""
        return (
            mock.Mock(status_code=requests.codes.ok, content=b'[{"Id": "a"}]')
            if headers["X-MediaBrowser-Token"] == "new"
            else mock.Mock(
                status_code=requests.codes.unauthorized, content=b""
            )
        )

    mock_post.side_effect = post
    mock_get.side_effect = get

    aobj = Apprise()
    assert aobj.add("emby://l2g:l2gpass@localhost?retry=1")
    assert aobj.notify(body="body")

    # The first list was refused, and the second one was read
    assert mock_get.call_count == 2

    # The message was sent once
    sent = [
        call
        for call in mock_post.call_args_list
        if call[0][0].endswith("/Sessions/a/Message")
    ]
    assert len(sent) == 1
