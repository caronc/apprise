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
from bisect import bisect_left, bisect_right
from collections.abc import Iterable
import contextlib
from email.utils import formataddr as _formataddr
from functools import reduce
import os
import re
from typing import Any, Optional, Union
from urllib.parse import quote, unquote, urlencode as _urlencode, urlparse

from .disk import tidy_path

# URL Indexing Table for returns via parse_url()
# The below accepts and scans for:
#  - schema://
#  - schema://path
#  - schema://path?kwargs
#
#  Surrounding whitespace is stripped before matching; matching it here
#  is very slow on long runs of spaces.
VALID_URL_RE = re.compile(
    # All of the slashes belong to the schema, except that the last one is the
    # path when a ? follows it. Only trying these two keeps this fast.
    r"^((?P<schema>[^:\s]+):([/\\]+(?![/\\])|[/\\]+?(?=[/\\]\?)))?"
    r"((?P<path>[^?]+)(\?(?P<kwargs>.+))?)?$",
)
VALID_QUERY_RE = re.compile(r"^(?P<path>.*[/\\])(?P<query>[^/\\]+)?$")

# RFC 3986 path characters that are safe to leave unencoded when we
# quote() a URL path. This is the pchar sub-delims set minus comma and
# semicolon, which Apprise reserves as its own list delimiters. Shared by
# parse_url() below and by every url() implementation that re-quotes a
# previously parsed fullpath, so a literal path character (such as the
# '@' in a jsDelivr version selector) is never re-percent-encoded when a
# URL is reconstructed.
URL_PATH_SAFE_CHARS = "/:@!$&'()*+="

# The same characters without the slash, for quoting one path segment.
# An encoded slash (%2F) inside a segment then stays encoded.
URL_SEGMENT_SAFE_CHARS = URL_PATH_SAFE_CHARS.replace("/", "")

# The same characters plus '%', for quoting a path that is already
# percent-encoded (the way parse_url() returns it).  Existing escapes
# such as %20 or %2F are kept instead of being encoded a second time.
URL_ENCODED_PATH_SAFE_CHARS = URL_PATH_SAFE_CHARS + "%"

# The symbols a user or password may hold as they are (RFC 3986).  The dollar
# sign is left out so ${NAME} is always written the same way.
URL_LOGIN_SAFE_CHARS = "!&'()*+,;="

# delimiters used to separate values when content is passed in by string.
# This is useful when turning a string into a list
STRING_DELIMITERS = r"[\[\]\;,\s]+"

# String Delimiters without the whitespace
STRING_DELIMITERS_NO_WS = r"[\[\]\;,]+"

# Where one path ends and the next begins when several are written in one
# string.  Folder names may hold spaces, so:
#  - a comma, semicolon, pipe or new line always ends a path
#  - a space only ends one when another path starts right after it:
#    /folder, //server/share, ~/folder, * (any folder), \folder,
#    \\server\share, \\?\C:\folder, C:\folder or C:/folder
#
# Only the separator itself is matched (one space, never a run of them);
# parse_paths() trims what is left around each path.  This keeps the work
# in step with the length of the string, however it is written.
PATH_DELIMITERS_RE = re.compile(
    r"[,;|\r\n]+|\s(?=[/\\~*]|[a-z]:[\\/])",
    re.I,
)

# The handling of custom arguments passed in the URL; we treat any
# argument (which would otherwise appear in the qsd area of our parse_url()
# function differently if they start with a +, - or : value
NOTIFY_CUSTOM_ADD_TOKENS = re.compile(r"^( |\+)(?P<key>.*)\s*")
NOTIFY_CUSTOM_DEL_TOKENS = re.compile(r"^-(?P<key>.*)\s*")
NOTIFY_CUSTOM_COLON_TOKENS = re.compile(r"^:(?P<key>.*)\s*")

# Used for attempting to acquire the schema if the URL can't be parsed.
GET_SCHEMA_RE = re.compile(r"\s*(?P<schema>[a-z0-9]{1,32})://.*$", re.I)

# Used for validating that a provided entry is indeed a schema
# this is slightly different then the GET_SCHEMA_RE above which
# insists the schema is only valid with a :// entry.  this one
# extrapolates the individual entries
URL_DETAILS_RE = re.compile(
    r"\s*(?P<schema>[a-z0-9]{1,32})(://(?P<base>.*))?$", re.I
)

# The characters allowed between the dots of an address, before the @
EMAIL_USER_CHARS = r"[a-z0-9_!#$%&'*/=?`{|}~^-]"

# GET_EMAIL_RE reads a name up to this long. A longer one has to be in double
# quotes
EMAIL_NAME_LIMIT = 128

# Regular expression based and expanded from:
# http://www.regular-expressions.info/email.html
# Extended to support colon (:) delimiter for parsing names from the URL
# such as:
#   - 'Optional Name':user@example.com
#   - 'Optional Name' <user@example.com>
#
# The expression also parses the general email as well such as:
#   - user@example.com
#   - label+user@example.com
#
# re.ASCII keeps the address to plain a-z letters.  Without it, ignoring
# case also lets look-alike letters through (such as the Kelvin sign for K).
# The label takes the same characters as the rest of the address, so it can
# never hold a second address.  A display name may still hold any character
#
# An apostrophe is a normal character in an address (o'brien@example.com), so
# one touching the address is part of it.  It is only a quote when a second
# one closes it right after the address ('user@example.com')
#   https://www.rfc-editor.org/rfc/rfc5322#section-3.2.3
GET_EMAIL_RE = re.compile(
    # The name, which may hold apostrophes (Pat O'Brien).  It never starts with
    # a space or quote, so those are only ever read one way
    r"([\s\"']{0,32}(?P<name>"
    # Only a new word may touch a closing quote ("Pat"me@example.com).  Other
    # text is not an address of its own ("me@example.com"?cc=you@example.com)
    rf"(?:[^\s:<\"'][^:<\"]{{0,{EMAIL_NAME_LIMIT - 1}}}"
    r"(?!\"[^\w\s:<\"']))?)"
    # What separates the name from the address.  An apostrophe only counts
    # when another separator follows it
    r"(?:[:<\s\"]|'(?=[:<\s\"])){1,32})?"
    # A quote opened here has to be closed after the address
    r"(?P<quote>')?"
    rf"(?P<full_email>((?P<label>(?:{EMAIL_USER_CHARS}|\.){{1,128}})\+)?"
    # Look for the @ first, so long text without one is refused quickly.  The
    # limit is only there for speed; email itself allows 64 characters
    r"(?P<email>(?=[^\s@:<>\"]{1,256}@)"
    # The label ends at the first +.  Any other is kept (user+a+b@gmail.com)
    rf"(?P<userid>(?:{EMAIL_USER_CHARS}|\+)+"
    rf"(?:\.(?:{EMAIL_USER_CHARS}|\+)+)*)"
    r"@(?P<domain>("
    r"(?:[a-z0-9](?:[a-z0-9_-]*[a-z0-9])?\.)+"
    r"[a-z0-9](?:[a-z0-9_-]*[a-z0-9]))|"
    r"[a-z0-9][a-z0-9_-]{5,})))"
    # A closing quote on its own is ignored, since no domain can end with one
    r"(?(quote)'|'?)\"?\s*>?",
    re.IGNORECASE | re.ASCII,
)

# The longest Apprise Server Config ID, in UTF-8 bytes. A plain letter is 1,
# an accented one 2 and a Chinese or Japanese one 3. This keeps every ID short
# enough for a file name, an HTTP header and a QR code.
CONFIG_ID_MAXLEN = 128

# A Config ID holds the letters and numbers of any language, underscores and
# dashes. The four characters named here are blank ones that Unicode calls
# letters (Hangul fillers), so they are left out. Every other blank or hidden
# character is not a letter to begin with.
#
# Apprise Server also builds its web addresses from this. A pattern can only
# count characters, so check an ID with is_config_id() instead.
CONFIG_ID_PATTERN = (
    rf"(?:[^\W\u115f\u1160\u3164\uffa0]|-){{1,{CONFIG_ID_MAXLEN}}}"
)
IS_CONFIG_ID = re.compile(rf"^{CONFIG_ID_PATTERN}\Z")

# A simple verification check to make sure the content specified
# rougly conforms to a phone number before we parse it further
IS_PHONE_NO = re.compile(r"^\+?(?P<phone>[0-9\s)(+-]+)$")

# Regular expression used to destinguish between multiple phone numbers.
PHONE_NO_DETECTION_RE = re.compile(
    r"((?:[+(][+(\s]{0,32})?[0-9][0-9()\s-]{1,32}[0-9])"
    r"(?=$|[\s,+(]+[0-9])",
    re.I,
)

