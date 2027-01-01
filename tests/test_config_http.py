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
import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import logging
import threading
import time
from typing import ClassVar
from unittest import mock

import pytest
import requests

from apprise import AppriseAsset, AppriseConfig, NotificationManager
from apprise.common import ConfigFormat
from apprise.config.http import ConfigHTTP
from apprise.exception import AppriseImproperlyConfigured
from apprise.logger import LogCapture
from apprise.plugins import NotifyBase
from apprise.utils import http as http_utils
from apprise.utils.http import AppriseWatchdogUnavailable

logging.disable(logging.CRITICAL)

# Grant access to our Notification Manager Singleton
N_MGR = NotificationManager()

# Some exception handling we'll use
REQUEST_EXCEPTIONS = (
    requests.ConnectionError(0, "requests.ConnectionError() not handled"),
    requests.RequestException(0, "requests.RequestException() not handled"),
    requests.HTTPError(0, "requests.HTTPError() not handled"),
    requests.ReadTimeout(0, "requests.ReadTimeout() not handled"),
    requests.TooManyRedirects(0, "requests.TooManyRedirects() not handled"),
)


@mock.patch("requests.Session.post")
def test_config_http(mock_post):
    """
    API: ConfigHTTP() object

    """

    # Define our good:// url
    class GoodNotification(NotifyBase):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

        def url(self, **kwargs):
            # Support url() function
            return ""

    # Store our good notification in our schema map
    N_MGR["good"] = GoodNotification

    # Our default content
    default_content = """taga,tagb=good://server01"""

    class DummyResponse:
        """A dummy response used to manage our object."""

        status_code = requests.codes.ok
        headers: ClassVar[dict[str, str]] = {
            "Content-Length": str(len(default_content)),
            "Content-Type": "text/plain",
        }

        text = default_content

        encoding = "utf-8"

        # Pointer to file
        ptr = None

        def iter_content(self, chunk_size=1, **kwargs):
            # Stream our text back in pieces, like requests does
            data = self.text.encode(self.encoding)
            for i in range(0, len(data), chunk_size):
                yield data[i : i + chunk_size]

        def close(self):
            return

        def raise_for_status(self):
            return

        def __enter__(self):
            return self

        def __exit__(self, *args, **kwargs):
            return

    # Prepare Mock
    dummy_response = DummyResponse()
    mock_post.return_value = dummy_response

    assert ConfigHTTP.parse_url("garbage://") is None

    results = ConfigHTTP.parse_url("http://user:pass@localhost?+key=value")
    assert isinstance(results, dict)
    ch = ConfigHTTP(**results)
    assert isinstance(ch.url(), str) is True
    assert isinstance(ch.read(), str) is True

    # one entry added
    assert len(ch) == 1

    # Password-only administrator credentials preserve the empty username.
    results = ConfigHTTP.parse_url("http://:pass@localhost/path/")
    assert isinstance(results, dict)
    ch = ConfigHTTP(**results)
    assert ch.url(privacy=False).startswith("http://:pass@localhost/path/")
    assert isinstance(ch.read(), str) is True
    assert mock_post.call_args.kwargs["auth"] == ("", "pass")

    results = ConfigHTTP.parse_url("http://localhost:8080/path/")
    assert isinstance(results, dict)
    ch = ConfigHTTP(**results)
    assert isinstance(ch.url(), str) is True
    assert isinstance(ch.read(), str) is True

    # one entry added
    assert len(ch) == 1

    # Clear all our mock counters
    mock_post.reset_mock()

    # Cache Handling; cache each request for 30 seconds
    results = ConfigHTTP.parse_url("http://localhost:8080/path/?cache=30")
    assert mock_post.call_count == 0
    assert isinstance(ch.url(), str) is True

    assert isinstance(results, dict)
    ch = ConfigHTTP(**results)
    assert mock_post.call_count == 0

    assert isinstance(ch.url(), str) is True
    assert mock_post.call_count == 0

    assert isinstance(ch.read(), str) is True
    assert mock_post.call_count == 1

    # Clear all our mock counters
    mock_post.reset_mock()

    # Behind the scenes we haven't actually made a fetch yet. We can consider
    # our content expired at this point
    assert ch.expired() is True

    # Test using boolean check; this will force a remote fetch
    assert ch

    # Now a call was made
    assert mock_post.call_count == 1
    mock_post.reset_mock()

    # Our content hasn't expired yet (it's good for 30 seconds)
    assert ch.expired() is False
    assert len(ch) == 1
    assert mock_post.call_count == 0

    # Test using boolean check; we will re-use our cache and not
    # make another remote request
    mock_post.reset_mock()
    assert ch
    assert len(ch.services()) == 1
    assert len(ch) == 1

    # No remote post has been made
    assert mock_post.call_count == 0

    with mock.patch("time.time", return_value=time.time() + 10):
        # even with 10 seconds elapsed, no fetch will be made
        assert ch.expired() is False
        assert ch
        assert len(ch.services()) == 1
        assert len(ch) == 1

    # No remote post has been made
    assert mock_post.call_count == 0

    with mock.patch("time.time", return_value=time.time() + 31):
        # but 30+ seconds from now is considered expired
        assert ch.expired() is True
        assert ch
        assert len(ch.services()) == 1
        assert len(ch) == 1

    # Our content would have been renewed with a single new fetch
    assert mock_post.call_count == 1

    # one entry added
    assert len(ch) == 1

    # Invalid cache
    results = ConfigHTTP.parse_url("http://localhost:8080/path/?cache=False")
    assert isinstance(results, dict)
    assert isinstance(ch.url(), str) is True

    results = ConfigHTTP.parse_url("http://localhost:8080/path/?cache=-10")
    assert isinstance(results, dict)
    with pytest.raises(AppriseImproperlyConfigured):
        ch = ConfigHTTP(**results)

    results = ConfigHTTP.parse_url("http://user@localhost?format=text")
    assert isinstance(results, dict)
    ch = ConfigHTTP(**results)
    assert isinstance(ch.url(), str) is True
    assert isinstance(ch.read(), str) is True

    # one entry added
    assert len(ch) == 1

    results = ConfigHTTP.parse_url("https://localhost")
    assert isinstance(results, dict)
    ch = ConfigHTTP(**results)
    assert isinstance(ch.url(), str) is True
    assert isinstance(ch.read(), str) is True

    # one entry added
    assert len(ch) == 1

    # Testing of pop
    ch = ConfigHTTP(**results)

    ref = ch[0]
    assert isinstance(ref, NotifyBase) is True

    ref_popped = ch.pop(0)
    assert isinstance(ref_popped, NotifyBase) is True

    assert ref == ref_popped

    assert len(ch) == 0

    # reference to calls on initial reference
    ch = ConfigHTTP(**results)
    assert isinstance(ch.pop(0), NotifyBase) is True

    ch = ConfigHTTP(**results)
    assert isinstance(ch[0], NotifyBase) is True
    # Second reference actually uses cache
    assert isinstance(ch[0], NotifyBase) is True

    ch = ConfigHTTP(**results)
    # Itereator creation (nothing needed to assert here)
    iter(ch)
    # Second reference actually uses cache
    iter(ch)

    # Test a buffer size limit reach
    ch.max_buffer_size = len(dummy_response.text)
    assert isinstance(ch.read(), str) is True

    # Test YAML detection
    yaml_supported_types = (
        "text/yaml",
        "text/x-yaml",
        "application/yaml",
        "application/x-yaml",
    )

    for st in yaml_supported_types:
        dummy_response.headers["Content-Type"] = st
        ch.default_config_format = None
        assert isinstance(ch.read(), str) is True
        # Set to YAML
        assert ch.default_config_format == ConfigFormat.YAML

    # Test TEXT detection
    text_supported_types = ("text/plain", "text/html")

    for st in text_supported_types:
        dummy_response.headers["Content-Type"] = st
        ch.default_config_format = None
        assert isinstance(ch.read(), str) is True
        # Set to TEXT
        assert ch.default_config_format == ConfigFormat.TEXT

    # The type is never adjusted to mime types we don't understand
    ukwn_supported_types = ("text/css", "application/zip")

    for st in ukwn_supported_types:
        dummy_response.headers["Content-Type"] = st
        ch.default_config_format = None
        assert isinstance(ch.read(), str) is True
        # Remains unchanged
        assert ch.default_config_format is None

    # When the entry is missing; we handle this too
    del dummy_response.headers["Content-Type"]
    ch.default_config_format = None
    assert isinstance(ch.read(), str) is True
    # Remains unchanged
    assert ch.default_config_format is None

    # Restore our content type object for lower tests
    dummy_response.headers["Content-Type"] = "text/plain"

    # Take a snapshot
    max_buffer_size = ch.max_buffer_size

    ch.max_buffer_size = len(dummy_response.text) - 1
    assert ch.read() is None

    # Restore buffer size count
    ch.max_buffer_size = max_buffer_size

    # Test erroneous Content-Length
    # Our content is still within the limits, so we're okay
    dummy_response.headers["Content-Length"] = "garbage"

    assert isinstance(ch.read(), str) is True

    dummy_response.headers["Content-Length"] = "None"
    # Our content is still within the limits, so we're okay
    assert isinstance(ch.read(), str) is True

    # Handle cases where the content length is exactly at our limit
    dummy_response.text = "a" * ch.max_buffer_size
    # This is acceptable
    assert isinstance(ch.read(), str) is True

    # If we are over our limit though..
    dummy_response.text = "b" * (ch.max_buffer_size + 1)
    assert ch.read() is None

    # Test an invalid return code
    dummy_response.status_code = 400
    assert ch.read() is None
    ch.max_error_buffer_size = 0
    assert ch.read() is None

    # Test that a 3xx redirect is rejected when redirect=no is set; a
    # status-code range guard (300-399) catches what raise_for_status() misses.
    class RedirectResponse:
        """Simulates a 301 response returned when allow_redirects=False."""

        status_code = requests.codes.moved_permanently
        headers: ClassVar[dict[str, str]] = {}
        text = ""

        def raise_for_status(self):
            return

        def __enter__(self):
            return self

        def __exit__(self, *args, **kwargs):
            return

    mock_post.return_value = RedirectResponse()
    results = ConfigHTTP.parse_url("http://localhost/?redirect=no")
    assert isinstance(results, dict)
    ch_no_redir = ConfigHTTP(**results)
    assert ch_no_redir.redirects is False
    # read() must return None -- returning redirect HTML as config is wrong
    assert ch_no_redir.read() is None
    # Restore for downstream tests
    mock_post.return_value = dummy_response

    # Exception handling
    for exception in REQUEST_EXCEPTIONS:
        mock_post.side_effect = exception
        assert ch.read() is None

    # Restore buffer size count
    ch.max_buffer_size = max_buffer_size


