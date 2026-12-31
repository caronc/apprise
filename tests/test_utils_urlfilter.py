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

from http.server import BaseHTTPRequestHandler, HTTPServer
import logging
import pickle
import socket
import threading
import time
from unittest import mock

import pytest
import requests

from apprise import AppriseAsset
from apprise.exception import AppriseImproperlyConfigured
from apprise.logger import LogCapture
from apprise.utils.http import HTTPPolicySession
from apprise.utils.urlfilter import (
    MAX_HOST_LENGTH,
    MAX_URL_LENGTH,
    MAX_WILDCARDS_PER_RULE,
    AppriseURLFilter,
    resolve_addresses,
)


def test_apprise_url_filter():
    """
    Test the apprise url filter
    """
    # empty allow and deny lists
    af = AppriseURLFilter("", "")

    # Test garbage entries
    assert not af.is_allowed("$")
    assert not af.is_allowed(b"13")
    assert not af.is_allowed("Mālō e Lelei")
    assert not af.is_allowed("")
    assert not af.is_allowed(None)
    assert not af.is_allowed(True)
    assert not af.is_allowed(42)

    # These ar blocked too since we have no allow list
    assert not af.is_allowed("http://localhost")
    assert not af.is_allowed("http://localhost")

    #
    # We have a wildcard for accept all in our allow list
    #
    af = AppriseURLFilter("*", "")

    # We still block junk
    assert not af.is_allowed("$")
    assert not af.is_allowed(b"13")
    assert not af.is_allowed("Mālō e Lelei")
    assert not af.is_allowed("")
    assert not af.is_allowed(None)
    assert not af.is_allowed(True)
    assert not af.is_allowed(42)

    # We however allow localhost now (caught with *)
    assert af.is_allowed("http://localhost")
    assert af.is_allowed("http://localhost/resources")
    assert af.is_allowed("http://localhost/images")

    #
    # Allow list accepts all, except we want to explicitely block https://localhost/resources
    #
    af = AppriseURLFilter("*", "https://localhost/resources")

    # We still block junk
    assert not af.is_allowed("$")
    assert not af.is_allowed(b"13")
    assert not af.is_allowed("Mālō e Lelei")
    assert not af.is_allowed("")
    assert not af.is_allowed(None)
    assert not af.is_allowed(True)
    assert not af.is_allowed(42)

    # Takeaway is https:// was blocked to resources, but not http:// request
    # because it was explicitly identify as so:
    assert af.is_allowed("http://localhost")
    assert af.is_allowed("http://localhost/resources")
    assert af.is_allowed("http://localhost/resources/sub/path/")
    assert not af.is_allowed("https://localhost/resources")
    assert not af.is_allowed("https://localhost/resources?view=1")
    assert not af.is_allowed("https://localhost/resources/sub/path/")
    assert af.is_allowed("http://localhost/images")

    #
    # Allow list accepts all, except we want to explicitely block both
    #   https://localhost/resources and http://localhost/resources
    #
    af = AppriseURLFilter("*", "localhost/resources")

    # We still block junk
    assert not af.is_allowed("$")
    assert not af.is_allowed(b"13")
    assert not af.is_allowed("Mālō e Lelei")
    assert not af.is_allowed("")
    assert not af.is_allowed(None)
    assert not af.is_allowed(True)
    assert not af.is_allowed(42)

    # Takeaway is https:// was blocked to resources, but not http:// request
    # because it was explicitly identify as so:
    assert af.is_allowed("http://localhost")
    assert not af.is_allowed("http://localhost/resources")
    assert not af.is_allowed("http://localhost/resources/sub/path")
    assert not af.is_allowed("https://localhost/resources")
    assert not af.is_allowed("https://localhost/resources/sub/path/")
    assert af.is_allowed("http://localhost/images")

    #
    # A more restrictive allow/block list
    #   https://localhost/resources and http://localhost/resources
    #
    af = AppriseURLFilter(
        "https://localhost, http://myserver.*", "localhost/resources"
    )

    # We still block junk
    assert not af.is_allowed("$")
    assert not af.is_allowed(b"13")
    assert not af.is_allowed("Mālō e Lelei")
    assert not af.is_allowed("")
    assert not af.is_allowed(None)
    assert not af.is_allowed(True)
    assert not af.is_allowed(42)

    # Explicitly only allows https
    assert not af.is_allowed("http://localhost")
    assert af.is_allowed("https://localhost")
    assert not af.is_allowed("https://localhost:8000")
    assert af.is_allowed("https://localhost/images")
    assert not af.is_allowed("https://localhost/resources")
    assert not af.is_allowed("https://localhost/resources/sub/path/")
    assert not af.is_allowed("http://localhost/resources")
    assert not af.is_allowed("http://localhost/resources/sub/path")
    assert not af.is_allowed("http://not-in-list")

    # An explicitly allowed hostname stops the below from working
    assert not af.is_allowed("localhost")

    #
    # Testing of hostnames only and ports
    #
    af = AppriseURLFilter("localhost, myserver:3000", "localhost/resources")

    # We still block junk
    assert not af.is_allowed("$")
    assert not af.is_allowed(b"13")
    assert not af.is_allowed("Mālō e Lelei")
    assert not af.is_allowed("")
    assert not af.is_allowed(None)
    assert not af.is_allowed(True)
    assert not af.is_allowed(42)

    # all forms of localhost is allowed (provided there is no port)
    assert af.is_allowed("http://localhost")
    assert af.is_allowed("https://localhost")
    assert not af.is_allowed("https://localhost:8000")
    assert not af.is_allowed("https://localhost:80")
    assert not af.is_allowed("https://localhost:443")
    assert af.is_allowed("https://localhost/images")
    assert not af.is_allowed("https://localhost/resources")
    assert not af.is_allowed("https://localhost/resources/sub/path")
    assert not af.is_allowed("http://localhost/resources")
    assert af.is_allowed("http://localhost/resourcesssssssss")
    assert not af.is_allowed("http://localhost/resources/sub/path/")
    assert not af.is_allowed("http://not-in-list")

    # myserver is only allowed if port is provided
    assert not af.is_allowed("http://myserver")
    assert not af.is_allowed("https://myserver")
    assert af.is_allowed("http://myserver:3000")
    assert af.is_allowed("https://myserver:3000")

    # Open range of hosts allows these to be accepted:
    assert af.is_allowed("localhost")
    assert af.is_allowed("myserver:3000")
    assert af.is_allowed("https://myserver:3000")
    assert af.is_allowed("http://myserver:3000")

    #
    # Testing of hostnames only and ports but via URLs (explicit http://)
    # Also tests path ending with `/` (slash)
    #
    af = AppriseURLFilter(
        "http://localhost, http://myserver:3000",
        "http://localhost/resources/",
    )

    # We still block junk
    assert not af.is_allowed("$")
    assert not af.is_allowed(b"13")
    assert not af.is_allowed("Mālō e Lelei")
    assert not af.is_allowed("")
    assert not af.is_allowed(None)
    assert not af.is_allowed(True)
    assert not af.is_allowed(42)

    # http://localhost acceptance only
    assert af.is_allowed("http://localhost")
    assert not af.is_allowed("https://localhost")
    assert not af.is_allowed("http://localhost:8000")
    assert not af.is_allowed("http://localhost:80")
    assert af.is_allowed("http://localhost/images")
    assert not af.is_allowed("https://localhost/images")
    assert not af.is_allowed("https://localhost/resources")
    assert not af.is_allowed("https://localhost/resources/sub/path")
    assert not af.is_allowed("http://localhost/resources")
    assert not af.is_allowed("http://not-in-list")

    # myserver is only allowed if port is provided and http://
    assert not af.is_allowed("http://myserver")
    assert not af.is_allowed("https://myserver")
    assert af.is_allowed("http://myserver:3000")
    assert not af.is_allowed("https://myserver:3000")
    assert af.is_allowed("http://myserver:3000/path/")

    # An explicit http:// rule does not allow the open range of hosts
    assert not af.is_allowed("localhost")
    assert not af.is_allowed("myserver:3000")
    assert not af.is_allowed("https://myserver:3000")

    #
    # Testing of hostnames only and ports but via URLs (explicit https://)
    # Also tests path ending with `/` (slash)
    #
    af = AppriseURLFilter(
        "https://localhost, https://myserver:3000",
        "https://localhost/resources/",
    )

    # We still block junk
    assert not af.is_allowed("$")
    assert not af.is_allowed(b"13")
    assert not af.is_allowed("Mālō e Lelei")
    assert not af.is_allowed("")
    assert not af.is_allowed(None)
    assert not af.is_allowed(True)
    assert not af.is_allowed(42)

    # http://localhost acceptance only
    assert af.is_allowed("https://localhost")
    assert not af.is_allowed("http://localhost")
    assert not af.is_allowed("localhost")
    assert not af.is_allowed("https://localhost:8000")
    assert not af.is_allowed("https://localhost:80")
    assert af.is_allowed("https://localhost/images")
    assert not af.is_allowed("http://localhost/images")
    assert not af.is_allowed("http://localhost/resources")
    assert not af.is_allowed("http://localhost/resources/sub/path")
    assert not af.is_allowed("https://localhost/resources")
    assert not af.is_allowed("https://not-in-list")

    # myserver is only allowed if port is provided and http://
    assert not af.is_allowed("https://myserver")
    assert not af.is_allowed("http://myserver")
    assert not af.is_allowed("myserver")
    assert af.is_allowed("https://myserver:3000")
    assert not af.is_allowed("http://myserver:3000")
    assert af.is_allowed("https://myserver:3000/path/")

    # An explicit http:// rule does not allow the open range of hosts
    assert not af.is_allowed("localhost")
    assert not af.is_allowed("myserver:3000")
    assert not af.is_allowed("http://myserver:3000")

    #
    # Testing Regular Expressions
    #
    af = AppriseURLFilter(
        "https://localhost/incoming/*/*", "https://localhost/*/*/var"
    )

    # We still block junk
    assert not af.is_allowed("$")
    assert not af.is_allowed(b"13")
    assert not af.is_allowed("Mālō e Lelei")
    assert not af.is_allowed("")
    assert not af.is_allowed(None)
    assert not af.is_allowed(True)
    assert not af.is_allowed(42)

    # Very specific paths are supported now in https://localhost only:
    assert not af.is_allowed("https://localhost")
    assert not af.is_allowed("http://localhost")
    assert not af.is_allowed("https://localhost/incoming")
    assert not af.is_allowed("https://localhost/incoming/dir1")
    assert not af.is_allowed("https://localhost/incoming/dir1/")

    assert af.is_allowed("https://localhost/incoming/dir1/dir2")
    assert af.is_allowed("https://localhost/incoming/dir1/dir2/")
    assert not af.is_allowed("http://localhost/incoming/dir1/dir2")
    assert not af.is_allowed("http://localhost/incoming/dir1/dir2/")

    # our incoming directory we restricted
    assert not af.is_allowed("https://localhost/incoming/dir1/var")
    assert not af.is_allowed("https://localhost/incoming/dir1/var/")
    assert not af.is_allowed("https://localhost/incoming/dir1/var/sub/dir")
    assert not af.is_allowed("https://localhost/incoming/dir1/var/sub")

    # Test the ? out
    af = AppriseURLFilter("localhost?", "")

    # Test garbage entries
    assert not af.is_allowed("$")
    assert not af.is_allowed(b"13")
    assert not af.is_allowed("Mālō e Lelei")
    assert not af.is_allowed("")
    assert not af.is_allowed(None)
    assert not af.is_allowed(True)
    assert not af.is_allowed(42)

    # These are blocked too since we have no allow list
    assert not af.is_allowed("http://localhost")
    assert af.is_allowed("http://localhost1")
    assert af.is_allowed("https://localhost1")
    assert not af.is_allowed("http://localhost%")
    assert not af.is_allowed("http://localhost10")

    # conflicting elements cancel one another
    af = AppriseURLFilter("localhost", "localhost")

    # These are blocked too since we have no allow list
    assert not af.is_allowed("localhost")