# Checks the [domain.]service name of an entry.  Anything after the colon is
# accepted, since only the service itself knows what a valid target is.
#
# re.ASCII keeps the name to plain a-z letters.  Without it, ignoring case
# also lets look-alike letters through (such as the Kelvin sign for K).
IS_DOMAIN_SERVICE_TARGET = re.compile(
    r"\s*((?P<domain>[a-z0-9_-]+)\.)?(?P<service>[a-z0-9_-]+)"
    r"(:(?P<targets>\S*))?\s*\Z",
    re.IGNORECASE | re.ASCII,
)

# Splits text into name[:target1,target2] entries.  A space always starts a new
# entry.  A comma does too, unless it separates the targets after a colon.
DOMAIN_SERVICE_TARGET_DETECTION_RE = re.compile(r"[^\s,;\[\]:]+(?::\S*)?")

# Support for prefix: (string followed by colon) infront of phone no.
PHONE_NO_WPREFIX_DETECTION_RE = re.compile(
    r"((?:[a-z]{1,32}:)?(?:[+(][+(\s]{0,32})?[0-9][0-9()\s-]{1,32}[0-9])"
    r"(?=$|(?:[a-z]{1,32}:)?[\s,+(]+[0-9]"
    r"|[\s,+(]+[a-z]{1,32}:[+(\s]{0,32}[0-9])",
    re.I,
)

# The prefix in front of a phone number (such as sms:)
PHONE_NO_PREFIX_RE = re.compile(r"^[a-z]{1,32}:(\s*)(?=[+(0-9])", re.I)

# The spaces and dashes (if any) between a phone number and another one that
# starts with a plus or a prefix (such as sms:), even inside of brackets
PHONE_NO_NEXT_RE = re.compile(
    r"(?<=[0-9)])[\s-]*"
    r"(?=(?:\([(\s]*)?(?:\+|[a-z]{1,32}:[+(\s]*[0-9]))",
    re.I,
)

# Quick sanity check - does this look like a valid callsign before we
# bother parsing it
IS_CALL_SIGN = re.compile(
    r"^(?P<callsign>[0-9a-z]{1,2}[0-9][a-z0-9]{1,3})"
    r"(-(?P<ssid>[0-9]{1,2}))?\s*$",
    re.I,
)

# Regex to split multiple callsigns from a single string
CALL_SIGN_DETECTION_RE = re.compile(
    r"\s*([0-9a-z]{1,2}[0-9][a-z0-9]{1,3}(?:-(?:[0-9]{1,2}))?)"
    r"(?=\s*$|\s*[,;\s]+)",
    re.I,
)

# Regular expression used to destinguish between multiple URLs.
# parse_urls() finds the same URLs with find_urls(), which reads the text
# once; this expression is kept for anyone who uses it directly.
URL_DETECTION_RE = re.compile(
    r"((?<![a-z0-9])[a-z0-9]+?:\/\/.*?)"
    r"(?=$|[\s,;]{1,32}[a-z0-9]{1,32}?:\/\/)",
    re.I,
)

# Where a URL may start: a schema that is not the tail of a longer run of
# letters and digits, followed by "://".
URL_START_RE = re.compile(r"(?<![a-z0-9])[a-z0-9]+?:\/\/", re.I)

# A run of the delimiters that may sit between two URLs.
URL_DELIMITER_RUN_RE = re.compile(r"[\s,;]+")

# A schema of at most 32 characters, directly after a delimiter run.
URL_NEXT_SCHEMA_RE = re.compile(r"[a-z0-9]{1,32}:\/\/", re.I)

# What may separate one email from the next.  A sender has them trimmed from
# either end, so "Chris <a@b.ca>," is still one sender
EMAIL_DELIMITERS = " ,;\t\r\n\x0b\x0c"

# A name holding any of these is written in double quotes by format_email()
# - Characters that divide emails, or start and end a comment
# - Spacing other than single spaces, which would not be kept
EMAIL_NAME_TO_QUOTE_RE = re.compile(r'[,;@:<"+()]|[^\S ]|\s{2}')

# Text in double quotes, which may hold escaped ones ("Pat \"PJ\" Doe")
#   https://www.rfc-editor.org/rfc/rfc5322#section-3.2.4
EMAIL_QUOTED = r'"(?:[^"\\\r\n]|\\.)*"'

# A name in double quotes, ahead of <address> or : address
EMAIL_QUOTED_NAME_RE = re.compile(rf"({EMAIL_QUOTED})\s*(?=[<:])")

# Text in brackets, which may hold others: (at work) or (at work (EU)).  It is
# kept in one piece, so an old address inside of it is never emailed
EMAIL_COMMENT = r"\((?:[^()]|\([^()]*\))*\)"

# Divides a list of emails.  A comma inside double quotes is part of a name
# ("Doe, Jane" <user@example.com>), and one inside brackets is part of a
# comment.  An escaped quote never starts or ends anything
EMAIL_ENTRY_RE = re.compile(
    rf'(?:{EMAIL_QUOTED}|\\"|{EMAIL_COMMENT}|[^,;\r\n])+'
)

# Divides an entry into words, keeping quoted text and comments together
EMAIL_WORD_RE = re.compile(
    rf'(?:{EMAIL_QUOTED}|\\"|{EMAIL_COMMENT}|\([^()]*|\S)+'
)

# The quoted text and comments of an entry
EMAIL_QUOTED_OR_COMMENT_RE = re.compile(rf"\\.|{EMAIL_QUOTED}|{EMAIL_COMMENT}")

# Finds the square brackets, but not those inside of a quoted name
EMAIL_LIST_BRACKET_RE = re.compile(rf"({EMAIL_QUOTED}|\\.)|[\[\]]")

# One or more lists in square brackets ([a@b.ca], [b@b.ca]).  They have to be
# all there is between two commas, as a name may hold brackets as well
# (Pat [Ops] <pat@b.ca>)
EMAIL_LISTS_RE = re.compile(
    # A quoted name is always kept as it is
    rf"(?P<quoted>{EMAIL_QUOTED}|\\.)"
    r"|(?:\A|[,;])\s*"
    rf"(?:\[(?:{EMAIL_QUOTED}|\\.|[^\[\]\"\\])*\]\s*)+(?=[,;]|\Z)"
)

# Used to prepare our UUID regex matching
UUID4_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z",
    re.IGNORECASE,
)

# Validate if we're a loadable Python file or not
VALID_PYTHON_FILE_RE = re.compile(r".+\.py(o|c)?$", re.IGNORECASE)

# Where full-mode (simple=False) parse_qsd() calls store each kind of custom
# argument. To support a new prefix, add it here.
QSD_CUSTOM_TOKENS = {
    "qsd+": NOTIFY_CUSTOM_ADD_TOKENS,
    "qsd-": NOTIFY_CUSTOM_DEL_TOKENS,
    "qsd:": NOTIFY_CUSTOM_COLON_TOKENS,
}

# Keys created exclusively by full-mode (simple=False) parse_qsd() calls.
QSD_FULL_MODE_KEYS = tuple(QSD_CUSTOM_TOKENS)

# validate_regex() utilizes this mapping to track and re-use pre-complied
# regular expressions
REGEX_VALIDATE_LOOKUP = {}


def is_ipaddr(addr, ipv4=True, ipv6=True):
    """Validates against IPV4 and IPV6 IP Addresses."""

    if ipv4:
        # Based on https://stackoverflow.com/questions/5284147/\
        #       validating-ipv4-addresses-with-regexp
        re_ipv4 = re.compile(
            r"^(?P<ip>((25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}"
            r"(25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?))\Z"
        )
        match = re_ipv4.match(addr)
        if match is not None:
            # Return our matched IP
            return match.group("ip")

    if ipv6:
        # Based on https://stackoverflow.com/questions/53497/\
        #              regular-expression-that-matches-valid-ipv6-addresses
        #
        # IPV6 URLs should be enclosed in square brackets when placed on a URL
        #   Source: https://tools.ietf.org/html/rfc2732
        #   - For this reason, they are additionally checked for existance
        #
        # The brackets are taken off before matching so that the pattern
        # below can be anchored at both ends. Anchoring matters: without a
        # closing anchor the pattern is happy to match just the leading
        # part of an address and hand that shortened value back, so
        # something like 2001:db8::1 would come back as 2001:db8:: and
        # point at a completely different machine.
        ip = addr
        if ip[:1] == "[":
            if ip[-1:] != "]":
                # Brackets have to come in pairs
                return False

            # Drop the brackets so the address can be matched on its own
            ip = ip[1:-1]

        elif ip[-1:] == "]":
            # Brackets have to come in pairs
            return False

        re_ipv6 = re.compile(
            r"^(?P<ip>(([0-9a-f]{1,4}:){7,7}[0-9a-f]{1,4}|([0-9a-f]{1,4}:)"
            r"{1,7}:|([0-9a-f]{1,4}:){1,6}:[0-9a-f]{1,4}|([0-9a-f]{1,4}:){1,5}"
            r"(:[0-9a-f]{1,4}){1,2}|([0-9a-f]{1,4}:){1,4}"
            r"(:[0-9a-f]{1,4}){1,3}|([0-9a-f]{1,4}:){1,3}"
            r"(:[0-9a-f]{1,4}){1,4}|([0-9a-f]{1,4}:){1,2}"
            r"(:[0-9a-f]{1,4}){1,5}|[0-9a-f]{1,4}:"
            r"((:[0-9a-f]{1,4}){1,6})|:((:[0-9a-f]{1,4}){1,7}|:)|"
            r"fe80:(:[0-9a-f]{0,4}){0,4}%[0-9a-z]{1,}|::"
            r"(ffff(:0{1,4}){0,1}:){0,1}((25[0-5]"
            r"|(2[0-4]|1{0,1}[0-9]){0,1}[0-9])\.){3,3}(25[0-5]|(2[0-4]|"
            r"1{0,1}[0-9]){0,1}[0-9])|([0-9a-f]{1,4}:){1,4}:((25[0-5]|"
            r"(2[0-4]|1{0,1}[0-9]){0,1}[0-9])\.){3,3}(25[0-5]|(2[0-4]|"
            r"1{0,1}[0-9]){0,1}[0-9])))\Z",
            re.I,
        )

        match = re_ipv6.match(ip)
        if match is not None:
            # Return our matched IP between square brackets since that is
            # required for URL formatting as per RFC 2732.
            return "[{}]".format(match.group("ip"))

    # There was no match
    return False


