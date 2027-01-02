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
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, AppriseAsset, PersistentStoreMode
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.threema import (
    NACL_SUPPORT,
    THREEMA_E2E_URL,
    THREEMA_PUBKEY_URL,
    NotifyThreema,
    ThreemaMode,
    ThreemaRecipientTypes,
)

logging.disable(logging.CRITICAL)

# A private key as it is given in an Apprise URL
PRIVKEY = "0123456789abcdef" * 4

# A recipient's private key, and the public key Threema returns for it
RECIPIENT_PRIVKEY = "77" * 32
RECIPIENT_PUBKEY = (
    "1cf579aba45a10ba1d1ef06d91fca2aa9ed0a1150515653155405d0b18cb9a67"
)

# Tests that encrypt a message need the optional PyNaCl library
needs_nacl = pytest.mark.skipif(
    not NACL_SUPPORT, reason="PyNaCl not installed"
)

# Our Testing URLs
apprise_url_tests = (
    (
        "threema://",
        {
            # No user/secret specified
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "threema://@:",
        {
            # Invalid url
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "threema://user@secret",
        {
            # gateway id must be 8 characters in len
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "threema://*THEGWID@secret/{targets}/".format(
            targets="/".join(["2222"])
        ),
        {
            # Invalid target phone number
            "instance": NotifyThreema,
            "notify_response": False,
            "privacy_url": "threema://*THEGWID@****/2222",
        },
    ),
    (
        "threema://*THEGWID@secret/{targets}/".format(
            targets="/".join(["16134442222"])
        ),
        {
            # Valid
            "instance": NotifyThreema,
            "privacy_url": "threema://*THEGWID@****/16134442222",
        },
    ),
    (
        "threema://*THEGWID@secret/{targets}/".format(
            targets="/".join(["16134442222", "16134443333"])
        ),
        {
            # Valid multiple targets
            "instance": NotifyThreema,
            "privacy_url": "threema://*THEGWID@****/16134442222/16134443333",
        },
    ),
    (
        "threema:///?secret=secret&from=*THEGWID&to={targets}".format(
            targets=",".join(["16134448888", "user1@gmail.com", "abcd1234"])
        ),
        {
            # Valid
            "instance": NotifyThreema,
        },
    ),
    (
        "threema:///?secret=secret&gwid=*THEGWID&to={targets}".format(
            targets=",".join(["16134448888", "user2@gmail.com", "abcd1234"])
        ),
        {
            # Valid
            "instance": NotifyThreema,
        },
    ),
    (
        "threema://*THEGWID@secret",
        {
            "instance": NotifyThreema,
            # No targets specified
            "notify_response": False,
        },
    ),
    (
        "threema://*THEGWID@secret/16134443333",
        {
            "instance": NotifyThreema,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "threema://*THEGWID@secret/16134443333",
        {
            "instance": NotifyThreema,
            # Throws a series of errors
            "test_requests_exceptions": True,
        },
    ),
    (
        "threema://THEGWID@secret/16134443333",
        {
            # The asterisk may be left off a Gateway ID
            "instance": NotifyThreema,
            "privacy_url": "threema://*THEGWID@****/16134443333",
        },
    ),
    (
        "threema://ABCDEFGH@secret/16134443333",
        {
            # A Gateway ID does not have to start with an asterisk
            "instance": NotifyThreema,
            "privacy_url": "threema://ABCDEFGH@****/16134443333",
        },
    ),
    (
        "threema://*THEGWID@secret/16134443333?mode=invalid",
        {
            # Invalid mode
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "threema://*THEGWID@secret/abcd1234?mode=e2e",
        {
            # End-to-end mode needs a private key
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"threema://*THEGWID@secret/{PRIVKEY[:-1]}/abcd1234",
        {
            # A private key that is one character short
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        f"threema://*THEGWID@secret/16134443333?mode=basic&privkey={PRIVKEY}",
        {
            # Basic mode ignores a private key
            "instance": NotifyThreema,
            "privacy_url": "threema://*THEGWID@****/16134443333",
        },
    ),
    (
        f"threema://*THEGWID@secret/{PRIVKEY}/16134443333",
        {
            # End-to-end mode can not reach a phone number
            "instance": NotifyThreema,
            "notify_response": False,
        },
    ),
    (
        f"threema://*THEGWID@secret/{PRIVKEY}/abcd1234",
        {
            # End-to-end mode with the private key in the path
            "instance": NotifyThreema,
            "requests_response_text": RECIPIENT_PUBKEY,
            "response": NACL_SUPPORT,
            "privacy_url": (
                "threema://*THEGWID@****/abcd1234/?mode=e2e&privkey=****"
            ),
        },
    ),
    (
        f"threema://*THEGWID@secret/abcd1234?privkey=private:{PRIVKEY}",
        {
            # End-to-end mode with the private key as an option
            "instance": NotifyThreema,
            "requests_response_text": RECIPIENT_PUBKEY,
            "response": NACL_SUPPORT,
        },
    ),
    (
        f"threema://*THEGWID@secret/{PRIVKEY}/abcd1234?mode=e2e",
        {
            "instance": NotifyThreema,
            # Throws a series of errors
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_threema():
    """NotifyThreema() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_threema_edge_cases(mock_post):
    """NotifyThreema() Edge Cases."""

    # Prepare our response
    response = requests.Request()
    response.status_code = requests.codes.ok

    # Prepare Mock
    mock_post.return_value = response

    # Initialize some generic (but valid) tokens
    gwid = "*THEGWID"
    secret = "mysecret"
    targets = "+1 (555) 123-9876"

    # No email specified
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyThreema(user=gwid, secret=None, targets=targets)

    results = NotifyThreema.parse_url(
        f"threema://?gwid={gwid}&secret={secret}&to={targets}"
    )

    assert isinstance(results, dict)
    assert results["user"] == gwid
    assert results["secret"] == secret
    assert results["password"] is None
    assert results["port"] is None
    assert results["host"] == ""
    assert results["fullpath"] == "/"
    assert results["path"] == "/"
    assert results["query"] is None
    assert results["schema"] == "threema"
    assert results["url"] == "threema:///"
    assert isinstance(results["targets"], list)
    assert len(results["targets"]) == 1
    assert results["targets"][0] == targets

    instance = NotifyThreema(**results)
    assert len(instance.targets) == 1
    assert instance.targets[0] == ("phone", "15551239876")
    assert isinstance(instance, NotifyThreema)

    response = instance.send(title="title", body="body 😊")
    assert response is True
    assert mock_post.call_count == 1

    details = mock_post.call_args_list[0]
    assert details[0][0] == "https://msgapi.threema.ch/send_simple"
    assert details[1]["headers"]["User-Agent"] == "Apprise"
    assert details[1]["headers"]["Accept"] == "*/*"
    assert (
        details[1]["headers"]["Content-Type"]
        == "application/x-www-form-urlencoded; charset=utf-8"
    )
    # Everything is sent in the request body, and never in the address
    assert "params" not in details[1]
    assert details[1]["data"]["secret"] == secret
    assert details[1]["data"]["from"] == gwid
    assert details[1]["data"]["phone"] == "15551239876"
    assert details[1]["data"]["text"] == "body 😊".encode()


@pytest.mark.parametrize("overflow,count", [("split", 2), ("truncate", 1)])
@pytest.mark.parametrize(
    "body,first",
    [
        # Nothing changes for plain ASCII
        ("a" * 4000, 3500),
        # 1 byte, and 2 bytes for the umlaut
        ("aä" * 2000, 2333),
        # 4 bytes
        ("😊" * 1000, 875),
    ],
)
@mock.patch("requests.post")
def test_plugin_threema_message_limit_in_bytes(
    mock_post, body, first, overflow, count
):
    """NotifyThreema() counts the message limit in bytes."""
    mock_post.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok
    )

    obj = Apprise.instantiate(
        f"threema://*THEGWID@secret/16134443333?overflow={overflow}"
    )
    assert isinstance(obj, NotifyThreema)
    assert obj.notify(body=body) is True

    messages = [c[1]["data"]["text"] for c in mock_post.call_args_list]
    assert len(messages) == count
    assert all(len(message) <= 3500 for message in messages)
    assert messages[0].decode("utf-8") == body[:first]
    if overflow == "split":
        assert b"".join(messages).decode("utf-8") == body


def decrypt(payload):
    """Open an encrypted message the way the recipient's phone does."""
    from nacl.public import Box, PrivateKey

    content = Box(
        PrivateKey(bytes.fromhex(RECIPIENT_PRIVKEY)),
        PrivateKey(bytes.fromhex(PRIVKEY)).public_key,
    ).decrypt(bytes.fromhex(payload["box"]), bytes.fromhex(payload["nonce"]))

    # The last byte tells how much padding there is, and fills all of it
    padding = content[-1]
    assert len(content) >= 32
    assert content[-padding:] == bytes([padding]) * padding

    # The first byte marks this as a text message
    assert content[:1] == b"\x01"
    return content[1:-padding].decode("utf-8")


@pytest.mark.parametrize(
    "key",
    [
        # As raw hex, in the Threema SDK format, and in upper case
        PRIVKEY,
        f"private:{PRIVKEY}",
        PRIVKEY.upper(),
    ],
)
@pytest.mark.parametrize(
    "url",
    [
        "threema://*THEGWID@secret/{key}/ABCD1234/WXYZ9876",
        "threema://*THEGWID@secret/ABCD1234/{key}/WXYZ9876",
        "threema://*THEGWID@secret/ABCD1234/WXYZ9876?privkey={key}",
        "threema://*THEGWID@secret/?to=ABCD1234,WXYZ9876&privkey={key}",
    ],
)
def test_plugin_threema_private_key_forms(url, key):
    """NotifyThreema() reads a private key from the path or an option."""
    obj = Apprise.instantiate(url.format(key=key), suppress_exceptions=False)
    assert obj.mode == ThreemaMode.E2E
    assert obj.privkey == PRIVKEY
    assert sorted(t for _, t in obj.targets) == ["ABCD1234", "WXYZ9876"]
    assert obj.invalid_targets == []

    # Nothing is lost when our URL is loaded again
    again = Apprise.instantiate(obj.url(), suppress_exceptions=False)
    assert again.url_identifier == obj.url_identifier
    assert again.targets == obj.targets

    # A basic account is a different connection
    basic = NotifyThreema(user="*THEGWID", secret="secret")
    assert basic.url_identifier != obj.url_identifier


@pytest.mark.parametrize(
    "key",
    [
        PRIVKEY[:-1],
        f"{PRIVKEY}0",
        f"private:{PRIVKEY[:-1]}",
        # The right length, but not 32 bytes of hex
        "ab " * 21 + "a",
        "g" * 64,
        # The letter o in place of a zero
        f"o{PRIVKEY[1:]}",
    ],
)
def test_plugin_threema_bad_private_key(key, caplog):
    """NotifyThreema() refuses a bad private key without showing it."""
    logging.disable(logging.NOTSET)
    try:
        with pytest.raises(AppriseImproperlyConfigured) as error:
            NotifyThreema(
                user="*THEGWID",
                secret="secret",
                targets=["ABCD1234"],
                privkey=key,
            )

        assert key not in str(error.value)
        assert key not in caplog.text

        # The same key in the path is never mistaken for a recipient, which
        # would send the message without encrypting it
        with pytest.raises(AppriseImproperlyConfigured):
            Apprise.instantiate(
                "threema://*THEGWID@secret/{}/ABCD1234".format(
                    NotifyThreema.quote(key)
                ),
                suppress_exceptions=False,
            )

        assert key not in caplog.text

    finally:
        logging.disable(logging.CRITICAL)


def test_plugin_threema_path_lists():
    """A long list of recipients in the path is not read as a private key."""

    targets = "ABCD1234,EFGH5678,IJKL9012,MNOP3456"
    obj = Apprise.instantiate(f"threema://*THEGWID@secret/{targets}")
    assert obj.mode == ThreemaMode.BASIC
    assert sorted(t[1] for t in obj.targets) == targets.split(",")

    # A key inside the list, or pasted with spaces around it, is still found
    for path in (
        f"{PRIVKEY},{targets}",
        f"{PRIVKEY}%0A/{targets}",
        f"%20{PRIVKEY}/{targets}",
    ):
        obj = Apprise.instantiate(f"threema://*THEGWID@secret/{path}")
        assert obj.mode == ThreemaMode.E2E
        assert obj.privkey == PRIVKEY
        assert len(obj) == 4


@needs_nacl
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_threema_e2e_send(mock_post, mock_get):
    """NotifyThreema() sends messages only the recipient can read."""
    mock_get.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok, text=RECIPIENT_PUBKEY
    )
    mock_post.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok
    )

    # Phone numbers and emails are left out, but kept in our URL
    obj = Apprise.instantiate(
        f"threema://*THEGWID@secret/{PRIVKEY}/ABCD1234/16134443333/"
        "user@example.com?redirect=no"
    )
    assert len(obj) == 1
    assert sorted(obj.invalid_targets) == ["16134443333", "user@example.com"]
    assert "16134443333" in obj.url()

    # Short text, other scripts, and the longest message allowed
    for body in ("hi", "body 😊", "a" * 3500):
        mock_post.reset_mock()
        assert obj.notify(body=body) is True
        assert mock_post.call_count == 1

        details = mock_post.call_args_list[0]
        assert details[0][0] == "https://msgapi.threema.ch/send_e2e"

        # An encrypted message is too long for the address
        assert "params" not in details[1]
        assert details[1]["allow_redirects"] is False

        payload = details[1]["data"]
        assert set(payload) == {"secret", "from", "to", "nonce", "box"}
        assert payload["from"] == "*THEGWID"
        assert payload["to"] == "ABCD1234"
        assert decrypt(payload) == body

        # Threema accepts up to 7812 bytes
        assert len(payload["box"]) / 2 <= 7812

    # The public key was only asked for once
    assert mock_get.call_count == 1
    details = mock_get.call_args_list[0]
    assert details[0][0] == "https://msgapi.threema.ch/pubkeys/ABCD1234"
    assert details[1]["params"] == {"secret": "secret", "from": "*THEGWID"}
    assert details[1]["allow_redirects"] is False


@needs_nacl
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_threema_e2e_key_stored(mock_post, mock_get, tmpdir):
    """NotifyThreema() keeps public keys between restarts."""
    mock_get.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok, text=RECIPIENT_PUBKEY
    )
    mock_post.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok
    )
    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir),
    )

    for _ in range(2):
        obj = Apprise.instantiate(
            f"threema://*THEGWID@secret/{PRIVKEY}/ABCD1234", asset=asset
        )
        assert obj.notify(body="body") is True
        assert decrypt(mock_post.call_args[1]["data"]) == "body"

    assert mock_post.call_count == 2
    assert mock_get.call_count == 1


@needs_nacl
@pytest.mark.parametrize(
    "response",
    [
        # Not found, and a code we do not know
        {"status_code": requests.codes.not_found, "text": ""},
        {"status_code": 999, "text": ""},
        # Too short, not hex, and hex that does not add up to 32 bytes
        {"status_code": requests.codes.ok, "text": "abcd"},
        {"status_code": requests.codes.ok, "text": "z" * 64},
        {"status_code": requests.codes.ok, "text": "ab " * 21 + "a"},
        # A key nothing can be encrypted with
        {"status_code": requests.codes.ok, "text": "0" * 64},
    ],
)
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_threema_e2e_bad_public_key(mock_post, mock_get, response):
    """NotifyThreema() sends nothing without a usable public key."""
    mock_get.return_value = mock.Mock(content=b"", **response)

    obj = Apprise.instantiate(f"threema://*THEGWID@secret/{PRIVKEY}/ABCD1234")
    assert obj.notify(body="body") is False
    assert mock_get.call_count == 1
    assert mock_post.call_count == 0


@needs_nacl
@mock.patch("requests.get")
def test_plugin_threema_e2e_lookup_address(mock_get):
    """NotifyThreema() can not be sent to another page by a target."""
    mock_get.side_effect = requests.RequestException()

    obj = NotifyThreema(
        user="*THEGWID",
        secret="secret",
        targets=["../a?b#c"],
        privkey=PRIVKEY,
    )
    # parse_list() splits on slashes, so place our target directly
    obj.targets = [("to", "../a?b#c")]
    assert obj.notify(body="body") is False
    assert mock_get.call_args[0][0] == (
        "https://msgapi.threema.ch/pubkeys/..%2Fa%3Fb%23c"
    )


@needs_nacl
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_threema_e2e_retry(mock_post, mock_get):
    """NotifyThreema() does not repeat a delivered encrypted message."""
    mock_get.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok, text=RECIPIENT_PUBKEY
    )

    def post(*args, **kwargs):
        # Only one of our recipients can be reached
        return mock.Mock(
            content=b"",
            status_code=(
                requests.codes.ok
                if kwargs["data"]["to"] == "ABCD1234"
                else requests.codes.bad_request
            ),
        )

    mock_post.side_effect = post

    aobj = Apprise()
    assert aobj.add(
        f"threema://*THEGWID@secret/{PRIVKEY}/ABCD1234/WXYZ9876?retry=1&wait=0"
    )
    assert not aobj.notify(body="body")

    sent = [c[1]["data"]["to"] for c in mock_post.call_args_list]
    assert sent.count("ABCD1234") == 1
    assert sent.count("WXYZ9876") == 2


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_threema_without_pynacl(mock_post, mock_get):
    """NotifyThreema() never sends unencrypted text in E2E mode."""
    with mock.patch("apprise.plugins.threema.NACL_SUPPORT", False):
        obj = Apprise.instantiate(
            f"threema://*THEGWID@secret/{PRIVKEY}/ABCD1234"
        )
        assert isinstance(obj, NotifyThreema)
        assert obj.notify(body="body") is False

    assert mock_get.call_count == 0
    assert mock_post.call_count == 0


@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_threema_basic_recipients(mock_post, mock_get):
    """NotifyThreema() sends basic messages to every kind of recipient."""
    mock_post.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok
    )

    obj = Apprise.instantiate(
        "threema://*THEGWID@secret/ABCD1234/16134443333/user@example.com"
        "?redirect=no"
    )
    assert obj.mode == ThreemaMode.BASIC
    assert len(obj) == 3
    assert obj.notify(body="body") is True
    assert mock_post.call_count == 3

    common = {"secret": "secret", "from": "*THEGWID", "text": b"body"}
    payloads = [c[1]["data"] for c in mock_post.call_args_list]
    for recipient in (
        {"to": "ABCD1234"},
        {"phone": "16134443333"},
        {"email": "user@example.com"},
    ):
        assert {**common, **recipient} in payloads

    for call in mock_post.call_args_list:
        assert call[0][0] == "https://msgapi.threema.ch/send_simple"
        assert call[1]["allow_redirects"] is False

    # Only end-to-end mode looks up public keys
    assert mock_get.call_count == 0


@pytest.mark.parametrize(
    "status,reason",
    [
        (400, "Invalid recipient"),
        (401, "Invalid Gateway ID or API Secret"),
        (402, "Insufficient credits"),
        (404, "Recipient not found"),
        (413, "Message too large"),
        (429, "Rate limited"),
        # Codes without a Threema message of their own
        (500, "error=500"),
        (999, "error=999"),
    ],
)
@mock.patch("requests.post")
def test_plugin_threema_basic_errors(mock_post, status, reason, caplog):
    """NotifyThreema() explains why a basic message was refused."""
    mock_post.return_value = mock.Mock(content=b"", status_code=status)
    obj = Apprise.instantiate("threema://*THEGWID@topsecret/ABCD1234")

    logging.disable(logging.NOTSET)
    try:
        assert obj.send(body="body") is False

    finally:
        logging.disable(logging.CRITICAL)

    assert mock_post.call_count == 1
    warnings = [
        r.getMessage() for r in caplog.records if r.levelno == logging.WARNING
    ]
    assert len(warnings) == 1
    assert reason in warnings[0]
    assert "ABCD1234" in warnings[0]
    assert "topsecret" not in warnings[0]


@mock.patch("requests.post")
def test_plugin_threema_basic_partial_failure(mock_post):
    """NotifyThreema() tries every basic recipient when one fails."""
    good = mock.Mock(content=b"", status_code=requests.codes.ok)
    bad = mock.Mock(content=b"", status_code=500)

    for responses in (
        [bad, good],
        [good, bad],
        [requests.RequestException(), good],
    ):
        mock_post.reset_mock()
        mock_post.side_effect = responses
        obj = Apprise.instantiate(
            "threema://*THEGWID@secret/16134442222/16134443333"
        )
        assert obj.send(body="body") is False
        assert mock_post.call_count == 2


def test_plugin_threema_modes():
    """NotifyThreema() mode detection and validation."""

    # Default mode is basic
    obj = NotifyThreema(user="*THEGWID", secret="secret", targets=["ABCD1234"])
    assert obj.mode == ThreemaMode.BASIC
    assert obj.privkey is None

    # Explicit basic mode
    obj = NotifyThreema(
        user="*THEGWID", secret="secret", targets=["ABCD1234"], mode="basic"
    )
    assert obj.mode == ThreemaMode.BASIC

    # Invalid modes, including one that is not text
    for mode in ("bad", 5):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyThreema(
                user="*THEGWID",
                secret="secret",
                targets=["ABCD1234"],
                mode=mode,
            )


def test_plugin_threema_e2e_init():
    """NotifyThreema() E2E mode initialisation."""

    # E2E is detected when a private key is supplied, or can be asked for
    for mode in (None, "e2e"):
        obj = NotifyThreema(
            user="*THEGWID",
            secret="secret",
            targets=["ABCD1234"],
            mode=mode,
            privkey=f"private:{PRIVKEY}",
        )
        assert obj.mode == ThreemaMode.E2E
        assert obj.privkey == PRIVKEY

    # A missing key, one that is not a key, and one that is not text
    for privkey in (None, "", "not-a-valid-key", 123):
        with pytest.raises(AppriseImproperlyConfigured):
            NotifyThreema(
                user="*THEGWID",
                secret="secret",
                targets=["ABCD1234"],
                mode="e2e",
                privkey=privkey,
            )


def test_plugin_threema_e2e_url():
    """NotifyThreema() URL round-trip for E2E mode."""
    obj = NotifyThreema(
        user="*THEGWID",
        secret="secret",
        targets=["ABCD1234"],
        privkey=f"private:{PRIVKEY}",
    )

    # url() includes the mode and private key
    url = obj.url()
    assert "mode=e2e" in url
    assert f"privkey={PRIVKEY}" in url

    # parse_url() reads them back
    results = NotifyThreema.parse_url(url)
    assert results["mode"] == "e2e"
    assert results["privkey"] == PRIVKEY
    assert results["targets"] == ["ABCD1234"]

    obj2 = NotifyThreema(**results)
    assert obj2.mode == ThreemaMode.E2E
    assert obj2.privkey == PRIVKEY
    assert obj2.url() == url


def test_plugin_threema_e2e_privkey_privacy_masking():
    """url(privacy=True) masks the private key."""
    obj = NotifyThreema(
        user="*THEGWID",
        secret="topsecret",
        targets=["ABCD1234"],
        privkey=f"private:{PRIVKEY}",
    )

    url = obj.url(privacy=True)
    assert PRIVKEY not in url
    assert "private:" not in url
    assert "topsecret" not in url
    assert "privkey=****" in url


@needs_nacl
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_threema_e2e_payload(mock_post, mock_get):
    """NotifyThreema() sends the nonce and message as hex."""
    mock_get.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok, text=RECIPIENT_PUBKEY
    )
    mock_post.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok
    )

    obj = Apprise.instantiate(f"threema://*THEGWID@secret/{PRIVKEY}/ABCD1234")
    assert obj.send(body="Hello E2E") is True
    assert obj.send(body="Hello E2E") is True
    assert mock_post.call_count == 2

    payloads = [c[1]["data"] for c in mock_post.call_args_list]
    for payload in payloads:
        assert payload["secret"] == "secret"

        # The nonce is 24 bytes
        assert len(bytes.fromhex(payload["nonce"])) == 24
        assert len(bytes.fromhex(payload["box"])) > 0

        # The message itself is not readable
        assert b"Hello" not in bytes.fromhex(payload["box"])

    # The same text never looks the same twice
    assert payloads[0]["nonce"] != payloads[1]["nonce"]
    assert payloads[0]["box"] != payloads[1]["box"]