def test_internal_token_blocks_literal_addresses():
    """
    The "internal" deny token resolves and IP-classifies the
    destination instead of string-matching it. Literal IP addresses
    need no DNS resolution, so these cases are deterministic and
    network-free.
    """
    af = AppriseURLFilter("*", "internal")

    # Loopback, in a few different spellings/encodings
    assert not af.is_allowed("http://127.0.0.1/x")
    assert not af.is_allowed("http://2130706433/x")  # decimal 127.0.0.1
    assert not af.is_allowed("http://[::1]/x")  # IPv6 loopback
    assert not af.is_allowed("http://[::ffff:127.0.0.1]/x")  # IPv4-mapped

    # RFC1918 private ranges
    assert not af.is_allowed("http://10.0.0.5/x")
    assert not af.is_allowed("http://172.16.0.5/x")
    assert not af.is_allowed("http://192.168.1.1/x")

    # Link-local / cloud metadata, unspecified, multicast, CGN shared space
    assert not af.is_allowed("http://169.254.169.254/x")
    assert not af.is_allowed("http://0.0.0.0/x")
    assert not af.is_allowed("http://224.0.0.1/x")
    assert not af.is_allowed("http://100.64.0.1/x")

    # A real public address is unaffected
    assert af.is_allowed("http://8.8.8.8/x")