def is_hostname(hostname, ipv4=True, ipv6=True, underscore=True):
    """Validate hostname."""
    # The entire hostname, including the delimiting dots, has a maximum of 253
    # ASCII characters.
    if len(hostname) > 253 or len(hostname) == 0:
        return False

    # Strip trailing period on hostname (if one exists)
    if hostname[-1] == ".":
        hostname = hostname[:-1]

    # Split our hostname up
    labels = hostname.split(".")

    # ipv4 check
    if len(labels) == 4 and re.match(r"^[0-9.]+\Z", hostname):
        return is_ipaddr(hostname, ipv4=ipv4, ipv6=False)

    # - RFC 1123 permits hostname labels to start with digits
    #     - digit must be followed by alpha/numeric so we don't end up
    #       processing IP addresses here
    # - Hostnames can ony be comprised of alpha-numeric characters and the
    #   hyphen (-) character.
    # - Hostnames can not start with the hyphen (-) character.
    # - as a workaround for https://github.com/docker/compose/issues/229 to
    #   being able to address services in other stacks, we also allow
    #   underscores in hostnames (if flag is set accordingly)
    # - labels can not exceed 63 characters
    # - allow single character alpha and numeric labels (0.pool.ntp.org)
    allowed = re.compile(
        (
            r"^([a-z0-9][a-z0-9_-]{1,62}|[a-z0-9_-])(?<![_-])\Z"
            if underscore
            else r"^([a-z0-9][a-z0-9-]{1,62}|[a-z0-9-])(?<!-)\Z"
        ),
        re.IGNORECASE,
    )

    if not all(allowed.match(x) for x in labels) or (
        # A single digit label is only accepted inside a named host
        # (0.pool.ntp.org), never in plain numbers such as 1.2.3
        re.match(r"^[0-9.]+\Z", hostname) and any(len(x) == 1 for x in labels)
    ):
        return is_ipaddr(hostname, ipv4=ipv4, ipv6=ipv6)

    return hostname


def is_uuid(uuid):
    """Determine if the specified entry is uuid v4 string.

    Args:
        address (str): The string you want to check.

    Returns:
        bool: Returns False if the specified element is not a uuid otherwise
              it returns True
    """

    try:
        match = UUID4_RE.match(uuid)

    except TypeError:
        # not parseable content
        return False

    return bool(match)


def is_config_id(config_id: Any) -> bool:
    """Determine if the entry can be used as an Apprise Server Config ID."""
    return (
        isinstance(config_id, str)
        and IS_CONFIG_ID.match(config_id) is not None
        # Letters outside of ASCII take up more than one byte
        and len(config_id.encode("utf-8")) <= CONFIG_ID_MAXLEN
    )


def is_domain_service_target(entry, domain="notify"):
    """Determine if the specified entry a domain.service:target type

    Expects a string containing the following formats:
      - service
      - service:target
      - service:target1,target2
      - domain.service:target
      - domain.service:target1,target2

    Args:
        entry (str): The string you want to check.

    Returns:
        bool: Returns False if the entry is not a domain.service:target and a
              dictionary of the parsed entry if it is as:
                {
                    'domain': 'notify',
                    'service': 'my_phone',
                    'targets': [],
                }
    """

    try:
        result = IS_DOMAIN_SERVICE_TARGET.match(entry)
        if not result:
            # not parseable content as it does not even conform closely to a
            # domain.service:target
            return False

    except TypeError:
        # not parseable content
        return False

    # Only a comma separates targets, so that any other punctuation stays part
    # of the target it was typed in.  Repeated targets are only kept once
    targets = dict.fromkeys((result.group("targets") or "").split(","))

    return {
        # Store domain or set default if not acquired
        "domain": result.group("domain") if result.group("domain") else domain,
        # store service
        "service": result.group("service"),
        # store targets if defined
        "targets": [target for target in targets if target],
    }


def is_phone_no(
    phone: Any, min_len: int = 10, max_len: int = 14
) -> Union[bool, dict[str, str]]:
    """Determine if the specified entry is a phone number.

    Args:
        phone (str): The string you want to check.
        min_len (int): Defines the smallest expected length of the phone
                       before it's to be considered invalid.
        max_len (int): Defines the largest length the phone can be before
                       it's to be considered invalid. By default the phone
                       number can't be any larger then 14

    Returns:
        bool: Returns False if the address specified is not a phone number
              and a dictionary of the parsed phone number if it is as:
                {
                    'country': '1',
                    'area': '800',
                    'line': '1234567',
                    'full': '18001234567',
                    'pretty': '+1 800-123-4567',
                }

        Non conventional numbers such as 411 would look like provided that
        `min_len` is set to at least a 3:
                {
                    'country': '',
                    'area': '',
                    'line': '411',
                    'full': '411',
                    'pretty': '411',
                }
    """

    try:
        if not IS_PHONE_NO.match(phone):
            # not parseable content as it does not even conform closely to a
            # phone number)
            return False

    except TypeError:
        return False

    # Tidy phone number up first
    phone = re.sub(r"[^\d]+", "", phone)
    if len(phone) > max_len or len(phone) < min_len:
        # Invalid phone number
        return False

    # Full phone number without any markup is as is now
    full = phone

    # Break apart our phone number
    line = phone[-7:]
    phone = phone[: len(phone) - 7] if len(phone) > 7 else ""

    # the area code (if present)
    area = phone[-3:] if phone else ""

    # The country code is the leftovers
    country = phone[: len(phone) - 3] if len(phone) > 3 else ""

    # Prepare a nicely (consistently) formatted phone number
    pretty = ""

    if country:
        # The leftover is the country code
        pretty += f"+{country} "

    if area:
        pretty += f"{area}-"

    if len(line) >= 7:
        pretty += f"{line[:3]}-{line[3:]}"

    else:
        pretty += line

    return {
        # The line code (last 7 digits)
        "line": line,
        # Area code
        "area": area,
        # The country code (if identified)
        "country": country,
        # A nicely formatted phone no
        "pretty": pretty,
        # All digits in-line
        "full": full,
    }


def is_call_sign(callsign):
    """Determine if the specified entry is a ham radio call sign.

    Args:
        callsign (str): The string you want to check.

    Returns:
        bool: Returns False if the enry specified is not a callsign
    """

    try:
        result = IS_CALL_SIGN.match(callsign)
        if not result:
            # not parseable content as it does not even conform closely to a
            # callsign
            return False

    except TypeError:
        # not parseable content
        return False

    ssid = result.group("ssid")
    return {
        # always treat call signs as uppercase content
        "callsign": result.group("callsign").upper(),
        # Prevent the storing of the None keyword in the event the SSID was
        # not detected
        "ssid": ssid if ssid else "",
    }


def formataddr(pair: tuple[Any, str], charset: str = "utf-8") -> str:
    """Return a display name and email address written as one sender.

    - Works like email.utils.formataddr(): ``(name, address)`` gives
      ``Name <address>``, with the name quoted or encoded where email needs
      it, and a missing name gives the address alone.
    - An address with non-ASCII characters makes the standard version
      raise.  It is written as given instead, so the caller can refuse it
      the usual way (``is_email()`` never accepts it).
    """
    try:
        return _formataddr(pair, charset=charset)

    except UnicodeEncodeError:
        # The standard version only takes an address made of ASCII
        # characters, so the address is written as it was given
        name, address = pair
        if not name:
            # No name, so the address is the whole sender
            return address

        # The name is still quoted or encoded the standard way.  Given an
        # empty address, the standard version ends with "<>", which the
        # real address then fills in
        return "{}<{}>".format(
            _formataddr((name, ""), charset=charset)[:-2], address
        )