@mock.patch("requests.Session.post")
def test_config_http_streaming(mock_post):
    """A response is read in pieces and dropped once it is too large."""

    class StreamResponse:
        """A response whose size is not known up front."""

        status_code = requests.codes.ok
        headers: ClassVar[dict[str, str]] = {"Content-Type": "text/plain"}
        encoding = "utf-8"

        def __init__(self, chunks):
            self.chunks = chunks
            self.read = 0

        def iter_content(self, chunk_size=1, **kwargs):
            for chunk in self.chunks:
                self.read += len(chunk)
                yield chunk

        def close(self):
            return

        def raise_for_status(self):
            return

        def __enter__(self):
            return self

        def __exit__(self, *args, **kwargs):
            return

    chunk = b"json://localhost\n" * 512

    def endless():
        # No Content-Length and no end; like a chunked or compressed reply
        while True:
            yield chunk

    ch = ConfigHTTP(**ConfigHTTP.parse_url("http://localhost/"))

    response = StreamResponse(endless())
    mock_post.return_value = response
    assert ch.read() is None
    # Reading stopped just past the limit
    assert ch.max_buffer_size < response.read
    assert response.read <= ch.max_buffer_size + len(chunk)

    # Content within the limit is decoded with the character set given
    mock_post.return_value = StreamResponse(["café".encode("latin-1")])
    mock_post.return_value.encoding = "latin-1"
    assert ch.read() == "café"

    # An unknown character set falls back to UTF-8
    mock_post.return_value = StreamResponse(["café".encode()])
    mock_post.return_value.encoding = "not-a-charset"
    assert ch.read() == "café"

    # So does one Python knows but can not read text with
    for encoding in ("idna", "undefined"):
        mock_post.return_value = StreamResponse(["café".encode()])
        mock_post.return_value.encoding = encoding
        assert ch.read() == "café"

    # No character set at all is read as UTF-8
    mock_post.return_value = StreamResponse(["café".encode()])
    mock_post.return_value.encoding = None
    assert ch.read() == "café"

    # A limit of zero means there is no limit
    ch.max_buffer_size = 0
    mock_post.return_value = StreamResponse([b"a" * 300000])
    assert ch.read() == "a" * 300000