def test_internal_token_resolves_hostnames():
    """
    A hostname that resolves to an internal address must be blocked
    the same way a literal internal IP is -- this is the exact
    bypass class (an internal DNS name) that a wildcard host/spelling
    deny list can't catch.
    """
    af = AppriseURLFilter("*", "internal")

    with mock.patch(
        "socket.getaddrinfo",
        return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.97.3", 0))
        ],
    ):
        assert not af.is_allowed("http://ssrf-marker.internal.example/x")

    with mock.patch(
        "socket.getaddrinfo",
        return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", 0))
        ],
    ):
        assert af.is_allowed("http://example.com/x")


def test_internal_token_fails_closed_on_unresolvable_host():
    """
    A host that can't be resolved at all can't be proven safe, so it
    must be treated as blocked rather than allowed.
    """
    af = AppriseURLFilter("*", "internal")

    with mock.patch(
        "socket.getaddrinfo", side_effect=socket.gaierror("name not known")
    ):
        assert not af.is_allowed("http://this-does-not-resolve.invalid/x")


def test_is_allowed_logs_the_reason():
    """is_allowed() answers True or False and logs why a URL was refused."""
    af = AppriseURLFilter("example.com", "blocked.example internal")
    private = [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.20", 0))
    ]

    # Remove the global test-suite log suppression for this check
    logging.disable(logging.NOTSET)
    try:
        with LogCapture(level=logging.DEBUG) as stream:
            assert af.is_allowed("not a url") is False
            assert (
                af.is_allowed("http://blocked.example/x", resolve=False)
                is False
            )
            assert (
                af.is_allowed("http://other.example/x", resolve=False) is False
            )

            # Looked up, a local address and a host with no address are
            # both refused
            with mock.patch("socket.getaddrinfo", return_value=private):
                assert af.is_allowed("http://example.com/x") is False

            with mock.patch(
                "socket.getaddrinfo",
                side_effect=socket.gaierror("name not known"),
            ):
                assert af.is_allowed("http://example.com/x") is False

            logs = stream.getvalue()

    finally:
        # Restore log suppression for the remainder of the test suite
        logging.disable(logging.CRITICAL)

    for reason in (
        "not a valid web address",
        "matches the reject list",
        "not on the allow list",
        "on the local network",
        "has no address",
    ):
        assert reason in logs, reason

    assert af.is_allowed("http://example.com/x", resolve=False) is True