def format_email(
    address: str, name: Optional[str] = None, short: bool = False
) -> str:
    """Write an email and its name so that is_email() reads both back.

    - Use this for a URL. An email header needs formataddr() instead, which
      also encodes names that are not in English
    - ``short`` writes ``Name:address`` instead of ``Name <address>``, unless
      the name has to be in double quotes
    """
    if not name:
        return address

    # A name is always on one line
    name = re.sub(r"[\r\n]+", " ", name)
    if len(name) <= EMAIL_NAME_LIMIT and not EMAIL_NAME_TO_QUOTE_RE.search(
        name
    ):
        return f"{name}:{address}" if short else f"{name} <{address}>"

    # Quote the name so it is not split apart
    name = name.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{name}" <{address}>'


def format_emails(
    emails: Iterable[str], names: dict[str, Any], short: bool = False
) -> str:
    """Write a list of emails for a URL, separated by commas.

    - ``names`` holds the name of each address, if it has one
    - ``short`` is passed along to format_email()
    """
    return ",".join(format_email(e, names.get(e), short) for e in emails)


def is_email(address):
    """Determine if the specified entry is an email address.

    Args:
        address (str): The string you want to check.

    Returns:
        bool: Returns False if the address specified is not an email address
              and a dictionary of the parsed email if it is as:
                {
                    'name': 'Parse Name'
                    'email': 'user@domain.com'
                    'full_email': 'label+user@domain.com'
                    'label': 'label'
                    'user': 'user',
                    'domain': 'domain.com'
                }
    """

    if not isinstance(address, str):
        # not parseable content
        return False

    # Spaces on either side are not part of the address
    address = address.strip()

    # Look for a name in double quotes first
    quoted = EMAIL_QUOTED_NAME_RE.match(address)
    if quoted:
        # The name is whatever is in the double quotes, so only the rest is
        # left to read
        result = is_email(address[quoted.end() :])
        if result:
            name = quoted.group(1)[1:-1]
            name = re.sub(r'\\(["\\])', r"\1", name).strip()

            # A second pair around the whole name ("'Pat'") is not part of it
            if re.fullmatch(r"'.+'|\"[^\"]+\"", name):
                name = name[1:-1].strip()

            result["name"] = name

        return result

    # Read the name (if any) and the address together
    match = GET_EMAIL_RE.match(address)
    if match and match.end() < len(address):
        # Only the start of the text reads as an address; a character the
        # address can't hold follows it (me@test.exämple would otherwise
        # be read as me@test.ex, a different domain)
        return False

    if match:
        # The name parsed from the URL (if one exists)
        name = (match.group("name") or "").rstrip()
        divider = address[
            match.start("name") + len(name) : match.start("full_email")
        ]
        if not re.search(r"\s", divider):
            # A + can be a space in a URL (Pat+<user@example.com>).  One that
            # has a real space after it is part of the name instead (C++ <...)
            name = name.rstrip(" \t\r\n\x0b\x0c+")

        if (
            "@" in name or name.count("(") > name.count(")")
        ) and not re.search(
            r"[<:]", address[match.end("name") : match.start("full_email")]
        ):
            # Two addresses side by side; one is only the name of the other
            # when it is written that way (me@example.com <user@example.com>).
            # An address inside a comment is not one to use either
            return False

        quotes = address[: match.start("name")].count("'") if name else 0
        if quotes:
            # Drop a closing quote for each one opened ahead of the name.  Any
            # other apostrophe belongs to the name (James' or 't Hooft)
            closed = min(quotes, len(name) - len(name.rstrip("'")))
            opened = (
                "'" * (quotes - closed)
                if address[match.start("name") - 1] == "'"
                else ""
            )
            name = f"{opened}{name[: len(name) - closed]}".rstrip()

        # Capitals make no difference in a domain, so they are dropped to let
        # the same address always compare as equal.  They are kept ahead of
        # the @, where a mail server is allowed to treat them as different
        # https://www.rfc-editor.org/rfc/rfc5321#section-2.4
        domain = match.group("domain").lower()

        return {
            "name": name,
            # The email address
            "email": f"{match.group('email').rpartition('@')[0]}@{domain}",
            # The full email address (includes label if specified)
            "full_email": (
                f"{match.group('full_email').rpartition('@')[0]}@{domain}"
            ),
            # The label (if specified) e.g: label+user@example.com
            "label": match.group("label") or "",
            # The user (which does not include the label) from the email
            # parsed.
            "user": match.group("userid"),
            # The domain associated with the email address
            "domain": domain,
        }

    return False


class URLDecodedStr(str):
    """A string that does not need to be URL decoded.

    It works like any other string, except that url_decode() returns it
    unchanged. This prevents a value from being decoded twice. For example,
    the password `5%20off` is written as `?pass=5%2520off` in a URL:

        parse_qsd() decodes it once:       5%20off   (correct)
        decoding it again would give us:   5 off     (wrong password)

    parse_qsd() returns all of its values this way, and so does
    url_decode(). parse_url(decode=True) does the same for the host, user
    and password. It is also used for values that were never encoded, such as
    a password set in a YAML file.

    Only strip() keeps the result protected. Others, such as lower() and
    split(), return a normal string that url_decode() will decode. Wrap the
    result in URLDecodedStr() if that is not what you want.

    Args:
        value (str): The text to protect; it is stored exactly as provided.
    """

    __slots__ = ()

    def strip(self, chars: Optional[str] = None) -> "URLDecodedStr":
        """Strip the string as usual, but keep it protected.

        Args:
            chars (str, optional): The characters to remove from both ends.
                Whitespace is removed if this is not set.

        Returns:
            URLDecodedStr: The stripped string.
        """
        # str.strip() returns plain text, which would be decoded again
        return URLDecodedStr(super().strip(chars))


def url_decode(
    content: Optional[str],
    encoding: str = "utf-8",
    errors: str = "replace",
    normalize: bool = False,
    safe: str = "",
) -> str:
    """Decode the %xx escapes of text taken from a URL, but only once.

    Text that was already decoded is returned as it is. The host, user,
    password and qsd that URLBase.parse_url() returns are decoded already, and
    URLBase.split_path() decodes the path, so this is only needed for text
    that was read from a URL some other way.

    Set normalize only for an option that may be encoded twice in a URL (such
    as ?secret= and ?keyfile=). Both of these then give a+b:

        a%2Bb   was encoded twice; it is decoded again
        a+b     was typed by hand; it is kept

    Args:
        content (str): The text to decode; None gives an empty string.
        encoding (str, optional): How the escaped characters are encoded.
        errors (str, optional): What to do with an invalid character. It is
            swapped for a placeholder by default.
        normalize (bool, optional): Decode the content again if it looks like
            url() encoded it twice.
        safe (str, optional): Only used with normalize. The characters url()
            does not encode for the same option.

    Returns:
        URLDecodedStr: The decoded text, or an empty string.
    """
    if not content:
        return ""

    if normalize:
        # Decode it, then encode it again. If that gives back what we started
        # with, then url() wrote it. Otherwise it was typed by hand.
        text = unquote(content, encoding=encoding, errors=errors)
        return URLDecodedStr(
            text if quote(text, safe=safe) == content else content
        )

    # Decoding this again would change a value such as 5%20off
    if isinstance(content, URLDecodedStr):
        return content

    return URLDecodedStr(unquote(content, encoding=encoding, errors=errors))


def split_url_options(qs: str) -> list[str]:
    """Split the options of a URL, which & or ; divide.

    - A semicolon ahead of an email address is part of the value instead
      (to=a@b.ca;c@d.ca), as is anything between the two (to=a@b.ca;;c@d.ca).
    """
    options = []
    for option in qs.split("&"):
        first, *entries = option.split(";")

        # The option being read, and what follows it until we know whether
        # another address comes after
        current = [first]
        pending = []
        for entry in entries:
            if "=" in entry:
                # The next option starts here
                options += [";".join(current), *pending]
                current = [entry]
                pending = []
                continue

            pending.append(entry)
            if "@" in entry or "%40" in entry:
                # An address, so everything up to here is part of the value
                current += pending
                pending = []

        options += [";".join(current), *pending]

    return options