@needs_nacl
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_threema_e2e_pubkey_cached(mock_post, mock_get):
    """NotifyThreema() only looks up public keys it does not have."""
    mock_get.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok, text=RECIPIENT_PUBKEY
    )
    mock_post.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok
    )

    obj = Apprise.instantiate(
        f"threema://*THEGWID@secret/{PRIVKEY}/ABCD1234/XXXXXXXX"
    )
    obj.store.set("pubkey_ABCD1234", bytes.fromhex(RECIPIENT_PUBKEY))

    assert obj.send(body="Cached") is True
    assert mock_post.call_count == 2

    # ABCD1234 was served from our store
    assert mock_get.call_count == 1
    assert mock_get.call_args[0][0] == THREEMA_PUBKEY_URL.format("XXXXXXXX")


@needs_nacl
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_threema_e2e_encrypt_failure(mock_post, mock_get):
    """NotifyThreema() sends nothing when encryption fails."""
    from nacl.exceptions import CryptoError

    mock_get.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok, text=RECIPIENT_PUBKEY
    )

    obj = Apprise.instantiate(f"threema://*THEGWID@secret/{PRIVKEY}/ABCD1234")
    with mock.patch(
        "apprise.plugins.threema._NaclBox", side_effect=CryptoError("boom")
    ):
        assert obj.send(body="test") is False

    assert mock_post.call_count == 0