def test_rules_may_be_a_list():
    """Rules can be one separated string or a list, read the same way.

    - The asset turns a list into a tuple so the rules are shared
    - A list entry that is not text is refused
    """
    af = AppriseURLFilter(["Example.com", " https://other.example/a "], [])
    assert len(af.allow_rules) == 2
    assert af.is_allowed("http://example.com/x", resolve=False)
    assert af.is_allowed("https://other.example/a/b", resolve=False)
    assert not af.is_allowed("http://third.example/", resolve=False)

    asset = AppriseAsset(allow_url=["example.com"], reject_url=("bad.com",))
    assert (
        asset.url_filter
        is AppriseAsset(
            allow_url=("example.com",), reject_url=["bad.com"]
        ).url_filter
    )
    assert asset.is_accepted_url("http://example.com/x")

    with pytest.raises(AppriseImproperlyConfigured):
        AppriseAsset(allow_url=[42])


def test_internal_token_fails_closed_on_resolution_timeout():
    """A resolver timeout is treated as blocked."""
    af = AppriseURLFilter("*", "internal")
    with mock.patch(
        "apprise.utils.urlfilter.HTTP_RESOLVER.resolve",
        side_effect=socket.gaierror("timed out"),
    ):
        assert not af.is_allowed("http://slow-dns.example/x")


def test_dns_resolution_failure_is_closed():
    """A failed shared resolver cannot make a host appear public."""

    with mock.patch(
        "apprise.utils.urlfilter.HTTP_RESOLVER.resolve",
        side_effect=RuntimeError("resolver unavailable"),
    ):
        assert resolve_addresses("busy.example") is None


def test_internal_token_skips_unparseable_resolved_records():
    """
    A malformed/unexpected address record from the resolver is
    skipped rather than crashing the whole lookup; the destination is
    still correctly classified using any remaining valid records.
    """
    af = AppriseURLFilter("*", "internal")

    with mock.patch(
        "socket.getaddrinfo",
        return_value=[
            # Malformed entry: not a parseable IP literal
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("not-an-ip", 0)),
            # Valid public address
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 0)),
        ],
    ):
        assert af.is_allowed("http://mixed-records.example/x")

    with mock.patch(
        "socket.getaddrinfo",
        return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("not-an-ip", 0)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.1", 0)),
        ],
    ):
        assert not af.is_allowed("http://mixed-records-internal.example/x")


def test_internal_token_in_allow_list_is_a_noop():
    """
    "internal" positive match handling.
    """
    af = AppriseURLFilter("internal", "")
    assert not af.is_allowed("http://8.8.8.8/x")
    assert not af.is_allowed("http://example.com/x")