def parse_qsd(qs, simple=False, plus_to_space=False, sanitize=True):
    """Query String Dictionary Builder.

    A custom implimentation of the parse_qsl() function already provided by
    Python.  This function is slightly more light weight and gives us more
    control over parsing out arguments such as the plus/+ symbol at the head of
    a key/value pair.

    qs should be a query string part made up as part of the URL such as
    a=1&c=2&d=

    a=1 gets interpreted as { 'a': '1' } a=  gets interpreted as { 'a': '' } a
    gets interpreted as { 'a': '' }

     This function returns a result object that fits with the apprise expected
    parameters (populating the 'qsd' portion of the dictionary

    if simple is set to true, then a ONE dictionary is returned and is not sub-
    parsed for additional elements

    plus_to_space will cause all `+` references to become a space as per normal
    URL Encoded defininition. Normal URL parsing applies this, but `+` is very
    actively used character with passwords, api keys, tokens, etc.  So Apprise
    does not do this by default.

    if sanitize is set to False, then kwargs are not placed into lowercase
    """

    # Our return result set:
    result = (
        # Full mode: create the base qsd dict plus all extended qsd dicts.
        {"qsd": {}, **{k: {} for k in QSD_FULL_MODE_KEYS}}
        if not simple
        # Simple mode: only the base qsd dict.
        else {"qsd": {}}
    )

    for name_value in split_url_options(qs):
        nv = name_value.split("=", 1)
        # Handle case of a control-name with no equal sign
        if len(nv) != 2:
            nv.append("")

        # Apprise keys can start with a + symbol; so we need to skip over
        # the very first entry
        key = "{}{}".format(
            "" if len(nv[0]) == 0 else nv[0][0],
            "" if len(nv[0]) <= 1 else nv[0][1:].replace("+", " "),
        )

        key = unquote(key)
        key = key if key else ""

        val = nv[1].replace("+", " ") if plus_to_space else nv[1]
        val = unquote(val)
        # Mark the value as decoded so a plugin does not decode it again
        val = URLDecodedStr("" if not val else val.strip())

        # Always Query String Dictionary (qsd) for every entry we have
        # content is always made lowercase for easy indexing
        result["qsd"][key.lower().strip() if sanitize else key] = val

        if simple:
            # move along
            continue

        # Check for tokens that start with one of our symbols (+, - or :)
        for store, pattern in QSD_CUSTOM_TOKENS.items():
            k = pattern.match(key)
            if k is not None:
                # Store content 'as-is'; the name is decoded already too
                result[store][URLDecodedStr(k.group("key"))] = val

    return result


def strip_empty_options(url: str) -> str:
    """Remove a ``?`` that no options follow; other URLs are unchanged.

    Example: ``"json://host/?"`` becomes ``"json://host/"``.
    """
    # Only the first ? starts the options; a later one belongs to a value
    address, mark, options = url.partition("?")
    return address if mark and not options.strip() else url


def is_valid_text(text: str) -> bool:
    """True if ``text`` can be written as UTF-8, as a URL must be."""
    try:
        text.encode("utf-8")

    except UnicodeEncodeError:
        # Half of a character, or a byte the terminal could not read
        return False

    return True


def quote_path(path: str) -> str:
    """Return a URL path in the form parse_url() gives it.

    - Each segment is decoded and re-encoded on its own, so an encoded
      slash (%2F) stays part of its segment instead of splitting it.
    - RFC 3986 path characters some services use literally are kept.
    - Commas and semicolons stay encoded, since Apprise splits on them.
    """
    return "/".join(
        quote(unquote(segment), safe=URL_SEGMENT_SAFE_CHARS)
        for segment in path.split("/")
    )


def parse_url(
    url,
    default_schema="http",
    verify_host=True,
    strict_port=False,
    simple=False,
    plus_to_space=False,
    sanitize=True,
    decode=False,
):
    """A function that greatly simplifies the parsing of a url specified by the
    end user.

    Valid syntaxes are:
       <schema>://<user>@<host>:<port>/<path>
       <schema>://<user>:<passwd>@<host>:<port>/<path>
       <schema>://<host>:<port>/<path>
       <schema>://<host>/<path>
       <schema>://<host>
       <host>

    Argument parsing is also supported:
       <schema>://<user>@<host>:<port>/<path>?key1=val&key2=val2
       <schema>://<user>:<passwd>@<host>:<port>/<path>?key1=val&key2=val2
       <schema>://<host>:<port>/<path>?key1=val&key2=val2
       <schema>://<host>/<path>?key1=val&key2=val2
       <schema>://<host>?key1=val&key2=val2

    The function returns a simple dictionary with all of
    the parsed content within it and returns 'None' if the
    content could not be extracted.

    The output of 'http://hostname' would look like:
       {
         'schema': 'http',
         'url': 'http://hostname',
         'host': 'hostname',

         'user': None,
         'password': None,
         'port': None,
         'fullpath': None,
         'path': None,
         'query': None,

         'qsd': {},

         'qsd+': {},
         'qsd-': {},
         'qsd:': {}
       }

    The simple switch cleans the dictionary response to only include the
    fields that were detected.

    The output of 'http://hostname' with the simple flag set would look like:
       {
         'schema': 'http',
         'url': 'http://hostname',
         'host': 'hostname',
       }

    If the URL can't be parsed then None is returned

    If sanitize is set to False, then kwargs are not placed in lowercase
    and wrapping whitespace is not removed

    If decode is set to True, then the host, user and password are URL decoded
    and returned as URLDecodedStr(), just like the values in qsd always are.
    The paths (and url) stay encoded, because decoding /a%2Fb/c too early would
    turn 2 entries into 3. URLBase.split_path() splits and decodes them.
    """

    if not isinstance(url, str):
        # Simple error checking
        return None

    # A ? with no options after it means nothing, so leave it out
    url = strip_empty_options(url)

    # Default Results
    result = (
        {
            # The username (if specified)
            "user": None,
            # The password (if specified)
            "password": None,
            # The port (if specified)
            "port": None,
            # The hostname
            "host": "",
            # The full path (query + path)
            "fullpath": None,
            # The path
            "path": None,
            # The query
            "query": None,
            # The schema
            "schema": None,
            # The schema
            "url": None,
            # The arguments passed in (the parsed query). This is in a
            # dictionary of {'key': 'val', etc }.  Keys are all made lowercase
            # before storing to simplify access to them.
            # qsd = Query String Dictionary
            "qsd": {},
            # Detected Entries that start with +, - or : are additionally
            # stored in these values (un-touched).  The +, -, and : however
            # are stripped from their name before they are stored here.
            **{k: {} for k in QSD_FULL_MODE_KEYS},
        }
        if not simple
        else {}
    )

    qsdata = ""
    match = VALID_URL_RE.search(url.strip())
    if match:
        # Extract basic results (with schema present)
        result["schema"] = (
            match.group("schema").lower().strip()
            if match.group("schema")
            else default_schema
        )
        host = match.group("path").strip() if match.group("path") else ""
        qsdata = (
            match.group("kwargs").strip() if match.group("kwargs") else None
        )

    else:
        # Could not extract basic content from the URL
        return None

    if not is_valid_text(host):
        # The login, host or path can not be encoded, so there is no way to
        # use them
        return None

    # Parse Query Arugments ?val=key&key=val
    # while ensuring that all keys are lowercase
    if qsdata:
        result.update(
            parse_qsd(
                qsdata,
                simple=simple,
                plus_to_space=plus_to_space,
                sanitize=sanitize,
            )
        )

    # Now do a proper extraction of data; http:// is just substitued in place
    # to allow urlparse() to function as expected, we'll swap this back to the
    # expected schema after.
    try:
        parsed = urlparse(f"http://{host}")

    except ValueError:
        # urlparse() raises ValueError on malformed authority content such
        # as an unmatched '[' from Markdown link syntax ("Invalid IPv6
        # URL"). Honor the documented contract and treat it as unparseable.
        return None

    # Parse results
    result["host"] = parsed[1].strip()
    path = parsed[2]

    # urlparse() sets aside what follows a semicolon.  An email address there
    # is another target (/a@b.ca;c@d.ca), up to the first option (;v=1)
    targets = re.split(r"(?:^|;)[^;=]*=", parsed[3], maxsplit=1)[0]
    if "@" in unquote(targets):
        path += f";{targets}"

    result["fullpath"] = quote_path(tidy_path(path.strip()))

    try:
        # Handle trailing slashes removed by tidy_path
        if result["fullpath"][-1] not in ("/", "\\") and url[-1] in (
            "/",
            "\\",
        ):
            result["fullpath"] += url.strip()[-1]

    except IndexError:
        # No problem, there simply isn't any returned results
        # and therefore, no trailing slash
        pass

    if not result["fullpath"]:
        if not simple:
            # Default
            result["fullpath"] = None
        else:
            # Remove entry
            del result["fullpath"]

    else:
        # Using full path, extract query from path
        match = VALID_QUERY_RE.search(result["fullpath"])
        result["path"] = match.group("path")
        result["query"] = match.group("query")
        if not result["query"]:
            if not simple:
                result["query"] = None
            else:
                del result["query"]

    with contextlib.suppress(ValueError):
        (result["user"], result["host"]) = re.split(r"[@]+", result["host"])[
            :2
        ]

    if result.get("user") is not None and ":" in result["user"]:
        # Only the first colon separates the user from the password;
        # passwords may themselves contain colons
        result["user"], result["password"] = result["user"].split(":", 1)

    # Port Parsing. An IPv6 address keeps its square brackets; whatever is
    # inside them (any case, an embedded IPv4 address) is checked by
    # is_hostname() below
    pmatch = re.search(
        r"^(?P<host>(\[[^\]]+\]|[^:]+)):(?P<port>[^:]*)$", result["host"]
    )

    if pmatch:
        # Separate our port from our hostname (if port is detected)
        result["host"] = pmatch.group("host")
        try:
            # If we're dealing with an integer, go ahead and convert it
            # otherwise return an 'x' which will raise a ValueError
            #
            # This small extra check allows us to treat floats/doubles
            # as strings. Hence a value like '4.2' won't be converted to a 4
            # (and the .2 lost)
            result["port"] = int(
                pmatch.group("port")
                if re.search(r"[0-9]", pmatch.group("port"))
                else "x"
            )

        except ValueError:
            if verify_host:
                # Invalid Host Specified
                return None

    # Acquire our port (if defined)
    port = result.get("port")

    if verify_host:
        # Verify and Validate our hostname
        result["host"] = is_hostname(result["host"])
        if not result["host"]:
            # Nothing more we can do without a hostname; give the user
            # some indication as to what went wrong
            return None

        # Max port is 65535 and min is 1
        if isinstance(port, int) and not (
            not strict_port or (strict_port and port > 0 and port <= 65535)
        ):
            # An invalid port was specified
            return None

    elif pmatch and not isinstance(port, int):
        if strict_port:
            # Store port
            result["port"] = pmatch.group("port").strip()

        else:
            # Fall back
            result["port"] = None
            result["host"] = f"{pmatch.group('host')}:{pmatch.group('port')}"

    # Re-assemble cleaned up version of the url
    result["url"] = f"{result['schema']}://"
    if isinstance(result.get("user"), str):
        result["url"] += result["user"]

        if isinstance(result.get("password"), str):
            result["url"] += f":{result['password']}@"

        else:
            result["url"] += "@"
    result["url"] += result["host"]

    if result.get("port") is not None:
        result["url"] += f":{result['port']}"

    elif "port" in result and simple:
        # Eliminate empty fields
        del result["port"]

    if result.get("fullpath"):
        result["url"] += result["fullpath"]

    if decode:
        # Nothing below needs the encoded text any more
        for key in ("host", "user", "password"):
            if isinstance(result.get(key), str):
                result[key] = URLDecodedStr(unquote(result[key]))

    if simple and not result["host"]:
        # simple mode does not carry over empty host names
        del result["host"]

    return result