@needs_nacl
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_threema_e2e_pubkey_fetch_error(mock_post, mock_get):
    """NotifyThreema() recovers once a public key can be fetched."""
    mock_post.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok
    )
    obj = Apprise.instantiate(f"threema://*THEGWID@secret/{PRIVKEY}/ABCD1234")

    # An HTTP error, a connection error, and two keys that are not valid
    mock_get.side_effect = [
        mock.Mock(content=b"", status_code=requests.codes.not_found, text=""),
        requests.RequestException("conn error"),
        mock.Mock(content=b"", status_code=requests.codes.ok, text="abcd"),
        mock.Mock(content=b"", status_code=requests.codes.ok, text="z" * 64),
    ]
    for attempt in range(1, 5):
        assert obj.send(body="test") is False
        assert mock_get.call_count == attempt

    assert mock_post.call_count == 0

    # None of the failures above were remembered
    mock_get.side_effect = None
    mock_get.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok, text=RECIPIENT_PUBKEY
    )
    assert obj.send(body="test") is True
    assert decrypt(mock_post.call_args[1]["data"]) == "test"


@needs_nacl
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_threema_e2e_send_http_error(mock_post, mock_get):
    """NotifyThreema() E2E handles errors from /send_e2e."""
    mock_get.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok, text=RECIPIENT_PUBKEY
    )
    obj = Apprise.instantiate(f"threema://*THEGWID@secret/{PRIVKEY}/ABCD1234")

    # Two HTTP errors, and a connection error
    mock_post.side_effect = [
        mock.Mock(content=b"", status_code=500),
        mock.Mock(content=b"", status_code=999),
        requests.RequestException("conn"),
    ]
    for attempt in range(1, 4):
        assert obj.send(body="test") is False
        assert mock_post.call_count == attempt

    # The public key was kept through all of them
    assert mock_get.call_count == 1