def test_malformed_url_does_not_raise():
    """
    handling of malformed urls.
    """
    af = AppriseURLFilter("*", "127.0.* localhost* internal")

    # Unbalanced IPv6 bracket: apprise's parse_url() raises here.
    assert not af.is_allowed("http://[/x")
    assert not af.is_allowed("http://[::1/x")


def test_query_rules_match_candidate_queries():
    """Configured query patterns participate in URL matching."""
    af = AppriseURLFilter(
        "https://example.com/path?view=*",
        "https://example.com/path?token=*",
    )

    assert not af.is_allowed("https://example.com/path?token=secret")
    assert af.is_allowed("https://example.com/path?view=summary")
    assert af.is_allowed("https://example.com/path?view=")
    assert not af.is_allowed("https://example.com/path?other=value")

    encoded = AppriseURLFilter(
        "*",
        "https://example.com/path?token=secret",
    )
    assert not encoded.is_allowed("https://example.com/path?token=%73ecret")

    single = AppriseURLFilter(
        "https://example.com/path?id=?",
        "",
    )
    assert single.is_allowed("https://example.com/path?id=a")
    assert not single.is_allowed("https://example.com/path?id=ab")


def test_query_wildcards_accept_query_punctuation():
    """A query wildcard may span URL values containing separators."""
    af = AppriseURLFilter(
        "https://example.com/path?next=*",
        "",
    )

    assert af.is_allowed("https://example.com/path?next=/one/two&mode=full")


def test_path_rules_use_canonical_paths():
    """Encoded names, separators, and dot segments cannot bypass rules."""
    deny_admin = AppriseURLFilter("*", "https://example.com/admin")
    assert not deny_admin.is_allowed("https://example.com/a%64min")
    assert not deny_admin.is_allowed("https://example.com/../admin")
    assert not deny_admin.is_allowed("https://example.com/x/../admin")
    assert not deny_admin.is_allowed("https://example.com/x%2f..%2fadmin")
    assert not deny_admin.is_allowed("https://example.com/x\\..\\admin")

    allow_public = AppriseURLFilter("https://example.com/public", "")
    assert not allow_public.is_allowed(
        "https://example.com/public/%2e%2e/admin"
    )
    assert allow_public.is_allowed("https://example.com/public/./images")


def test_ambiguous_url_encoding_fails_closed():
    """Malformed, nested, invalid UTF-8, and control escapes are denied."""
    af = AppriseURLFilter("*", "")

    assert not af.is_allowed("https://example.com/bad%escape")
    assert not af.is_allowed("https://example.com/%252e%252e/admin")
    assert not af.is_allowed("https://example.com/%ff")
    assert not af.is_allowed("https://example.com/path?value=%00")


def test_unsafe_configured_rule_is_rejected():
    """Ambiguous administrator URL rules fail during configuration."""

    with pytest.raises(AppriseImproperlyConfigured):
        AppriseURLFilter("https://example.com/%252e", "")

    # A broken IPv6 address in either list
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseURLFilter("http://[::1", "")

    with pytest.raises(AppriseImproperlyConfigured):
        AppriseURLFilter("", "https://[::1/path")


@pytest.mark.parametrize(
    "rule",
    [
        # Ports that are not a number from 1 to 65535
        "https://example.com:not-a-port/private",
        "example.com:not-a-port",
        "example.com:",
        "example.com:0",
        "example.com:65536",
        "example.com:00000",
        "example.com:065536",
        # A port far too long to be one
        "example.com:" + "9" * 5000,
        # Digits that are not 0 to 9
        "example.com:²",
        # Ports and addresses are compared without leading zeros
        "example.com:0*",
        "example.com:080*",
        "127.00.*",
        "010.*.*.*",
        # No host at all
        "https://",
        "https:///private",
        # A user name, which addresses are never compared with
        "https://user@example.com/private",
        "user:pass@example.com",
        # Full URL rules compare ports exactly, so a pattern never matches
        "https://example.com:80*/",
    ],
)
def test_rule_that_can_never_match_is_refused(rule):
    """A rule that could never match stops configuration in either list."""
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseURLFilter(rule, "")

    with pytest.raises(AppriseImproperlyConfigured):
        AppriseURLFilter("", rule)


def test_rule_ports_may_use_wildcards():
    """A host rule's port may be a number in range, or use * or ?."""
    af = AppriseURLFilter(
        "example.com:80*, example.org:844?, example.net:65535", ""
    )
    assert af.is_allowed("https://example.com:8080/", resolve=False)
    assert af.is_allowed("https://example.org:8443/", resolve=False)
    assert af.is_allowed("http://example.net:65535/", resolve=False)
    assert not af.is_allowed("https://example.com:9090/", resolve=False)

    # Wildcard hosts with numbers in them still load
    af = AppriseURLFilter("10.?.0.1, 007.example.*", "")
    assert af.is_allowed("http://10.1.0.1/", resolve=False)
    assert af.is_allowed("http://007.example.com/", resolve=False)


