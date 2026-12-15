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

from __future__ import annotations

import ipaddress
import re
from typing import Any, Optional, Union
from urllib.parse import unquote, urlsplit

from ..exception import AppriseImproperlyConfigured
from .http import HTTPPolicy, is_public_ip_address
from .parse import parse_url

# A reserved deny-list token; see the "internal" entry in the
# AppriseURLFilter class docstring below for what it does.
INTERNAL_TOKEN = "internal"

# The bounded resolver used to look up hosts for the "internal" rule
_HTTP_RESOLVER = HTTPPolicy()

# Keep patterns reasonably sized even though matching is bounded
_MAX_WILDCARDS_PER_RULE = 8

# The longest host (with its port) we will try to match
_MAX_HOST_LENGTH = 255

# The longest URL we will try to match; it leaves room for a normal
# hostname, path, and query string
_MAX_URL_LENGTH = 4096

# Finds a % that is not followed by two hex digits (a malformed escape)
_INVALID_PERCENT_ESCAPE = re.compile(r"%(?![0-9a-f]{2})", re.IGNORECASE)

# Finds a %XX escape still left after decoding (an escape that was
# encoded twice)
_ENCODED_PERCENT_ESCAPE = re.compile(r"%[0-9a-f]{2}", re.IGNORECASE)


class _TooManyWildcardsError(AppriseImproperlyConfigured):
    """Raised when a URL filter rule contains too many wildcards."""


class _InvalidURLRuleError(AppriseImproperlyConfigured):
    """Raised when a URL rule cannot be compared safely."""


def _resolve_addresses(
    host: str,
) -> Optional[list[Union[ipaddress.IPv4Address, ipaddress.IPv6Address]]]:
    """Resolve a host into IP objects using Apprise's bounded resolver.

    Failures return ``None`` so callers can deny an unclassified target.
    """
    # A literal IP (optionally bracketed, e.g. "[::1]") needs no lookup.
    literal = (
        host[1:-1] if host.startswith("[") and host.endswith("]") else host
    )
    try:
        # Return the address as-is when the host is already an IP
        return [ipaddress.ip_address(literal)]

    except ValueError:
        # Not a literal address; fall through to DNS resolution below.
        pass

    try:
        # Look the hostname up
        results = _HTTP_RESOLVER.resolve(literal, None)
    except Exception:
        # DNS resolution failed.
        return None

    # One hostname can legitimately have several IPv4 and IPv6 answers.
    addresses = []
    for _family, _type, _proto, _canonname, sockaddr in results:
        try:
            # The address is the first entry of each answer
            addresses.append(ipaddress.ip_address(sockaddr[0]))

        except ValueError:
            # Unexpected address shape; skip rather than fail closed on
            # the whole lookup over one bad record.
            continue

    # No usable answers counts as a failed lookup
    return addresses or None


def _decode_url_component(value: str) -> str:
    """Decode one URL component or reject ambiguous input."""
    # A % that does not start a valid escape can not be decoded safely
    if _INVALID_PERCENT_ESCAPE.search(value):
        raise ValueError("malformed percent escape")

    # Decode the %XX escapes; invalid UTF-8 raises here
    decoded = unquote(value, encoding="utf-8", errors="strict")

    # A remaining escape would require another decode with server-specific
    # behavior, so fail closed rather than risk inconsistent authorization.
    if _ENCODED_PERCENT_ESCAPE.search(decoded):
        raise ValueError("nested percent escape")

    # Control characters (including NUL) are never part of a real URL
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in decoded):
        raise ValueError("control character in URL")

    # The component is safe to compare
    return decoded


def _canonicalize_path(path: str) -> str:
    """Decode and collapse URL path separators and dot segments."""
    # Treat a backslash the same as a forward slash
    decoded = _decode_url_component(path).replace("\\", "/")

    # Remember the path's shape before it is split apart
    trailing_slash = decoded.endswith(("/", "/.", "/.."))
    absolute = decoded.startswith("/")

    # The path segments that remain once dot segments are applied
    segments = []

    for segment in decoded.split("/"):
        # Empty segments and "." do not change the path
        if not segment or segment == ".":
            continue

        # ".." steps back up one level, but never above the root
        if segment == "..":
            if segments:
                segments.pop()
            continue

        # Keep everything else
        segments.append(segment)

    # Put the path back together
    canonical = ("/" if absolute else "") + "/".join(segments)

    # Restore a trailing slash the original path had
    if trailing_slash and canonical not in ("", "/"):
        canonical += "/"

    # Paths are compared without regard to case
    return canonical.lower()