def parse_bool(arg, default=False):
    """Support string based boolean settings.

    If the content could not be parsed, then the default is returned.
    """

    if isinstance(arg, str):
        # no = no - False
        # of = short for off - False
        # 0  = int for False
        # fa = short for False - False
        # f  = short for False - False
        # n  = short for No or Never - False
        # ne  = short for Never - False
        # di  = short for Disable(d) - False
        # de  = short for Deny - False
        if arg.lower()[0:2] in (
            "de",
            "di",
            "ne",
            "f",
            "n",
            "no",
            "of",
            "0",
            "fa",
        ):
            return False
        # ye = yes - True
        # on = short for off - True
        # 1  = int for True
        # tr = short for True - True
        # t  = short for True - True
        # al = short for Always (and Allow) - True
        # en  = short for Enable(d) - True
        elif arg.lower()[0:2] in ("en", "al", "t", "y", "ye", "on", "1", "tr"):
            return True
        # otherwise
        return default

    # Handle other types
    return bool(arg)


def parse_choice(
    value: Any,
    choices: Any,
    default: Optional[Any] = None,
    length: Optional[int] = None,
) -> Optional[Any]:
    """Match a value to one of the choices.

    - Case and surrounding spaces in the value are ignored.
    - An exact match wins; otherwise the first choice (in the order given)
      that starts with the value is returned, so abbreviations work.
    - Set length to only compare the first few characters of the value;
      with length=2, "highest" matches "high". An invalid length is
      ignored.
    - Choices can be a list, tuple, dict (its keys) or a str Enum.
    - The matching choice is returned as-is; default is returned when
      nothing matches or the input can not be used.
    """

    if not isinstance(value, str):
        # Only strings can be matched
        return default

    # Ignore case and surrounding spaces
    value = value.strip().lower()
    if not value:
        # Nothing to match against
        return default

    if isinstance(choices, str):
        # A single string is a single choice, not a set of characters
        choices = (choices,)

    try:
        # Pair each choice with its lowercase name; keep the order given
        options = [(c, c.lower()) for c in choices if isinstance(c, str)]

    except Exception:
        # Choices can not be iterated over (or broke while we tried)
        return default

    # An exact match always wins
    for choice, name in options:
        if name == value:
            return choice

    if isinstance(length, int) and not isinstance(length, bool) and length > 0:
        # Only the first few characters of our value are compared
        value = value[:length]

    # Otherwise take the first choice that starts with our value
    return next(
        (choice for choice, name in options if name.startswith(value)),
        default,
    )


def flatten_values(*args: Any) -> Iterable[Any]:
    """Yield values from nested lists, sets, and tuples.

    Iterative traversal handles deep nesting. A list that appears more than
    once is walked each time, but a list found inside itself is skipped.
    """
    # The lists we are currently inside of
    active = set()
    pending = [(None, iter(args))]
    while pending:
        for arg in pending[-1][1]:
            if not isinstance(arg, (set, list, tuple)):
                yield arg
                continue

            if id(arg) not in active:
                # Walk this list first, then resume its parent where we left
                # off so the original order is kept
                active.add(id(arg))
                pending.append((id(arg), iter(arg)))
                break

        else:
            # Everything at this level has been handled
            active.discard(pending.pop()[0])


def parse_domain_service_targets(
    *args, store_unparseable=True, domain="notify", **kwargs
):
    """
    Takes a string containing the following formats separated by space
      - service
      - service:target
      - service:target1,target2
      - domain.service:target
      - domain.service:target1,target2

      If no domain is parsed, the default domain is returned.

      Targets can be comma separated (if multiple are to be defined)
    """

    result = []
    for arg in flatten_values(*args):
        if isinstance(arg, str) and arg:
            for entry in DOMAIN_SERVICE_TARGET_DETECTION_RE.findall(arg):
                # A comma left at the end does not name another target
                entry = entry.rstrip(",")

                # Keep invalid values so callers can report them to the user.
                if store_unparseable or is_domain_service_target(entry):
                    result.append(entry)

    return result


def parse_phone_no(
    *args: Any,
    store_unparseable: bool = True,
    prefix: bool = False,
    **kwargs: Any,
) -> list[str]:
    """Takes a string containing phone numbers separated by comma's and/or
    spaces and returns a list."""

    # Pick the pattern that finds our phone numbers
    detect = (
        PHONE_NO_DETECTION_RE if not prefix else PHONE_NO_WPREFIX_DETECTION_RE
    )

    def complete_numbers(text: str) -> list[str]:
        """Return the numbers between the spaces, if all are complete."""
        parts = text.split()
        return (
            parts
            if len(parts) > 1
            and all(
                # A prefix (such as sms:) is not part of the number
                detect.fullmatch(part) and is_phone_no(part.rpartition(":")[2])
                for part in parts
            )
            else []
        )

    result = []
    for arg in flatten_values(*args):
        if isinstance(arg, str) and arg:
            # A plus or a prefix after a number starts a new number, just as a
            # comma would
            arg = PHONE_NO_NEXT_RE.sub(",", arg)

            # A phone number never holds a comma, a semicolon or a bracket,
            # so each entry between them is read on its own.  A bad entry
            # then can not hide the phone number written next to it.
            for entry in re.split(STRING_DELIMITERS_NO_WS, arg):
                # Trim the spaces around the entry, so a number can end
                # where the entry does
                entry = entry.strip()

                # A prefix is only kept when asked for, and when it is written
                # directly in front of its number
                match = PHONE_NO_PREFIX_RE.match(entry)
                number = entry[match.end() :] if match else entry
                text = (
                    entry
                    if prefix and match and not match.group(1)
                    else number
                )

                # Keep what is_phone_no() reads as one number whole.  A plus
                # further in could be the start of a second number.
                if "+" not in number.lstrip("+( ") and is_phone_no(number):
                    result.append(text)
                    continue

                # Spaces can sit inside one number, or between two.  Split
                # them only when every part is a complete number.
                numbers = complete_numbers(text)
                if numbers:
                    result += numbers
                    continue

                # Do our best with anything else
                result_ = detect.findall(text)
                if result_:
                    # Numbers found together here may be cut short, so they
                    # can not be trusted.  Dashes keep them as one entry, even
                    # if what we return is parsed again.
                    result += [
                        "-".join(complete_numbers(match)) or match
                        for match in result_
                    ]

                elif store_unparseable:
                    # Keep invalid values so callers can report them to the
                    # user.
                    result += list(
                        filter(bool, re.split(STRING_DELIMITERS, entry))
                    )

    return result