@pytest.mark.parametrize(
    "rule, url",
    [
        # A port written with leading zeros
        ("example.com:080", "http://example.com:80/"),
        (
            "https://example.com:0443/private",
            "https://example.com:443/private",
        ),
        # An IPv4 address written as one number
        ("2130706433", "http://127.0.0.1/"),
        # An IPv6 address written out in full
        ("[0:0:0:0:0:0:0:1]", "http://[::1]/"),
        ("[0:0:0:0:0:0:0:1]:8080", "http://[::1]:8080/"),
    ],
)
def test_reject_rule_matches_other_spellings(rule, url):
    """A reject rule refuses an address however either one is spelled."""
    assert not AppriseURLFilter("*", rule).is_allowed(url, resolve=False)


def test_unresolvable_host_does_not_raise():
    """
    A hostname whose IDNA encoding is invalid or too long raises
    UnicodeError from socket.getaddrinfo(); verify we handle this.
    """
    af = AppriseURLFilter("*", "internal")

    # 300 raw characters is long enough to fail IDNA encoding
    # regardless of whether it also happens to get rejected earlier
    # by apprise's own URL parsing.
    assert not af.is_allowed("http://" + "a" * 300 + "/x")


def test_resolve_addresses_never_raises_on_bad_host():
    """
    resolve_addresses() resolution failure handling.
    """

    assert resolve_addresses("a" * 300) is None
    assert resolve_addresses("xn--" + "a" * 70) is None


def test_empty_parsed_host_is_blocked_not_crashed():
    """
    handling of unparsable hosts
    """
    af = AppriseURLFilter("*", "internal")

    for host_value in ("", None):
        with mock.patch(
            "apprise.utils.urlfilter.parse_url",
            return_value={"host": host_value},
        ):
            assert not af.is_allowed("http://whatever/x")


def test_parse_url_value_error_is_blocked_not_crashed():
    """Malformed URLs are blocked when Apprise cannot parse them."""
    af = AppriseURLFilter("*", "internal")

    with mock.patch(
        "apprise.utils.urlfilter.parse_url", side_effect=ValueError
    ):
        assert not af.is_allowed("http://whatever/x")


def test_excessive_wildcards_are_rejected_at_compile_time():
    """A pattern past the wildcard cap rejects invalid configuration."""

    # One more wildcard than the cap allows.
    pattern = "*" + ("a*" * (MAX_WILDCARDS_PER_RULE + 1))
    with pytest.raises(AppriseImproperlyConfigured):
        AppriseURLFilter("", pattern)


def test_wildcard_count_at_the_cap_still_compiles_and_matches():
    """The cap does not reject legitimate patterns at or under the limit."""

    # Exactly MAX_WILDCARDS_PER_RULE wildcards, not one more.
    pattern = "a*" * MAX_WILDCARDS_PER_RULE
    af = AppriseURLFilter(pattern, "")
    assert af.is_allowed("http://" + "a" * 20 + "/")


def test_excessive_wildcard_pattern_stays_fast():
    """Allowed wildcard patterns match in bounded time."""
    pattern = "*" + ("a*" * (MAX_WILDCARDS_PER_RULE - 1)) + "b"
    af = AppriseURLFilter("", pattern)
    hostile = "http://" + "a" * 253 + "/"

    start = time.perf_counter()
    result = af.is_allowed(hostile)
    elapsed = time.perf_counter() - start

    assert not result
    assert elapsed < 1.0, (
        "Matching took too long; wildcard backtracking may be unbounded again"
    )


def test_path_prefix_matching_stays_fast():
    """Many path boundaries do not cause repeated glob evaluation."""
    af = AppriseURLFilter("https://example.com/a*a*a*a*a*a*a*b", "")
    hostile = "https://example.com/" + ("a/" * 1500)

    start = time.perf_counter()
    result = af.is_allowed(hostile)
    elapsed = time.perf_counter() - start

    assert not result
    assert elapsed < 1.0


def test_overlong_url_is_rejected_before_matching():
    """A URL past the length ceiling is denied without ever being parsed."""

    af = AppriseURLFilter("*", "")
    overlong = "http://example.com/" + ("a" * MAX_URL_LENGTH)
    assert not af.is_allowed(overlong)


def test_overlong_host_is_rejected_before_matching():
    """A host past the length ceiling is denied, even in a short URL."""

    af = AppriseURLFilter("*", "")
    overlong_host = "http://" + ("a" * (MAX_HOST_LENGTH + 1)) + "/x"
    assert not af.is_allowed(overlong_host)

    # Keep the post-parse guard covered independently of parser limits.
    with mock.patch(
        "apprise.utils.urlfilter.parse_url",
        return_value={"host": "a" * (MAX_HOST_LENGTH + 1)},
    ):
        assert not af.is_allowed("http://example.com/x")