@needs_nacl
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_threema_e2e_partial_failure(mock_post, mock_get):
    """NotifyThreema() E2E returns False when any target fails."""
    mock_get.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok, text=RECIPIENT_PUBKEY
    )
    good = mock.Mock(content=b"", status_code=requests.codes.ok)
    bad = mock.Mock(content=b"", status_code=500)

    for responses in ([good, bad], [bad, good]):
        mock_post.reset_mock()
        mock_post.side_effect = responses
        obj = Apprise.instantiate(
            f"threema://*THEGWID@secret/{PRIVKEY}/ABCD1234/XXXXXXXX"
        )
        assert obj.send(body="test") is False
        assert mock_post.call_count == 2


@needs_nacl
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_threema_e2e_skip_non_id_targets(mock_post, mock_get):
    """NotifyThreema() E2E has nobody to send to without a Threema ID."""
    for targets in ([], ["16134442222"], ["user@example.com"]):
        obj = NotifyThreema(
            user="*THEGWID",
            secret="secret",
            targets=targets,
            privkey=PRIVKEY,
        )
        assert obj.targets == []
        assert obj.invalid_targets == targets
        assert obj.send(body="test") is False

    # Nothing was looked up or sent
    assert mock_get.call_count == 0
    assert mock_post.call_count == 0


