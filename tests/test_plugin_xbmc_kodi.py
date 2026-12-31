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
from json import dumps, loads
import logging
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import Apprise, NotifyType
from apprise.plugins.kodi import NotifyXBMC

logging.disable(logging.CRITICAL)

# Our Testing URLs
apprise_url_tests = (
    (
        "kodi://",
        {
            "instance": None,
        },
    ),
    (
        "kodis://",
        {
            "instance": None,
        },
    ),
    (
        "kodi://localhost",
        {
            "instance": NotifyXBMC,
        },
    ),
    (
        "kodi://192.168.4.1",
        {
            # Support IPv4 Addresses
            "instance": NotifyXBMC,
        },
    ),
    (
        "kodi://[2001:db8:002a:3256:adfe:05c0:0003:0006]",
        {
            # Support IPv6 Addresses
            "instance": NotifyXBMC,
            # Privacy URL
            "privacy_url": "kodi://[2001:db8:002a:3256:adfe:05c0:0003:0006]",
        },
    ),
    (
        "kodi://[2001:db8:002a:3256:adfe:05c0:0003:0006]:8282",
        {
            # Support IPv6 Addresses with port
            "instance": NotifyXBMC,
            # Privacy URL
            "privacy_url": (
                "kodi://[2001:db8:002a:3256:adfe:05c0:0003:0006]:8282"
            ),
        },
    ),
    (
        "kodi://user:pass@localhost",
        {
            "instance": NotifyXBMC,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "kodi://user:****@localhost",
        },
    ),
    (
        "kodi://localhost:8080",
        {
            "instance": NotifyXBMC,
        },
    ),
    (
        "kodi://user:pass@localhost:8080",
        {
            "instance": NotifyXBMC,
        },
    ),
    (
        "kodis://localhost",
        {
            "instance": NotifyXBMC,
        },
    ),
    (
        "kodis://user:pass@localhost",
        {
            "instance": NotifyXBMC,
        },
    ),
    (
        "kodis://localhost:8080/path/",
        {
            "instance": NotifyXBMC,
        },
    ),
    (
        "kodis://user:password@localhost:8080",
        {
            "instance": NotifyXBMC,
            # Our expected url(privacy=True) startswith() response:
            "privacy_url": "kodis://user:****@localhost:8080",
        },
    ),
    (
        "kodi://localhost",
        {
            "instance": NotifyXBMC,
            # Experement with different notification types
            "notify_type": NotifyType.WARNING,
        },
    ),
    (
        "kodi://localhost",
        {
            "instance": NotifyXBMC,
            # Experement with different notification types
            "notify_type": NotifyType.FAILURE,
        },
    ),
    (
        "kodis://localhost:443",
        {
            "instance": NotifyXBMC,
            # don't include an image by default
            "include_image": False,
        },
    ),
    (
        "kodi://:@/",
        {
            "instance": None,
        },
    ),
    (
        "kodi://user:pass@localhost:8081",
        {
            "instance": NotifyXBMC,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "kodi://user:pass@localhost:8082",
        {
            "instance": NotifyXBMC,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "kodi://user:pass@localhost:8083",
        {
            "instance": NotifyXBMC,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
    #
    # XMBC (Legacy Platform) Shares this same KODI Plugin
    #
    (
        "xbmc://",
        {
            "instance": None,
        },
    ),
    (
        "xbmc://localhost",
        {
            "instance": NotifyXBMC,
        },
    ),
    (
        "xbmc://localhost?duration=14",
        {
            "instance": NotifyXBMC,
        },
    ),
    (
        "xbmc://localhost?duration=invalid",
        {
            "instance": NotifyXBMC,
        },
    ),
    (
        "xbmc://localhost?duration=-1",
        {
            "instance": NotifyXBMC,
        },
    ),
    (
        "xbmc://user:pass@localhost",
        {
            "instance": NotifyXBMC,
        },
    ),
    (
        "xbmc://localhost:8080",
        {
            "instance": NotifyXBMC,
        },
    ),
    (
        "xbmc://user:pass@localhost:8080",
        {
            "instance": NotifyXBMC,
        },
    ),
    (
        "xbmc://user@localhost",
        {
            "instance": NotifyXBMC,
            # don't include an image by default
            "include_image": False,
        },
    ),
    (
        "xbmc://localhost",
        {
            "instance": NotifyXBMC,
            # Experement with different notification types
            "notify_type": NotifyType.WARNING,
        },
    ),
    (
        "xbmc://localhost",
        {
            "instance": NotifyXBMC,
            # Experement with different notification types
            "notify_type": NotifyType.FAILURE,
        },
    ),
    (
        "xbmc://:@/",
        {
            "instance": None,
        },
    ),
    (
        "xbmc://user:pass@localhost:8081",
        {
            "instance": NotifyXBMC,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "xbmc://user:pass@localhost:8082",
        {
            "instance": NotifyXBMC,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "xbmc://user:pass@localhost:8083",
        {
            "instance": NotifyXBMC,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_xbmc_kodi_urls():
    """NotifyXBMC() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_xbmc_kodi_protocol_comes_from_the_schema():
    """Select the remote protocol from the supplied schema."""
    assert (
        NotifyXBMC(host="localhost").protocol
        == NotifyXBMC.xbmc_remote_protocol
    )
    assert NotifyXBMC(host="localhost").url().startswith("xbmc://")
    for schema in ("kodi", "KODIS"):
        obj = NotifyXBMC(host="localhost", schema=schema)
        assert obj.protocol == NotifyXBMC.kodi_remote_protocol
    assert (
        NotifyXBMC(host="localhost", schema="xbmc").protocol
        == NotifyXBMC.xbmc_remote_protocol
    )
    # An explicit protocol always wins
    assert (
        NotifyXBMC(host="localhost", schema="kodi", protocol=2).protocol == 2
    )


@pytest.mark.parametrize(
    ("url", "rebuilt_url", "endpoint"),
    [
        # kodi:// uses the standard web ports unless told otherwise
        ("kodi://host", "kodi://host/", "http://host/"),
        ("kodi://host:80", "kodi://host:80/", "http://host:80/"),
        ("kodi://host:8080", "kodi://host:8080/", "http://host:8080/"),
        ("kodis://host", "kodis://host/", "https://host/"),
        ("kodis://host:443", "kodis://host:443/", "https://host:443/"),
        ("kodis://host:8080", "kodis://host:8080/", "https://host:8080/"),
        # xbmc:// and xbmcs:// both use port 8080 unless told otherwise
        ("xbmc://host", "xbmc://host:8080/", "http://host:8080/"),
        ("xbmc://host:8080", "xbmc://host:8080/", "http://host:8080/"),
        ("xbmc://host:80", "xbmc://host:80/", "http://host:80/"),
        ("xbmcs://host", "xbmcs://host:8080/", "https://host:8080/"),
        ("xbmcs://host:443", "xbmcs://host:443/", "https://host:443/"),
    ],
)
def test_plugin_xbmc_kodi_url_keeps_port(url, rebuilt_url, endpoint):
    """A URL rebuilt with url() notifies the port of the original."""
    obj = Apprise.instantiate(url)
    assert obj.url().split("?")[0] == rebuilt_url

    rebuilt = Apprise.instantiate(obj.url())
    assert rebuilt.url_id() == obj.url_id()

    response = mock.Mock(status_code=requests.codes.ok, content=b"")
    with mock.patch("requests.post", return_value=response) as mock_post:
        assert rebuilt.notify(body="body") is True

    assert mock_post.call_args.args[0] == f"{endpoint}jsonrpc"


def test_plugin_xbmc_kodi_url_id_port():
    """Kodi servers on different ports of one host have their own id."""
    default = Apprise.instantiate("kodi://host").url_id()
    assert Apprise.instantiate("kodi://host:80").url_id() == default
    assert Apprise.instantiate("kodi://host:8080").url_id() != default

    # XBMC uses its own default port when built without one
    default = Apprise.instantiate({"schema": "xbmc", "host": "host"}).url_id()
    assert Apprise.instantiate("xbmc://host:8080").url_id() == default
    assert Apprise.instantiate("xbmc://host:80").url_id() != default


@pytest.mark.parametrize("schema", ["kodi", "xbmc"])
@pytest.mark.parametrize(
    ("duration", "displaytime"),
    [
        # Kodi refuses anything below 1500
        ("0", 1500),
        ("1", 1500),
        # These are sent as they are
        ("2", 2000),
        ("14", 14000),
        # Our default
        ("", 12000),
    ],
)
@mock.patch("requests.post")
def test_plugin_xbmc_kodi_displaytime(
    mock_post, duration, displaytime, schema
):
    """NotifyXBMC() never asks for less time than Kodi accepts."""
    mock_post.return_value = mock.Mock(
        content=b"", status_code=requests.codes.ok
    )

    obj = Apprise.instantiate(f"{schema}://localhost?duration={duration}")
    assert isinstance(obj, NotifyXBMC)
    assert obj.notify(body="test") is True

    payload = loads(mock_post.call_args[1]["data"])
    assert payload["params"]["displaytime"] == displaytime

    # The duration itself is kept
    assert f"duration={duration or 12}" in obj.url()


@pytest.mark.parametrize("schema", ["kodi", "xbmc"])
@pytest.mark.parametrize(
    ("content", "expected"),
    [
        # Shown
        (dumps({"id": 1, "jsonrpc": "2.0", "result": "OK"}).encode(), True),
        # Refused
        (
            dumps(
                {
                    "error": {"code": -32602, "message": "Invalid params."},
                    "id": 1,
                    "jsonrpc": "2.0",
                }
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
def test_plugin_xbmc_kodi_refused(mock_post, content, expected, schema):
    """NotifyXBMC() reports a refused call that has an HTTP 200."""
    mock_post.return_value = mock.Mock(
        content=content, status_code=requests.codes.ok
    )

    obj = Apprise.instantiate(f"{schema}://localhost")
    assert isinstance(obj, NotifyXBMC)
    assert obj.notify(body="test") is expected


@mock.patch("requests.post")
def test_plugin_xbmc_kodi_refused_log(mock_post, caplog):
    """NotifyXBMC() keeps the reply to a refused call out of warnings."""
    mock_post.return_value = mock.Mock(
        content=dumps(
            {"error": {"code": -32602, "message": "REASON"}}
        ).encode(),
        status_code=requests.codes.ok,
    )
    obj = Apprise.instantiate("kodi://localhost")

    # Our other tests run with logging turned off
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
    assert "refused the notification" in warnings[0]
    assert "REASON" not in warnings[0]
    assert "REASON" in caplog.text