def test_rule_ports_name_a_host():
    """Hosts and ports are compared exactly as written, in either list.

    - A rule naming no port covers only an address that writes none
    - A rule naming a port covers only an address that writes it
    - A trailing * in the host also covers every port
    - A URL rule with a port refuses only that port's paths
    """
    af = AppriseURLFilter("*", "evil.com https://evil.com/secret")
    for url in ("https://evil.com/a", "https://evil.com/secret/a"):
        assert not af.is_allowed(url, resolve=False), url

    # A port, even the default one, makes another host
    assert af.is_allowed("https://evil.com:443/a", resolve=False)
    assert af.is_allowed("http://evil.com:8080/a", resolve=False)

    # A rule naming a port needs the address to write it
    af = AppriseURLFilter("*", "evil.com:443 https://other.com:443/x")
    assert not af.is_allowed("https://evil.com:443/", resolve=False)
    assert not af.is_allowed("https://other.com:443/x/y", resolve=False)
    assert af.is_allowed("https://evil.com/", resolve=False)
    assert af.is_allowed("https://other.com/x/y", resolve=False)

    # A trailing * covers every port
    af = AppriseURLFilter("*", "evil.com* 127.0.* localhost*")
    for url in (
        "https://evil.com/",
        "https://evil.com:443/",
        "https://evil.com:8443/",
        "http://127.0.0.1:8080/",
        "http://localhost:9000/",
    ):
        assert not af.is_allowed(url, resolve=False), url

    # A path refused on one port only
    af = AppriseURLFilter("*", "example.com:3435/bad/path/")
    assert not af.is_allowed(
        "https://example.com:3435/bad/path/x", resolve=False
    )
    assert af.is_allowed("https://example.com:3435/good/", resolve=False)
    assert af.is_allowed("https://example.com/bad/path/x", resolve=False)

    # The allow list reads ports the same way
    af = AppriseURLFilter("example.com", "")
    assert af.is_allowed("https://example.com/", resolve=False)
    assert not af.is_allowed("https://example.com:443/", resolve=False)
    assert not af.is_allowed("https://example.com:8443/", resolve=False)


def test_deny_rules_ignore_user_info():
    """A username or password in the address does not hide its host."""
    af = AppriseURLFilter("*", "https://evil.com/secret evil.net")
    for url in (
        "https://u@evil.com/secret/a",
        "https://u:p@evil.com/secret/a",
        "https://u:p@EVIL.net./a",
    ):
        assert not af.is_allowed(url, resolve=False), url

    # The same holds for allow rules
    af = AppriseURLFilter("https://good.com/files/", "")
    assert af.is_allowed("https://u@good.com/files/x", resolve=False)


def test_ip_spellings_are_normalized():
    """Another way of writing an address does not get past a rule."""
    af = AppriseURLFilter("*", "127.0.* [::1]")
    for url in (
        "http://2130706433/x",
        "http://0x7f000001/x",
        "http://017700000001/x",
        "http://0x7f.1/x",
        "http://[::ffff:127.0.0.1]/x",
        "http://[0:0:0:0:0:0:0:1]/x",
    ):
        assert not af.is_allowed(url, resolve=False), url

    # Hostnames that only look like numbers are left alone
    af = AppriseURLFilter("*", "0.0.0.0")
    assert af.is_allowed("http://1e100.net/", resolve=False)
    assert af.is_allowed("http://09/", resolve=False)


def test_parser_disagreement_is_refused():
    """An address two parsers read differently is refused."""
    af = AppriseURLFilter("*", "")
    assert not af.is_allowed("http://a@b@evil.com/", resolve=False)


def test_url_filter_can_be_pickled():
    """A filter and its download policy survive pickling."""
    af = pickle.loads(pickle.dumps(AppriseURLFilter("*", "evil.com")))
    assert not af.policy.url_filter("https://evil.com/")
    assert af.policy.url_filter("https://example.com/")


def _leads_to(*addresses):
    """Make every host lead to these addresses."""
    return mock.patch(
        "socket.getaddrinfo",
        return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 0))
            for address in addresses
        ],
    )


