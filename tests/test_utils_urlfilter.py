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

import socket
import time
from unittest import mock

import pytest

from apprise.exception import AppriseImproperlyConfigured
from apprise.utils.urlfilter import (
    _MAX_HOST_LENGTH,
    _MAX_URL_LENGTH,
    _MAX_WILDCARDS_PER_RULE,
    AppriseURLFilter,
    _resolve_addresses,
    _TooManyWildcardsError,
    _URLRule,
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


def test_refusal_names_the_rule():
    """refusal() says which rule refused a URL, and None when it is allowed."""
    af = AppriseURLFilter("example.com", "blocked.example internal")
    assert af.refusal("not a url") == "invalid"
    assert af.refusal("http://blocked.example/x", resolve=False) == "deny"
    assert af.refusal("http://other.example/x", resolve=False) == "allow"
    assert af.refusal("http://example.com/x", resolve=False) is None

    # Looked up, a local address and a host with no address are told apart
    private = [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.20", 0))
    ]
    with mock.patch("socket.getaddrinfo", return_value=private):
        assert af.refusal("http://example.com/x") == "internal"

    with mock.patch(
        "socket.getaddrinfo", side_effect=socket.gaierror("name not known")
    ):
        assert af.refusal("http://example.com/x") == "unresolved"


def test_internal_token_fails_closed_on_resolution_timeout():
    """A resolver timeout is treated as blocked."""
    af = AppriseURLFilter("*", "internal")
    with mock.patch(
        "apprise.utils.urlfilter._HTTP_RESOLVER.resolve",
        side_effect=socket.gaierror("timed out"),
    ):
        assert not af.is_allowed("http://slow-dns.example/x")


def test_dns_resolution_failure_is_closed():
    """A failed shared resolver cannot make a host appear public."""

    with mock.patch(
        "apprise.utils.urlfilter._HTTP_RESOLVER.resolve",
        side_effect=RuntimeError("resolver unavailable"),
    ):
        assert _resolve_addresses("busy.example") is None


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


def test_url_rule_rejects_non_string_value():
    """A URL rule safely rejects values outside normal filter input."""

    assert not _URLRule("https://example.com").match(None)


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
    _resolve_addresses() resolution failure handling.
    """

    assert _resolve_addresses("a" * 300) is None
    assert _resolve_addresses("xn--" + "a" * 70) is None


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
    pattern = "*" + ("a*" * (_MAX_WILDCARDS_PER_RULE + 1))
    with pytest.raises(_TooManyWildcardsError):
        AppriseURLFilter("", pattern)


def test_wildcard_count_at_the_cap_still_compiles_and_matches():
    """The cap does not reject legitimate patterns at or under the limit."""

    # Exactly _MAX_WILDCARDS_PER_RULE wildcards, not one more.
    pattern = "a*" * _MAX_WILDCARDS_PER_RULE
    af = AppriseURLFilter(pattern, "")
    assert af.is_allowed("http://" + "a" * 20 + "/")


def test_excessive_wildcard_pattern_stays_fast():
    """Allowed wildcard patterns match in bounded time."""
    pattern = "*" + ("a*" * (_MAX_WILDCARDS_PER_RULE - 1)) + "b"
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
    overlong = "http://example.com/" + ("a" * _MAX_URL_LENGTH)
    assert not af.is_allowed(overlong)


def test_overlong_host_is_rejected_before_matching():
    """A host past the length ceiling is denied, even in a short URL."""

    af = AppriseURLFilter("*", "")
    overlong_host = "http://" + ("a" * (_MAX_HOST_LENGTH + 1)) + "/x"
    assert not af.is_allowed(overlong_host)

    # Keep the post-parse guard covered independently of parser limits.
    with mock.patch(
        "apprise.utils.urlfilter.parse_url",
        return_value={"host": "a" * (_MAX_HOST_LENGTH + 1)},
    ):
        assert not af.is_allowed("http://example.com/x")