def _glob_match(
    pattern: str,
    value: str,
    host: bool = False,
    prefix: bool = False,
    query: bool = False,
) -> bool:
    """Match ``*`` and ``?`` in predictable O(pattern x value) time."""
    # previous[i] is True when the pattern so far matches the first i
    # characters of the value; an empty pattern matches an empty value
    previous = [False] * (len(value) + 1)
    previous[0] = True

    # Work through the pattern one character at a time
    for token in pattern:
        # The matches after adding this pattern character
        current = [False] * (len(value) + 1)

        if token == "*":
            # Host and query stars may be empty; path stars stay in one
            # segment
            current[0] = previous[0] if host or query else False
            for index, char in enumerate(value, 1):
                if host or query:
                    # A star here may cover any character
                    current[index] = previous[index] or current[index - 1]

                elif char != "/":
                    # A path star never crosses a slash
                    current[index] = previous[index - 1] or current[index - 1]

        elif token == "?":
            for index, char in enumerate(value, 1):
                # A host "?" is one letter, digit, dash or underscore; a
                # path "?" is any character but a slash
                valid = (
                    char.isascii() and (char.isalnum() or char in "-_")
                    if host
                    else query or char != "/"
                )
                current[index] = previous[index - 1] and valid

        else:
            for index, char in enumerate(value, 1):
                # Any other pattern character must match exactly
                current[index] = previous[index - 1] and token == char

        # Move on to the next pattern character
        previous = current

    # The whole value matched
    if previous[-1]:
        return True

    # URL paths may match descendants, but only across a slash boundary.
    return prefix and any(
        matched and value[index] == "/"
        for index, matched in enumerate(previous[:-1])
    )


def _strip_host_dot(value: str) -> str:
    """Drop a hostname's trailing dot, keeping any port."""
    # A host with a port: strip the dot from the host part only
    if value.count(":") == 1:
        host, separator, port = value.rpartition(":")
        return f"{host.rstrip('.')}{separator}{port}"

    # No port (or an IPv6 address); strip the dot from the end
    return value.rstrip(".")


class _HostRule:
    """A deterministic host glob with the same ``match`` interface as regex."""

    def __init__(self, pattern: str) -> None:
        # Store the pattern without a trailing dot
        self.pattern = _strip_host_dot(pattern)

    def match(self, value: str) -> bool:
        # Compare against the lower-cased host without a trailing dot
        return _glob_match(
            self.pattern, _strip_host_dot(value.lower()), host=True
        )