def parse_call_sign(*args, store_unparseable=True, **kwargs):
    """Takes a string containing ham radio call signs separated by comma and/or
    spacesand returns a list."""

    result = []
    for arg in flatten_values(*args):
        if isinstance(arg, str) and arg:
            result_ = CALL_SIGN_DETECTION_RE.findall(arg)
            if result_:
                result += result_

            elif not result_ and store_unparseable:
                # Keep invalid values so callers can report them to the user.
                result += list(filter(bool, re.split(STRING_DELIMITERS, arg)))

    return result


def split_emails(text: str) -> list[str]:
    """Divide ``text`` into entries, each holding no more than one email."""
    entries = []
    for part in EMAIL_ENTRY_RE.findall(text):
        part = part.strip()
        if "@" in part and re.fullmatch(EMAIL_QUOTED, part):
            # Double quotes around emails, and not just around a name
            # ("a@example.com, b@example.com")
            entries += split_emails(part[1:-1])
            continue

        words = EMAIL_WORD_RE.findall(part)

        # The last word to hold a < or : is where a name can no longer start
        last_named = max(
            (i for i, word in enumerate(words) if re.search(r"[<:]", word)),
            default=-1,
        )

        # The words with a < or : after them, ahead of any other address.  An
        # address in double quotes is only part of a name there
        # (Pat "old@example.com" Doe <user@example.com>)
        in_name = set()
        divider = False
        for i in range(len(words) - 1, -1, -1):
            if divider:
                in_name.add(i)

            word = EMAIL_QUOTED_OR_COMMENT_RE.sub("", words[i])
            if re.search(r"[<:]", word):
                divider = True

            elif "@" in word:
                divider = False

        # Where the current entry starts, and whether its name was given
        start = 0
        named = False
        for i, word in enumerate(words):
            named = named or bool(re.search(r"[<:]", word))
            following = words[i + 1] if i + 1 < len(words) else ""
            if "@" not in word:
                # Part of a name
                continue

            address = is_email(word)
            if not address:
                continue

            if following and (
                # Pat "old@example.com" Doe <user@example.com>
                (word.endswith('"') and i in in_name)
                # Me@example.com <user@example.com>
                or (following[0] in "<:" and not named)
                # C@k3MiX Jr <user@example.com>
                or ("." not in address["domain"] and i < last_named)
            ):
                # This is only the name of the address that follows
                continue

            # An address ends the entry
            entries.append(" ".join([*words[start:i], word]))
            start = i + 1
            named = False

        # Keep what is left, so it can be reported.  Plain words are listed one
        # by one.  Punctuation on its own is ignored
        entry = " ".join(words[start:])
        rest = [entry] if re.search("[@<]", entry) else entry.split()
        entries += [item for item in rest if re.search(r"\w", item)]

    # Punctuation is still reported when there is nothing else
    return entries or list(filter(bool, re.split(STRING_DELIMITERS, text)))


def remove_list_brackets(text: str) -> str:
    """Remove the square brackets around lists of emails.

    - ``[a@b.ca], [b@b.ca]`` becomes ``a@b.ca, b@b.ca``
    - Brackets that are part of a name are kept (``Pat [Ops] <a@b.ca>``)
    """
    if "[" not in text:
        # There is nothing to remove
        return text

    # A comma takes the place of each bracket, so that one list never runs
    # into the next ([a@b.ca][b@b.ca])
    return EMAIL_LISTS_RE.sub(
        lambda lists: (
            lists.group("quoted")
            or EMAIL_LIST_BRACKET_RE.sub(
                lambda match: match.group(1) or ",", lists.group()
            )
        ),
        text,
    ).strip(EMAIL_DELIMITERS)


def parse_emails(
    *args: Any,
    store_unparseable: bool = True,
    unique: bool = False,
    **kwargs: Any,
) -> list[str]:
    """Takes strings (or lists of them) and returns a list of the emails found.

    - Commas, semicolons and spaces separate one email from the next
    - An email may have a name: ``Name <user@example.com>`` or
      ``Name: user@example.com``. The name is kept in the entry returned
    - Double quotes around a whole list are removed, and so are square
      brackets around one or more lists
    - Each entry is one that is_email() accepts, or one it refuses as a whole

    Args:
        store_unparseable (bool): Also return the entries that could not be
            read as an email, so they can be reported. When False, only the
            ones that is_email() accepts are returned.
        unique (bool): Only list each address once. The first entry is kept,
            even if a later one has a different name.
    """

    result = []
    for arg in flatten_values(*args):
        if not isinstance(arg, str):
            continue

        result += [
            entry
            for entry in split_emails(remove_list_brackets(arg.strip()))
            if store_unparseable or is_email(entry)
        ]

    if unique:
        # Keep the first entry of each address
        found = {}
        for entry in result:
            email = is_email(entry)
            found.setdefault(email["full_email"] if email else entry, entry)

        result = list(found.values())

    return result


def parse_sender(sender: Any) -> Optional[tuple[str, str]]:
    """Read who a message is from: a name, an address, or both.

    - Returns the name and the address. One that wasn't given is empty
    - Returns None if there is more than one address, or one that can't be
      used. It should be refused, so that mail is never quietly sent from
      another address instead
    - Commas, semicolons and spaces at either end are ignored
    - A number (YAML may hand us one) is read as text
    """
    if sender is None:
        return ("", "")

    if not isinstance(sender, (str, int, float)):
        # Nothing else can be read as text
        return None

    # Read the sender the same way as a list of recipients
    text = str(sender).strip(EMAIL_DELIMITERS)
    if "@" not in text:
        # This can only be a name
        return (text, "")

    if len(parse_emails(text, store_unparseable=False)) > 1:
        return None

    result = is_email(text)
    if result:
        name = result["name"]
        if not EMAIL_QUOTED_NAME_RE.match(text):
            # A comma between the name and the address only separates them
            # ("Chris Caron, a@b.ca"), so it is not kept in the name.  One
            # inside of double quotes ("ACME," <a@b.ca>) is part of it
            name = name.rstrip(" ,;")

        return (name, result["full_email"])

    # A word with a dot after its @ (pat@bad..ca) is an address that can't be
    # used.  Anything else is a name, such as "Ops @ Home"
    return None if re.search(r"@[^\s@]+\.\w", text) else (text, "")


def format_sender(
    address: str, name: Optional[str], default: Optional[str]
) -> str:
    """Write who a message is from, for the from= option of a URL.

    - ``default`` is the address used when from= does not have one. There is
      no need to write that one, so only the name is returned (if any)
    - A name such as "old@example.com" would be mistaken for the address, so
      it is always written next to the real one
    """
    if address == default and (not name or parse_sender(name) == (name, "")):
        return name or ""

    return format_email(address, name)


def rename_sender(sender: Any, name: str) -> str:
    """Give a sender another name, for the services that have a name= option.

    - A name next to the sender's address is replaced
    - A sender that is only a name is kept (``Bob <Joe>``)
    - One that parse_sender() refuses is returned as it was, so that it is
      still refused when it is used
    """
    result = parse_sender(sender)
    if result is None:
        return sender

    current = result[1] or result[0]
    return format_email(current, name) if current else name


def url_assembly(encode=False, **kwargs):
    """This function reverses the parse_url() function by taking in the
    provided result set and re-assembling a URL.

    Text is used as it is unless encode is set. A URLDecodedStr is always
    encoded, since it would otherwise be decoded again by the next reader.
    """

    def _encode_decoded(content, safe=""):
        # Keep the symbols a login may hold as they are normally typed
        return (
            quote(content, safe=safe + URL_LOGIN_SAFE_CHARS)
            if isinstance(content, URLDecodedStr)
            else content
        )

    quote_ = quote if encode else _encode_decoded

    # Only an IPv6 address may hold a colon; any other one is not a port
    host = kwargs.get("host") or ""
    host_safe = "[]:" if is_ipaddr(host, ipv4=False) else ""

    # Determine Authentication
    auth = ""
    if kwargs.get("user") is not None and kwargs.get("password") is not None:
        auth = "{user}:{password}@".format(
            user=quote_(kwargs.get("user"), safe=""),
            password=quote_(kwargs.get("password"), safe=""),
        )

    elif kwargs.get("user") is not None:
        auth = "{user}@".format(
            user=quote_(kwargs.get("user"), safe=""),
        )

    return "{schema}://{auth}{hostname}{port}{fullpath}{params}".format(
        schema="" if not kwargs.get("schema") else kwargs.get("schema"),
        auth=auth,
        # Only a decoded hostname is encoded, since we're otherwise expecting
        # it to be a valid one. An IPv6 address keeps its brackets.
        hostname=_encode_decoded(host, safe=host_safe),
        # A port of 0 is a real value, so only a None or empty port is
        # left out.
        port=(
            ""
            if kwargs.get("port") in (None, "")
            else ":{}".format(kwargs.get("port"))
        ),
        # parse_url() sets fullpath to None for a URL without a path, so
        # treat it the same as a missing one.
        fullpath=quote_(kwargs.get("fullpath") or "", safe="/"),
        params=(
            ""
            if not kwargs.get("qsd")
            else "?{}".format(urlencode(kwargs.get("qsd")))
        ),
    )