@needs_nacl
@mock.patch("requests.get")
@mock.patch("requests.post")
def test_plugin_threema_e2e_mixed_targets(mock_post, mock_get):
    """NotifyThreema() E2E sends to Threema IDs and skips phone numbers."""
    mock_get.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok, text=RECIPIENT_PUBKEY
    )
    mock_post.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok
    )

    obj = NotifyThreema(
        user="*THEGWID",
        secret="secret",
        targets=["16134442222", "ABCD1234"],
        privkey=PRIVKEY,
    )
    assert obj.send(body="test") is True
    assert mock_post.call_count == 1
    assert mock_post.call_args[1]["data"]["to"] == "ABCD1234"


@pytest.mark.skipif(NACL_SUPPORT, reason="PyNaCl IS installed")
def test_plugin_threema_e2e_no_nacl():
    """NotifyThreema() loads but send() returns False without PyNaCl."""
    obj = NotifyThreema(
        user="*THEGWID",
        secret="secret",
        targets=["ABCD1234"],
        privkey=PRIVKEY,
    )
    assert obj.mode == ThreemaMode.E2E
    assert obj.send(body="test") is False


@needs_nacl
@mock.patch("requests.get")
def test_plugin_threema_e2e_encrypt_message(mock_get):
    """encrypt_message() returns fields the recipient can decrypt."""
    mock_get.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok, text=RECIPIENT_PUBKEY
    )
    obj = NotifyThreema(
        user="*THEGWID",
        secret="secret",
        targets=["ABCD1234"],
        privkey=PRIVKEY,
    )

    # The shortest and longest padding that can be picked
    for pick in (0, 254):
        with mock.patch("secrets.randbelow", return_value=pick):
            fields = obj.encrypt_message("hello", "ABCD1234")

        assert set(fields) == {"nonce", "box"}
        assert decrypt(fields) == "hello"