@pytest.mark.parametrize(
    ("allow", "url", "allowed"),
    [
        # The address, or a pattern covering it, is named
        ("* 192.168.1.5", "http://192.168.1.5/x", True),
        ("* 192.168.*", "https://192.168.1.5/x", True),
        ("192.168.*", "http://192.168.1.5/x", True),
        ("* 127.0.0.1", "http://2130706433/x", True),
        ("* 192.168.1.5", "http://[::ffff:192.168.1.5]/x", True),
        ("* [fd00::1]", "http://[fd00::1]/x", True),
        # Another address is not
        ("* 192.168.1.5", "http://192.168.1.6/x", False),
        ("* 192.168.*", "http://10.0.0.5/x", False),
        ("* 192.168.*", "http://169.254.169.254/x", False),
        # A port is compared as written; a trailing star covers every port
        ("* 192.168.1.5", "http://192.168.1.5:8080/x", False),
        ("* 192.168.1.5:8080", "http://192.168.1.5:8080/x", True),
        ("* 192.168.1.5:8080", "http://192.168.1.5/x", False),
        ("* 192.168.*", "http://192.168.1.5:8080/x", True),
        # Only an address makes an exception
        ("*", "http://192.168.1.5/x", False),
        ("*.*", "http://192.168.1.5/x", False),
        ("1*", "http://192.168.1.5/x", False),
        ("* http://192.168.1.5/x", "http://192.168.1.5/x", False),
        ("* 192.168.1.5/x", "http://192.168.1.5/x", False),
        # Public addresses still need to be on the allow list
        ("* 192.168.*", "http://8.8.8.8/x", True),
        ("192.168.*", "http://8.8.8.8/x", False),
    ],
)
def test_allow_list_names_local_addresses(allow, url, allowed):
    """A local address named in the allow list passes "internal"."""
    assert AppriseURLFilter(allow, "internal").is_allowed(url) is allowed


def test_local_exceptions_follow_the_real_address():
    """A hostname is judged by where it leads, never by its name."""
    af = AppriseURLFilter("* 192.168.*", "internal")
    with _leads_to("192.168.1.5"):
        assert af.is_allowed("http://camera.lan/x")

    # A name that only looks like a local address
    with _leads_to("10.0.0.5"):
        assert not af.is_allowed("http://192.168.evil.com/x")

    # Every address must be public or named
    with _leads_to("192.168.1.5", "10.0.0.5"):
        assert not af.is_allowed("http://camera.lan/x")

    # Allowing a hostname does not let it lead to the local network
    named = AppriseURLFilter("camera.lan", "internal")
    with _leads_to("192.168.1.5"):
        assert not named.is_allowed("http://camera.lan/x")


@pytest.mark.parametrize(
    ("deny", "url", "allowed"),
    [
        ("192.168.1.1", "http://192.168.1.1/x", False),
        ("192.168.1.1", "http://192.168.1.1:8080/x", False),
        ("192.168.1.1", "http://router.lan/x", False),
        ("192.168.1.1:80", "http://router.lan/x", False),
        ("192.168.1.1:80", "http://router.lan:8080/x", True),
        ("192.168.1.1:80*", "http://router.lan:8080/x", False),
        # A rule with a path refuses that path, and any name for the address
        ("192.168.1.1/admin", "http://192.168.1.1/admin", False),
        ("192.168.1.1/admin", "http://192.168.1.1/x", True),
        ("192.168.1.1/admin", "http://router.lan/admin", False),
        # Rules for other hosts change nothing
        ("192.168.1.2 example.com", "http://router.lan/x", True),
    ],
)
def test_deny_rules_win_over_local_exceptions(deny, url, allowed):
    """A deny rule still refuses a local address the allow list names."""
    af = AppriseURLFilter("* 192.168.*", f"internal {deny}")
    with _leads_to("192.168.1.1"):
        assert af.is_allowed(url) is allowed


def test_local_exceptions_apply_to_downloads():
    """A download connects only to the local addresses that are named."""

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args):
            """Keep the test output quiet."""

    server = HTTPServer(("127.0.0.1", 0), Page)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        for allow, url, allowed in (
            (f"* 127.0.0.1:{port}", f"http://127.0.0.1:{port}/", True),
            (f"* 127.0.0.1:{port}", f"http://camera.lan:{port}/", True),
            ("*", f"http://127.0.0.1:{port}/", False),
            ("* 127.0.0.1:1", f"http://127.0.0.1:{port}/", False),
        ):
            af = pickle.loads(
                pickle.dumps(AppriseURLFilter(allow, "internal"))
            )
            local = [
                (
                    socket.AF_INET,
                    socket.SOCK_STREAM,
                    6,
                    "",
                    ("127.0.0.1", port),
                )
            ]
            with (
                HTTPPolicySession(af.policy) as session,
                mock.patch("socket.getaddrinfo", return_value=local),
            ):
                if allowed:
                    assert session.get(url, timeout=5).text == "ok"
                else:
                    with pytest.raises(requests.exceptions.RequestException):
                        session.get(url, timeout=5)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