def urlencode(query, doseq=False, safe="", encoding=None, errors=None):
    """Convert a mapping object or a sequence of two-element tuples.

    Wrapper to Python's unquote while remaining compatible with both
    Python 2 & 3 since the reference to this function changed between
    versions.

    The resulting string is a series of key=value pairs separated by '&'
    characters, where both key and value are quoted using the quote()
    function.

    Note: If the dictionary entry contains an entry that is set to None
          it is not included in the final result set. If you want to
          pass in an empty variable, set it to an empty string.

    Args:
        query (str): The dictionary to encode
        doseq (:obj:`bool`, optional): Handle sequences
        safe (:obj:`str`): non-ascii characters and URI specific ones that
            you do not wish to escape (if detected). Setting this string
            to an empty one causes everything to be escaped.
        encoding (:obj:`str`, optional): encoding type
        errors (:obj:`str`, errors): how to handle invalid character found
            in encoded string (defined by encoding)

    Returns:
        str: The escaped parameters returned as a string
    """
    # Tidy query by eliminating any records set to None
    query_ = {k: v for (k, v) in query.items() if v is not None}
    # Use quote (not quote_plus) so spaces become %20 rather than +.
    # Apprise's parse_qsd intentionally leaves + raw (it is a reserved
    # character in tokens/passwords), so values encoded with + can never
    # round-trip cleanly.  %20 is decoded correctly by unquote() and is
    # safe across all Apprise plugin URL round-trips.
    return _urlencode(
        query_,
        doseq=doseq,
        safe=safe,
        encoding=encoding,
        errors=errors,
        quote_via=quote,
    )


def find_urls(text: str) -> list[str]:
    """Return the detected URLs.

    - A URL runs from its schema to the first place where up to 32
      delimiters lead into another schema, or to the end of the text.
    - It never runs past a new line.
    - The regular expression scans to the end of the line again for every
      schema that fails, which takes time that grows with the square of
      the text's length. Here each position is looked at a set number of
      times instead.
    """
    # Where a URL may end before another: anywhere in the last 32
    # characters of a delimiter run that leads into a schema, kept as
    # (first position, one past the last).
    spans = []
    for run in URL_DELIMITER_RUN_RE.finditer(text):
        if URL_NEXT_SCHEMA_RE.match(text, run.end()):
            spans.append((max(run.start(), run.end() - 32), run.end()))

    # The end of the text also ends a URL; like "$", that includes the
    # place just before a new line that closes the text.
    tail = len(text) - 1 if text.endswith("\n") else len(text)

    # Each URL stops at the first new line after its schema.
    newlines = [index for index, char in enumerate(text) if char == "\n"]
    highs = [high for _, high in spans]

    found = []
    # Where the last URL found ended; the next one starts after it.
    resume = 0
    for start in URL_START_RE.finditer(text):
        if start.start() < resume:
            # Part of the URL just found.
            continue

        # The text after the schema's "://".
        body = start.end()

        # The first new line at or after the body, if any.
        index = bisect_left(newlines, body)
        limit = newlines[index] if index < len(newlines) else None

        # The first place to end at or after the body: in a delimiter
        # span, or at the end of the text. The body always starts before
        # any new line that closes the text, so it never starts past it.
        index = bisect_right(highs, body)
        ends = [max(spans[index][0], body)] if index < len(spans) else []
        ends.append(tail)

        ends = [end for end in ends if limit is None or end <= limit]
        if not ends:
            # It cannot end on its own line, so it is not a URL.
            continue

        resume = min(ends)
        found.append(text[start.start() : resume])

    return found


def parse_urls(*args, store_unparseable=True, **kwargs):
    """Takes a string containing URLs separated by commas, semicolons and/or
    spaces and returns a list."""

    result = []
    for arg in flatten_values(*args):
        if isinstance(arg, str) and arg:
            result_ = find_urls(arg.rstrip()) if "://" in arg else []
            if result_:
                result += result_

            elif not result_ and store_unparseable:
                # Keep invalid values so callers can report them to the user.
                result += list(filter(bool, re.split(STRING_DELIMITERS, arg)))

    return result


def parse_list(*args, cast=None, allow_whitespace=True, sort=True):
    """Split strings and nested containers into a list of values.

    Results are unique and sorted by default. Set ``sort=False`` to preserve
    their order and duplicates. Accepted delimiters include whitespace,
    slashes, commas, semicolons, and pipes.

    ``parse_list('.mkv, .iso, .avi')`` becomes:
        ['.mkv', '.iso', '.avi']

    ``parse_list('.mkv, .iso, .avi', ['.avi', '.mp4'])`` becomes:
        ['.mkv', '.iso', '.avi', '.mp4']
    """

    result = []
    for arg in args:
        if not isinstance(arg, (str, set, list, bool, tuple)) and arg and cast:
            arg = cast(arg)

        # Only top-level values are cast; inside a list, strings are kept
        # and anything else is skipped
        for value in flatten_values(arg):
            if isinstance(value, str):
                entries = re.split(
                    (
                        STRING_DELIMITERS
                        if allow_whitespace
                        else STRING_DELIMITERS_NO_WS
                    ),
                    value,
                )

                # The entries of decoded text are decoded too
                result += (
                    map(URLDecodedStr, entries)
                    if isinstance(value, URLDecodedStr)
                    else entries
                )

    # Remove empty entries; sorting also removes duplicates.
    if sort:
        return (
            sorted(filter(bool, set(result)))
            if allow_whitespace
            else sorted({x.strip() for x in result if x.strip()})
        )
    return (
        list(filter(bool, result))
        if allow_whitespace
        else [x.strip() for x in result if x.strip()]
    )


def parse_paths(*args: Union[str, Iterable[str]]) -> list[str]:
    """Split folder and file paths into a list, keeping their order.

    - A string is split where one path ends (see PATH_DELIMITERS_RE), so
      spaces inside a folder name are kept.
    - A list already holds one path per entry; each is kept whole, so it
      may even hold a comma.

    ``parse_paths('/srv/my folder /srv/b, .git')`` becomes:
        ['/srv/my folder', '/srv/b', '.git']
    """

    result = []
    for arg in args:
        # Split a string where each path ends; a list is already split
        entries = (
            PATH_DELIMITERS_RE.split(arg) if isinstance(arg, str) else arg
        )

        # Trim each entry and drop the empty ones.  os.fspath() also takes
        # a pathlib.Path, and raises TypeError for anything that is not a
        # path at all
        result += [
            entry
            for entry in (os.fspath(entry).strip() for entry in entries)
            if entry
        ]

    return result


def validate_regex(value, regex=r"[^\s]+", flags=re.I, strip=True, fmt=None):
    """A lot of the tokens, secrets, api keys, etc all have some regular
    expression validation they support.  This hashes the regex after it's
    compiled and returns it's content if matched, otherwise it returns None.

    This function greatly increases performance as it prevents apprise modules
    from having to pre-compile all of their regular expressions.

    value is the element being tested regex is the regular expression to be
    compiled and tested. By default  we extract the first chunk of code while
    eliminating surrounding  whitespace (if present)

    flags is the regular expression flags that should be applied format is used
    to alter the response format if the regular  expression matches. You
    identify your format using {tags}.  Effectively nesting your ID's between
    {}. Consider a regex of:   '(?P<year>[0-9]{2})[0-9]+(?P<value>[A-Z])' to
    which you could set your format up as '{value}-{year}'. This would
    substitute the matched groups and format a response.
    """

    if flags:
        # Regex String -> Flag Lookup Map
        map_ = {
            # Ignore Case
            "i": re.I,
            # Multi Line
            "m": re.M,
            # Dot Matches All
            "s": re.S,
            # Locale Dependant
            "L": re.L,
            # Unicode Matching
            "u": re.U,
            # Verbose
            "x": re.X,
        }

        if isinstance(flags, str):
            # Convert a string of regular expression flags into their
            # respected integer (expected) Python values and perform
            # a bit-wise or on each match found:
            flags = reduce(
                lambda x, y: x | y, [0] + [map_[f] for f in flags if f in map_]
            )

    else:
        # Handles None/False/'' cases
        flags = 0

    # A key is used to store our compiled regular expression
    key = f"{regex}{flags}"

    if key not in REGEX_VALIDATE_LOOKUP:
        REGEX_VALIDATE_LOOKUP[key] = re.compile(regex, flags)

    # Perform our lookup usig our pre-compiled result
    try:
        result = REGEX_VALIDATE_LOOKUP[key].match(value)
        if not result:
            # let outer exception handle this
            raise TypeError

        if fmt:
            # Map our format back to our response
            value = fmt.format(**result.groupdict())

    except (TypeError, AttributeError):
        return None

    # Return our response
    return value.strip() if strip else value