def test_plugin_threema_url_identifier():
    """url_identifier tells two Threema connections apart."""

    def identifier(**kwargs):
        return NotifyThreema(
            **{"user": "*THEGWID", "secret": "secret", **kwargs}
        ).url_identifier

    basic = identifier()
    e2e = identifier(privkey=PRIVKEY)
    assert basic == ("threema", "basic", "*THEGWID", "secret", None)
    assert e2e == ("threema", "e2e", "*THEGWID", "secret", PRIVKEY)

    # Recipients are not part of it
    assert identifier(targets=["ABCD1234"]) == basic

    # Another key is another connection
    assert identifier(privkey=RECIPIENT_PRIVKEY) != e2e


def test_plugin_threema_parse_url_e2e():
    """NotifyThreema.parse_url() reads the E2E parameters."""
    results = NotifyThreema.parse_url(
        "threema://*THEGWID@secret/ABCD1234"
        f"?mode=e2e&privkey=private:{PRIVKEY}"
    )
    assert results["mode"] == "e2e"
    assert results["privkey"] == f"private:{PRIVKEY}"
    assert results["targets"] == ["ABCD1234"]


def test_plugin_threema_parse_url_no_privkey():
    """NotifyThreema.parse_url() finds no private key in a basic URL."""
    results = NotifyThreema.parse_url("threema://*THEGWID@secret/ABCD1234")
    assert results["targets"] == ["ABCD1234"]
    assert not results.get("privkey")
    assert not results.get("mode")


def test_plugin_threema_len():
    """NotifyThreema.__len__() returns at least 1."""
    obj = NotifyThreema(user="*THEGWID", secret="secret", targets=[])
    assert len(obj) == 1

    obj = NotifyThreema(
        user="*THEGWID",
        secret="secret",
        targets=["16134442222", "16134443333"],
    )
    assert len(obj) == 2


def test_plugin_threema_constants():
    """The Threema addresses and recipient fields are as documented."""
    assert THREEMA_E2E_URL == "https://msgapi.threema.ch/send_e2e"
    assert (
        THREEMA_PUBKEY_URL.format("ABCD1234")
        == "https://msgapi.threema.ch/pubkeys/ABCD1234"
    )
    assert ThreemaRecipientTypes.THREEMA_ID == "to"
    assert ThreemaRecipientTypes.PHONE == "phone"
    assert ThreemaRecipientTypes.EMAIL == "email"


def test_plugin_threema_runtime_deps():
    """NotifyThreema() lists its optional library."""
    assert NotifyThreema.runtime_deps() == ("nacl",)
