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
import json
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.teltonika import NotifyTeltonika

logging.disable(logging.CRITICAL)

# Our router login
USER = "admin"
PASSWORD = "Rut0s-Pass"

# The token the router hands back when we sign in
TOKEN = "f3a1c2d4e5b6a7980123456789abcdef"

# Phone numbers we send to
PHONE1 = "+15551234567"
PHONE2 = "+447700900123"

# A response that satisfies both the login and the send calls
OK_RESPONSE = {
    "success": True,
    "data": {"token": TOKEN, "expires": 299, "sms_used": 1},
}

# Our Testing URLs
apprise_url_tests = (
    (
        "teltonika://",
        {
            # No host specified
            "instance": None,
        },
    ),
    (
        "teltonika://localhost/15551234567",
        {
            # No username or password
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "teltonika://admin@localhost/15551234567",
        {
            # No password
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "teltonika://admin:pass@localhost/15551234567?modem=bad!modem",
        {
            # An invalid modem
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "teltonika://admin:pass@localhost/15551234567?modem=1-1",
        {
            # A plain HTTP router
            "instance": NotifyTeltonika,
            "requests_response_text": OK_RESPONSE,
            # Our expected url(privacy=True) startswith() response
            "privacy_url": "teltonika://admin:****@localhost/+15551234567",
        },
    ),
    (
        "teltonikas://admin:pass@192.168.1.1:8443/15551234567/447700900123"
        "?modem=2-1.1",
        {
            # HTTPS on a custom port with two phone numbers
            "instance": NotifyTeltonika,
            "requests_response_text": OK_RESPONSE,
            "privacy_url": (
                "teltonikas://admin:****@192.168.1.1:8443/"
                "+15551234567/+447700900123"
            ),
        },
    ),
    (
        "teltonikas://admin:pass@router.local?to=15551234567&modem=3-1",
        {
            # Phone numbers given with ?to=
            "instance": NotifyTeltonika,
            "requests_response_text": OK_RESPONSE,
            "privacy_url": "teltonikas://admin:****@router.local/+15551234567",
        },
    ),
    (
        "teltonikas://admin:pass@router.local/15551234567/abcd?modem=1-1",
        {
            # An invalid phone number is dropped; the good one still works
            "instance": NotifyTeltonika,
            "requests_response_text": OK_RESPONSE,
            "privacy_url": (
                "teltonikas://admin:****@router.local/+15551234567/abcd"
            ),
        },
    ),
    (
        "teltonikas://admin:pass@router.local/abcd",
        {
            # Nobody valid to send to
            "instance": NotifyTeltonika,
            "notify_response": False,
        },
    ),
    (
        "teltonikas://admin:pass@router.local/15551234567",
        {
            # The modem lookup finds nothing in a login style response
            "instance": NotifyTeltonika,
            "requests_response_text": OK_RESPONSE,
            "notify_response": False,
        },
    ),
    (
        "teltonikas://admin:pass@router.local/15551234567?modem=1-1",
        {
            # The router reported a failure
            "instance": NotifyTeltonika,
            "requests_response_text": {
                "success": False,
                "errors": [{"code": 120, "error": "Invalid username"}],
            },
            "notify_response": False,
        },
    ),
    (
        "teltonikas://admin:pass@router.local/15551234567?modem=1-1",
        {
            # A bad status code
            "instance": NotifyTeltonika,
            "requests_response_text": OK_RESPONSE,
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "teltonikas://admin:pass@router.local/15551234567?modem=1-1",
        {
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "instance": NotifyTeltonika,
            "requests_response_text": OK_RESPONSE,
            "test_requests_exceptions": True,
        },
    ),
)


@pytest.fixture
def mock_request():
    """Send requests.post() and requests.get() through one mock.

    - Each call is recorded as (method, url) plus its keyword arguments.
    - Set side_effect on the returned mock to script the responses.
    """
    recorder = mock.Mock()
    with (
        mock.patch(
            "requests.post",
            side_effect=lambda url, **kw: recorder("POST", url, **kw),
        ),
        mock.patch(
            "requests.get",
            side_effect=lambda url, **kw: recorder("GET", url, **kw),
        ),
    ):
        yield recorder


def _resp(content, code=requests.codes.ok):
    """Build a mocked router response."""
    r = mock.Mock()
    r.status_code = code
    r.content = (
        content if isinstance(content, bytes) else json.dumps(content).encode()
    )
    return r


def _login(**data):
    """A successful login response."""
    payload = {"token": TOKEN, "expires": 299}
    payload.update(data)
    return _resp({"success": True, "data": payload})


def _modems(*modems):
    """A modem status response."""
    return _resp({"success": True, "data": list(modems)})


def _sent():
    """A successful SMS response."""
    return _resp({"success": True, "data": {"sms_used": 1}})


def test_plugin_teltonika_urls():
    """NotifyTeltonika() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_teltonika_send(mock_request):
    """Sign in, find the primary modem and send to each phone number."""

    mock_request.side_effect = [
        _login(),
        _modems(
            {"id": "1-1", "primary": False},
            {"id": "2-1", "primary": True},
        ),
        _sent(),
        _sent(),
    ]

    obj = Apprise.instantiate(
        f"teltonikas://{USER}:{PASSWORD}@192.168.1.1/{PHONE1}/{PHONE2}"
        "?verify=no"
    )
    assert isinstance(obj, NotifyTeltonika)
    assert len(obj) == 2
    assert obj.notify(body="Backup failed", title="Alert") is True

    calls = mock_request.call_args_list
    assert len(calls) == 4

    # We sign in with our username and password
    assert calls[0][0] == ("POST", "https://192.168.1.1/api/login")
    assert json.loads(calls[0][1]["data"]) == {
        "username": USER,
        "password": PASSWORD,
    }
    assert "Authorization" not in calls[0][1]["headers"]
    assert calls[0][1]["verify"] is False

    # The modems are looked up with our token
    assert calls[1][0] == ("GET", "https://192.168.1.1/api/modems/status")
    assert calls[1][1]["data"] is None
    assert calls[1][1]["headers"]["Authorization"] == f"Bearer {TOKEN}"

    # Each phone number gets its own SMS from the primary modem; the title
    # is placed in the body
    for call, phone in zip(calls[2:], (PHONE1, PHONE2)):
        assert call[0] == (
            "POST",
            "https://192.168.1.1/api/messages/actions/send",
        )
        assert call[1]["headers"]["Authorization"] == f"Bearer {TOKEN}"
        assert json.loads(call[1]["data"]) == {
            "data": {
                "number": phone,
                "message": "Alert\r\nBackup failed",
                "modem": "2-1",
            },
        }

    # Our token and modem are reused for the next notification
    mock_request.reset_mock()
    mock_request.side_effect = [_sent(), _sent()]
    assert obj.notify(body="Backup ok") is True
    assert mock_request.call_count == 2
    assert all(
        c[0][1].endswith("/messages/actions/send")
        for c in mock_request.call_args_list
    )

    # A modem we were given is used without a lookup
    mock_request.reset_mock()
    mock_request.side_effect = [_login(), _sent()]
    obj = Apprise.instantiate(
        f"teltonika://{USER}:{PASSWORD}@router.local:8080/{PHONE1}?modem=3-1"
    )
    assert obj.notify(body="test") is True
    assert mock_request.call_count == 2
    assert mock_request.call_args_list[0][0] == (
        "POST",
        "http://router.local:8080/api/login",
    )
    assert json.loads(mock_request.call_args[1]["data"])["data"]["modem"] == (
        "3-1"
    )


def test_plugin_teltonika_login(mock_request):
    """Token lifetimes, a failed login and an expired token."""

    obj = NotifyTeltonika(
        user=USER, password=PASSWORD, host="router.local", targets=PHONE1
    )

    # A lifetime that is not a number falls back to our default
    for expires in ("invalid", None, [], 10**400):
        mock_request.side_effect = [_login(expires=expires)]
        assert obj.login() == TOKEN
        assert obj.store.get("session_token") == TOKEN

    # A very short lifetime is still kept for a moment
    mock_request.side_effect = [_login(expires=1)]
    assert obj.login() == TOKEN
    assert obj.store.get("session_token") == TOKEN

    # A failed login stops the send early and keeps nothing
    mock_request.reset_mock()
    mock_request.side_effect = [
        _resp(
            {
                "success": False,
                "errors": [
                    {
                        "source": "Authorization",
                        "error": "Invalid username and/or password!",
                        "code": 120,
                    }
                ],
            },
            requests.codes.unauthorized,
        ),
    ]
    assert obj.send(body="hello") is False
    assert obj.store.get("session_token") is None
    assert mock_request.call_count == 1

    # A login without a token is refused
    for content in (
        {"success": True, "data": {}},
        {"success": True, "data": []},
        {"success": True},
        {"success": True, "data": {"2fa_login": True}},
    ):
        mock_request.side_effect = [_resp(content)]
        assert obj.login() is None

    # A response that is not JSON, or not a dict, is survived
    for content in (b"not json", b"[]", b""):
        mock_request.side_effect = [_resp(content)]
        assert obj.login() is None

    # A 401 forgets our token so the next send signs in again
    mock_request.reset_mock()
    mock_request.side_effect = [
        _login(),
        _resp(
            {
                "success": False,
                "errors": [{"code": 401, "error": "Unauthorized access"}],
            },
            requests.codes.unauthorized,
        ),
    ]
    obj = NotifyTeltonika(
        user=USER,
        password=PASSWORD,
        host="router.local",
        targets=PHONE1,
        modem="1-1",
    )
    assert obj.send(body="hello") is False
    assert obj.store.get("session_token") is None

    mock_request.reset_mock()
    mock_request.side_effect = [_login(), _sent()]
    assert obj.send(body="hello") is True
    assert mock_request.call_count == 2


def test_plugin_teltonika_refused_token(mock_request):
    """A refused token stops the send instead of failing every target."""

    obj = NotifyTeltonika(
        user=USER,
        password=PASSWORD,
        host="router.local",
        targets=[PHONE1, PHONE2, "+15551230003"],
        modem="1-1",
    )

    # The first target is delivered, then the router refuses our token
    mock_request.side_effect = [
        _login(),
        _sent(),
        _resp({"success": False}, requests.codes.unauthorized),
    ]
    assert obj.send(body="hello") is False

    # The third target is never tried with the refused token
    assert mock_request.call_count == 3
    assert obj.store.get("session_token") is None


def test_plugin_teltonika_modem_lookup(mock_request):
    """Pick the primary modem, else the first, else give up."""

    def _obj():
        return NotifyTeltonika(
            user=USER, password=PASSWORD, host="router.local", targets=PHONE1
        )

    # Without a primary modem, the first one is used
    obj = _obj()
    mock_request.side_effect = [
        _modems({"name": "no id"}, "junk", {"id": "1-1"}, {"id": "2-1"}),
    ]
    assert obj.find_modem(TOKEN) == "1-1"
    assert obj.store.get("modem") == "1-1"

    # No usable modem, a failed lookup or an odd response all stop the send
    for response in (
        _modems(),
        _modems({"primary": True}),
        _resp({"success": True, "data": {"id": "1-1"}}),
        _resp({"success": False, "data": [{"id": "1-1"}]}),
        _resp(b"not json", requests.codes.internal_server_error),
    ):
        obj = _obj()
        mock_request.reset_mock()
        mock_request.side_effect = [_login(), response]
        assert obj.send(body="hello") is False
        assert mock_request.call_count == 2
        assert obj.store.get("modem") is None


def test_plugin_teltonika_send_errors(mock_request):
    """The router's own explanation is used when it gives one."""

    obj = NotifyTeltonika(
        user=USER,
        password=PASSWORD,
        host="router.local",
        targets=PHONE1,
        modem="1-1",
    )

    for response in (
        # success is not true, even with a 200
        _resp({"success": False}),
        _resp({"data": {"sms_used": 1}}),
        # Errors in shapes we do not expect
        _resp({"success": False, "errors": []}, 422),
        _resp({"success": False, "errors": ["oops"]}, 422),
        _resp({"success": False, "errors": [{"code": 1}]}, 422),
        _resp({"success": False, "errors": "oops"}, 422),
        # The router's own error
        _resp(
            {
                "success": False,
                "errors": [
                    {
                        "code": 100,
                        "error": "Modem is not available",
                        "source": "modem",
                    }
                ],
            },
            422,
        ),
    ):
        mock_request.reset_mock()
        mock_request.side_effect = [_login(), response]
        obj.store.clear("session_token")
        assert obj.send(body="hello") is False
        assert mock_request.call_count == 2


def test_plugin_teltonika_password_not_logged(mock_request, caplog):
    """Our password and token never reach the logs."""

    logging.disable(logging.NOTSET)
    try:
        caplog.set_level(logging.DEBUG)
        mock_request.side_effect = [
            _login(),
            _modems({"id": "1-1", "primary": True}),
            _resp(b"Bad Gateway", requests.codes.bad_gateway),
        ]
        obj = NotifyTeltonika(
            user=USER, password=PASSWORD, host="router.local", targets=PHONE1
        )
        assert obj.send(body="hello") is False

        # The message payload is still shown for debugging
        assert PHONE1 in caplog.text
        assert PASSWORD not in caplog.text
        assert TOKEN not in caplog.text

    finally:
        logging.disable(logging.CRITICAL)


def test_plugin_teltonika_retry_skips_delivered(mock_request):
    """A retry only sends to the numbers that failed."""

    mock_request.side_effect = [
        _login(),
        _sent(),
        _resp({"success": False}, 422),
        _sent(),
    ]

    apobj = Apprise()
    assert apobj.add(
        f"teltonikas://{USER}:{PASSWORD}@router.local/{PHONE1}/{PHONE2}"
        "?modem=1-1&retry=1&wait=0"
    )
    assert bool(apobj.notify(body="hello")) is True

    numbers = [
        json.loads(c[1]["data"])["data"]["number"]
        for c in mock_request.call_args_list[1:]
    ]
    assert numbers == [PHONE1, PHONE2, PHONE2]


def test_plugin_teltonika_round_trip():
    """url() and parse_url() agree, refused numbers included."""

    obj = Apprise.instantiate(
        f"teltonikas://{USER}:{PASSWORD}@router.local:8443/"
        f"{PHONE1}/abcd/%2B%2B123?modem=2-1&to={PHONE2}"
    )
    assert isinstance(obj, NotifyTeltonika)
    assert obj.targets == [PHONE1, PHONE2]
    assert obj.invalid_targets == ["abcd", "++123"]

    # Our password is hidden in a privacy URL
    assert PASSWORD not in obj.url(privacy=True)

    obj2 = Apprise.instantiate(obj.url())
    assert isinstance(obj2, NotifyTeltonika)
    assert obj2.url_identifier == obj.url_identifier
    assert obj2.targets == obj.targets
    assert obj2.invalid_targets == obj.invalid_targets
    assert obj2.modem == "2-1"
    assert obj2.url() == obj.url()

    # Only refused numbers means nobody to send to, before and after
    obj = Apprise.instantiate(
        f"teltonikas://{USER}:{PASSWORD}@router.local/abcd"
    )
    assert obj.targets == []
    obj2 = Apprise.instantiate(obj.url())
    assert obj2.targets == []
    assert obj2.invalid_targets == ["abcd"]

    # The identifier ignores the phone numbers
    assert (
        Apprise.instantiate(
            f"teltonikas://{USER}:{PASSWORD}@router.local/{PHONE1}"
        ).url_identifier
        == Apprise.instantiate(
            f"teltonikas://{USER}:{PASSWORD}@router.local/{PHONE2}"
        ).url_identifier
    )


def test_plugin_teltonika_modem_validation():
    """The whole modem value must be valid."""

    for modem in ("1-1", "2-1.1", "3-1", "1"):
        assert (
            NotifyTeltonika(
                user=USER,
                password=PASSWORD,
                host="router.local",
                modem=modem,
            ).modem
            == modem
        )

    for modem in ("1 1", "a-1", "1-1;", "1" * 40):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyTeltonika(
                user=USER, password=PASSWORD, host="router.local", modem=modem
            )
