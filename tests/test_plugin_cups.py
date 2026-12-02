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
from http.server import BaseHTTPRequestHandler
import logging
import os
import socket
import socketserver
import tempfile
import threading
from unittest import mock

from helpers import (
    IPP_NOT_FOUND,
    IPP_OK,
    AppriseURLTester,
    ipp_decode,
)
import pytest
import requests

from apprise import Apprise, AppriseAttachment
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.cups import CUPSMode, NotifyCUPS

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# Our Testing URLs.  No CUPS socket is reachable here, so local mode always
# fails; it is sent through the tests that start a server.
apprise_url_tests = (
    (
        "cups://",
        {
            "instance": NotifyCUPS,
            "notify_response": False,
            "privacy_url": "cups://",
        },
    ),
    (
        "cups://HL-L8360CDW",
        {
            "instance": NotifyCUPS,
            "notify_response": False,
            "privacy_url": "cups://HL-L8360CDW/",
        },
    ),
    (
        "cups://office/lab?to=upstairs",
        {
            "instance": NotifyCUPS,
            "notify_response": False,
            "privacy_url": "cups://office/lab/upstairs/",
        },
    ),
    (
        # A login is ignored by local mode
        "cups://user:pass@office?mode=local",
        {
            "instance": NotifyCUPS,
            "notify_response": False,
            "privacy_url": "cups://office/",
        },
    ),
    (
        "cups://office?mode=invalid",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        # Remote mode needs a server
        "cups://?mode=remote",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "cups://printserver.lan/office",
        {
            "instance": NotifyCUPS,
            "requests_response_text": IPP_OK,
            "privacy_url": "cups://printserver.lan/office/",
        },
    ),
    (
        "cupss://user:pass@printserver/office/lab",
        {
            "instance": NotifyCUPS,
            "requests_response_text": IPP_OK,
            "privacy_url": "cupss://user:****@printserver/office/lab/",
        },
    ),
    (
        "cups://printserver:8631/office",
        {
            "instance": NotifyCUPS,
            "requests_response_text": IPP_OK,
            "privacy_url": "cups://printserver:8631/office/",
        },
    ),
    (
        "cups://printserver/office?mode=r",
        {
            "instance": NotifyCUPS,
            "requests_response_text": IPP_OK,
            "privacy_url": "cups://printserver/office/",
        },
    ),
    (
        # A remote server with no printers has nothing to print on
        "cups://printserver.lan",
        {
            "instance": NotifyCUPS,
            "notify_response": False,
        },
    ),
    (
        "cups://printserver.lan/office",
        {
            "instance": NotifyCUPS,
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "cups://printserver.lan/office",
        {
            "instance": NotifyCUPS,
            "test_requests_exceptions": True,
        },
    ),
)


class _CUPSHandler(BaseHTTPRequestHandler):
    """Answer each POST with the IPP reply chosen for that printer."""

    def do_POST(self):
        # Keep what was sent so the test can inspect it
        size = int(self.headers["Content-Length"])
        self.server.received.append((self.path, self.rfile.read(size)))

        reply = self.server.replies.get(self.path, IPP_OK)
        self.send_response(200)
        self.send_header("Content-Type", "application/ipp")
        self.send_header("Content-Length", str(len(reply)))
        self.end_headers()
        self.wfile.write(reply)

    def log_message(self, *args):
        # Keep the test output quiet
        pass


@pytest.fixture(autouse=True)
def cups_missing(tmp_path):
    """Load the plugin with no CUPS socket to be found."""
    with mock.patch.object(
        NotifyCUPS, "socket_paths", (str(tmp_path / "missing.sock"),)
    ):
        yield


@pytest.fixture
def cups_server():
    """Run a small CUPS stand-in on a real unix socket."""
    if not hasattr(socketserver, "UnixStreamServer"):
        # Windows has no unix sockets
        pytest.skip("Unix sockets are not available")

    # A socket path is limited to about 100 characters, which the pytest
    # folder can pass on macOS, so a short temporary folder is used
    folder = tempfile.TemporaryDirectory()
    path = os.path.join(folder.name, "cups.sock")
    server = socketserver.UnixStreamServer(path, _CUPSHandler)
    server.received = []
    server.replies = {}

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    with mock.patch.object(NotifyCUPS, "socket_paths", (path,)):
        yield server

    server.shutdown()
    server.server_close()
    folder.cleanup()


def test_plugin_cups_urls():
    """NotifyCUPS() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


def test_plugin_cups_url():
    """NotifyCUPS() round trips its printers and shares one identity."""
    obj = Apprise.instantiate("cups://office/lab")
    assert isinstance(obj, NotifyCUPS)
    assert obj.targets == ["office", "lab"]
    assert obj.printers == ["/printers/office", "/printers/lab"]
    assert len(obj) == 2

    # The socket is local, even though cups ends with an s
    assert obj.secure is False

    # A round trip keeps every printer
    copy = Apprise.instantiate(obj.url())
    assert copy.targets == obj.targets

    # Every printer goes through the same CUPS server
    other = Apprise.instantiate("cups://upstairs")
    assert other.url_identifier == obj.url_identifier

    # No printers still counts as one notification
    assert len(Apprise.instantiate("cups://")) == 1


def test_plugin_cups_mode():
    """NotifyCUPS() works out local or remote mode from the URL."""

    # (url, expected mode, expected server)
    for url, mode, host in (
        ("cups://HL-L8360CDW", CUPSMode.LOCAL, "localhost"),
        ("cups://Lab.2?mode=local", CUPSMode.LOCAL, "localhost"),
        ("cups://printserver.lan/office", CUPSMode.REMOTE, "printserver.lan"),
        ("cups://192.168.0.10/office", CUPSMode.REMOTE, "192.168.0.10"),
        ("cups://[::1]/office", CUPSMode.REMOTE, "[::1]"),
        ("cups://localhost/office", CUPSMode.REMOTE, "localhost"),
        ("cups://printserver:8631/office", CUPSMode.REMOTE, "printserver"),
        ("cups://user@printserver/office", CUPSMode.REMOTE, "printserver"),
        ("cupss://printserver/office", CUPSMode.REMOTE, "printserver"),
        ("cups://printserver/office?mode=r", CUPSMode.REMOTE, "printserver"),
    ):
        obj = Apprise.instantiate(url)
        assert obj.mode == mode, url
        assert obj.host == host, url
        assert obj.targets[-1] in ("HL-L8360CDW", "Lab.2", "office"), url

        # The mode is written out, so a reload never has to guess it
        copy = Apprise.instantiate(obj.url())
        assert copy.mode == obj.mode
        assert copy.url_identifier == obj.url_identifier
        assert copy.targets == obj.targets

    # Only cupss:// is encrypted
    assert Apprise.instantiate("cups://printserver/office").secure is False
    assert Apprise.instantiate("cupss://printserver/office").secure is True

    # Remote servers are told apart, and from local printers
    local = Apprise.instantiate("cups://office")
    a = Apprise.instantiate("cups://printserver/office?mode=remote")
    b = Apprise.instantiate("cups://printserver:631/lab?mode=remote")
    c = Apprise.instantiate("cups://other.lan/office")
    assert a.url_identifier == b.url_identifier
    assert a.url_identifier != c.url_identifier
    assert a.url_identifier != local.url_identifier

    # A direct load picks the mode from whether a server is given
    assert NotifyCUPS(targets="office").mode == CUPSMode.LOCAL
    assert NotifyCUPS(host="srv", targets="office").mode == CUPSMode.REMOTE

    # A mode that is not text is refused
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyCUPS(targets="office", mode=5)


@mock.patch("requests.post")
def test_plugin_cups_remote(mock_post):
    """NotifyCUPS() sends UTF-8 text to a remote CUPS server."""
    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = IPP_OK
    mock_post.return_value = response

    obj = Apprise.instantiate("cupss://alice:secret@printserver.lan/office")
    assert obj.notify(title="Alert", body="Bonjour 世界") is True

    # The server is reached over https on the CUPS port
    url = mock_post.call_args[0][0]
    assert url == "https://printserver.lan:631/printers/office"
    assert mock_post.call_args[1]["auth"] == ("alice", "secret")

    attributes, document = ipp_decode(mock_post.call_args[1]["data"])
    assert attributes["printer-uri"] == (
        "ipps://printserver.lan:631/printers/office"
    )
    assert attributes["requesting-user-name"] == "alice"
    assert attributes["document-format"] == "text/plain"
    assert document == "Alert\n\nBonjour 世界".encode()


def test_plugin_cups_send(cups_server):
    """NotifyCUPS() prints UTF-8 text and attachments to each printer."""
    obj = Apprise.instantiate("cups://office/lab")
    assert obj.notify(title="Alert", body="Bonjour 世界") is True

    # One job reached each printer
    assert [x[0] for x in cups_server.received] == [
        "/printers/office",
        "/printers/lab",
    ]

    attributes, document = ipp_decode(cups_server.received[0][1])
    assert attributes["printer-uri"] == "ipp://localhost:631/printers/office"
    assert attributes["document-format"] == "text/plain"
    assert attributes["job-name"] == "Alert"
    assert document == "Alert\n\nBonjour 世界".encode()

    # Without a title only the body is printed
    cups_server.received.clear()
    assert obj.notify(body="body only") is True
    _, document = ipp_decode(cups_server.received[0][1])
    assert document == b"body only"

    # Text that is not valid unicode prints as ? instead of failing
    cups_server.received.clear()
    assert obj.notify(title="\ud800", body="x") is True
    attributes, document = ipp_decode(cups_server.received[0][1])
    assert attributes["job-name"] == "?"
    assert document == b"?\n\nx"

    # Attachments follow the message to every printer
    cups_server.received.clear()
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.png"))
    assert obj.notify(body="see attached", attach=attach) is True
    assert len(cups_server.received) == 4

    attributes, _ = ipp_decode(cups_server.received[1][1])
    assert attributes["document-format"] == "image/png"


def test_plugin_cups_retry(cups_server):
    """NotifyCUPS() only reprints on the printer that failed."""
    cups_server.replies["/printers/lab"] = IPP_NOT_FOUND

    apobj = Apprise()
    apobj.add("cups://office/lab?retry=2")
    with mock.patch("apprise.apprise.time.sleep"):
        assert not apobj.notify(body="test")

    paths = [x[0] for x in cups_server.received]
    assert paths.count("/printers/office") == 1
    assert paths.count("/printers/lab") == 3


def test_plugin_cups_unavailable(cups_server, tmp_path):
    """NotifyCUPS() fails cleanly when it cannot use CUPS."""

    # No printers were given
    assert Apprise.instantiate("cups://").notify(body="test") is False
    assert cups_server.received == []

    # The socket went away after the plugin was loaded
    obj = Apprise.instantiate("cups://office")
    with mock.patch("os.access", return_value=False):
        assert obj.notify(body="test") is False
    assert cups_server.received == []

    # The path is a plain file, so nothing answers on it
    path = tmp_path / "plain.sock"
    path.write_text("")
    with mock.patch.object(NotifyCUPS, "socket_paths", (str(path),)):
        obj = Apprise.instantiate("cups://office")
        assert obj.socket_path == str(path)
        assert obj.notify(body="test") is False


def test_plugin_cups_no_socket():
    """NotifyCUPS() fails when no CUPS socket was found."""
    obj = Apprise.instantiate("cups://office")
    assert obj.socket_path is None
    assert obj.notify(body="test") is False


def test_plugin_cups_socket_found_later(cups_server):
    """NotifyCUPS() finds the socket again when CUPS starts or moves."""

    # CUPS is not running yet
    with mock.patch("os.access", return_value=False):
        obj = Apprise.instantiate("cups://office")
        assert obj.socket_path is None
        assert obj.notify(body="test") is False

    # The same instance prints once CUPS is up
    assert obj.notify(body="test") is True
    assert obj.socket_path == cups_server.server_address

    # A socket that went away is swapped for one that works
    obj.socket_path = "/missing/cups.sock"
    assert obj.notify(body="test") is True
    assert obj.socket_path == cups_server.server_address
    assert len(cups_server.received) == 2


@pytest.mark.parametrize("retry", [0, 1])
@pytest.mark.parametrize(
    "url", ["cups://office/office", "cups://office?to=office"]
)
def test_plugin_cups_repeated_printer(cups_server, url, retry):
    """NotifyCUPS() prints a copy for each time a printer is listed."""
    apobj = Apprise()
    apobj.add(f"{url}{'&' if '?' in url else '?'}retry={retry}")
    assert apobj.notify(body="test")
    assert [x[0] for x in cups_server.received] == ["/printers/office"] * 2


def test_plugin_cups_to_order():
    """NotifyCUPS() keeps ?to= printers in the order given, with repeats."""
    obj = Apprise.instantiate("cups://office?to=upstairs,lab,upstairs")
    assert obj.targets == ["office", "upstairs", "lab", "upstairs"]


def test_plugin_cups_socket_error(cups_server):
    """NotifyCUPS() fails cleanly when no socket can be created."""
    obj = Apprise.instantiate("cups://office")
    with mock.patch("socket.socket", side_effect=OSError("too many files")):
        assert obj.notify(body="test") is False
    assert cups_server.received == []


def test_plugin_cups_socket_timeouts(cups_server):
    """NotifyCUPS() connects within cto, then waits rto for the reply."""
    timeouts = []
    settimeout = socket.socket.settimeout

    def _settimeout(sock, value):
        # Note each timeout as it is set
        timeouts.append(value)
        settimeout(sock, value)

    obj = Apprise.instantiate("cups://office?cto=1.5&rto=2.5")
    with mock.patch.object(socket.socket, "settimeout", _settimeout):
        assert obj.notify(body="test") is True

    assert timeouts == [1.5, 2.5]


def test_plugin_cups_queue_names(cups_server):
    """NotifyCUPS() keeps a comma or semicolon inside one printer name."""
    obj = Apprise.instantiate("cups://a%2Cb/c%3Bd")
    assert obj.targets == ["a,b", "c;d"]

    # A round trip keeps both names whole
    copy = Apprise.instantiate(obj.url())
    assert copy.targets == obj.targets

    # Each name reaches exactly one printer
    assert copy.notify(body="test") is True
    assert [x[0] for x in cups_server.received] == [
        "/printers/a%2Cb",
        "/printers/c%3Bd",
    ]

    # Names given as text are still split on commas
    assert NotifyCUPS(targets="office, lab").targets == ["office", "lab"]