def test_config_http_follows_download_rules():
    """Web configuration, included or not, follows the asset's URL rules."""
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            hits.append(self.path)
            body = b"json://localhost"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/apprise.txt"

    def config(asset):
        return ConfigHTTP(**ConfigHTTP.parse_url(url), asset=asset)

    try:
        # Lists that allow loopback let the read through
        assert config(AppriseAsset(allow_url="*")).read() is not None
        assert len(hits) == 1

        # A rejected address, or "internal", stops the read before it starts
        assert config(AppriseAsset(reject_url="127.0.*")).read() is None
        assert config(AppriseAsset(reject_url="internal")).read() is None
        assert len(hits) == 1

        # An include line follows the same rules
        for asset, expected in (
            (AppriseAsset(allow_url="*"), 1),
            (AppriseAsset(reject_url="127.0.*"), 0),
        ):
            ac = AppriseConfig(asset=asset, recursion=1)
            assert ac.add_config(f"include {url}", format="text")
            assert len(ac.services()) == expected

        assert len(hits) == 2

    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize(
    "url, reject",
    [
        # Refused by the address as written
        ("https://evil.com/apprise.txt", "evil.com"),
        # Refused once its host resolves to a private address
        ("http://localhost:9/apprise.txt", "internal"),
    ],
)
def test_config_http_refusal_is_logged(url, reject):
    """A read the address rules refuse says so in the log."""
    ch = ConfigHTTP(
        **ConfigHTTP.parse_url(url),
        asset=AppriseAsset(reject_url=reject),
    )

    # Remove the global test-suite log suppression for this check
    logging.disable(logging.NOTSET)
    try:
        with LogCapture(level=logging.ERROR) as stream:
            assert ch.read() is None
            logs = stream.getvalue()

    finally:
        # Restore log suppression for the remainder of the test suite
        logging.disable(logging.CRITICAL)

    assert "refused by the download address rules" in logs
    assert "Connection error" not in logs