class _URLRule:
    """Match a URL rule by scheme, authority, and path."""

    def __init__(self, token: str, implicit: bool = False) -> None:
        # Split the rule into its URL parts
        parsed = urlsplit(token)

        # A rule written without a scheme matches both http and https
        self.schemes = ("http", "https") if implicit else (parsed.scheme,)

        # Only a rule that names a query string checks the query
        self.has_query = "?" in token.split("#", 1)[0]

        try:
            # Store the path and query in the form they are compared in
            self.path = _canonicalize_path(parsed.path)
            self.query = _decode_url_component(parsed.query).lower()
        except (UnicodeError, ValueError) as exc:
            # A rule that can not be read safely stops configuration
            raise _InvalidURLRuleError(
                f"URL filter rule cannot be normalized safely: {token}"
            ) from exc

        # A missing rule port must not match an explicit candidate port.
        authority = parsed.netloc
        self.host, separator, self.port = authority.rpartition(":")
        if not separator or ":" in self.host:
            # No port, or an IPv6 address
            self.host = authority
            self.port = None

        # Store the host without a trailing dot
        self.host = self.host.rstrip(".")

    def match(self, value: Any) -> bool:
        try:
            # Split the URL and put its path and query in compared form
            candidate = urlsplit(value.lower())
            candidate_path = _canonicalize_path(candidate.path)
            candidate_query = _decode_url_component(candidate.query).lower()
        except (AttributeError, TypeError, UnicodeError, ValueError):
            # Anything that can not be read is not a match
            return False

        # The scheme must be one the rule allows
        if candidate.scheme not in self.schemes:
            return False

        # The host and port part of the URL
        authority = candidate.netloc

        # Split off the port, if there is one
        candidate_host, port_separator, candidate_port = authority.rpartition(
            ":"
        )
        if not port_separator or ":" in candidate_host:
            # No port, or an IPv6 address
            candidate_host = authority
            candidate_port = None

        # Normalize a fully-qualified hostname's optional trailing dot.
        candidate_host = candidate_host.rstrip(".")

        # The port must be the same and the host must match the pattern
        if self.port != candidate_port or not _glob_match(
            self.host,
            candidate_host,
            host=True,
        ):
            return False

        if self.path in ("", "/"):
            # A rule without a path matches every path
            path_matches = True
        elif self.path.endswith("/"):
            # A trailing slash means the path itself and all descendants.
            prefix = self.path.rstrip("/")
            path_matches = _glob_match(
                prefix,
                candidate_path.rstrip("/"),
                prefix=True,
            )
        elif self.path.endswith("*"):
            # A trailing star accepts the path with an optional final slash.
            path_matches = _glob_match(
                self.path,
                candidate_path.rstrip("/"),
            )
        else:
            # Other paths match exactly or at a directory boundary.
            path_matches = _glob_match(
                self.path,
                candidate_path,
                prefix=True,
            )

        # The path did not match
        if not path_matches:
            return False

        # A rule without a query continues to accept any candidate query.
        return not self.has_query or _glob_match(
            self.query,
            candidate_query,
            query=True,
        )


class AppriseURLFilter:
    """Match attachment URLs against parsed allow and deny lists.

    Deny rules take priority. A URL not denied must match an allow rule.

    Each entry in the allow/deny lists can be provided as:
      - A full URL (with http:// or https://)
      - A URL without a scheme (e.g. "localhost/resources")
      - A plain hostname or IP
      - The special token "internal" (see INTERNAL_TOKEN below)

    Wildcards:
      - '*' will match any sequence of characters.
      - '?' will match a single alphanumeric/dash/underscore character.

    URL paths also match their descendants at a directory boundary.
    """

    def __init__(self, allow_list: str, deny_list: str) -> None:
        # Parse once so request-time checks remain small and predictable.
        self.allow_rules = self._parse_list(allow_list)
        self.deny_rules = self._parse_list(deny_list)

        # Download rules for HTTPPolicySession: the URL and every address it
        # resolves to are checked against these same lists
        self.policy = HTTPPolicy(
            url_filter=lambda url: self.is_allowed(url, resolve=False),
            address_filter=self.is_address_allowed,
        )

    def _parse_list(self, list_str: str) -> list[tuple[Any, str]]:
        """Parse comma- or whitespace-separated filter rules.

        Tokens are classified as follows:
          - The reserved "internal" token (resolve + IP-class check).
          - URL tokens with a scheme or path.
          - Host-based tokens: those that do not contain a "/".
        """
        # Rules are separated by commas or whitespace and compared in
        # lower case
        tokens = re.split(r"[\s,]+", list_str.strip().lower())

        # Each rule is stored as (compiled rule, kind)
        rules = []
        for token in tokens:
            # Skip the empty pieces left by extra separators
            if not token:
                continue

            if token == INTERNAL_TOKEN:
                # Resolved/classified at match time; nothing to compile.
                rules.append((None, "internal"))
                continue

            if token.count("*") > _MAX_WILDCARDS_PER_RULE:
                # Invalid administrator policy should stop startup clearly.
                raise _TooManyWildcardsError(
                    "URL filter rules may contain at most"
                    f" {_MAX_WILDCARDS_PER_RULE} wildcards: {token}"
                )

            if token.startswith(("http://", "https://")):
                # Explicit URL tokens retain their selected scheme.
                rules.append((_URLRule(token), "url"))

            elif "/" in token:
                # Implicit URL tokens match HTTP and HTTPS.
                rules.append(
                    (_URLRule("http://" + token, implicit=True), "url")
                )

            else:
                # A hostname, with an optional port
                rules.append((_HostRule(token), "host"))

        return rules

    def _internal_target(self, host: str) -> Optional[str]:
        """Return why a host counts as internal, or ``None`` when it is public.

        - ``"unresolved"``: it has no address, so it is refused to be safe.
        - ``"internal"``: one of its addresses is on the local network.
        """
        # Look up every address the host has
        addresses = _resolve_addresses(host)

        # A host with no address can not be shown to be public
        if not addresses:
            return "unresolved"

        # One private address is enough to refuse the host
        return (
            "internal"
            if not all(is_public_ip_address(addr) for addr in addresses)
            else None
        )

    @property
    def blocks_internal(self) -> bool:
        """Return whether the deny list enables internal-address blocking."""
        # True when "internal" is one of the deny rules
        return any(kind == "internal" for _pattern, kind in self.deny_rules)

    def is_address_allowed(self, address: str) -> bool:
        """Apply the configured internal-address policy to one DNS answer."""
        # Every address is allowed unless "internal" is denied
        if not self.blocks_internal:
            return True

        # Only public addresses are allowed
        return is_public_ip_address(address)

    def is_allowed(self, url: Any, resolve: bool = True) -> bool:
        """Check a URL against the deny list first, then the allow list."""
        # Allowed when no rule refuses it
        return self.refusal(url, resolve=resolve) is None

    def refusal(self, url: Any, resolve: bool = True) -> Optional[str]:
        """Return which rule refuses a URL, or ``None`` when it is allowed.

        - ``"invalid"``: it cannot be read as a web address.
        - ``"internal"``: the deny list holds ``internal`` and the host is on
          the local network (only looked up when ``resolve`` is set).
        - ``"unresolved"``: the same, but the host has no address at all.
        - ``"deny"``: a deny rule matches it.
        - ``"allow"``: no allow rule matches it.
        """
        # Reject invalid or unusually long values before parsing or matching.
        if not isinstance(url, str) or len(url) > _MAX_URL_LENGTH:
            return "invalid"

        try:
            # Read the host and port the way Apprise does
            parsed = parse_url(url, strict_port=True, simple=True)

            # Validate the raw components even when only a host rule applies.
            raw_url = urlsplit(url)
            _canonicalize_path(raw_url.path)
            _decode_url_component(raw_url.query)

        except (UnicodeError, ValueError):
            # Treat malformed URLs that raise, such as broken IPv6, as denied.
            return "invalid"

        # The URL could not be parsed at all
        if not parsed:
            return "invalid"

        # A parsed result with no usable host can't be matched against
        # anything meaningfully -- treat it as blocked rather than let an
        # empty/None host reach string formatting or DNS resolution below.
        host = parsed.get("host")
        if not host:
            return "invalid"

        # includes port if present
        port = parsed.get("port")
        netloc = f"{host}:{port}" if port is not None else host

        # Reject an unusually long host before matching it
        if len(netloc) > _MAX_HOST_LENGTH:
            return "invalid"

        # Check deny rules first.
        for pattern, kind in self.deny_rules:
            if kind == "internal":
                # Only looked up when asked, as it needs a DNS lookup.
                internal = self._internal_target(host) if resolve else None
                if internal is not None:
                    return internal

            elif kind == "url":
                # A URL rule is compared against the whole URL
                if pattern.match(url):
                    return "deny"

            elif pattern.match(netloc):
                # A host rule is compared against the host and port
                return "deny"

        # Then check allow rules. "internal" has no meaning as a positive
        # match (there's nothing bounded to allow), so it's ignored here.
        for pattern, kind in self.allow_rules:
            if kind == "internal":
                continue

            if kind == "url":
                # A URL rule is compared against the whole URL
                if pattern.match(url):
                    return None

            elif pattern.match(netloc):
                # A host rule is compared against the host and port
                return None

        # Nothing on the allow list matched
        return "allow"