@pytest.mark.parametrize("allow_url", [None, "*"])
def test_config_http_trickle(allow_url):
    """A server that trickles its configuration in is cut off in time.

    - Without download rules (Requests' own session)
    - With download rules (the session that checks every address)
    """
    stop = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()

            # One byte at a time, never long enough apart to trip the
            # read timeout
            with contextlib.suppress(OSError):
                while not stop.is_set():
                    self.wfile.write(b"x")
                    self.wfile.flush()
                    time.sleep(0.1)

        def log_message(self, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        ch = ConfigHTTP(
            **ConfigHTTP.parse_url(
                f"http://127.0.0.1:{server.server_port}/apprise.txt"
            ),
            asset=AppriseAsset(service_timeout=0.5, allow_url=allow_url),
        )

        started = time.monotonic()
        assert ch.read() is None

        # Without the limit this would never end; allow a slow machine
        assert time.monotonic() - started < 5.0

    finally:
        stop.set()
        server.shutdown()
        thread.join()
        server.server_close()


@mock.patch("requests.Session.post")
def test_config_http_time_limit(mock_post):
    """The read time limit applies to slow and late replies, and 0 turns it
    off."""

    class SlowResponse:
        """A reply whose body arrives after the time limit."""

        status_code = requests.codes.ok
        headers: ClassVar[dict[str, str]] = {"Content-Type": "text/plain"}
        encoding = "utf-8"

        def iter_content(self, chunk_size=1, **kwargs):
            # Ten times the limit, so the watchdog fires part way through
            # even on a slow machine
            time.sleep(1.0)
            yield b"json://localhost"

        def close(self):
            return

        def raise_for_status(self):
            return

        def __enter__(self):
            return self

        def __exit__(self, *args, **kwargs):
            return

    def config(service_timeout):
        return ConfigHTTP(
            **ConfigHTTP.parse_url("http://localhost/apprise.txt"),
            asset=AppriseAsset(service_timeout=service_timeout),
        )

    # This reply has no connection to cut off, but the read still fails
    mock_post.return_value = SlowResponse()
    assert config(0.1).read() is None

    # 0 turns the limit off
    assert config(0).read() == "json://localhost"

    # A reply that arrives just after time ran out is not used
    def late(*args, **kwargs):
        time.sleep(1.0)
        return SlowResponse()

    mock_post.side_effect = late
    assert config(0.1).read() is None


@mock.patch("requests.Session.post")
def test_config_http_needs_its_time_limit(mock_post):
    """A read is not made when no thread can keep its time limit."""
    ch = ConfigHTTP(**ConfigHTTP.parse_url("http://localhost/apprise.txt"))

    with mock.patch.object(
        http_utils._WATCHDOG,
        "watch",
        side_effect=AppriseWatchdogUnavailable("no thread"),
    ):
        assert ch.read() is None

    # Nothing was sent
    assert mock_post.call_count == 0
