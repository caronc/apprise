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

from datetime import tzinfo
from email.header import decode_header, make_header
import errno
from inspect import cleandoc

# Disable logging for a cleaner testing output
import logging
import os
from pathlib import PurePosixPath
import platform
import random
import re
import sys
import tempfile
import time
import unicodedata
from unittest import mock
from urllib.parse import unquote

import pytest

from apprise import Apprise, NotificationManager, utils
from apprise.common import NotifyType
from apprise.tag import AppriseTag

logging.disable(logging.CRITICAL)

# Ensure we don't create .pyc files for these tests
sys.dont_write_bytecode = True

# Grant access to our Notification Manager Singleton
N_MGR = NotificationManager()


def test_parse_qsd():
    "utils: parse_qsd() testing"

    result = utils.parse.parse_qsd("a=1&b=&c&d=abcd")
    assert isinstance(result, dict)
    assert len(result) == 4
    assert "qsd" in result
    assert "qsd+" in result
    assert "qsd-" in result
    assert "qsd:" in result

    assert len(result["qsd"]) == 4
    assert "a" in result["qsd"]
    assert "b" in result["qsd"]
    assert "c" in result["qsd"]
    assert "d" in result["qsd"]

    assert len(result["qsd-"]) == 0
    assert len(result["qsd+"]) == 0
    assert len(result["qsd:"]) == 0


def test_parse_url_general():
    "utils: parse_url() testing"

    result = utils.parse.parse_url("http://hostname")
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert result["url"] == "http://hostname"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # GitHub Ticket 1234 - Unparseable Hostname
    result = utils.parse.parse_url("http://5t4m59hl-34343.euw.devtunnels.ms")
    assert result["schema"] == "http"
    assert result["host"] == "5t4m59hl-34343.euw.devtunnels.ms"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert result["url"] == "http://5t4m59hl-34343.euw.devtunnels.ms"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    result = utils.parse.parse_url("http://hostname/")
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["query"] is None
    assert result["url"] == "http://hostname/"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # colon after hostname without port number is no good
    assert utils.parse.parse_url("http://hostname:") is None

    # An invalid port
    result = utils.parse.parse_url(
        "http://hostname:invalid", verify_host=False, strict_port=True
    )
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == "invalid"
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert result["url"] == "http://hostname:invalid"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # However if we don't verify the host, it is okay
    result = utils.parse.parse_url("http://hostname:", verify_host=False)
    assert result["schema"] == "http"
    assert result["host"] == "hostname:"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert result["url"] == "http://hostname:"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # A port of Zero is not valid with strict port checking
    assert utils.parse.parse_url("http://hostname:0", strict_port=True) is None

    # Without strict port checking however, it is okay
    result = utils.parse.parse_url("http://hostname:0", strict_port=False)
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == 0
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert result["url"] == "http://hostname:0"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # A negative port is not valid
    assert (
        utils.parse.parse_url("http://hostname:-92", strict_port=True) is None
    )
    result = utils.parse.parse_url(
        "http://hostname:-92", verify_host=False, strict_port=True
    )
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == -92
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert result["url"] == "http://hostname:-92"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # A password may contain colons; only the first one separates it
    # from the user
    result = utils.parse.parse_url("http://user:p:ss:word@hostname/path")
    assert result["user"] == "user"
    assert result["password"] == "p:ss:word"
    assert result["host"] == "hostname"
    assert result["url"] == "http://user:p:ss:word@hostname/path"

    # A port that is too large is not valid
    assert (
        utils.parse.parse_url("http://hostname:65536", strict_port=True)
        is None
    )

    # This is an accetable port (the maximum)
    result = utils.parse.parse_url("http://hostname:65535", strict_port=True)
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == 65535
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert result["url"] == "http://hostname:65535"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # This is an accetable port (the maximum)
    result = utils.parse.parse_url("http://hostname:1", strict_port=True)
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == 1
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert result["url"] == "http://hostname:1"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # A port that was identfied as a string is invalid
    assert (
        utils.parse.parse_url("http://hostname:invalid", strict_port=True)
        is None
    )
    result = utils.parse.parse_url(
        "http://hostname:invalid", verify_host=False, strict_port=True
    )
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == "invalid"
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert result["url"] == "http://hostname:invalid"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    result = utils.parse.parse_url(
        "http://hostname:invalid", verify_host=False, strict_port=False
    )
    assert result["schema"] == "http"
    assert result["host"] == "hostname:invalid"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert result["url"] == "http://hostname:invalid"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    result = utils.parse.parse_url(
        "http://hostname:invalid?key=value&-minuskey=mvalue",
        verify_host=False,
        strict_port=False,
    )
    assert result["schema"] == "http"
    assert result["host"] == "hostname:invalid"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert result["url"] == "http://hostname:invalid"
    assert unquote(result["qsd"]["-minuskey"]) == "mvalue"
    assert unquote(result["qsd"]["key"]) == "value"
    assert unquote(result["qsd-"]["minuskey"]) == "mvalue"
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # Handling of floats
    assert (
        utils.parse.parse_url("http://hostname:4.2", strict_port=True) is None
    )
    result = utils.parse.parse_url(
        "http://hostname:4.2", verify_host=False, strict_port=True
    )
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == "4.2"
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert result["url"] == "http://hostname:4.2"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # A Port of zero is not acceptable for a regular hostname
    assert utils.parse.parse_url("http://hostname:0", strict_port=True) is None

    # No host verification (zero is an acceptable port when this is the case
    result = utils.parse.parse_url("http://hostname:0", verify_host=False)
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == 0
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert result["url"] == "http://hostname:0"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    result = utils.parse.parse_url(
        "http://[2001:db8:002a:3256:adfe:05c0:0003:0006]:8080",
        verify_host=False,
    )
    assert result["schema"] == "http"
    assert result["host"] == "[2001:db8:002a:3256:adfe:05c0:0003:0006]"
    assert result["port"] == 8080
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert (
        result["url"] == "http://[2001:db8:002a:3256:adfe:05c0:0003:0006]:8080"
    )
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # An IPv6 address with a port is read in any case, and with an IPv4
    # address inside it
    result = utils.parse.parse_url("json://[2001:DB8::1]:8080/path")
    assert result["host"] == "[2001:DB8::1]"
    assert result["port"] == 8080
    assert result["fullpath"] == "/path"

    result = utils.parse.parse_url("json://[::ffff:192.168.1.1]:8080")
    assert result["host"] == "[::ffff:192.168.1.1]"
    assert result["port"] == 8080

    # Brackets that hold no address are still refused
    assert utils.parse.parse_url("json://[zz]:8080") is None

    result = utils.parse.parse_url(
        "http://hostname:0", verify_host=False, strict_port=True
    )
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == 0
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert result["url"] == "http://hostname:0"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    result = utils.parse.parse_url("http://hostname/?-KeY=Value")
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["query"] is None
    assert result["url"] == "http://hostname/"
    assert "-key" in result["qsd"]
    assert unquote(result["qsd"]["-key"]) == "Value"
    assert "KeY" in result["qsd-"]
    assert unquote(result["qsd-"]["KeY"]) == "Value"
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    result = utils.parse.parse_url("http://hostname/?+KeY=Value")
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["query"] is None
    assert result["url"] == "http://hostname/"
    assert "+key" in result["qsd"]
    assert "KeY" in result["qsd+"]
    assert result["qsd+"]["KeY"] == "Value"
    assert result["qsd-"] == {}
    assert result["qsd:"] == {}

    result = utils.parse.parse_url("http://hostname/?:kEy=vALUE")
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["query"] is None
    assert result["url"] == "http://hostname/"
    assert ":key" in result["qsd"]
    assert "kEy" in result["qsd:"]
    assert result["qsd:"]["kEy"] == "vALUE"
    assert result["qsd+"] == {}
    assert result["qsd-"] == {}

    result = utils.parse.parse_url(
        "http://hostname/?+KeY=ValueA&-kEy=ValueB&KEY=Value%20+C&:colon=y"
    )
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["query"] is None
    assert result["url"] == "http://hostname/"
    assert "+key" in result["qsd"]
    assert "-key" in result["qsd"]
    assert ":colon" in result["qsd"]
    assert result["qsd:"]["colon"] == "y"
    assert "key" in result["qsd"]
    assert "KeY" in result["qsd+"]
    assert result["qsd+"]["KeY"] == "ValueA"
    assert "kEy" in result["qsd-"]
    assert result["qsd-"]["kEy"] == "ValueB"
    assert result["qsd"]["key"] == "Value +C"
    assert result["qsd"]["+key"] == result["qsd+"]["KeY"]
    assert result["qsd"]["-key"] == result["qsd-"]["kEy"]

    result = utils.parse.parse_url(
        "http://hostname/?+KeY=ValueA&-kEy=ValueB&KEY=Value%20+C&:colon=y",
        plus_to_space=True,
    )
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["query"] is None
    assert result["url"] == "http://hostname/"
    assert "+key" in result["qsd"]
    assert "-key" in result["qsd"]
    assert ":colon" in result["qsd"]
    assert result["qsd:"]["colon"] == "y"
    assert "key" in result["qsd"]
    assert "KeY" in result["qsd+"]
    assert result["qsd+"]["KeY"] == "ValueA"
    assert "kEy" in result["qsd-"]
    assert result["qsd-"]["kEy"] == "ValueB"
    assert result["qsd"]["key"] == "Value  C"
    assert result["qsd"]["+key"] == result["qsd+"]["KeY"]
    assert result["qsd"]["-key"] == result["qsd-"]["kEy"]

    result = utils.parse.parse_url("http://hostname////")
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["query"] is None
    assert result["url"] == "http://hostname/"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    result = utils.parse.parse_url("http://hostname:40////")
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == 40
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["query"] is None
    assert result["url"] == "http://hostname:40/"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    result = utils.parse.parse_url("HTTP://HoStNaMe:40/test.php")
    assert result["schema"] == "http"
    assert result["host"] == "HoStNaMe"
    assert result["port"] == 40
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] == "/test.php"
    assert result["path"] == "/"
    assert result["query"] == "test.php"
    assert result["url"] == "http://HoStNaMe:40/test.php"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    result = utils.parse.parse_url("HTTPS://user@hostname/test.py")
    assert result["schema"] == "https"
    assert result["host"] == "hostname"
    assert result["port"] is None
    assert result["user"] == "user"
    assert result["password"] is None
    assert result["fullpath"] == "/test.py"
    assert result["path"] == "/"
    assert result["query"] == "test.py"
    assert result["url"] == "https://user@hostname/test.py"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    result = utils.parse.parse_url("  HTTPS://///user@@@hostname///test.py  ")
    assert result["schema"] == "https"
    assert result["host"] == "hostname"
    assert result["port"] is None
    assert result["user"] == "user"
    assert result["password"] is None
    assert result["fullpath"] == "/test.py"
    assert result["path"] == "/"
    assert result["query"] == "test.py"
    assert result["url"] == "https://user@hostname/test.py"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    result = utils.parse.parse_url(
        "HTTPS://user:password@otherHost/full///path/name/",
    )
    assert result["schema"] == "https"
    assert result["host"] == "otherHost"
    assert result["port"] is None
    assert result["user"] == "user"
    assert result["password"] == "password"
    assert result["fullpath"] == "/full/path/name/"
    assert result["path"] == "/full/path/name/"
    assert result["query"] is None
    assert result["url"] == "https://user:password@otherHost/full/path/name/"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    result = utils.parse.parse_url(
        "HTTPS://hostname/a/path/ending/with/slash/?key=value",
    )
    assert result["schema"] == "https"
    assert result["host"] == "hostname"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] == "/a/path/ending/with/slash/"
    assert result["path"] == "/a/path/ending/with/slash/"
    assert result["query"] is None
    assert result["url"] == "https://hostname/a/path/ending/with/slash/"
    assert result["qsd"] == {"key": "value"}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # Handle garbage
    assert utils.parse.parse_url(None) is None

    result = utils.parse.parse_url(
        "mailto://user:password@otherHost/lead2gold@gmail.com"
        + "?from=test@test.com&name=Chris%20Caron&format=text"
    )
    assert result["schema"] == "mailto"
    assert result["host"] == "otherHost"
    assert result["port"] is None
    assert result["user"] == "user"
    assert result["password"] == "password"
    assert unquote(result["fullpath"]) == "/lead2gold@gmail.com"
    assert result["path"] == "/"
    assert unquote(result["query"]) == "lead2gold@gmail.com"
    assert (
        unquote(result["url"])
        == "mailto://user:password@otherHost/lead2gold@gmail.com"
    )
    assert len(result["qsd"]) == 3
    assert "name" in result["qsd"]
    assert unquote(result["qsd"]["name"]) == "Chris Caron"
    assert "from" in result["qsd"]
    assert unquote(result["qsd"]["from"]) == "test@test.com"
    assert "format" in result["qsd"]
    assert unquote(result["qsd"]["format"]) == "text"
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # Test Passwords with question marks ?; not supported
    result = utils.parse.parse_url("http://user:pass.with.?question@host")
    assert result is None

    # just hostnames
    result = utils.parse.parse_url("nuxref.com")
    assert result["schema"] == "http"
    assert result["host"] == "nuxref.com"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert result["url"] == "http://nuxref.com"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # just host and path
    result = utils.parse.parse_url("invalid/host")
    assert result["schema"] == "http"
    assert result["host"] == "invalid"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] == "/host"
    assert result["path"] == "/"
    assert result["query"] == "host"
    assert result["url"] == "http://invalid/host"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # just all out invalid
    assert utils.parse.parse_url("?") is None
    assert utils.parse.parse_url("/") is None

    # Test some illegal strings
    result = utils.parse.parse_url(object, verify_host=False)
    assert result is None
    result = utils.parse.parse_url(None, verify_host=False)
    assert result is None

    # Just a schema; invalid host
    result = utils.parse.parse_url("test://")
    assert result is None

    # Do it again without host validation
    result = utils.parse.parse_url("test://", verify_host=False)
    assert result["schema"] == "test"
    # It's worth noting that the hostname is an empty string and is NEVER set
    # to None if it wasn't specified.
    assert result["host"] == ""
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    assert result["url"] == "test://"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    result = utils.parse.parse_url("testhostname")
    assert result["schema"] == "http"
    assert result["host"] == "testhostname"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    # The default_schema kicks in here
    assert result["url"] == "http://testhostname"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    result = utils.parse.parse_url("example.com", default_schema="unknown")
    assert result["schema"] == "unknown"
    assert result["host"] == "example.com"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    # The default_schema kicks in here
    assert result["url"] == "unknown://example.com"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # An empty string without a hostame is still valid if verify_host is set
    result = utils.parse.parse_url("", verify_host=False)
    assert result["schema"] == "http"
    assert result["host"] == ""
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] is None
    assert result["path"] is None
    assert result["query"] is None
    # The default_schema kicks in here
    assert result["url"] == "http://"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # A messed up URL
    result = utils.parse.parse_url("test://:@/", verify_host=False)
    assert result["schema"] == "test"
    assert result["host"] == ""
    assert result["port"] is None
    assert result["user"] == ""
    assert result["password"] == ""
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["query"] is None
    assert result["url"] == "test://:@/"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    result = utils.parse.parse_url(
        "crazy://:@//_/@^&/jack.json", verify_host=False
    )
    assert result["schema"] == "crazy"
    assert result["host"] == ""
    assert result["port"] is None
    assert result["user"] == ""
    assert result["password"] == ""
    assert unquote(result["fullpath"]) == "/_/@^&/jack.json"
    assert unquote(result["path"]) == "/_/@^&/"
    assert result["query"] == "jack.json"
    assert unquote(result["url"]) == "crazy://:@/_/@^&/jack.json"
    assert result["qsd"] == {}
    assert result["qsd-"] == {}
    assert result["qsd+"] == {}
    assert result["qsd:"] == {}

    # Sanitizing
    result = utils.parse.parse_url(
        "hTTp://hostname/?+KeY=ValueA&-kEy=ValueB&KEY=Value%20+C&:cOlON=YeS",
        sanitize=False,
    )

    assert len(result["qsd-"]) == 1
    assert len(result["qsd+"]) == 1
    assert len(result["qsd"]) == 4
    assert len(result["qsd:"]) == 1

    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["query"] is None
    assert result["url"] == "http://hostname/"
    assert "+KeY" in result["qsd"]
    assert "-kEy" in result["qsd"]
    assert ":cOlON" in result["qsd"]
    assert result["qsd:"]["cOlON"] == "YeS"
    assert "key" not in result["qsd"]
    assert "KeY" in result["qsd+"]
    assert result["qsd+"]["KeY"] == "ValueA"
    assert "kEy" in result["qsd-"]
    assert result["qsd-"]["kEy"] == "ValueB"
    assert result["qsd"]["KEY"] == "Value +C"
    assert result["qsd"]["+KeY"] == result["qsd+"]["KeY"]
    assert result["qsd"]["-kEy"] == result["qsd-"]["kEy"]

    # Testing Defect 1264 - whitespaces in url
    result = utils.parse.parse_url(
        "posts://example.com/my endpoint?-token=ab cdefg"
    )

    assert len(result["qsd-"]) == 1
    assert len(result["qsd+"]) == 0
    assert len(result["qsd"]) == 1
    assert len(result["qsd:"]) == 0

    assert result["schema"] == "posts"
    assert result["host"] == "example.com"
    assert result["port"] is None
    assert result["user"] is None
    assert result["password"] is None
    assert result["fullpath"] == "/my%20endpoint"
    assert result["path"] == "/"
    assert result["query"] == "my%20endpoint"
    assert result["url"] == "posts://example.com/my%20endpoint"
    assert "-token" in result["qsd"]
    assert result["qsd-"]["token"] == "ab cdefg"

    # Testing Defect 1672 - reserved characters in URL paths
    url = "https://cdn.jsdelivr.net/gh/Cleanuparr/Cleanuparr@main/Logo/256.png"
    result = utils.parse.parse_url(url)
    assert result["fullpath"] == "/gh/Cleanuparr/Cleanuparr@main/Logo/256.png"
    assert result["url"] == url

    # RFC 3986 path characters must survive a parse_url() round trip because
    # some services distinguish literal characters from encoded ones.
    url = "https://example.com/a:b@c!d$e&f'g(h)i*j+k=n/file.txt"
    result = utils.parse.parse_url(url)
    assert result["fullpath"] == "/a:b@c!d$e&f'g(h)i*j+k=n/file.txt"
    assert result["url"] == url

    # Keep commas and semicolons encoded because Apprise uses them as path/list
    # delimiters. Otherwise path data such as a Home Assistant target list
    # could become extra segments. Related regressions have dedicated plugin
    # tests.
    result = utils.parse.parse_url("https://example.com/a,b;c/file.txt")
    assert result["fullpath"] == "/a%2Cb%3Bc/file.txt"

    # Characters outside an RFC 3986 path segment must remain encoded when the
    # safe list is expanded.
    result = utils.parse.parse_url("https://example.com/a b/c[1]#/file.txt")
    assert "%20" in result["fullpath"]
    assert "[" not in result["fullpath"]
    assert "]" not in result["fullpath"]

    # An encoded slash belongs to its segment and must not become a
    # separator, while a literal slash still splits the path.
    result = utils.parse.parse_url(
        "https://example.com/api/v4/projects/my%2Frepo/file%2fname"
    )
    assert result["fullpath"] == "/api/v4/projects/my%2Frepo/file%2Fname"
    assert result["query"] == "file%2Fname"


def test_parse_url_markdown_content():
    """
    utils: parse_url() with unmatched-bracket content (GH#1693)
    """
    # Content whose host portion carries an unmatched '[' (for example from
    # Markdown link syntax) makes the underlying urlparse() raise
    # "Invalid IPv6 URL". parse_url() documents that it returns None when
    # content cannot be extracted, so that ValueError must not propagate.
    assert (
        utils.parse.parse_url("**bold** and [link](https://example.com)")
        is None
    )
    assert utils.parse.parse_url("text with [unclosed bracket") is None


def test_parse_url_path_no_redos():
    "utils: parse_url() does not regress into slow/backtracking behavior"

    # Escaping uses linear-time table lookups. This guards against a future
    # regex-based implementation backtracking on untrusted paths.
    segment = "%40%3A%21%24%26%27%28%29%2A%2B%2C%3B%3D-a" * 5000
    url = f"https://example.com/{segment}/file.txt?foo=bar"

    start = time.time()
    result = utils.parse.parse_url(url)
    elapsed = time.time() - start

    assert result is not None
    # The generous limit allows slower CI while catching nonlinear behavior.
    assert elapsed < 5.0


def test_parse_url_whitespace_no_redos():
    "utils: parse_url() stays fast on long runs of whitespace"

    start = time.time()
    # Exercise whitespace around each URL component.
    assert utils.parse.parse_url(" " * 5000 + "json://h/?a\n!") is None
    assert utils.parse.parse_url("json://h/?a=" + " " * 50000 + "\n!") is None
    assert utils.parse.parse_url("json://" + " " * 50000 + "\n?") is None
    # An empty ? after a long run of slashes is dropped
    assert utils.parse.parse_url("json:" + "/" * 50000 + "?") is None
    # A long run of slashes is not retried one slash at a time; the line
    # break stops the URL from matching, which is what forces a retry
    assert utils.parse.parse_url("json:" + "/" * 50000 + "?a\n!") is None
    elapsed = time.time() - start

    # The generous limit allows slower CI while catching nonlinear behavior.
    assert elapsed < 5.0

    # The slashes before a ? still allow for a URL without a host
    result = utils.parse.parse_url("json:///?to=a", verify_host=False)
    assert result["schema"] == "json"
    assert result["host"] == ""
    assert result["qsd"] == {"to": "a"}

    # Surrounding whitespace is still ignored
    result = utils.parse.parse_url("  \t json://host/path?to=a \r\n")
    assert result["schema"] == "json"
    assert result["host"] == "host"
    assert result["fullpath"] == "/path"
    assert result["qsd"] == {"to": "a"}

    # A trailing ? with nothing after it is ignored, with or without
    # trailing whitespace
    for url in ("json://host/?", "json://host/? "):
        result = utils.parse.parse_url(url)
        assert result["host"] == "host"
        assert result["fullpath"] == "/"
        assert result["qsd"] == {}


def test_parse_url_simple():
    "utils: parse_url() testing"

    result = utils.parse.parse_url("http://hostname", simple=True)
    assert len(result) == 3
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["url"] == "http://hostname"

    result = utils.parse.parse_url("http://hostname/", simple=True)
    assert len(result) == 5
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["url"] == "http://hostname/"

    # colon after hostname without port number is no good
    assert utils.parse.parse_url("http://hostname:", simple=True) is None

    # An invalid port
    result = utils.parse.parse_url(
        "http://hostname:invalid",
        verify_host=False,
        strict_port=True,
        simple=True,
    )
    assert len(result) == 4
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == "invalid"
    assert result["url"] == "http://hostname:invalid"

    # However if we don't verify the host, it is okay
    result = utils.parse.parse_url(
        "http://hostname:", verify_host=False, simple=True
    )
    assert len(result) == 3
    assert result["schema"] == "http"
    assert result["host"] == "hostname:"
    assert result["url"] == "http://hostname:"

    # A port of Zero is not valid with strict port checking
    assert (
        utils.parse.parse_url(
            "http://hostname:0", strict_port=True, simple=True
        )
        is None
    )

    # Without strict port checking however, it is okay
    result = utils.parse.parse_url(
        "http://hostname:0", strict_port=False, simple=True
    )
    assert len(result) == 4
    assert result["schema"] == "http"
    assert result["port"] == 0
    assert result["host"] == "hostname"
    assert result["url"] == "http://hostname:0"

    # A negative port is not valid
    assert (
        utils.parse.parse_url(
            "http://hostname:-92", strict_port=True, simple=True
        )
        is None
    )
    result = utils.parse.parse_url(
        "http://hostname:-92", verify_host=False, strict_port=True, simple=True
    )
    assert len(result) == 4
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == -92
    assert result["url"] == "http://hostname:-92"

    # A port that is too large is not valid
    assert (
        utils.parse.parse_url(
            "http://hostname:65536", strict_port=True, simple=True
        )
        is None
    )

    # This is an accetable port (the maximum)
    result = utils.parse.parse_url(
        "http://hostname:65535", strict_port=True, simple=True
    )
    assert len(result) == 4
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == 65535
    assert result["url"] == "http://hostname:65535"

    # This is an accetable port (the maximum)
    result = utils.parse.parse_url(
        "http://hostname:1", strict_port=True, simple=True
    )
    assert len(result) == 4
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == 1
    assert result["url"] == "http://hostname:1"

    # A port that was identfied as a string is invalid
    assert (
        utils.parse.parse_url(
            "http://hostname:invalid", strict_port=True, simple=True
        )
        is None
    )
    result = utils.parse.parse_url(
        "http://hostname:invalid",
        verify_host=False,
        strict_port=True,
        simple=True,
    )
    assert len(result) == 4
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == "invalid"
    assert result["url"] == "http://hostname:invalid"

    result = utils.parse.parse_url(
        "http://hostname:invalid",
        verify_host=False,
        strict_port=False,
        simple=True,
    )
    assert len(result) == 3
    assert result["schema"] == "http"
    assert result["host"] == "hostname:invalid"
    assert result["url"] == "http://hostname:invalid"

    result = utils.parse.parse_url(
        "http://hostname:invalid?key=value&-minuskey=mvalue",
        verify_host=False,
        strict_port=False,
        simple=True,
    )
    assert len(result) == 4
    assert result["schema"] == "http"
    assert result["host"] == "hostname:invalid"
    assert result["url"] == "http://hostname:invalid"
    assert isinstance(result["qsd"], dict)
    assert len(result["qsd"]) == 2
    assert unquote(result["qsd"]["-minuskey"]) == "mvalue"
    assert unquote(result["qsd"]["key"]) == "value"

    # Handling of floats
    assert (
        utils.parse.parse_url(
            "http://hostname:4.2", strict_port=True, simple=True
        )
        is None
    )
    result = utils.parse.parse_url(
        "http://hostname:4.2", verify_host=False, strict_port=True, simple=True
    )
    assert len(result) == 4
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == "4.2"
    assert result["url"] == "http://hostname:4.2"

    # A Port of zero is not acceptable for a regular hostname
    assert (
        utils.parse.parse_url(
            "http://hostname:0", strict_port=True, simple=True
        )
        is None
    )

    # No host verification (zero is an acceptable port when this is the case
    result = utils.parse.parse_url(
        "http://hostname:0", verify_host=False, simple=True
    )
    assert len(result) == 4
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == 0
    assert result["url"] == "http://hostname:0"

    result = utils.parse.parse_url(
        "http://[2001:db8:002a:3256:adfe:05c0:0003:0006]:8080",
        verify_host=False,
        simple=True,
    )
    assert len(result) == 4
    assert result["schema"] == "http"
    assert result["host"] == "[2001:db8:002a:3256:adfe:05c0:0003:0006]"
    assert result["port"] == 8080
    assert (
        result["url"] == "http://[2001:db8:002a:3256:adfe:05c0:0003:0006]:8080"
    )

    result = utils.parse.parse_url(
        "http://hostname:0", verify_host=False, strict_port=True, simple=True
    )
    assert len(result) == 4
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == 0
    assert result["url"] == "http://hostname:0"

    result = utils.parse.parse_url("http://hostname/?-KeY=Value", simple=True)
    assert len(result) == 6
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["url"] == "http://hostname/"
    assert "-key" in result["qsd"]
    assert unquote(result["qsd"]["-key"]) == "Value"

    result = utils.parse.parse_url("http://hostname/?+KeY=Value", simple=True)
    assert len(result) == 6
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["url"] == "http://hostname/"
    assert "+key" in result["qsd"]
    assert result["qsd"]["+key"] == "Value"

    result = utils.parse.parse_url("http://hostname/?:kEy=vALUE", simple=True)
    assert len(result) == 6
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["url"] == "http://hostname/"
    assert ":key" in result["qsd"]
    assert result["qsd"][":key"] == "vALUE"

    result = utils.parse.parse_url(
        "http://hostname/?+KeY=ValueA&-kEy=ValueB&KEY=Value%20+C&:colon=y",
        simple=True,
    )
    assert len(result) == 6
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["url"] == "http://hostname/"
    assert "+key" in result["qsd"]
    assert "-key" in result["qsd"]
    assert ":colon" in result["qsd"]
    assert result["qsd"][":colon"] == "y"
    assert result["qsd"]["key"] == "Value +C"
    assert result["qsd"]["+key"] == "ValueA"
    assert result["qsd"]["-key"] == "ValueB"

    result = utils.parse.parse_url("http://hostname////", simple=True)
    assert len(result) == 5
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["url"] == "http://hostname/"

    result = utils.parse.parse_url("http://hostname:40////", simple=True)
    assert len(result) == 6
    assert result["schema"] == "http"
    assert result["host"] == "hostname"
    assert result["port"] == 40
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["url"] == "http://hostname:40/"

    result = utils.parse.parse_url("HTTP://HoStNaMe:40/test.php", simple=True)
    assert len(result) == 7
    assert result["schema"] == "http"
    assert result["host"] == "HoStNaMe"
    assert result["port"] == 40
    assert result["fullpath"] == "/test.php"
    assert result["path"] == "/"
    assert result["query"] == "test.php"
    assert result["url"] == "http://HoStNaMe:40/test.php"

    result = utils.parse.parse_url(
        "HTTPS://user@hostname/test.py", simple=True
    )
    assert len(result) == 7
    assert result["schema"] == "https"
    assert result["host"] == "hostname"
    assert result["user"] == "user"
    assert result["fullpath"] == "/test.py"
    assert result["path"] == "/"
    assert result["query"] == "test.py"
    assert result["url"] == "https://user@hostname/test.py"

    result = utils.parse.parse_url(
        "  HTTPS://///user@@@hostname///test.py  ", simple=True
    )
    assert len(result) == 7
    assert result["schema"] == "https"
    assert result["host"] == "hostname"
    assert result["user"] == "user"
    assert result["fullpath"] == "/test.py"
    assert result["path"] == "/"
    assert result["query"] == "test.py"
    assert result["url"] == "https://user@hostname/test.py"

    result = utils.parse.parse_url(
        "HTTPS://user:password@otherHost/full///path/name/",
        simple=True,
    )
    assert len(result) == 7
    assert result["schema"] == "https"
    assert result["host"] == "otherHost"
    assert result["user"] == "user"
    assert result["password"] == "password"
    assert result["fullpath"] == "/full/path/name/"
    assert result["path"] == "/full/path/name/"
    assert result["url"] == "https://user:password@otherHost/full/path/name/"

    # Handle garbage
    assert utils.parse.parse_url(None) is None

    result = utils.parse.parse_url(
        "mailto://user:password@otherHost/lead2gold@gmail.com"
        + "?from=test@test.com&name=Chris%20Caron&format=text",
        simple=True,
    )
    assert len(result) == 9
    assert result["schema"] == "mailto"
    assert result["host"] == "otherHost"
    assert result["user"] == "user"
    assert result["password"] == "password"
    assert unquote(result["fullpath"]) == "/lead2gold@gmail.com"
    assert result["path"] == "/"
    assert unquote(result["query"]) == "lead2gold@gmail.com"
    assert (
        unquote(result["url"])
        == "mailto://user:password@otherHost/lead2gold@gmail.com"
    )
    assert len(result["qsd"]) == 3
    assert "name" in result["qsd"]
    assert unquote(result["qsd"]["name"]) == "Chris Caron"
    assert "from" in result["qsd"]
    assert unquote(result["qsd"]["from"]) == "test@test.com"
    assert "format" in result["qsd"]
    assert unquote(result["qsd"]["format"]) == "text"

    # Test Passwords with question marks ?; not supported
    result = utils.parse.parse_url(
        "http://user:pass.with.?question@host", simple=True
    )
    assert result is None

    # just hostnames
    result = utils.parse.parse_url(
        "nuxref.com",
        simple=True,
    )
    assert len(result) == 3
    assert result["schema"] == "http"
    assert result["host"] == "nuxref.com"
    assert result["url"] == "http://nuxref.com"

    # just host and path
    result = utils.parse.parse_url("invalid/host", simple=True)
    assert len(result) == 6
    assert result["schema"] == "http"
    assert result["host"] == "invalid"
    assert result["fullpath"] == "/host"
    assert result["path"] == "/"
    assert result["query"] == "host"
    assert result["url"] == "http://invalid/host"

    # just all out invalid
    assert utils.parse.parse_url("?", simple=True) is None
    assert utils.parse.parse_url("/", simple=True) is None

    # Test some illegal strings
    result = utils.parse.parse_url(object, verify_host=False, simple=True)
    assert result is None
    result = utils.parse.parse_url(None, verify_host=False, simple=True)
    assert result is None

    # Just a schema; invalid host
    result = utils.parse.parse_url("test://", simple=True)
    assert result is None

    # Do it again without host validation
    result = utils.parse.parse_url("test://", verify_host=False, simple=True)
    assert len(result) == 2
    assert result["schema"] == "test"
    assert result["url"] == "test://"

    result = utils.parse.parse_url("testhostname", simple=True)
    assert len(result) == 3
    assert result["schema"] == "http"
    assert result["host"] == "testhostname"
    # The default_schema kicks in here
    assert result["url"] == "http://testhostname"

    result = utils.parse.parse_url(
        "example.com", default_schema="unknown", simple=True
    )
    assert len(result) == 3
    assert result["schema"] == "unknown"
    assert result["host"] == "example.com"
    # The default_schema kicks in here
    assert result["url"] == "unknown://example.com"

    # An empty string without a hostame is still valid if verify_host is set
    result = utils.parse.parse_url("", verify_host=False, simple=True)
    assert len(result) == 2
    assert result["schema"] == "http"
    # The default_schema kicks in here
    assert result["url"] == "http://"

    # A messed up URL
    result = utils.parse.parse_url(
        "test://:@/", verify_host=False, simple=True
    )
    assert len(result) == 6
    assert result["schema"] == "test"
    assert result["user"] == ""
    assert result["password"] == ""
    assert result["fullpath"] == "/"
    assert result["path"] == "/"
    assert result["url"] == "test://:@/"

    result = utils.parse.parse_url(
        "crazy://:@//_/@^&/jack.json", verify_host=False, simple=True
    )
    assert len(result) == 7
    assert result["schema"] == "crazy"
    assert result["user"] == ""
    assert result["password"] == ""
    assert unquote(result["fullpath"]) == "/_/@^&/jack.json"
    assert unquote(result["path"]) == "/_/@^&/"
    assert result["query"] == "jack.json"
    assert unquote(result["url"]) == "crazy://:@/_/@^&/jack.json"


def test_url_assembly():
    """ "utils: url_assembly() testing."""

    url = "schema://user:password@hostname:port/path/?key=value"
    assert (
        utils.parse.url_assembly(
            **utils.parse.parse_url(url, verify_host=False)
        )
        == url
    )

    # Same URL without trailing slash after path
    url = "schema://user:password@hostname:port/path?key=value"
    assert (
        utils.parse.url_assembly(
            **utils.parse.parse_url(url, verify_host=False)
        )
        == url
    )

    url = "schema://user@hostname:port/path?key=value"
    assert (
        utils.parse.url_assembly(
            **utils.parse.parse_url(url, verify_host=False)
        )
        == url
    )

    url = "schema://hostname:10/a/file.php"
    assert (
        utils.parse.url_assembly(
            **utils.parse.parse_url(url, verify_host=False)
        )
        == url
    )

    # When spaces and special characters are introduced, the URL
    # is hard to mimic what was entered. Instead it is normalized
    url = (
        "schema://hostname:10/a space/file.php?"
        "arg=a+space&arg2=a%20space&arg3=a space"
    )
    assert (
        utils.parse.url_assembly(
            **utils.parse.parse_url(url, verify_host=False)
        )
        == "schema://hostname:10/a%20space/file.php?"
        "arg=a%2Bspace&arg2=a%20space&arg3=a%20space"
    )

    # encode=True should only be used if you're passing in un-assembled
    # content... hence the following is likely not what is expected:
    assert (
        utils.parse.url_assembly(
            **utils.parse.parse_url(url, verify_host=False), encode=True
        )
        == "schema://hostname:10/a%2520space/file.php?"
        "arg=a%2Bspace&arg2=a%20space&arg3=a%20space"
    )

    # But the following utilizes the encode=True and produces the
    # desired effects:
    content = {
        "host": "hostname",
        # Note that fullpath requires escaping in this case
        "fullpath": "/a space/file.php",
        "path": "/a space/",
        "query": "file.php",
        "schema": "schema",
        # our query arguments also require escaping as well
        "qsd": {"arg": "a+space", "arg2": "a space", "arg3": "a space"},
    }
    assert (
        utils.parse.url_assembly(**content, encode=True)
        == "schema://hostname/a%20space/file.php?"
        "arg=a%2Bspace&arg2=a%20space&arg3=a%20space"
    )

    # A URL without a path still round-trips cleanly (fullpath is None)
    for url in ("schema://hostname", "schema://user@hostname"):
        assert (
            utils.parse.url_assembly(
                **utils.parse.parse_url(url, verify_host=False)
            )
            == url
        )

    # ... and does not raise a TypeError with encode=True either
    assert (
        utils.parse.url_assembly(
            **utils.parse.parse_url("schema://hostname", verify_host=False),
            encode=True,
        )
        == "schema://hostname"
    )

    # A port of 0 is a real value and is kept
    assert (
        utils.parse.url_assembly(
            **utils.parse.parse_url("schema://hostname:0", verify_host=False)
        )
        == "schema://hostname:0"
    )


def test_parse_bool():
    "utils: parse_bool() testing"

    assert utils.parse.parse_bool("Enabled", None) is True
    assert utils.parse.parse_bool("Disabled", None) is False
    assert utils.parse.parse_bool("Allow", None) is True
    assert utils.parse.parse_bool("Deny", None) is False
    assert utils.parse.parse_bool("Yes", None) is True
    assert utils.parse.parse_bool("YES", None) is True
    assert utils.parse.parse_bool("Always", None) is True
    assert utils.parse.parse_bool("No", None) is False
    assert utils.parse.parse_bool("NO", None) is False
    assert utils.parse.parse_bool("NEVER", None) is False
    assert utils.parse.parse_bool("TrUE", None) is True
    assert utils.parse.parse_bool("tRUe", None) is True
    assert utils.parse.parse_bool("FAlse", None) is False
    assert utils.parse.parse_bool("F", None) is False
    assert utils.parse.parse_bool("T", None) is True
    assert utils.parse.parse_bool("0", None) is False
    assert utils.parse.parse_bool("1", None) is True
    assert utils.parse.parse_bool("True", None) is True
    assert utils.parse.parse_bool("Yes", None) is True
    assert utils.parse.parse_bool(1, None) is True
    assert utils.parse.parse_bool(0, None) is False
    assert utils.parse.parse_bool(True, None) is True
    assert utils.parse.parse_bool(False, None) is False

    # only the int of 0 will return False since the function
    # casts this to a boolean
    assert utils.parse.parse_bool(2, None) is True
    # An empty list is still false
    assert utils.parse.parse_bool([], None) is False
    # But a list that contains something is True
    assert (
        utils.parse.parse_bool(
            [
                "value",
            ],
            None,
        )
        is True
    )

    # Use Default (which is False)
    assert utils.parse.parse_bool("OhYeah") is False
    # Adjust Default and get a different result
    assert utils.parse.parse_bool("OhYeah", True) is True


def test_parse_choice_matches():
    """utils: parse_choice() resolves full, partial and mixed-case values."""
    choices = ("webhook", "bot", "workflow")

    # Full names, any case, surrounding spaces ignored
    assert utils.parse.parse_choice("bot", choices) == "bot"
    assert utils.parse.parse_choice("BOT", choices) == "bot"
    assert utils.parse.parse_choice("  WebHook \n", choices) == "webhook"

    # Abbreviations take the first match in the order given
    assert utils.parse.parse_choice("w", choices) == "webhook"
    assert utils.parse.parse_choice("WO", choices) == "workflow"
    assert utils.parse.parse_choice("b", choices) == "bot"

    # An exact match beats an earlier, longer choice
    assert utils.parse.parse_choice("ab", ("abc", "ab")) == "ab"
    assert utils.parse.parse_choice("a", ("abc", "ab")) == "abc"

    # Mixed-case choices are matched and returned untouched
    assert utils.parse.parse_choice("info", ("INFO", "WARNING")) == "INFO"

    # A dict matches on its keys
    assert utils.parse.parse_choice("hi", {"low": 1, "high": 2}) == "high"

    # A str Enum returns its member
    assert utils.parse.parse_choice("warn", NotifyType) is NotifyType.WARNING

    # A single string is treated as one choice
    assert utils.parse.parse_choice("al", "alpha") == "alpha"
    assert utils.parse.parse_choice("p", "alpha") is None

    # A length limits how much of the value is compared
    priorities = ("min", "low", "normal", "high", "max")
    assert utils.parse.parse_choice("highest", priorities, length=2) == "high"
    assert utils.parse.parse_choice("MAXIMUM", priorities, length=2) == "max"
    assert utils.parse.parse_choice("n", priorities, length=2) == "normal"
    assert utils.parse.parse_choice("highest", priorities) is None

    # An exact match is checked on the whole value first
    assert utils.parse.parse_choice("abc", ("ab", "abc"), length=2) == "abc"
    assert utils.parse.parse_choice("abd", ("ab", "abc"), length=2) == "ab"

    # An invalid length is ignored
    for length in (None, 0, -1, True, 1.5, "2"):
        assert (
            utils.parse.parse_choice("highest", priorities, length=length)
            is None
        )
        assert (
            utils.parse.parse_choice("hi", priorities, length=length) == "high"
        )

    # Generators work, and non-string entries are skipped
    assert (
        utils.parse.parse_choice("t", (c for c in (None, 3, b"two", "two")))
        == "two"
    )


def test_parse_choice_no_match():
    """utils: parse_choice() returns the default for anything unusable."""
    choices = ("webhook", "bot")

    # Nothing matches
    assert utils.parse.parse_choice("invalid", choices) is None
    assert utils.parse.parse_choice("bots", choices) is None
    assert utils.parse.parse_choice("invalid", choices, "bot") == "bot"

    # Empty or blank values never match the first choice
    assert utils.parse.parse_choice("", choices) is None
    assert utils.parse.parse_choice("   ", choices) is None
    assert utils.parse.parse_choice("", choices, default="x") == "x"

    # Values that are not strings
    for value in (None, 0, 1, True, 1.5, b"bot", ["bot"], ("bot",), {}):
        assert utils.parse.parse_choice(value, choices) is None
        assert utils.parse.parse_choice(value, choices, "d") == "d"

    # Choices that can not be used
    for bad in (None, 0, 1.5, True, object(), (), [], {}, ""):
        assert utils.parse.parse_choice("bot", bad) is None
        assert utils.parse.parse_choice("bot", bad, "d") == "d"

    # Choices that hold no strings
    assert utils.parse.parse_choice("1", (1, 2, None, b"1")) is None

    class Broken:
        """An iterable that fails part way through."""

        def __iter__(self):
            yield "bot"
            raise RuntimeError("broken")

    assert utils.parse.parse_choice("bot", Broken()) is None

    # A dict that changes while it is read
    shifting = {"bot": 1}

    def mutate():
        for key in shifting:
            shifting["x"] = 1
            yield key

    assert utils.parse.parse_choice("bot", mutate()) is None


def test_is_uuid():
    """
    API: is_uuid() function
    """
    # Invalid Entries
    assert utils.parse.is_uuid("invalid") is False
    assert utils.parse.is_uuid(None) is False
    assert utils.parse.is_uuid(5) is False
    assert utils.parse.is_uuid(object) is False

    # A slightly invalid uuid4 entry
    assert utils.parse.is_uuid("591ed387-fa65-ac97-9712-b9d2a15e42a9") is False
    assert utils.parse.is_uuid("591ed387-fa65-Jc97-9712-b9d2a15e42a9") is False

    # Valid UUID4 Entries
    assert utils.parse.is_uuid("591ed387-fa65-4c97-9712-b9d2a15e42a9") is True
    assert utils.parse.is_uuid("32b0b447-fe84-4df1-8368-81925e729265") is True

    # A valid UUID4 followed (or preceded) by anything else is not a UUID4;
    # the whole string has to be the UUID, not just a prefix of it
    valid = "591ed387-fa65-4c97-9712-b9d2a15e42a9"
    assert utils.parse.is_uuid(valid + "EXTRA") is False
    assert utils.parse.is_uuid(valid + "-1234") is False
    assert utils.parse.is_uuid(valid + " ") is False
    assert utils.parse.is_uuid(valid + "\n") is False
    assert utils.parse.is_uuid(" " + valid) is False


def test_is_config_id():
    """A Config ID holds letters of any language, within its byte limit."""
    is_config_id = utils.parse.is_config_id
    for entry in ("a", "Team_1-b", "caf\u00e9", "\u65e5\u672c", "\u0664"):
        assert is_config_id(entry) is True

    for entry in ("", " ", "a b", "a\n", "a.b", "../a", "a%20", "\U0001f642"):
        assert is_config_id(entry) is False

    # Not text at all, or not a whole character
    for entry in (None, 5, b"a", "\ud800"):
        assert is_config_id(entry) is False

    # Nothing blank or hidden is accepted, wherever it sits in the ID
    for code in range(sys.maxunicode + 1):
        char = chr(code)
        if utils.parse.IS_CONFIG_ID.match(char):
            assert char.isprintable()
            assert not char.isspace()
            assert unicodedata.category(char)[0] in "LN" or char in "_-"

    for char in (
        "\u115f\u1160\u3164\uffa0"  # Hangul fillers
        "\u200b\u200c\u200d\u2060\ufeff"  # zero width
        "\u200e\u202e\u00ad\ufe0f\u0301"  # direction, hyphen, marks
        "\u00a0\u2003\u3000\u2028\u2800"  # spaces and blanks
    ):
        for entry in (char, f"a{char}b", f"{char}ab", f"ab{char}"):
            assert is_config_id(entry) is False

    # Each letter counts for the bytes it takes
    for letter in ("a", "\u00e9", "\u65e5", "\U00020bb7"):
        longest = utils.parse.CONFIG_ID_MAXLEN // len(letter.encode("utf-8"))
        assert is_config_id(letter * longest) is True
        assert is_config_id(letter * (longest + 1)) is False


def test_is_hostname():
    """
    API: is_hostname() function

    """
    # Valid Hostnames
    assert utils.parse.is_hostname("yahoo.ca") == "yahoo.ca"
    assert utils.parse.is_hostname("yahoo.ca.") == "yahoo.ca"
    assert (
        utils.parse.is_hostname("valid-dashes-in-host.ca")
        == "valid-dashes-in-host.ca"
    )
    assert (
        utils.parse.is_hostname("valid-underscores_in_host.ca")
        == "valid-underscores_in_host.ca"
    )

    # Underscores are supported by default
    assert (
        utils.parse.is_hostname("valid_dashes_in_host.ca")
        == "valid_dashes_in_host.ca"
    )
    # However they are not if specified otherwise:
    assert (
        utils.parse.is_hostname("valid_dashes_in_host.ca", underscore=False)
        is False
    )

    # Invalid Hostnames
    assert (
        utils.parse.is_hostname("-hostname.that.starts.with.a.dash") is False
    )
    assert utils.parse.is_hostname("invalid-characters_#^.ca") is False
    assert utils.parse.is_hostname("    spaces   ") is False
    assert utils.parse.is_hostname("       ") is False
    assert utils.parse.is_hostname("") is False

    # Valid IPv4 Addresses
    assert utils.parse.is_hostname("127.0.0.1") == "127.0.0.1"
    assert utils.parse.is_hostname("0.0.0.0") == "0.0.0.0"
    assert utils.parse.is_hostname("255.255.255.255") == "255.255.255.255"

    # But not if we're not checking for this:
    assert utils.parse.is_hostname("127.0.0.1", ipv4=False) is False
    assert utils.parse.is_hostname("0.0.0.0", ipv4=False) is False
    assert utils.parse.is_hostname("255.255.255.255", ipv4=False) is False

    # Invalid IPv4 Addresses
    assert utils.parse.is_hostname("1.2.3") is False
    assert utils.parse.is_hostname("256.256.256.256") is False
    assert utils.parse.is_hostname("999.0.0.0") is False
    assert utils.parse.is_hostname("1.2.3.4.5") is False
    assert utils.parse.is_hostname("    127.0.0.1   ") is False
    assert utils.parse.is_hostname("       ") is False
    assert utils.parse.is_hostname("") is False

    # Valid IPv6 Addresses (square brakets supported for URL construction)
    assert (
        utils.parse.is_hostname("[2001:0db8:85a3:0000:0000:8a2e:0370:7334]")
        == "[2001:0db8:85a3:0000:0000:8a2e:0370:7334]"
    )
    assert (
        utils.parse.is_hostname("2001:0db8:85a3:0000:0000:8a2e:0370:7334")
        == "[2001:0db8:85a3:0000:0000:8a2e:0370:7334]"
    )
    assert (
        utils.parse.is_hostname("[2001:db8:002a:3256:adfe:05c0:0003:0006]")
        == "[2001:db8:002a:3256:adfe:05c0:0003:0006]"
    )

    # localhost
    assert utils.parse.is_hostname("::1") == "[::1]"
    assert utils.parse.is_hostname("0:0:0:0:0:0:0:1") == "[0:0:0:0:0:0:0:1]"

    # compressed addresses
    assert utils.parse.is_hostname("2001:db8::1") == "[2001:db8::1]"
    assert utils.parse.is_hostname("[2001:db8::1]") == "[2001:db8::1]"
    assert utils.parse.is_hostname("fd00::5") == "[fd00::5]"
    assert utils.parse.is_hostname("[fd00::5]") == "[fd00::5]"

    # A malformed address is refused rather than partially accepted
    assert utils.parse.is_hostname("2001:db8::1::2") is False
    assert utils.parse.is_hostname("[2001:db8::1") is False

    # But not if we're not checking for this:
    assert (
        utils.parse.is_hostname(
            "[2001:0db8:85a3:0000:0000:8a2e:0370:7334]", ipv6=False
        )
        is False
    )
    assert (
        utils.parse.is_hostname(
            "2001:0db8:85a3:0000:0000:8a2e:0370:7334", ipv6=False
        )
        is False
    )

    # Test hostnames with a single character hostname
    assert (
        utils.parse.is_hostname("cloud.a.example.com", ipv4=False, ipv6=False)
        == "cloud.a.example.com"
    )

    # Test hostnames with a single digit label (RFC 1123)
    assert utils.parse.is_hostname("0.pool.ntp.org") == "0.pool.ntp.org"
    assert (
        utils.parse.is_hostname("1.debian.pool.ntp.org", underscore=False)
        == "1.debian.pool.ntp.org"
    )

    # A lone number is still a hostname (a GitHub owner can be all digits)
    assert utils.parse.is_hostname("12345") == "12345"
    assert utils.parse.is_hostname("foo.123") == "foo.123"

    # A single digit on its own is still not a hostname
    assert utils.parse.is_hostname("7") is False
    assert utils.parse.is_hostname("1.2") is False

    # A trailing newline is not part of a hostname
    assert utils.parse.is_hostname("yahoo.ca\n") is False
    assert utils.parse.is_hostname("localhost\n") is False
    assert utils.parse.is_hostname("yahoo.ca\n", underscore=False) is False
    assert utils.parse.is_hostname("127.0.0.1\n") is False

    # Nor is any other whitespace, so a host that passes can be used as is
    assert utils.parse.is_hostname("yahoo.ca\r\n") is False
    assert utils.parse.is_hostname("yahoo.ca.\n") is False
    assert utils.parse.is_hostname("\tyahoo.ca") is False
    assert utils.parse.is_hostname("\xa0yahoo.ca") is False
    assert utils.parse.is_hostname("yahoo\n.ca") is False
    assert utils.parse.is_hostname("[2001:db8::1]\n") is False
    assert utils.parse.is_hostname("\n") is False


def test_is_ipaddr():
    """
    API: is_ipaddr() function

    """
    # Valid IPv4 Addresses
    assert utils.parse.is_ipaddr("127.0.0.1") == "127.0.0.1"
    assert utils.parse.is_ipaddr("0.0.0.0") == "0.0.0.0"
    assert utils.parse.is_ipaddr("255.255.255.255") == "255.255.255.255"

    # Invalid IPv4 Addresses
    assert utils.parse.is_ipaddr("1.2.3") is False
    assert utils.parse.is_ipaddr("256.256.256.256") is False
    assert utils.parse.is_ipaddr("999.0.0.0") is False
    assert utils.parse.is_ipaddr("1.2.3.4.5") is False
    assert utils.parse.is_ipaddr("    127.0.0.1   ") is False
    assert utils.parse.is_ipaddr("127.0.0.1\n") is False
    assert utils.parse.is_ipaddr("2001:db8::1\n") is False
    assert utils.parse.is_ipaddr("       ") is False
    assert utils.parse.is_ipaddr("") is False

    # Valid IPv6 Addresses (square brakets supported for URL construction)
    assert (
        utils.parse.is_ipaddr("[2001:0db8:85a3:0000:0000:8a2e:0370:7334]")
        == "[2001:0db8:85a3:0000:0000:8a2e:0370:7334]"
    )
    assert (
        utils.parse.is_ipaddr("2001:0db8:85a3:0000:0000:8a2e:0370:7334")
        == "[2001:0db8:85a3:0000:0000:8a2e:0370:7334]"
    )
    assert (
        utils.parse.is_ipaddr("[2001:db8:002a:3256:adfe:05c0:0003:0006]")
        == "[2001:db8:002a:3256:adfe:05c0:0003:0006]"
    )

    # localhost
    assert utils.parse.is_ipaddr("::1") == "[::1]"
    assert utils.parse.is_ipaddr("0:0:0:0:0:0:0:1") == "[0:0:0:0:0:0:0:1]"

    # Compressed addresses
    assert utils.parse.is_ipaddr("2001:db8::1") == "[2001:db8::1]"
    assert utils.parse.is_ipaddr("[2001:db8::1]") == "[2001:db8::1]"
    assert utils.parse.is_ipaddr("fd00::5") == "[fd00::5]"
    assert utils.parse.is_ipaddr("fe80::1") == "[fe80::1]"
    assert utils.parse.is_ipaddr("::") == "[::]"
    assert utils.parse.is_ipaddr("1::") == "[1::]"
    assert utils.parse.is_ipaddr("1::8") == "[1::8]"
    assert utils.parse.is_ipaddr("2001:db8::8a2e:370:7334") == (
        "[2001:db8::8a2e:370:7334]"
    )
    assert utils.parse.is_ipaddr("2001:db8:85a3::8a2e:370:7334") == (
        "[2001:db8:85a3::8a2e:370:7334]"
    )
    assert utils.parse.is_ipaddr("2001:db8:0:0:1::1") == (
        "[2001:db8:0:0:1::1]"
    )

    # IPv4 mapped and embedded forms
    assert utils.parse.is_ipaddr("::ffff:192.0.2.1") == "[::ffff:192.0.2.1]"
    assert utils.parse.is_ipaddr("::192.0.2.1") == "[::192.0.2.1]"
    assert utils.parse.is_ipaddr("2001:db8::192.0.2.1") == (
        "[2001:db8::192.0.2.1]"
    )

    # A link local address may carry a zone id
    assert utils.parse.is_ipaddr("fe80::1%eth0") == "[fe80::1%eth0]"
    assert utils.parse.is_ipaddr("[fe80::1%eth0]") == "[fe80::1%eth0]"

    # Invalid IPv6 Addresses; more than one :: is not allowed
    assert utils.parse.is_ipaddr("2001:db8::1::2") is False
    assert utils.parse.is_ipaddr("::1::") is False

    # Groups longer than four hex digits, or that are not hex at all
    assert utils.parse.is_ipaddr("2001:db8::12345") is False
    assert utils.parse.is_ipaddr("not:an:address") is False
    assert utils.parse.is_ipaddr("2001:db8::xyz") is False

    # Too many groups
    assert utils.parse.is_ipaddr("1:2:3:4:5:6:7:8:9") is False

    # Trailing and leading junk is not quietly dropped
    assert utils.parse.is_ipaddr("2001:db8::1junk") is False
    assert utils.parse.is_ipaddr("junk2001:db8::1") is False
    assert utils.parse.is_ipaddr("2001:db8::1 ") is False
    assert utils.parse.is_ipaddr(" 2001:db8::1") is False

    # Brackets have to come in pairs
    assert utils.parse.is_ipaddr("[2001:db8::1") is False
    assert utils.parse.is_ipaddr("2001:db8::1]") is False
    assert utils.parse.is_ipaddr("[::1") is False
    assert utils.parse.is_ipaddr("::1]") is False

    # An IPv6 address is not accepted when we are not looking for one
    assert utils.parse.is_ipaddr("2001:db8::1", ipv6=False) is False
    assert utils.parse.is_ipaddr("fd00::5", ipv6=False) is False

    # ...and likewise for IPv4
    assert utils.parse.is_ipaddr("127.0.0.1", ipv4=False) is False

    # An IPv4 address is not an IPv6 one, brackets or not
    assert utils.parse.is_ipaddr("[127.0.0.1]") is False

    # Whitespace is never part of an address, so one that passes can be
    # used as is
    assert utils.parse.is_ipaddr("127.0.0.1\r\n") is False
    assert utils.parse.is_ipaddr("\t127.0.0.1") is False
    assert utils.parse.is_ipaddr("\xa0127.0.0.1") is False
    assert utils.parse.is_ipaddr("[2001:db8::1]\n") is False
    assert utils.parse.is_ipaddr("[2001:db8::1\n]") is False
    assert utils.parse.is_ipaddr("[::1]\r\n") is False


def test_parse_url_ipv6_host():
    """
    API: parse_url() IPv6 host handling

    """
    # Compressed addresses
    result = utils.parse.parse_url("https://[2001:db8::1]/path")
    assert result["host"] == "[2001:db8::1]"
    assert result["port"] is None
    assert result["url"] == "https://[2001:db8::1]/path"

    # ...and the port is kept separate from the address
    result = utils.parse.parse_url("https://[2001:db8::1]:8443/path")
    assert result["host"] == "[2001:db8::1]"
    assert result["port"] == 8443
    assert result["url"] == "https://[2001:db8::1]:8443/path"

    # An address written without brackets and without a port also works
    result = utils.parse.parse_url("https://fd00::5/path")
    assert result["host"] == "[fd00::5]"
    assert result["port"] is None
    assert result["url"] == "https://[fd00::5]/path"

    # A full length address is unchanged
    result = utils.parse.parse_url(
        "https://[2001:0db8:85a3:0000:0000:8a2e:0370:7334]:443/x"
    )
    assert result["host"] == "[2001:0db8:85a3:0000:0000:8a2e:0370:7334]"
    assert result["port"] == 443

    # Credentials sit alongside an IPv6 host without disturbing it
    result = utils.parse.parse_url("https://user:pass@[fd00::5]:8443/path")
    assert result["host"] == "[fd00::5]"
    assert result["port"] == 8443
    assert result["user"] == "user"
    assert result["password"] == "pass"

    # A malformed bracketed address is refused.
    assert utils.parse.parse_url("https://[2001:db8::1::2]/x") is None
    assert (
        utils.parse.parse_url("https://[2001:db8::1::2]/x", verify_host=False)
        is None
    )

    # An address written without brackets
    assert utils.parse.parse_url("https://2001:db8::1::2/x") is None

    result = utils.parse.parse_url(
        "https://2001:db8::1::2/x", verify_host=False
    )
    assert result["host"] == "2001:db8::1::2"


def test_parse_url_ipv6_round_trip():
    """
    API: parse_url() IPv6 addresses survive a round trip

    """
    # ipv6 host checks
    for host in (
        "[2001:db8::1]",
        "[fd00::5]",
        "[::1]",
        "[2001:db8:85a3::8a2e:370:7334]",
        "[2001:0db8:85a3:0000:0000:8a2e:0370:7334]",
    ):
        url = f"https://{host}:8443/path"
        first = utils.parse.parse_url(url)
        assert first["host"] == host

        second = utils.parse.parse_url(first["url"])
        assert second["host"] == host
        assert second["url"] == first["url"]


def test_parse_url_semicolon():
    """A semicolon ahead of an email address divides values, not options."""
    result = utils.parse.parse_url(
        "http://host/a@b.ca;c@d.ca?to=a@b.ca;c%40d.ca;e@f.ca&cc=g@h.ca"
    )
    assert result["fullpath"] == "/a@b.ca%3Bc@d.ca"
    assert result["qsd"] == {"to": "a@b.ca;c@d.ca;e@f.ca", "cc": "g@h.ca"}

    # Everything else is still an option of its own
    result = utils.parse.parse_qsd("a=1;b=2;flag;to=a@b.ca;cc=c@d.ca")
    assert result["qsd"] == {
        "a": "1",
        "b": "2",
        "flag": "",
        "to": "a@b.ca",
        "cc": "c@d.ca",
    }

    # Repeated semicolons, and what sits between two addresses, are kept
    for value in (
        "a@b.ca;;c@d.ca",
        "a@b.ca; ;c@d.ca",
        ";;a@b.ca",
        "a@b;x;c@d",
    ):
        result = utils.parse.parse_qsd(f"to={value};;b=1;")
        assert result["qsd"] == {"to": value, "b": "1", "": ""}

    # Other services keep the path they always had
    for option in ("v=1", "owner=ops@example.com"):
        result = utils.parse.parse_url(f"json://host/path;{option}?a=1")
        assert result["fullpath"] == "/path"

    # An address ahead of an option is still kept
    for path, expected in (
        ("a@b.ca;c@d.ca;v=1", "/a@b.ca%3Bc@d.ca"),
        (";a@b.ca;v=1;w=2", "/%3Ba@b.ca"),
        ("a@b.ca;c%40d.ca;v=e@f.ca", "/a@b.ca%3Bc@d.ca"),
    ):
        result = utils.parse.parse_url(f"http://host/{path}")
        assert result["fullpath"] == expected

    # Long runs are split in moments
    started = time.monotonic()
    for text in ("a=1" + ";b" * 50000, ";" * 50000, ";@" * 50000 + "="):
        utils.parse.parse_qsd(text)

    assert time.monotonic() - started < 10.0


def test_is_email_never_reads_part_of_an_address():
    """An address must be read whole, or it is no address at all."""
    # A letter the address can't hold would otherwise cut the domain short
    assert utils.parse.is_email("me@test.exämple") is False
    assert utils.parse.is_email("me@test.exampleé") is False
    assert utils.parse.is_email("victim@example.com@evil.com") is False

    # A look-alike letter (the Kelvin sign, the long s or the dotless i)
    # is not the plain letter it resembles
    assert utils.parse.is_email("\u212aelvin@example.com") is False
    assert utils.parse.is_email("\u017fam@example.com") is False
    assert utils.parse.is_email("me@exam\u0131ple.com") is False

    # The label before the + is plain ASCII too; the display name is not
    assert utils.parse.is_email("caf\u00e9+owner@example.com") is False
    results = utils.parse.is_email("Caf\u00e9 <tag+owner@example.com>")
    assert results["name"] == "Caf\u00e9"
    assert results["full_email"] == "tag+owner@example.com"
    assert results["label"] == "tag"

    # Spaces after the address are fine
    results = utils.parse.is_email("Me <me@test.example>  ")
    assert results["full_email"] == "me@test.example"


@pytest.mark.parametrize("value", (42, 4.2, True, b"me@test.example", ["a"]))
def test_is_email_only_reads_text(value):
    """Anything that isn't text is not an address."""
    assert utils.parse.is_email(value) is False


def test_is_email():
    """
    API: is_email() function

    """
    # Valid Emails
    results = utils.parse.is_email("test@gmail.com")
    assert results["name"] == ""
    assert results["email"] == "test@gmail.com"
    assert results["full_email"] == "test@gmail.com"
    assert results["domain"] == "gmail.com"
    assert results["user"] == "test"
    assert results["label"] == ""

    results = utils.parse.is_email("test@my-valid_host.com")
    assert results["name"] == ""
    assert results["email"] == "test@my-valid_host.com"
    assert results["full_email"] == "test@my-valid_host.com"
    assert results["domain"] == "my-valid_host.com"
    assert results["user"] == "test"
    assert results["label"] == ""

    results = utils.parse.is_email("tag+test@gmail.com")
    assert results["name"] == ""
    assert results["email"] == "test@gmail.com"
    assert results["full_email"] == "tag+test@gmail.com"
    assert results["domain"] == "gmail.com"
    assert results["user"] == "test"
    assert results["label"] == "tag"

    # Support Full Names as well
    results = utils.parse.is_email("Bill Gates: bgates@microsoft.com")
    assert results["name"] == "Bill Gates"
    assert results["email"] == "bgates@microsoft.com"
    assert results["full_email"] == "bgates@microsoft.com"
    assert results["domain"] == "microsoft.com"
    assert results["user"] == "bgates"
    assert results["label"] == ""

    results = utils.parse.is_email("Bill Gates <bgates@microsoft.com>")
    assert results["name"] == "Bill Gates"
    assert results["email"] == "bgates@microsoft.com"
    assert results["full_email"] == "bgates@microsoft.com"
    assert results["domain"] == "microsoft.com"
    assert results["user"] == "bgates"
    assert results["label"] == ""

    results = utils.parse.is_email("Bill Gates: <bgates@microsoft.com>")
    assert results["name"] == "Bill Gates"
    assert results["email"] == "bgates@microsoft.com"
    assert results["full_email"] == "bgates@microsoft.com"
    assert results["domain"] == "microsoft.com"
    assert results["user"] == "bgates"
    assert results["label"] == ""

    results = utils.parse.is_email("Sundar Pichai <ceo+spichai@gmail.com>")
    assert results["name"] == "Sundar Pichai"
    assert results["email"] == "spichai@gmail.com"
    assert results["full_email"] == "ceo+spichai@gmail.com"
    assert results["domain"] == "gmail.com"
    assert results["user"] == "spichai"
    assert results["label"] == "ceo"

    # Support Quotes
    results = utils.parse.is_email('"Chris Hemsworth" <ch@test.com>')
    assert results["name"] == "Chris Hemsworth"
    assert results["email"] == "ch@test.com"
    assert results["full_email"] == "ch@test.com"
    assert results["domain"] == "test.com"
    assert results["user"] == "ch"
    assert results["label"] == ""

    # An email without name, but contains delimiters
    results = utils.parse.is_email("      <spichai@gmail.com>")
    assert results["name"] == ""
    assert results["email"] == "spichai@gmail.com"
    assert results["full_email"] == "spichai@gmail.com"
    assert results["domain"] == "gmail.com"
    assert results["user"] == "spichai"
    assert results["label"] == ""

    # a valid email not properly delimited with a colon or angle bracket
    # We do a best guess and still parse it correctly
    results = utils.parse.is_email("Name valid@example.com")
    assert results["name"] == "Name"
    assert results["email"] == "valid@example.com"
    assert results["full_email"] == "valid@example.com"
    assert results["domain"] == "example.com"
    assert results["user"] == "valid"
    assert results["label"] == ""

    # a valid email not properly delimited with a colon or angle bracket
    # We do a best guess and still parse it correctly
    results = utils.parse.is_email("Руслан Эра russian+russia@example.ru")
    assert results["name"] == "Руслан Эра"
    assert results["email"] == "russia@example.ru"
    assert results["full_email"] == "russian+russia@example.ru"
    assert results["domain"] == "example.ru"
    assert results["user"] == "russia"
    assert results["label"] == "russian"

    # Invalid Emails
    assert utils.parse.is_email("invalid.com") is False
    assert utils.parse.is_email(object()) is False
    assert utils.parse.is_email(None) is False
    assert utils.parse.is_email("Just A Name") is False
    assert utils.parse.is_email("Name <bademail>") is False

    # Extended valid emails
    #
    # The first + denotes our label, so this test really validates
    # that there is a correct split and parsing of our email
    results = utils.parse.is_email("a-z0-9_!#$%&*+/=?%`{|}~^.-@gmail.com")
    assert results["name"] == ""
    assert results["label"] == "a-z0-9_!#$%&*"
    assert results["email"] == "/=?%`{|}~^.-@gmail.com"
    assert results["full_email"] == "a-z0-9_!#$%&*+/=?%`{|}~^.-@gmail.com"
    assert results["domain"] == "gmail.com"
    assert results["user"] == "/=?%`{|}~^.-"

    # A similar test without '+' (use of a label)

    # The first + denotes our label, so this test really validates
    # that there is a correct split and parsing of our email
    results = utils.parse.is_email("a-z0-9_!#$%&*/=?%`{|}~^.-@gmail.com")
    assert results["name"] == ""
    assert results["label"] == ""
    assert results["email"] == "a-z0-9_!#$%&*/=?%`{|}~^.-@gmail.com"
    assert results["full_email"] == "a-z0-9_!#$%&*/=?%`{|}~^.-@gmail.com"
    assert results["domain"] == "gmail.com"
    assert results["user"] == "a-z0-9_!#$%&*/=?%`{|}~^.-"


@pytest.mark.parametrize(
    "entry, name, address",
    (
        # Anywhere in the address, including its first character
        ("o'brien@example.com", "", "o'brien@example.com"),
        ("<o'brien@example.com>", "", "o'brien@example.com"),
        ("o''brien@example.com", "", "o''brien@example.com"),
        ("a.'b@example.com", "", "a.'b@example.com"),
        ("'alice@example.com", "", "'alice@example.com"),
        ("<'alice@example.com>", "", "'alice@example.com"),
        ("Pat <'alice@example.com>", "Pat", "'alice@example.com"),
        ("'Pat'@example.com", "", "'Pat'@example.com"),
        ("'Pat'pat@example.com", "", "'Pat'pat@example.com"),
        # Quotes around the whole address are removed
        ("'alice@example.com'", "", "alice@example.com"),
        ("'o'brien@example.com'", "", "o'brien@example.com"),
        ("'Pat': 'pat@example.com'", "Pat", "pat@example.com"),
        # Anywhere in the name
        ("Pat O'Brien <o'b@example.com>", "Pat O'Brien", "o'b@example.com"),
        ("James' Phone <pat@example.com>", "James' Phone", "pat@example.com"),
        ("James' Phone: pat@example.com", "James' Phone", "pat@example.com"),
        ("James' O'Brien <p@example.com>", "James' O'Brien", "p@example.com"),
        ("O''Brien pat@example.com", "O''Brien", "pat@example.com"),
        ("James' <pat@example.com>", "James'", "pat@example.com"),
        ("'James'' <pat@example.com>", "James'", "pat@example.com"),
        ('"James\'" <pat@example.com>', "James'", "pat@example.com"),
        # Quotes around the name are removed
        ("'Pat' <pat@example.com>", "Pat", "pat@example.com"),
        ("'Pat':pat@example.com", "Pat", "pat@example.com"),
        ("'Pat O'Brien' <p@example.com>", "Pat O'Brien", "p@example.com"),
        ("'\"Pat\"' <pat@example.com>", "Pat", "pat@example.com"),
    ),
)
def test_is_email_apostrophe(entry, name, address):
    """An apostrophe is kept unless it is a quote around the entry."""
    # The same entry is read out of a list of recipients
    assert utils.parse.parse_emails(f"{entry}, b@example.com") == [
        entry,
        "b@example.com",
    ]

    result = utils.parse.is_email(entry)
    assert result["name"] == name
    assert result["full_email"] == address
    assert result["user"] == address.split("@")[0]


@pytest.mark.parametrize(
    "entry, label, user",
    (
        ("user+travel@gmail.com", "user", "travel"),
        ("us.er+tra.vel-1@gmail.com", "us.er", "tra.vel-1"),
        # Only the first + ends the label
        ("user+a+b@gmail.com", "user", "a+b"),
        ("user+a.b+c@gmail.com", "user", "a.b+c"),
        ("user++b@gmail.com", "user", "+b"),
        ("o'brien+o'x@gmail.com", "o'brien", "o'x"),
    ),
)
def test_is_email_tags(entry, label, user):
    """Tags after a + are kept in the address mail is sent to."""
    # On its own, next to a name and in a list
    for text in (entry, f"Pat <{entry}>", f"C@k3MiX <{entry}>"):
        assert utils.parse.parse_emails(f"{text}; a@b.ca") == [text, "a@b.ca"]

        result = utils.parse.is_email(text)
        assert result["full_email"] == entry
        assert result["label"] == label
        assert result["user"] == user


def test_is_email_apostrophe_label():
    """An apostrophe is kept on either side of a label's plus sign."""
    result = utils.parse.is_email("o'brien+'tag@example.com")
    assert result["full_email"] == "o'brien+'tag@example.com"
    assert result["label"] == "o'brien"
    assert result["user"] == "'tag"

    # A label never holds a second address
    for entry in (
        "me@b.ca,tag+you@b.ca",
        "me@b.ca;tag+you@b.ca",
        "me@b.ca+you@b.ca",
    ):
        assert utils.parse.is_email(entry) is False

    # A quote that was never opened is ignored, since no domain can hold it
    result = utils.parse.is_email("o'brien@example.com'")
    assert result["full_email"] == "o'brien@example.com"


@pytest.mark.parametrize(
    "entry",
    (
        "'" * 40000,
        "a'" * 40000,
        "' " * 40000,
        "'" + " " * 40000 + "x",
        "'" * 60 + "a" * 40000,
        "a'" * 40000 + "@",
        "'a@" + "a." * 5000 + "!",
        " '" * 130 + "a." * 20000,
        # A quoted name, a label and a domain that never ends well
        "'" + "a " * 60 + "' <" + "a" * 100 + "+a@" + "a." * 5000 + "!",
        "a@b.ca" + "!" * 40000,
        "a@b.ca!" * 5000,
        "a@b.ca, " * 5000 + "!",
        "a" * 40000 + "@",
    ),
)
def test_long_apostrophe_entry_is_fast(entry):
    """Long text holding apostrophes is refused in moments."""
    started = time.monotonic()
    assert utils.parse.is_email(entry) is False
    utils.parse.parse_emails(entry)

    # This takes about a second at most; a slow pattern needs far longer
    assert time.monotonic() - started < 10.0


def test_is_domain_service_target():
    """
    API: is_domain_service_target() function

    """
    # Invalid information
    assert utils.parse.is_domain_service_target(None) is False
    assert utils.parse.is_domain_service_target(42) is False
    assert utils.parse.is_domain_service_target(object) is False
    assert utils.parse.is_domain_service_target("") is False
    assert utils.parse.is_domain_service_target("+()") is False
    assert utils.parse.is_domain_service_target("+") is False

    # The whole name must conform; its ending is not silently dropped
    assert utils.parse.is_domain_service_target("a.b.c") is False
    assert utils.parse.is_domain_service_target("service!") is False
    assert utils.parse.is_domain_service_target("service!:target") is False

    # Look-alike letters are not a-z (Kelvin sign, long s, dotted/dotless i)
    for letter in ("\u212a", "\u017f", "\u0130", "\u0131"):
        for entry in (f"notify.{letter}ey", f"{letter}ey.service"):
            assert utils.parse.is_domain_service_target(entry) is False

    # They are still fine in a target, which is passed along as typed
    assert utils.parse.is_domain_service_target("service:\u212aey")[
        "targets"
    ] == ["\u212aey"]

    # Targets are passed along exactly as they were typed
    for target in (
        "phone!!!",
        "target:extra",
        "+15551234567",
        "user@example.com",
        "#room:example.com",
    ):
        result = utils.parse.is_domain_service_target(
            f"domain.service:{target}"
        )
        assert result["domain"] == "domain"
        assert result["service"] == "service"
        assert result["targets"] == [target]

    # A colon with nothing after it is the same as having no targets
    assert utils.parse.is_domain_service_target("service:")["targets"] == []

    # Valid entries
    result = utils.parse.is_domain_service_target("service")
    assert isinstance(result, dict)
    assert result["service"] == "service"
    # Default domain
    assert result["domain"] == "notify"
    assert isinstance(result["targets"], list)
    assert len(result["targets"]) == 0

    result = utils.parse.is_domain_service_target("domain.service")
    assert isinstance(result, dict)
    assert result["service"] == "service"
    assert result["domain"] == "domain"
    assert isinstance(result["targets"], list)
    assert len(result["targets"]) == 0

    result = utils.parse.is_domain_service_target("domain.service:target")
    assert isinstance(result, dict)
    assert result["service"] == "service"
    assert result["domain"] == "domain"
    assert isinstance(result["targets"], list)
    assert len(result["targets"]) == 1
    assert result["targets"][0] == "target"

    result = utils.parse.is_domain_service_target("domain.service:t1,t2,t3")
    assert isinstance(result, dict)
    assert result["service"] == "service"
    assert result["domain"] == "domain"
    assert isinstance(result["targets"], list)
    assert len(result["targets"]) == 3
    assert "t1" in result["targets"]
    assert "t2" in result["targets"]
    assert "t3" in result["targets"]

    result = utils.parse.is_domain_service_target(
        "service:t1,t2,t3", domain="new_default"
    )
    assert isinstance(result, dict)
    assert result["service"] == "service"
    # Default domain
    assert result["domain"] == "new_default"
    assert isinstance(result["targets"], list)
    assert len(result["targets"]) == 3
    assert "t1" in result["targets"]
    assert "t2" in result["targets"]
    assert "t3" in result["targets"]


def test_is_call_sign_no():
    """
    API: is_call_sign() function

    """
    # Invalid numbers
    assert utils.parse.is_call_sign(None) is False
    assert utils.parse.is_call_sign(42) is False
    assert utils.parse.is_call_sign(object) is False
    assert utils.parse.is_call_sign("") is False
    assert utils.parse.is_call_sign("1") is False
    assert utils.parse.is_call_sign("12") is False
    assert utils.parse.is_call_sign("abc") is False
    assert utils.parse.is_call_sign("+()") is False
    assert utils.parse.is_call_sign("+") is False
    assert utils.parse.is_call_sign(None) is False
    assert utils.parse.is_call_sign(42) is False

    # To short or 2 long
    assert utils.parse.is_call_sign("DF1ABCX") is False
    assert utils.parse.is_call_sign("DF1ABCEFG") is False
    assert utils.parse.is_call_sign("1ABCX") is False
    # 4th character is not an number
    assert utils.parse.is_call_sign("XXXXXX") is False

    # Some valid checks
    # 1x2
    result = utils.parse.is_call_sign("A0AF")
    assert isinstance(result, dict)
    assert result["callsign"] == "A0AF"
    assert result["ssid"] == ""

    # 2x1
    result = utils.parse.is_call_sign("AA0A")
    assert isinstance(result, dict)
    assert result["callsign"] == "AA0A"
    assert result["ssid"] == ""

    # 2x2
    result = utils.parse.is_call_sign("AA0AF")
    assert isinstance(result, dict)
    assert result["callsign"] == "AA0AF"
    assert result["ssid"] == ""

    result = utils.parse.is_call_sign("AA0AF-23")
    assert isinstance(result, dict)
    assert result["callsign"] == "AA0AF"
    assert result["ssid"] == "23"

    # 1x3
    result = utils.parse.is_call_sign("K0ACL")
    assert isinstance(result, dict)
    assert result["callsign"] == "K0ACL"
    assert result["ssid"] == ""

    # 2x3
    result = utils.parse.is_call_sign("DF1ABC")
    assert isinstance(result, dict)
    assert result["callsign"] == "DF1ABC"
    assert result["ssid"] == ""

    # Get our SSID
    result = utils.parse.is_call_sign("DF1ABC-14")
    assert result["callsign"] == "DF1ABC"
    assert result["ssid"] == "14"


def test_is_phone_no():
    """
    API: is_phone_no() function

    """
    # Invalid numbers
    assert utils.parse.is_phone_no(None) is False
    assert utils.parse.is_phone_no(42) is False
    assert utils.parse.is_phone_no(object) is False
    assert utils.parse.is_phone_no("") is False
    assert utils.parse.is_phone_no("1") is False
    assert utils.parse.is_phone_no("12") is False
    assert utils.parse.is_phone_no("abc") is False
    assert utils.parse.is_phone_no("+()") is False
    assert utils.parse.is_phone_no("+") is False
    assert utils.parse.is_phone_no(None) is False
    assert utils.parse.is_phone_no(42) is False
    assert utils.parse.is_phone_no(object, min_len=0) is False
    assert utils.parse.is_phone_no("", min_len=1) is False
    assert utils.parse.is_phone_no("abc", min_len=0) is False
    assert utils.parse.is_phone_no("", min_len=0) is False

    # The largest length accepted can be changed
    assert utils.parse.is_phone_no("1" * 15) is False
    assert utils.parse.is_phone_no("1" * 15, max_len=15)["full"] == "1" * 15
    assert utils.parse.is_phone_no("1" * 16, max_len=15) is False

    # Ambigious, but will document it here in this test as such
    results = utils.parse.is_phone_no("+((()))--+", min_len=0)
    assert results["country"] == ""
    assert results["area"] == ""
    assert results["line"] == ""
    assert results["pretty"] == ""
    assert results["full"] == ""

    # Valid phone numbers
    assert utils.parse.is_phone_no("+(0)") is False
    results = utils.parse.is_phone_no("+(0)", min_len=1)
    assert results["country"] == ""
    assert results["area"] == ""
    assert results["line"] == "0"
    assert results["pretty"] == "0"
    assert results["full"] == "0"

    assert utils.parse.is_phone_no("1") is False
    results = utils.parse.is_phone_no("1", min_len=1)
    assert results["country"] == ""
    assert results["area"] == ""
    assert results["line"] == "1"
    assert results["pretty"] == "1"
    assert results["full"] == "1"

    assert utils.parse.is_phone_no("12") is False
    results = utils.parse.is_phone_no("12", min_len=2)
    assert results["country"] == ""
    assert results["area"] == ""
    assert results["line"] == "12"
    assert results["pretty"] == "12"
    assert results["full"] == "12"

    assert utils.parse.is_phone_no("911") is False
    results = utils.parse.is_phone_no("911", min_len=3)
    assert isinstance(results, dict)
    assert results["country"] == ""
    assert results["area"] == ""
    assert results["line"] == "911"
    assert results["pretty"] == "911"
    assert results["full"] == "911"

    assert utils.parse.is_phone_no("1234") is False
    results = utils.parse.is_phone_no("1234", min_len=4)
    assert isinstance(results, dict)
    assert results["country"] == ""
    assert results["area"] == ""
    assert results["line"] == "1234"
    assert results["pretty"] == "1234"
    assert results["full"] == "1234"

    assert utils.parse.is_phone_no("12345") is False
    results = utils.parse.is_phone_no("12345", min_len=5)
    assert isinstance(results, dict)
    assert results["country"] == ""
    assert results["area"] == ""
    assert results["line"] == "12345"
    assert results["pretty"] == "12345"
    assert results["full"] == "12345"

    assert utils.parse.is_phone_no("123456") is False
    results = utils.parse.is_phone_no("123456", min_len=6)
    assert isinstance(results, dict)
    assert results["country"] == ""
    assert results["area"] == ""
    assert results["line"] == "123456"
    assert results["pretty"] == "123456"
    assert results["full"] == "123456"

    # at 7 digits, the format hyphenates in the `pretty` section
    assert utils.parse.is_phone_no("1234567") is False
    results = utils.parse.is_phone_no("1234567", min_len=7)
    assert isinstance(results, dict)
    assert results["country"] == ""
    assert results["area"] == ""
    assert results["line"] == "1234567"
    assert results["pretty"] == "123-4567"
    assert results["full"] == "1234567"

    results = utils.parse.is_phone_no("1(800) 123-4567")
    assert isinstance(results, dict)
    assert results["country"] == "1"
    assert results["area"] == "800"
    assert results["line"] == "1234567"
    assert results["pretty"] == "+1 800-123-4567"
    assert results["full"] == "18001234567"


def test_parse_call_sign():
    """utils: parse_call_sign() testing"""
    # A simple single array entry (As str)
    results = utils.parse.parse_call_sign("")
    assert isinstance(results, list)
    assert len(results) == 0

    # just delimeters
    results = utils.parse.parse_call_sign(",  ,, , ,,, ")
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_call_sign(None)
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_call_sign(42)
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_call_sign(
        "this is not a parseable call sign at all"
    )
    assert isinstance(results, list)
    assert len(results) == 9

    results = utils.parse.parse_call_sign(
        "this is not a parseable call sign at all", store_unparseable=False
    )
    assert isinstance(results, list)
    assert len(results) == 0

    # Now test valid call signs
    results = utils.parse.parse_call_sign("0A1DEF")
    assert isinstance(results, list)
    assert len(results) == 1
    assert "0A1DEF" in results

    results = utils.parse.parse_call_sign("0A1DEF, DF1ABC")
    assert isinstance(results, list)
    assert len(results) == 2
    assert "0A1DEF" in results
    assert "DF1ABC" in results

    results = utils.parse.parse_call_sign("AA0A, A0AF-12, GARBAGE")
    assert isinstance(results, list)
    assert len(results) == 2
    assert "AA0A" in results
    assert "A0AF-12" in results


def test_parse_domain_service_targets():
    """utils: parse_domain_service_targets() testing"""

    results = utils.parse.parse_domain_service_targets("")
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_domain_service_targets("service1 service2")
    assert isinstance(results, list)
    assert len(results) == 2
    assert "service1" in results
    assert "service2" in results

    results = utils.parse.parse_domain_service_targets(
        "service1:target1,target2"
    )
    assert isinstance(results, list)
    assert len(results) == 1
    assert "service1:target1,target2" in results

    results = utils.parse.parse_domain_service_targets(
        "service1:target1,target2 service2 domain.service3"
    )
    assert isinstance(results, list)
    assert len(results) == 3
    assert "service1:target1,target2" in results
    assert "service2" in results
    assert "domain.service3" in results

    # Support a comma in the space between entries
    results = utils.parse.parse_domain_service_targets(
        "service1:target1,target2, service2 ,domain.service3,    ,  , service4"
    )
    assert isinstance(results, list)
    assert len(results) == 4
    assert "service1:target1,target2" in results
    assert "service2" in results
    assert "domain.service3" in results
    assert "service4" in results

    results = utils.parse.parse_domain_service_targets(
        "service:target1,target2"
    )
    assert isinstance(results, list)
    assert len(results) == 1
    assert "service:target1,target2" in results

    # One target, or more than two, all stay with their service
    for entry in ("service:t1", "domain.service:t1", "service:t1,t2,t3"):
        assert utils.parse.parse_domain_service_targets(entry) == [entry]

    # Several entries in one string are still told apart
    assert utils.parse.parse_domain_service_targets(
        "service1:t1 domain.service2:t2,t3,t4, service3"
    ) == ["service1:t1", "domain.service2:t2,t3,t4", "service3"]

    # Entries are kept whole, whatever they hold
    for entry in (
        "a.b.c",
        "service:target:extra",
        "service:my.device",
        "service:a@example.com,b@example.com",
    ):
        assert utils.parse.parse_domain_service_targets(entry) == [entry]

    # A bad entry is kept for reporting, or left out if asked
    assert utils.parse.parse_domain_service_targets("a.b.c service") == [
        "a.b.c",
        "service",
    ]
    assert utils.parse.parse_domain_service_targets(
        "a.b.c service", store_unparseable=False
    ) == ["service"]

    # Handle unparseables
    results = utils.parse.parse_domain_service_targets(
        ": %invalid ^entries%", store_unparseable=False
    )
    assert isinstance(results, list)
    assert len(results) == 0

    # Verify many separators complete in reasonable time.
    t0 = time.monotonic()
    utils.parse.parse_domain_service_targets("ha.smtp" + " , " * 30)
    utils.parse.parse_domain_service_targets(" " * 20000 + "!")
    assert time.monotonic() - t0 < 5.0


def test_parse_phone_no():
    """utils: parse_phone_no() testing"""
    # A simple single array entry (As str)
    results = utils.parse.parse_phone_no("")
    assert isinstance(results, list)
    assert len(results) == 0

    # just delimeters
    results = utils.parse.parse_phone_no(",  ,, , ,,, ")
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_phone_no(",")
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_phone_no(None)
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_phone_no(42)
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_phone_no(
        "this is not a parseable phoneno at all"
    )
    assert isinstance(results, list)
    assert len(results) == 8
    # Now we do it again with the store_unparsable flag set to False
    results = utils.parse.parse_phone_no(
        "this is not a parseable email at all", store_unparseable=False
    )
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_phone_no("+", store_unparseable=False)
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_phone_no("(", store_unparseable=False)
    assert isinstance(results, list)
    assert len(results) == 0

    # Number is too short
    results = utils.parse.parse_phone_no("0", store_unparseable=False)
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_phone_no("12", store_unparseable=False)
    assert isinstance(results, list)
    assert len(results) == 0

    # Now test valid phone numbers
    results = utils.parse.parse_phone_no("+1 (124) 245 2345")
    assert isinstance(results, list)
    assert len(results) == 1
    assert "+1 (124) 245 2345" in results

    results = utils.parse.parse_phone_no("911", store_unparseable=False)
    assert isinstance(results, list)
    assert len(results) == 1
    assert "911" in results

    results = utils.parse.parse_phone_no(
        "911, 123-123-1234", store_unparseable=False
    )
    assert isinstance(results, list)
    assert len(results) == 2
    assert "911" in results
    assert "123-123-1234" in results

    # Space variations
    results = utils.parse.parse_phone_no(" 911  , +1 (123) 123-1234")
    assert isinstance(results, list)
    assert len(results) == 2
    assert "911" in results
    assert "+1 (123) 123-1234" in results

    results = utils.parse.parse_phone_no(" 911  , + 1 ( 123 ) 123-1234")
    assert isinstance(results, list)
    assert len(results) == 2
    assert "911" in results
    assert "+ 1 ( 123 ) 123-1234" in results

    # Verify trailing-whitespace runs complete in reasonable time.
    t0 = time.monotonic()
    results = utils.parse.parse_phone_no("+12345678901" + " " * 1000)
    assert time.monotonic() - t0 < 5.0
    assert results == ["+12345678901"]


def test_parse_phone_no_mixed_entries():
    """utils: parse_phone_no() keeps every entry of a mixed list."""

    # A bad entry no longer hides the phone number before it, and is kept
    # (in order) so the caller can report it
    mixed = "+12025550123, rubbish, +12025550124"
    assert utils.parse.parse_phone_no(mixed) == [
        "+12025550123",
        "rubbish",
        "+12025550124",
    ]
    assert utils.parse.parse_phone_no(mixed, store_unparseable=False) == [
        "+12025550123",
        "+12025550124",
    ]
    assert utils.parse.parse_phone_no("rubbish, +12025550123") == [
        "rubbish",
        "+12025550123",
    ]

    # A number followed by a separator and nothing else
    assert utils.parse.parse_phone_no(
        "+12025550123,", store_unparseable=False
    ) == ["+12025550123"]

    # Semicolons and brackets separate numbers just as commas do
    assert utils.parse.parse_phone_no(
        "+12025550123,+12025550124;+12025550125"
    ) == ["+12025550123", "+12025550124", "+12025550125"]
    assert utils.parse.parse_phone_no(
        "[+12025550123][+12025550124]", store_unparseable=False
    ) == ["+12025550123", "+12025550124"]

    # A number written with spaces is kept whole beside other targets
    assert utils.parse.parse_phone_no("+1 202 555 0123, @group, #chan") == [
        "+1 202 555 0123",
        "@group",
        "#chan",
    ]

    # The same holds when numbers carry a prefix
    assert utils.parse.parse_phone_no(
        "sms:+12025550123, bogus, tel:+12025550124", prefix=True
    ) == ["sms:+12025550123", "bogus", "tel:+12025550124"]

    # Numbers separated by spaces alone still read as before
    assert utils.parse.parse_phone_no("+12025550123 +12025550124") == [
        "+12025550123",
        "+12025550124",
    ]

    # Many short entries are still read in reasonable time
    t0 = time.monotonic()
    results = utils.parse.parse_phone_no(
        "+12025550123, rubbish; " * 20000, store_unparseable=False
    )
    assert time.monotonic() - t0 < 5.0
    assert len(results) == 20000


def test_parse_emails():
    """utils: parse_emails() testing"""
    # A simple single array entry (As str)
    results = utils.parse.parse_emails("")
    assert isinstance(results, list)
    assert len(results) == 0

    # just delimeters
    results = utils.parse.parse_emails(",  ,, , ,,, ")
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_emails(",")
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_emails(None)
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_emails(42)
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_emails("this is not a parseable email at all")
    assert isinstance(results, list)
    assert len(results) == 8
    # Now we do it again with the store_unparsable flag set to False
    results = utils.parse.parse_emails(
        "this is not a parseable email at all", store_unparseable=False
    )
    assert isinstance(results, list)
    assert len(results) == 0

    # Now test valid emails
    results = utils.parse.parse_emails("user@example.com")
    assert isinstance(results, list)
    assert len(results) == 1
    assert "user@example.com" in results

    results = utils.parse.parse_emails("a@")
    assert isinstance(results, list)
    assert len(results) == 1
    assert "a@" in results

    results = utils.parse.parse_emails("user1@example.com user2@example.com")
    assert isinstance(results, list)
    assert len(results) == 2
    assert "user1@example.com" in results
    assert "user2@example.com" in results

    # Commas and spaces found inside URLs are ignored
    emails = [
        "user1@example.com,",
        "test1@example.com,,, abcd@example.com",
        "Chuck Norris roundhouse@kick.com",
        "David Spade dspade@example.com, Yours Truly yours@truly.com",
    ]

    results = utils.parse.parse_emails(", ".join(emails))
    assert isinstance(results, list)
    assert len(results) == 6
    assert "user1@example.com" in results
    assert "test1@example.com" in results
    assert "abcd@example.com" in results
    assert "Chuck Norris roundhouse@kick.com" in results
    assert "David Spade dspade@example.com" in results
    assert "Yours Truly yours@truly.com" in results

    # Test triangle bracket parsing
    # Commas and spaces found inside URLs are ignored
    emails = [
        "User1 user1@example.com",
        "User 2 user2@example.com",
        "User Three <user3@example.com>",
        "The Forth User: <user4@example.com>",
        "5th User: user4@example.com",
    ]

    results = utils.parse.parse_emails(", ".join(emails))
    assert isinstance(results, list)
    assert len(results) == len(emails)
    for email in emails:
        assert email in results
        is_email = utils.parse.is_email(email)
        assert is_email
        assert is_email.get("name")

    # pass the entries in as a list
    results = utils.parse.parse_emails(emails)
    assert isinstance(results, list)
    assert len(results) == len(emails)
    for email in emails:
        assert email in results

    # Pass in some unparseables
    results = utils.parse.parse_emails("garbage")
    assert isinstance(results, list)
    assert len(results) == 1

    results = utils.parse.parse_emails("garbage", store_unparseable=False)
    assert isinstance(results, list)
    assert len(results) == 0

    # Pass in garbage
    results = utils.parse.parse_emails(object)
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_emails(42)
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_emails([None, object, 42])
    assert isinstance(results, list)
    assert len(results) == 0

    # Verify trailing-whitespace runs complete in reasonable time.
    t0 = time.monotonic()
    results = utils.parse.parse_emails("victim@example.com" + " " * 400)
    assert time.monotonic() - t0 < 5.0
    assert results == ["victim@example.com"]

    # Quoted display names containing commas are kept as a single token.
    results = utils.parse.parse_emails(
        '"John, Jason & Mike" <team@example.com>'
    )
    assert results == ['"John, Jason & Mike" <team@example.com>']

    results = utils.parse.parse_emails(
        '"Smith, Jane" <jane@example.com>, Bob Jones <bob@example.com>'
    )
    assert len(results) == 2
    assert '"Smith, Jane" <jane@example.com>' in results
    assert "Bob Jones <bob@example.com>" in results


@pytest.mark.parametrize(
    "entry",
    (
        "me@test.exämple",
        # The same letter with its accent stored on its own
        "me@test.exa\u0308mple",
        "o'brien@test.exämple",
        "me@mail.example.c0é",
        "o'brien@example.com@evil.com",
        # Other characters that may join two parts of a domain
        "me@example.com\u3002org",
        "me@example.com\u2013test.org",
        "'alice@example.com'@other.com",
        "'alice@example.com.'",
        # Too long to be an address
        "x" * 300 + "@example.com",
        "<" + "x" * 300 + "@example.com>",
    ),
)
def test_parse_emails_never_shortens_an_address(entry):
    """An unusable address is returned whole so it can be refused."""
    results = utils.parse.parse_emails(f"a@example.com, {entry}, b@b.ca")
    assert results == ["a@example.com", entry, "b@b.ca"]
    assert utils.parse.is_email(entry) is False


# The ways to write an address
EMAIL_STYLES = (
    "{}",
    "'{}'",
    '"{}"',
    "<{}>",
    "Pat <{}>",
    '"Pat" <{}>',
    "Pat: {}",
    "Pat: <{}>",
)


@pytest.mark.parametrize("separator", (",", ", ", " , ", ";", "; ", "\n", " "))
@pytest.mark.parametrize("first", EMAIL_STYLES)
@pytest.mark.parametrize("second", EMAIL_STYLES)
def test_parse_emails_two_addresses(first, second, separator):
    """Two addresses are always read as two, however they are written."""
    addresses = ["o'brien@b.ca", "you@b.ca"]
    if (
        separator == " "
        and second == "<{}>"
        and first in ("{}", "'{}'", '"{}"')
    ):
        # This is a name and its address instead
        addresses = addresses[1:]

    entry = separator.join(
        (first.format("o'brien@b.ca"), second.format("you@b.ca"))
    )

    results = utils.parse.parse_emails(entry)
    if separator == " " and first == '"{}"' and "Pat" in second:
        # The first may only be a part of the name, so neither is used
        assert results == [entry]
        assert utils.parse.is_email(entry) is False
        return

    assert [
        utils.parse.is_email(result)["full_email"] for result in results
    ] == addresses


@pytest.mark.parametrize(
    "separator",
    (
        ",",
        " , ",
        "  ,\t",
        ",,",
        ", ,",
        "\t",
        "\r\n",
        "   ",
        "\u00a0",
        " ; ",
        ";;",
    ),
)
def test_parse_emails_spacing(separator):
    """Any mix of spaces, commas and semicolons divides recipients."""
    entries = ["a@b.ca", "Pat O'Brien <o'b@b.ca>", "<c@b.ca>", "'d@b.ca'"]
    entry = f"  {separator.join(entries)} , "

    results = utils.parse.parse_emails(entry)
    assert [
        utils.parse.is_email(result)["full_email"] for result in results
    ] == ["a@b.ca", "o'b@b.ca", "c@b.ca", "d@b.ca"]


@pytest.mark.parametrize(
    "name",
    (
        "Chris C",
        "C@k3MiX",
        "DJ C@k3MiX Jr",
        "C@k3.mix",
        "@chris",
        "Ops @ Home",
        "me@b.ca",
        "Pat me@b.ca",
    ),
)
@pytest.mark.parametrize(
    "style", ("{} <you@b.ca>", "{}: you@b.ca", "{}:you@b.ca")
)
def test_parse_emails_at_in_name(name, style):
    """Text ahead of an address is a name, even when it holds an @."""
    entry = style.format(name)
    results = utils.parse.parse_emails(f"a@b.ca, {entry}; {entry}, c@b.ca")
    assert results == ["a@b.ca", entry, entry, "c@b.ca"]

    result = utils.parse.is_email(entry)
    assert result["name"] == name
    assert result["full_email"] == "you@b.ca"


@pytest.mark.parametrize(
    "address, valid",
    (
        ("you@localhost", True),
        ("you@example.co1", True),
        ("you@example.xn--p1ai", True),
        ("you@test.exämple", False),
        ("you@b.ca-", False),
        ("you@", False),
        ("@b.ca", False),
        ("bad", False),
        ("", False),
        (" ", False),
        ("x" * 300 + "@b.ca", False),
    ),
)
@pytest.mark.parametrize(
    "name", ("me@b.ca", "me@localhost", '"me@b.ca, Team"', "Pat")
)
@pytest.mark.parametrize("ending", (">", ""))
def test_parse_emails_name_never_used(name, address, valid, ending):
    """A name is never read as the address, whatever the address is."""
    entry = f"{name} <{address}{ending}"
    results = utils.parse.parse_emails(entry)
    found = [
        result["full_email"]
        for result in map(utils.parse.is_email, results)
        if result
    ]
    assert found == ([address] if valid else [])


@pytest.mark.parametrize(
    "name",
    (
        "me@b.ca",
        "me@localhost",
        '"me@b.ca, Al"',
        '"Al, me@b.ca"',
        '"Pat" me@b.ca',
        'Pat "me@b.ca"',
        '"Pat" "PJ" me@b.ca',
    ),
)
@pytest.mark.parametrize("colon", (":", ": ", " : "))
def test_parse_emails_name_before_colon(name, colon):
    """A name ahead of a colon is never read as the address."""
    for address in ("bad", "@b.ca", "you@", "you@test.exämple"):
        entry = f"{name}{colon}{address}"
        results = utils.parse.parse_emails(f"{entry}, x@b.ca")
        assert results == [entry, "x@b.ca"]
        assert utils.parse.is_email(entry) is False

    # Quotes around the address are fine.  A name that is only partly in
    # quotes is not supported
    supported = '"' not in name or name[0] + name[-1] == '""'
    for address in ("you@b.ca", "'you@b.ca'", '"you@b.ca"'):
        results = utils.parse.parse_emails(f"{name}{colon}{address}")
        assert [bool(utils.parse.is_email(r)) for r in results] == [supported]
        if supported:
            result = utils.parse.is_email(results[0])
            assert result["full_email"] == "you@b.ca"

    # A colon needs an address after it
    results = utils.parse.parse_emails("me@b.ca: , x@b.ca")
    assert results == ["me@b.ca:", "x@b.ca"]
    assert utils.parse.is_email("me@b.ca:") is False


def test_parse_emails_unfinished_bracket():
    """An unfinished entry never takes the next one with it."""
    for separator in (",", ";"):
        results = utils.parse.parse_emails(f"Pat <bad{separator} good@b.ca")
        assert results == ["Pat <bad", "good@b.ca"]


def test_parse_emails_starts_at_a_word():
    """An address is never taken from the middle of other text."""
    for entry in (
        "bad@o'b@c.ca",
        "me@localhost@o'b@c.ca",
        "x@(o'b@c.ca",
        "a@b.ca?cc=c@b.ca",
        "a@b.ca/c@b.ca",
        "Pat: a@b.ca?cc=c@b.ca",
        "mailto:a@b.ca?cc=c@b.ca",
        "<a@b.ca>?cc=c@b.ca",
        "Pat <a@b.ca>?cc=c@b.ca",
        "Pat <bad>?cc=c@b.ca",
        '"a@b.ca"?cc=c@b.ca',
        "'a@b.ca'?cc=c@b.ca",
        'Pat: "a@b.ca"?cc=c@b.ca',
        '"a@b.ca"@c.ca',
    ):
        assert utils.parse.parse_emails(entry) == [entry]
        assert utils.parse.is_email(entry) is False

    # A symbol may still start an address in quotes
    for entry in ('"#team@b.ca"', 'Pat: "#team@b.ca"'):
        (result,) = utils.parse.parse_emails(entry)
        assert utils.parse.is_email(result)["full_email"] == "#team@b.ca"

    # Two addresses need something between them
    for entry in ("<a@b.ca><c@b.ca>", "<a@b.ca>c@b.ca", '"a@b.ca""c@b.ca"'):
        assert utils.parse.parse_emails(entry) == [entry]
        assert utils.parse.is_email(entry) is False

    results = utils.parse.parse_emails('"a@b.ca" me@b.ca <bad>')
    assert results == ['"a@b.ca"', "me@b.ca <bad>"]


def test_parse_emails_name_with_bracket():
    """A name followed by a bracket or colon needs an address after it."""
    for entry in (
        "C@k3MiX <3",
        "Pat <user@>",
        "C@k3MiX: the best",
        "me@b.ca <3",
        "me@b.ca: bad",
    ):
        assert utils.parse.parse_emails(entry, store_unparseable=False) == []


def test_parse_emails_address_ahead_of_name():
    """An address followed by a name, or a new line, is its own entry."""
    results = utils.parse.parse_emails("a@b.ca Pat <c@b.ca>")
    assert results == ["a@b.ca", "Pat <c@b.ca>"]

    results = utils.parse.parse_emails("a@b.ca\n<c@b.ca>")
    assert results == ["a@b.ca", "<c@b.ca>"]


def test_parse_emails_single_quotes():
    """A single quote belongs to the entry it is typed in."""
    for entries in (
        ["'a@b.ca", "c@b.ca'"],
        ["'a@b.ca", "Bob <b@b.ca>'"],
        ["'alice@b.ca", "Bob 'bob@b.ca'"],
        ["'alice@b.ca", "'bob@b.ca'"],
        ["'alice@b.ca'", "bob@b.ca'"],
        ["'Pat' <pat@b.ca>", "bob@b.ca'"],
        ["'alice@b.ca", "Bob <bob@b.ca>"],
    ):
        assert utils.parse.parse_emails(", ".join(entries)) == entries

    # One after the > is not closing anything
    for entry in ("Bob <b@b.ca>'", "'Pat <pat@b.ca>'"):
        assert utils.parse.is_email(entry) is False


@pytest.mark.parametrize(
    "entry",
    (
        "me@b.ca",
        "me@localhost",
        "o'brien@b.ca",
        "user+tag@b.ca",
        "<me@b.ca>",
        "'me@b.ca'",
        "Pat O'Brien <o'brien@b.ca>",
        "\"O'Brien, Pat\" <o'brien@b.ca>",
        "Pat O'Brien: o'brien@b.ca",
        "Pat O'Brien o'brien@b.ca",
        "C@k3MiX <me@b.ca>",
        "C@k3MiX: me@b.ca",
        "me@b.ca <you@b.ca>",
        "me@b.ca <bad>",
        "me@b.ca: bad",
        "bad@",
    ),
)
def test_parse_emails_agrees_with_is_email(entry):
    """Both functions read an entry the same way, alone or in a list."""
    others = ["a@b.ca", "Bob <c@b.ca>"]
    assert utils.parse.parse_emails(entry) == [entry]
    assert utils.parse.parse_emails(", ".join([entry, *others])) == [
        entry,
        *others,
    ]
    assert utils.parse.parse_emails(", ".join([*others, entry])) == [
        *others,
        entry,
    ]

    # Only the entries that can't be used are refused
    usable = "bad" not in entry
    assert bool(utils.parse.is_email(entry)) is usable


@pytest.mark.parametrize(
    "entry, name",
    (
        ('"Pat" <pat@b.ca>', "Pat"),
        ("'Pat' <pat@b.ca>", "Pat"),
        ("\"'Pat'\" <pat@b.ca>", "Pat"),
        ("'\"Pat\"' <pat@b.ca>", "Pat"),
        ('"\\"Pat\\"" <pat@b.ca>', "Pat"),
        ("'Pat': pat@b.ca", "Pat"),
        ('"Pat <pat@b.ca>"', "Pat"),
        ("'O'Brien' <pat@b.ca>", "O'Brien"),
        ("\"'O'Brien'\" <pat@b.ca>", "O'Brien"),
        # These do not surround the name
        ("James' <pat@b.ca>", "James'"),
        ('"\\"PJ\\" Doe" <pat@b.ca>', '"PJ" Doe'),
        ('"\\"A\\" and \\"B\\"" <pat@b.ca>', '"A" and "B"'),
    ),
)
def test_parse_emails_drops_surrounding_quotes(entry, name):
    """Quotes around a name are not part of it."""
    (result,) = utils.parse.parse_emails(entry)
    result = utils.parse.is_email(result)
    assert (result["name"], result["full_email"]) == (name, "pat@b.ca")


def test_parse_emails_comments():
    """An address inside a comment is never used."""
    for comment in (
        "(formerly old@b.ca)",
        "(was <old@b.ca>)",
        "(old@b.ca)",
        "(sales, old@b.ca)",
        "(formerly old@b.ca",
    ):
        entries = [f"Pat <pat@b.ca> {comment}", "a@b.ca"]
        results = utils.parse.parse_emails("\n".join(entries))
        assert results == ["Pat <pat@b.ca>", comment, "a@b.ca"]
        assert utils.parse.is_email(comment) is False

    # The words of any other comment are reported as well
    results = utils.parse.parse_emails("Pat <pat@b.ca> (at work), a@b.ca")
    assert results == ["Pat <pat@b.ca>", "(at", "work)", "a@b.ca"]


@pytest.mark.parametrize(
    "entry, name",
    (
        ('"Pat \\"PJ\\" Doe" <pat@b.ca>', 'Pat "PJ" Doe'),
        (
            '"Ops \\"old, old@b.ca, new\\" team" <pat@b.ca>',
            'Ops "old, old@b.ca, new" team',
        ),
        ('"Support: Billing" <pat@b.ca>', "Support: Billing"),
        ('"Support: me@b.ca" <pat@b.ca>', "Support: me@b.ca"),
        ('"Support: Billing": pat@b.ca', "Support: Billing"),
        ('"a < b" <pat@b.ca>', "a < b"),
        ('"\'t Hooft" <pat@b.ca>', "'t Hooft"),
        ("'t Hooft <pat@b.ca>", "'t Hooft"),
        ("'t Hooft: pat@b.ca", "'t Hooft"),
    ),
)
def test_parse_emails_quoted_names(entry, name):
    """A name in double quotes is kept exactly as it is written."""
    assert utils.parse.parse_emails(f"a@b.ca, {entry}; c@b.ca") == [
        "a@b.ca",
        entry,
        "c@b.ca",
    ]
    result = utils.parse.is_email(entry)
    assert result["name"] == name
    assert result["full_email"] == "pat@b.ca"

    # The address is still checked
    assert utils.parse.is_email(entry.replace("pat@", "pat")) is False


def test_is_email_two_addresses():
    """Two addresses side by side are never read as one."""
    for entry in ("a@b.ca c@b.ca", '"a@b.ca" c@b.ca', "a@b.ca, c@b.ca"):
        assert utils.parse.is_email(entry) is False


def test_parse_emails_keeps_every_entry():
    """An entry is never dropped from a list without a trace."""
    entry = "me@localhost, a@b.ca, bad@, @b.ca, b@b.ca, Pat <it@localhost>"
    assert utils.parse.parse_emails(entry) == entry.split(", ")

    # Only the emails that can be used are asked for
    results = utils.parse.parse_emails(entry, store_unparseable=False)
    assert results == [
        "me@localhost",
        "a@b.ca",
        "b@b.ca",
        "Pat <it@localhost>",
    ]


@pytest.mark.parametrize(
    "part",
    (
        '"' + "a" * 250 + '"',
        "a" * 250 + '"',
        '"\\"' + "a" * 60,
        '"a a a a a a a a "',
        '"\\',
        "<a@",
        "'a@b.c!",
        "@a.a.a.a.a.a.a ",
        "@ ",
        "@" + "a" * 250 + " ",
        "a+" * 100 + "@",
        ": ",
        "a: ",
        "<",
        "<a",
        '"a@b.ca" ',
        "a@b.ca' ",
        "' ",
        "a@b.c: ",
        "<a@b.ca?",
        "a " * 120 + "<" + "b" * 2000,
    ),
)
def test_parse_emails_long_text_is_fast(part):
    """Repeated names and quotes are read in moments."""
    entry = "@" + part * (40000 // len(part)) + "!"
    started = time.monotonic()
    for result in utils.parse.parse_emails(entry):
        utils.parse.is_email(result)

    # This takes about a second at most; a slow pattern needs far longer
    assert time.monotonic() - started < 15.0


def test_parse_emails_domain_endings():
    """A domain ending in digits or dashes is read to its end."""
    for entry in ("me@example.co1", "me@example.xn--p1ai"):
        assert utils.parse.parse_emails(entry) == [entry]
        assert utils.parse.is_email(entry)["full_email"] == entry

    # A long label and address are read whole
    entry = "l" * 100 + "+" + "x" * 200 + "@example.com"
    assert utils.parse.parse_emails(entry) == [entry]
    assert utils.parse.is_email(entry)["full_email"] == entry

    # An address with punctuation after it is refused as it was typed
    for entry in ("me@example.com.", "me@example.com)", "me@example.com:"):
        assert utils.parse.parse_emails(entry) == [entry]
        assert utils.parse.is_email(entry) is False

    # Punctuation on its own is ignored
    assert utils.parse.parse_emails("me@example.com -") == ["me@example.com"]


def test_parse_urls():
    """utils: parse_urls() testing"""
    # A simple single array entry (As str)
    results = utils.parse.parse_urls("")
    assert isinstance(results, list)
    assert len(results) == 0

    # just delimeters
    results = utils.parse.parse_urls(",  ,, , ,,, ")
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_urls(",")
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_urls(None)
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_urls(42)
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_urls("this is not a parseable url at all")
    assert isinstance(results, list)
    # we still end up returning this
    assert len(results) == 8

    results = utils.parse.parse_urls(
        "this is not a parseable url at all", store_unparseable=False
    )
    assert isinstance(results, list)
    assert len(results) == 0

    # Now test valid URLs
    results = utils.parse.parse_urls("windows://")
    assert isinstance(results, list)
    assert len(results) == 1
    assert "windows://" in results

    results = utils.parse.parse_urls("windows:// gnome://")
    assert isinstance(results, list)
    assert len(results) == 2
    assert "windows://" in results
    assert "gnome://" in results

    # We don't want to parse out URLs that are part of another URL's arguments
    results = utils.parse.parse_urls("discord://host?url=https://localhost")
    assert isinstance(results, list)
    assert len(results) == 1
    assert "discord://host?url=https://localhost" in results

    # Commas and spaces found inside URLs are ignored
    urls = [
        (
            "mailgun://noreply@sandbox.mailgun.org/apikey/"
            "?to=test@example.com,test2@example.com,,"
            " abcd@example.com"
        ),
        (
            "mailgun://noreply@sandbox.another.mailgun.org/apikey/"
            "?to=hello@example.com,,hmmm@example.com,, abcd@example.com, ,"
        ),
        "windows://",
    ]

    # Since comma's and whitespace are the delimiters; they won't be
    # present at the end of the URL; so we just need to write a special
    # rstrip() as a regular exression to handle whitespace (\s) and comma
    # delimiter
    rstrip_re = re.compile(r"[\s,]+$")

    # Since a comma acts as a delimiter, we run a risk of a problem where the
    # comma exists as part of the URL and is therefore lost if it was found
    # at the end of it.

    results = utils.parse.parse_urls(", ".join(urls))
    assert isinstance(results, list)
    assert len(results) == len(urls)
    for url in urls:
        assert rstrip_re.sub("", url) in results

    # However if a comma is found at the end of a single url without a new
    # match to hit, it is saved and not lost

    # The comma at the end of the password will not be lost if we're
    # dealing with a single entry:
    url = "http://hostname?password=,abcd,"
    results = utils.parse.parse_urls(url)
    assert isinstance(results, list)
    assert len(results) == 1
    assert url in results

    # however if we have multiple entries, commas and spaces between
    # URLs will be lost, however the last URL will not lose the comma
    urls = [
        "schema1://hostname?password=,abcd,",
        "schema2://hostname?password=,abcd,",
    ]
    results = utils.parse.parse_urls(", ".join(urls))
    assert isinstance(results, list)
    assert len(results) == len(urls)

    # No match because the comma is gone in the results entry
    # schema1://hostname?password=,abcd
    assert urls[0] not in results
    assert urls[0][:-1] in results

    # However we wouldn't have lost the comma in the second one:
    # schema2://hostname?password=,abcd,
    assert urls[1] in results

    # Pass the list in (as a list); results are the same
    results = utils.parse.parse_urls(urls)
    assert isinstance(results, list)
    assert len(results) == len(urls)

    # Pass in garbage
    results = utils.parse.parse_urls(object)
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_urls(42)
    assert isinstance(results, list)
    assert len(results) == 0

    results = utils.parse.parse_urls([None, object, 42])
    assert isinstance(results, list)
    assert len(results) == 0

    # Verify trailing-whitespace runs complete in reasonable time.
    t0 = time.monotonic()
    results = utils.parse.parse_urls("https://example.com" + " " * 50000)
    assert time.monotonic() - t0 < 5.0
    assert results == ["https://example.com"]

    # A long run of letters with no "://" after it is also read quickly
    t0 = time.monotonic()
    results = utils.parse.parse_urls("://" + "a" * 50000)
    assert time.monotonic() - t0 < 5.0
    # Nothing in it is a URL, so it is kept as written to be reported
    assert results == ["://" + "a" * 50000]

    # Many schemas on a line that can never end a URL are read quickly
    t0 = time.monotonic()
    utils.parse.parse_urls("a://" * 50000 + "\nx")
    assert time.monotonic() - t0 < 5.0

    # A schema glued to the text before it is still read as one URL
    assert utils.parse.parse_urls("abcjson://a json://b") == [
        "abcjson://a",
        "json://b",
    ]


def test_parse_urls_nested_urls():
    """utils: parse_urls() only starts a new URL after a delimiter

    - A URL inside another (after "=", "/", "&", "#" or "@") stays part
      of it.
    - A space, tab, new line, comma or semicolon before a schema starts a
      new URL, even inside a query value.
    """
    cases = (
        # A URL inside another stays one URL
        (
            "reddit://credentials?url=https://url",
            ["reddit://credentials?url=https://url"],
        ),
        (
            "json://host/path?cb=https://a.example/x?y=1&z=http://b.example",
            ["json://host/path?cb=https://a.example/x?y=1&z=http://b.example"],
        ),
        (
            "json://host/https://other.example/path",
            ["json://host/https://other.example/path"],
        ),
        (
            "json://host#https://other.example",
            ["json://host#https://other.example"],
        ),
        (
            "json://user@https://other.example",
            ["json://user@https://other.example"],
        ),
        (
            "mailto://user:pass@example.com?to=mailto://a@example.com",
            ["mailto://user:pass@example.com?to=mailto://a@example.com"],
        ),
        (
            "reddit://credentials?url=https%3A%2F%2Furl",
            ["reddit://credentials?url=https%3A%2F%2Furl"],
        ),
        # An encoded comma keeps a list inside a query value together
        (
            "reddit://credentials?url=https://a%2Chttps://b",
            ["reddit://credentials?url=https://a%2Chttps://b"],
        ),
        # A URL inside another, followed by a second URL
        (
            "reddit://credentials?url=https://url, mailto://u:p@example.com",
            [
                "reddit://credentials?url=https://url",
                "mailto://u:p@example.com",
            ],
        ),
        # Each delimiter starts a new URL, even inside a query value
        (
            "reddit://credentials?url=https://a,https://b",
            ["reddit://credentials?url=https://a", "https://b"],
        ),
        (
            "reddit://credentials?url=https://a https://b",
            ["reddit://credentials?url=https://a", "https://b"],
        ),
        (
            "reddit://credentials?url=https://a;https://b",
            ["reddit://credentials?url=https://a", "https://b"],
        ),
        ("json://a\tjson://b", ["json://a", "json://b"]),
        ("json://a\njson://b", ["json://a", "json://b"]),
        ("json://a\r\njson://b", ["json://a", "json://b"]),
        ("JSON://a, HTTPS://b; xml://c", ["JSON://a", "HTTPS://b", "xml://c"]),
    )
    for text, expected in cases:
        assert utils.parse.parse_urls(text) == expected, repr(text)


def test_find_urls_matches_regex():
    """utils: find_urls() finds exactly what URL_DETECTION_RE finds"""
    # The expression as it was before find_urls() replaced it. Every
    # change to how URLs are split must still agree with it.
    original = re.compile(
        r"([a-z0-9]+?:\/\/.*?)(?=$|[\s,;]{1,32}[a-z0-9]{1,32}?:\/\/)", re.I
    )

    # Pieces that build every case the expression handles: schemas, the
    # delimiters, new lines, long runs and letters that fold to a-z.
    pieces = (
        "a",
        "Z",
        "1",
        "\u212a",
        "\u017f",
        ":",
        "/",
        "://",
        "json://",
        " ",
        "  ",
        "\t",
        "\n",
        ",",
        ";",
        "x",
        ".",
        "?",
        "=",
        "&",
        "#",
        "@",
        "%2C",
    )
    rng = random.Random(7)
    for _ in range(20000):
        text = "".join(rng.choice(pieces) for _ in range(rng.randint(0, 40)))
        if rng.random() < 0.05:
            # Around the 32 delimiter limit
            text = " " * rng.randint(30, 34) + text

        if rng.random() < 0.05:
            # Around the 32 character schema limit
            text += "a" * rng.randint(30, 34) + "://x"

        found = utils.parse.find_urls(text)
        assert found == utils.parse.URL_DETECTION_RE.findall(text), repr(text)
        assert found == original.findall(text), repr(text)


def test_parse_urls_semicolon_delimiter():
    """utils: parse_urls() accepts a semicolon between URLs"""

    # A semicolon is a delimiter just like the comma and whitespace
    for text in (
        "json://a/;json://b/",
        "json://a/ ; json://b/",
        "json://a/; json://b/",
        "json://a/,;  json://b/",
        "json://a/ ,; json://b/",
    ):
        assert utils.parse.parse_urls(text) == ["json://a/", "json://b/"]

    results = utils.parse.parse_urls("json://a/;json://b/;mailto://c/")
    assert results == ["json://a/", "json://b/", "mailto://c/"]

    # Each URL becomes its own service, the same as the comma form
    for text in (
        "json://a/;json://b/",
        "mailtos://u:p@h.com;json://b/",
    ):
        asset = Apprise()
        assert asset.add(text) is True
        assert len(asset) == 2
        comma = Apprise()
        assert comma.add(text.replace(";", ",")) is True
        assert len(asset) == len(comma)

    # A semicolon not followed by another URL is part of the URL
    for text in (
        "json://a/?x=1;2",
        "json://u:p;w@h/",
        "json://a/;b",
        "json://a/?url=x;y,z",
    ):
        assert utils.parse.parse_urls(text) == [text]

    # Even when other URLs are present
    results = utils.parse.parse_urls("json://a/?x=1;2;json://u:p;w@h/")
    assert results == ["json://a/?x=1;2", "json://u:p;w@h/"]


def test_dict_full_update():
    """utils: dict_full_update() testing"""
    dict_1 = {
        "a": 1,
        "b": 2,
        "c": 3,
        "d": {
            "z": 27,
            "y": 26,
            "x": 25,
        },
    }

    dict_2 = {
        "d": {
            "x": "updated",
            "w": 24,
        },
        "c": "updated",
        "e": 5,
    }
    utils.logic.dict_full_update(dict_1, dict_2)
    # Dictionary 2 is untouched
    assert len(dict_2) == 3
    assert dict_2["c"] == "updated"
    assert dict_2["d"]["w"] == 24
    assert dict_2["d"]["x"] == "updated"
    assert dict_2["e"] == 5

    # Dictionary 3 however has entries from Dict 2 applied
    # without disrupting entries that were not matched.
    assert len(dict_1) == 5
    assert dict_1["a"] == 1
    assert dict_1["b"] == 2
    assert dict_1["c"] == "updated"
    assert dict_1["d"]["w"] == 24
    assert dict_1["d"]["x"] == "updated"
    assert dict_1["d"]["y"] == 26
    assert dict_1["d"]["z"] == 27
    assert dict_1["e"] == 5


def test_parse_paths_keeps_spaces_in_names():
    """utils: parse_paths() splits only where a path ends.

    - Commas, semicolons, pipes and new lines always split
    - A space splits only before a new path (/, ~, *, C:\\, \\\\server)
    - List entries are kept whole; anything not a path raises TypeError
    """
    parse_paths = utils.parse.parse_paths

    # Spaces inside a name are kept; a space before a new path splits
    assert parse_paths("/srv/my folder /srv/b, .git") == [
        "/srv/my folder",
        "/srv/b",
        ".git",
    ]

    # Names are separated with a comma; a space keeps them together
    assert parse_paths(".git, .config") == [".git", ".config"]
    assert parse_paths(".git .config") == [".git .config"]

    # Every separator, with extra spacing and empty entries
    assert parse_paths(" /a;/b|/c \n\n /d ,, ~/e * ") == [
        "/a",
        "/b",
        "/c",
        "/d",
        "~/e",
        "*",
    ]

    # A folder name may hold spaces; the comma still separates entries
    assert parse_paths("/a path with a space/and another dir, /etc") == [
        "/a path with a space/and another dir",
        "/etc",
    ]
    assert parse_paths(
        "C:\\Program Files\\Apprise, C:\\Program Files (x86)\\Apprise"
    ) == ["C:\\Program Files\\Apprise", "C:\\Program Files (x86)\\Apprise"]

    # Windows drives (either slash) and network shares
    assert parse_paths(
        "C:\\Program Files\\Apprise d:/data \\\\server\\share"
    ) == ["C:\\Program Files\\Apprise", "d:/data", "\\\\server\\share"]

    # Nothing to split
    assert parse_paths("") == []
    assert parse_paths(" , ") == []

    # List entries are kept whole, even with a comma; a Path is accepted
    assert parse_paths(
        ["/srv/a,b", " /srv/my folder ", PurePosixPath("/p q"), ""]
    ) == [
        "/srv/a,b",
        "/srv/my folder",
        "/p q",
    ]

    # Several arguments are joined in order
    assert parse_paths("/a /b", ["/c d"]) == ["/a", "/b", "/c d"]

    # A list entry that is not a path is an error, not skipped
    with pytest.raises(TypeError):
        parse_paths([None])


def test_parse_list():
    """utils: parse_list() testing"""

    # Entries that only differ by surrounding whitespace are duplicates
    assert utils.parse.parse_list(
        "Tag A, Tag A,Tag B", allow_whitespace=False
    ) == ["Tag A", "Tag B"]

    # Blank and space-only entries are dropped whether sorting or not
    assert utils.parse.parse_list(
        ",Tag B, ,,Tag A, ", allow_whitespace=False
    ) == ["Tag A", "Tag B"]
    assert utils.parse.parse_list(
        ",Tag B, ,,Tag A, ", allow_whitespace=False, sort=False
    ) == ["Tag B", "Tag A"]
    assert utils.parse.parse_list(",b,,a, ") == ["a", "b"]
    assert utils.parse.parse_list(",b,,a, ", sort=False) == ["b", "a"]

    # A simple single array entry (As str)
    results = utils.parse.parse_list(
        ".mkv,.avi,.divx,.xvid,.mov,.wmv,.mp4,.mpg,.mpeg,.vob,.iso"
    )

    assert results == sorted(
        [
            ".divx",
            ".iso",
            ".mkv",
            ".mov",
            ".mpg",
            ".avi",
            ".mpeg",
            ".vob",
            ".xvid",
            ".wmv",
            ".mp4",
        ]
    )

    class StrangeObject:
        def __str__(self):
            return ".avi"

    # Now 2 lists with lots of duplicates and other delimiters
    results = utils.parse.parse_list(
        ".mkv,.avi,.divx,.xvid,.mov,.wmv,.mp4,.mpg .mpeg,.vob,,; ;",
        (".mkv,.avi,.divx,.xvid,.mov    ", "    .wmv,.mp4;.mpg,.mpeg,"),
        ".vob,.iso",
        [
            ".vob",
            [
                ".vob",
                ".mkv",
                StrangeObject(),
            ],
        ],
        StrangeObject(),
    )

    assert results == sorted(
        [
            ".divx",
            ".iso",
            ".mkv",
            ".mov",
            ".mpg",
            ".avi",
            ".mpeg",
            ".vob",
            ".xvid",
            ".wmv",
            ".mp4",
        ]
    )

    # Garbage in is removed
    assert utils.parse.parse_list(object(), 42, None) == []

    # Now a list with extras we want to add as strings
    # empty entries are removed
    results = utils.parse.parse_list(
        [
            ".divx",
            ".iso",
            ".mkv",
            ".mov",
            "",
            "  ",
            ".avi",
            ".mpeg",
            ".vob",
            ".xvid",
            ".mp4",
        ],
        ".mov,.wmv,.mp4,.mpg",
    )

    assert results == sorted(
        [
            ".divx",
            ".wmv",
            ".iso",
            ".mkv",
            ".mov",
            ".mpg",
            ".avi",
            ".vob",
            ".xvid",
            ".mpeg",
            ".mp4",
        ]
    )


def test_parse_helpers_nested_lists():
    """Nested input is walked without recursion and loops are skipped."""
    parse = utils.parse

    # Nesting far deeper than Python's recursion limit
    deep = ["a@example.com"]
    for _ in range(sys.getrecursionlimit() * 5):
        deep = [deep]

    assert parse.parse_list(deep) == ["a@example.com"]
    assert parse.parse_emails(deep) == ["a@example.com"]

    # A list that contains itself gives the same result as its flat form
    loop = ["b@example.com", "+15551234567", "DF1ABC", "light.on"]
    flat = list(loop)
    loop.append(loop)

    for fn in (
        parse.parse_list,
        parse.parse_emails,
        parse.parse_urls,
        parse.parse_phone_no,
        parse.parse_call_sign,
        parse.parse_domain_service_targets,
    ):
        assert fn(loop) == fn(flat)

    # A list that appears more than once keeps all of its values
    shared = ["c"]
    assert parse.parse_list([shared, shared], sort=False) == ["c", "c"]
    assert parse.parse_list([loop, loop], sort=False) == (
        parse.parse_list(flat + flat, sort=False)
    )

    # Order is kept when sorting is turned off
    assert parse.parse_list(["c", ("a", ["b"])], "d", sort=False) == [
        "c",
        "a",
        "b",
        "d",
    ]

    # Only top-level values are cast; non-strings inside a list are skipped
    assert parse.parse_list(1, [2, "x"], cast=str) == ["1", "x"]


def test_import_module(tmpdir):
    """utils: import_module testing"""
    # Prepare ourselves a file to work with
    bad_file_base = tmpdir.mkdir("a")
    bad_file = bad_file_base.join("README.md")
    bad_file.write(
        cleandoc("""
    I'm a README file, not a Python one.

    I can't be loaded
    """)
    )
    assert utils.module.import_module(str(bad_file), "invalidfile1") is None
    assert (
        utils.module.import_module(str(bad_file_base), "invalidfile2") is None
    )


def test_module_detection(tmpdir):
    """utils: test_module_detection() testing"""

    # Clear our working variables so they don't obstruct with the tests here
    N_MGR._paths_previously_scanned.clear()
    N_MGR._custom_module_map.clear()

    # Test case where we load invalid data
    N_MGR.module_detection(None)

    # Invalid data does not load anything
    assert len(N_MGR._paths_previously_scanned) == 0
    assert len(N_MGR._custom_module_map) == 0

    # Prepare ourselves a file to work with
    notify_hook_a_base = tmpdir.mkdir("a")
    notify_hook_a = notify_hook_a_base.join("hook.py")
    notify_hook_a.write(
        cleandoc("""
    from apprise.decorators import notify

    @notify(on="clihook")
    def mywrapper(body, title, notify_type, *args, **kwargs):
        pass
    """)
    )

    notify_ignore = notify_hook_a_base.join("README.md")
    notify_ignore.write(
        cleandoc("""
    We're not a .py file, so this file gets gracefully skipped
    """)
    )

    # Not previously loaded
    assert "clihook" not in N_MGR

    # load entry by string
    N_MGR.module_detection(str(notify_hook_a))
    N_MGR.module_detection(str(notify_ignore))
    N_MGR.module_detection(str(notify_hook_a_base))

    assert len(N_MGR._paths_previously_scanned) == 3
    assert len(N_MGR._custom_module_map) == 1

    # Now loaded
    assert "clihook" in N_MGR

    # load entry by array
    N_MGR.module_detection([str(notify_hook_a)])

    # No changes to our path
    assert len(N_MGR._paths_previously_scanned) == 3
    assert len(N_MGR._custom_module_map) == 1

    # Reset our variables for the next test
    N_MGR._paths_previously_scanned.clear()
    N_MGR._custom_module_map.clear()

    # Hidden files are ignored
    notify_hook_b_base = tmpdir.mkdir("b")
    notify_hook_b = notify_hook_b_base.join(".hook.py")
    notify_hook_b.write(
        cleandoc("""
    from apprise.decorators import notify

    # this is in a hidden file so it will not load
    @notify(on="hidden")
    def mywrapper(body, title, notify_type, *args, **kwargs):
        pass
    """)
    )

    assert "hidden" not in N_MGR

    N_MGR.module_detection([str(notify_hook_b)])

    # Verify that it did not load
    assert "hidden" not in N_MGR

    # Path was scanned; nothing loaded
    assert len(N_MGR._paths_previously_scanned) == 1
    assert len(N_MGR._custom_module_map) == 0

    # Reset our variables for the next test
    N_MGR._paths_previously_scanned.clear()
    N_MGR._custom_module_map.clear()

    # modules with no hooks found are ignored
    notify_hook_c_base = tmpdir.mkdir("c")
    notify_hook_c = notify_hook_c_base.join("empty.py")
    notify_hook_c.write("")

    N_MGR.module_detection([str(notify_hook_c)])

    # File was found, no custom modules
    assert len(N_MGR._paths_previously_scanned) == 1
    assert len(N_MGR._custom_module_map) == 0

    # A new path scanned
    N_MGR.module_detection([str(notify_hook_c_base)])
    assert len(N_MGR._paths_previously_scanned) == 2
    assert len(N_MGR._custom_module_map) == 0

    def create_hook(tdir, cache=True, on="valid1"):
        """Just a temporary hook creation tool for writing a working notify
        hook."""
        tdir.write(
            cleandoc(f"""
        from apprise.decorators import notify

        # this is a good hook but burried in hidden directory which won't
        # be accessed unless the file is pointed to via absolute path
        @notify(on="{on}")
        def mywrapper(body, title, notify_type, *args, **kwargs):
            pass
        """)
        )

        N_MGR.module_detection([str(tdir)], cache=cache)

    create_hook(notify_hook_c, on="valid1")
    assert "valid1" not in N_MGR

    # Even if we correct our empty file; the fact the directory has been
    # scanned and failed to load (same with file), it won't be loaded
    # a second time. This is intentional since module_detection() get's
    # called for every AppriseAsset() object creation.  This prevents us
    # from reloading conent over and over again wasting resources
    assert "valid1" not in N_MGR
    N_MGR.module_detection([str(notify_hook_c)])
    assert len(N_MGR._paths_previously_scanned) == 2
    assert len(N_MGR._custom_module_map) == 0

    # Even by absolute path...
    N_MGR.module_detection([str(notify_hook_c)])
    assert "valid1" not in N_MGR
    assert len(N_MGR._paths_previously_scanned) == 2
    assert len(N_MGR._custom_module_map) == 0

    # However we can bypass the cache if we really want to
    N_MGR.module_detection([str(notify_hook_c_base)], cache=False)
    assert "valid1" in N_MGR
    assert len(N_MGR._paths_previously_scanned) == 2
    assert len(N_MGR._custom_module_map) == 1

    # Bypassing it twice causes the module to load twice (not very efficient)
    # However we can bypass the cache if we really want to
    N_MGR.module_detection([str(notify_hook_c_base)], cache=False)
    assert "valid1" in N_MGR
    assert len(N_MGR._paths_previously_scanned) == 2
    assert len(N_MGR._custom_module_map) == 1

    # If you update the module (corrupting it in the process and reload)
    notify_hook_c.write(
        cleandoc("""
    raise ValueError
    """)
    )

    # Force no cache to cause the file to be replaced
    N_MGR.module_detection([str(notify_hook_c_base)], cache=False)

    # Our valid entry is no longer loaded
    assert "valid1" not in N_MGR

    # No change to scanned paths
    assert len(N_MGR._paths_previously_scanned) == 2
    # The previously loaded module is now gone
    assert len(N_MGR._custom_module_map) == 0

    # Reload our valid1 entry
    create_hook(notify_hook_c, on="valid1", cache=False)
    assert "valid1" in N_MGR
    assert len(N_MGR._paths_previously_scanned) == 2
    assert len(N_MGR._custom_module_map) == 1

    # Prepare an empty file
    notify_hook_c.write("")
    N_MGR.module_detection([str(notify_hook_c_base)], cache=False)

    # Our valid entry is no longer loaded
    assert "valid1" not in N_MGR
    assert len(N_MGR._paths_previously_scanned) == 2
    assert len(N_MGR._custom_module_map) == 0

    # Now reload our module again (this time rather then an exception, the
    # module is read back and swaps `valid1` for `valid2`
    create_hook(notify_hook_c, on="valid1", cache=False)
    assert "valid1" in N_MGR
    assert "valid2" not in N_MGR
    assert len(N_MGR._paths_previously_scanned) == 2
    assert len(N_MGR._custom_module_map) == 1

    create_hook(notify_hook_c, on="valid2", cache=False)
    assert "valid1" not in N_MGR
    assert "valid2" in N_MGR
    assert len(N_MGR._paths_previously_scanned) == 2
    assert len(N_MGR._custom_module_map) == 1

    # Reset our variables for the next test
    create_hook(notify_hook_c, on="valid1", cache=False)
    del N_MGR["valid1"]
    N_MGR._paths_previously_scanned.clear()
    N_MGR._custom_module_map.clear()

    notify_hook_d = notify_hook_c_base.join(".ignore.py")
    notify_hook_d.write("")
    notify_hook_e_base = notify_hook_c_base.mkdir(".ignore")
    notify_hook_e = notify_hook_e_base.join("__init__.py")
    notify_hook_e.write(
        cleandoc("""
    from apprise.decorators import notify

    # this is a good hook but burried in hidden directory which won't
    # be accessed unless the file is pointed to via absolute path
    @notify(on="valid2")
    def mywrapper(body, title, notify_type, *args, **kwargs):
        pass
    """)
    )

    # Try to load our base directory again; this time we search by the
    # directory; the only edge case we're testing here is it will not
    # even look at the .ignore.py file found since it is invalid
    N_MGR.module_detection([str(notify_hook_c_base)])
    assert "valid1" in N_MGR
    assert len(N_MGR._paths_previously_scanned) == 2
    assert len(N_MGR._custom_module_map) == 1

    # Reset our variables for the next test
    del N_MGR._schema_map["valid1"]
    N_MGR._paths_previously_scanned.clear()
    N_MGR._custom_module_map.clear()

    # Try to load our base directory again
    N_MGR.module_detection([str(notify_hook_c)])
    assert "valid1" in N_MGR

    # Hidden directories are not scanned
    assert "valid2" not in N_MGR

    assert len(N_MGR._paths_previously_scanned) == 1
    assert str(notify_hook_c) in N_MGR._paths_previously_scanned
    assert len(N_MGR._custom_module_map) == 1

    # However a direct reference to the hidden directory is okay
    N_MGR.module_detection([str(notify_hook_e_base)])

    # We loaded our module
    assert "valid2" in N_MGR
    assert len(N_MGR._paths_previously_scanned) == 3
    assert str(notify_hook_c) in N_MGR._paths_previously_scanned
    assert str(notify_hook_e) in N_MGR._paths_previously_scanned
    assert str(notify_hook_e_base) in N_MGR._paths_previously_scanned
    assert len(N_MGR._custom_module_map) == 2

    # Reset our variables for the next test
    del N_MGR._schema_map["valid1"]
    del N_MGR._schema_map["valid2"]
    N_MGR._paths_previously_scanned.clear()
    N_MGR._custom_module_map.clear()

    # Load our file directly
    assert "valid2" not in N_MGR
    N_MGR.module_detection([str(notify_hook_e)])

    # Now we have it loaded as expected
    assert "valid2" in N_MGR
    assert len(N_MGR._paths_previously_scanned) == 1
    assert str(notify_hook_e) in N_MGR._paths_previously_scanned
    assert len(N_MGR._custom_module_map) == 1

    # however if we try to load the base directory where the __init__.py
    # was already loaded from, it will not change anything
    N_MGR.module_detection([str(notify_hook_e_base)])
    assert "valid2" in N_MGR
    assert len(N_MGR._paths_previously_scanned) == 2
    assert str(notify_hook_e) in N_MGR._paths_previously_scanned
    assert str(notify_hook_e_base) in N_MGR._paths_previously_scanned
    assert len(N_MGR._custom_module_map) == 1

    # Tidy up for the next test
    del N_MGR._schema_map["valid2"]
    N_MGR._paths_previously_scanned.clear()
    N_MGR._custom_module_map.clear()

    assert "valid1" not in N_MGR
    assert "valid2" not in N_MGR
    assert "valid3" not in N_MGR
    notify_hook_f_base = tmpdir.mkdir("f")
    notify_hook_f = notify_hook_f_base.join("invalid.py")
    notify_hook_f.write(
        cleandoc("""
    from apprise.decorators import notify

    # A very invalid hook type... on should not be None
    @notify(on=None)
    def mywrapper(body, title, notify_type, *args, **kwargs):
        pass

    # An invalid name
    @notify(on='valid1', name=None)
    def mywrapper(body, title, notify_type, *args, **kwargs):
        pass

    # Another invalid name (so it's ignored)
    @notify(on='valid2', name=object)
    def mywrapper(body, title, notify_type, *args, **kwargs):
        pass

    # Simply put... the name has to be a string to be referenced
    # however this will still be loaded
    @notify(on='valid3', name=4)
    def mywrapper(body, title, notify_type, *args, **kwargs):
        pass

    """)
    )

    N_MGR.module_detection([str(notify_hook_f)])

    assert len(N_MGR._paths_previously_scanned) == 1
    assert len(N_MGR._custom_module_map) == 1
    assert "valid1" in N_MGR
    assert "valid2" in N_MGR
    assert "valid3" in N_MGR

    # Reset our variables for the next test
    del N_MGR._schema_map["valid1"]
    del N_MGR._schema_map["valid2"]
    del N_MGR._schema_map["valid3"]
    N_MGR._paths_previously_scanned.clear()
    N_MGR._custom_module_map.clear()

    # Now test the handling of just bad data entirely
    notify_hook_g_base = tmpdir.mkdir("g")
    notify_hook_g = notify_hook_g_base.join("binary.py")
    with open(str(notify_hook_g), "wb") as fout:
        fout.write(os.urandom(512))

    N_MGR.module_detection([str(notify_hook_g)])
    assert len(N_MGR._paths_previously_scanned) == 1
    assert len(N_MGR._custom_module_map) == 0

    # Reset our variables before we leave
    N_MGR._paths_previously_scanned.clear()
    N_MGR._custom_module_map.clear()


def test_exclusive_match():
    """utils: is_exclusive_match() testing"""

    # No Logic always returns True if there is also no data
    assert utils.logic.is_exclusive_match(data=None, logic=None) is True
    assert utils.logic.is_exclusive_match(data=None, logic=set()) is True
    assert utils.logic.is_exclusive_match(data="", logic=set()) is True
    assert utils.logic.is_exclusive_match(data="", logic=set()) is True

    # however, once data is introduced, True is no longer returned
    # if no logic has been specified
    assert utils.logic.is_exclusive_match(data="check", logic=set()) is False
    assert (
        utils.logic.is_exclusive_match(data=["check", "checkb"], logic=set())
        is False
    )

    # String delimters are stripped out so that a list can be formed
    # the below is just an empty token list
    assert utils.logic.is_exclusive_match(data=set(), logic=",;   ,") is True

    # garbage logic is never an exclusive match
    assert utils.logic.is_exclusive_match(data=set(), logic=object()) is False
    assert (
        utils.logic.is_exclusive_match(
            data=set(),
            logic=[
                object(),
            ],
        )
        is False
    )

    #
    # Test with logic:
    #
    data = {"abc"}

    # def in data
    assert utils.logic.is_exclusive_match(logic="def", data=data) is False
    # def in data
    assert (
        utils.logic.is_exclusive_match(
            logic=[
                "def",
            ],
            data=data,
        )
        is False
    )
    # def in data
    assert utils.logic.is_exclusive_match(logic=("def",), data=data) is False
    # def in data
    assert (
        utils.logic.is_exclusive_match(
            logic={
                "def",
            },
            data=data,
        )
        is False
    )
    # abc in data
    assert (
        utils.logic.is_exclusive_match(
            logic=[
                "abc",
            ],
            data=data,
        )
        is True
    )
    # abc in data
    assert utils.logic.is_exclusive_match(logic=("abc",), data=data) is True
    # abc in data
    assert (
        utils.logic.is_exclusive_match(
            logic={
                "abc",
            },
            data=data,
        )
        is True
    )
    # abc or def in data
    assert utils.logic.is_exclusive_match(logic="abc, def", data=data) is True

    #
    # Update our data set so we can do more advance checks
    #
    data = {"abc", "def", "efg", "xyz"}

    # match_all matches everything
    assert utils.logic.is_exclusive_match(logic="all", data=data) is True
    assert utils.logic.is_exclusive_match(logic=["all"], data=data) is True

    # def and abc in data
    assert (
        utils.logic.is_exclusive_match(logic=[("abc", "def")], data=data)
        is True
    )

    # cba and abc in data
    assert (
        utils.logic.is_exclusive_match(logic=[("cba", "abc")], data=data)
        is False
    )

    # www or zzz or abc and xyz
    assert (
        utils.logic.is_exclusive_match(
            logic=["www", "zzz", ("abc", "xyz")], data=data
        )
        is True
    )
    # www or zzz or abc and xyz (strings are valid too)
    assert (
        utils.logic.is_exclusive_match(
            logic=["www", "zzz", "abc, xyz"], data=data
        )
        is True
    )

    # www or zzz or abc and jjj
    assert (
        utils.logic.is_exclusive_match(
            logic=["www", "zzz", ("abc", "jjj")], data=data
        )
        is False
    )

    #
    # Empty data set
    #
    data = set()
    assert utils.logic.is_exclusive_match(logic=["www"], data=data) is False
    assert utils.logic.is_exclusive_match(logic="all", data=data) is True

    #
    # Update our data set so we can do more advance checks
    #
    data = {"always", "entry1"}
    # We'll always match on the with keyword always
    assert utils.logic.is_exclusive_match(logic="always", data=data) is True
    assert utils.logic.is_exclusive_match(logic="garbage", data=data) is True
    # However we will not match if we turn this feature off
    assert (
        utils.logic.is_exclusive_match(
            logic="garbage", data=data, match_always=False
        )
        is False
    )

    # Change default value from 'all' to 'match_me'. Logic matches
    # so we pass
    assert (
        utils.logic.is_exclusive_match(
            logic="match_me", data=data, match_all="match_me"
        )
        is True
    )


def test_exclusive_match_priority_tokens():
    """utils: is_exclusive_match() with priority-prefixed filter tokens"""

    # AppriseTag.__hash__ is name-only, so a set holds at most one entry per
    # tag name -- matching real usage where each URL has one priority.
    tag_ep3 = AppriseTag("endpoint", priority=3, has_priority=True)
    tag_other = AppriseTag("other", priority=1, has_priority=True)

    data = {tag_ep3, tag_other}

    # Exact priority match
    assert (
        utils.logic.is_exclusive_match(logic="3:endpoint", data=data) is True
    )

    # Priority mismatch -- "2:endpoint" does not match priority-3 entry
    assert (
        utils.logic.is_exclusive_match(logic="2:endpoint", data=data) is False
    )

    # Name-only filter matches via O(1) hash path regardless of stored priority
    assert utils.logic.is_exclusive_match(logic="endpoint", data=data) is True

    # Absent tag returns False
    assert utils.logic.is_exclusive_match(logic="absent", data=data) is False

    # AND group: both tokens present with correct priorities
    assert (
        utils.logic.is_exclusive_match(
            logic=[("3:endpoint", "1:other")], data=data
        )
        is True
    )

    # AND group: one priority mismatch fails the whole group
    assert (
        utils.logic.is_exclusive_match(
            logic=[("2:endpoint", "1:other")], data=data
        )
        is False
    )

    # OR: failing AND group rescued by a matching single token
    assert (
        utils.logic.is_exclusive_match(
            logic=[("2:endpoint", "1:other"), "3:endpoint"], data=data
        )
        is True
    )

    # OR: no term matches -- all fail
    assert (
        utils.logic.is_exclusive_match(
            logic=[("2:endpoint", "1:other"), "99:endpoint"], data=data
        )
        is False
    )

    # Backward compat: plain strings in data matched by a priority-prefixed
    # filter token (the for-loop fallback in _token_matches_data)
    str_data = {"endpoint", "other"}
    assert (
        utils.logic.is_exclusive_match(logic="7:endpoint", data=str_data)
        is True
    )
    assert (
        utils.logic.is_exclusive_match(logic="7:absent", data=str_data)
        is False
    )

    # match_all keyword short-circuits even with priority data
    assert utils.logic.is_exclusive_match(logic="all", data=data) is True


def test_apprise_validate_regex():
    """
    API: Apprise() Validate Regex tests

    """
    assert utils.parse.validate_regex(None) is None
    assert utils.parse.validate_regex(object) is None
    assert utils.parse.validate_regex(42) is None
    assert utils.parse.validate_regex("") is None
    assert utils.parse.validate_regex("  ") is None
    assert utils.parse.validate_regex("abc") == "abc"

    # value is a keyword that is extracted (if found)
    assert (
        utils.parse.validate_regex(
            "- abcd -", r"-(?P<value>[^-]+)-", fmt="{value}"
        )
        == "abcd"
    )
    assert (
        utils.parse.validate_regex(
            "- abcd -", r"-(?P<value>[^-]+)-", strip=False, fmt="{value}"
        )
        == " abcd "
    )

    # String flags supported in addition to numeric
    assert (
        utils.parse.validate_regex(
            "- abcd -", r"-(?P<value>[^-]+)-", "i", fmt="{value}"
        )
        == "abcd"
    )
    assert (
        utils.parse.validate_regex(
            "- abcd -", r"-(?P<value>[^-]+)-", re.I, fmt="{value}"
        )
        == "abcd"
    )

    # Test multiple flag settings
    assert (
        utils.parse.validate_regex(
            "- abcd -", r"-(?P<value>[^-]+)-", "isax", fmt="{value}"
        )
        == "abcd"
    )

    # Invalid flags are just ignored. The below fails to match
    # because the default value of 'i' is over-ridden by what is
    # identfied below, and no flag is set at the end of the day
    assert (
        utils.parse.validate_regex(
            "- abcd -", r"-(?P<value>[ABCD]+)-", "-%2gb", fmt="{value}"
        )
        is None
    )
    assert (
        utils.parse.validate_regex(
            "- abcd -", r"-(?P<value>[ABCD]+)-", "", fmt="{value}"
        )
        is None
    )
    assert (
        utils.parse.validate_regex(
            "- abcd -", r"-(?P<value>[ABCD]+)-", None, fmt="{value}"
        )
        is None
    )


def test_apply_templating():
    """utils: apply_template() testing"""

    template = "Hello {{fname}}, How are you {{whence}}?"

    result = utils.templates.apply_template(
        template, **{"fname": "Chris", "whence": "this morning"}
    )
    assert isinstance(result, str)
    assert result == "Hello Chris, How are you this morning?"

    # In this example 'whence' isn't provided, so it isn't swapped
    result = utils.templates.apply_template(template, **{"fname": "Chris"})
    assert isinstance(result, str)
    assert result == "Hello Chris, How are you {{whence}}?"

    # white space won't cause any ill affects:
    template = "Hello {{ fname }}, How are you {{   whence}}?"
    result = utils.templates.apply_template(
        template, **{"fname": "Chris", "whence": "this morning"}
    )
    assert isinstance(result, str)
    assert result == "Hello Chris, How are you this morning?"

    # No arguments won't cause any problems
    template = "Hello {{fname}}, How are you {{whence}}?"
    result = utils.templates.apply_template(template)
    assert isinstance(result, str)
    assert result == template

    # Wrong elements are simply ignored
    result = utils.templates.apply_template(
        template, **{"fname": "l2g", "whence": "this evening", "ignore": "me"}
    )
    assert isinstance(result, str)
    assert result == "Hello l2g, How are you this evening?"

    # Empty template makes things easy
    result = utils.templates.apply_template(
        "", **{"fname": "l2g", "whence": "this evening"}
    )
    assert isinstance(result, str)
    assert result == ""

    # Regular expressions are safely escapped and act as normal
    # tokens:
    template = "Hello {{.*}}, How are you {{[A-Z0-9]+}}?"
    result = utils.templates.apply_template(
        template, **{".*": "l2g", "[A-Z0-9]+": "this afternoon"}
    )
    assert result == "Hello l2g, How are you this afternoon?"

    # JSON is handled too such as escaping quotes
    template = '{value: "{{ value }}"}'
    result = utils.templates.apply_template(
        template,
        app_mode=utils.templates.TemplateType.JSON,
        **{"value": '"quotes are escaped"'},
    )
    assert result == '{value: "\\"quotes are escaped\\""}'

    # Keywords are matched without regard to case, and are swapped in too
    result = utils.templates.apply_template(
        "{{ Title }} {{BODY}} {{body}}", **{"title": "t", "body": "b"}
    )
    assert result == "t b b"

    # An exact case match wins when keywords only differ by case
    result = utils.templates.apply_template(
        "{{A}} {{a}} {{ a }}", **{"A": "1", "a": "2"}
    )
    assert result == "1 2 2"

    # Case matching follows the pattern, not str.lower()
    result = utils.templates.apply_template("{{\u03a3}}", **{"\u03c2": "s"})
    assert result == "s"

    # An empty placeholder is never swapped
    assert utils.templates.apply_template("{{}} {{ }}") == "{{}} {{ }}"


def test_cwe312_word():
    """utils: cwe312_word() testing"""
    assert utils.cwe312.cwe312_word(None) is None
    assert utils.cwe312.cwe312_word(42) == 42
    assert utils.cwe312.cwe312_word("") == ""
    assert utils.cwe312.cwe312_word(" ") == " "
    assert utils.cwe312.cwe312_word("!") == "!"

    assert utils.cwe312.cwe312_word("a") == "a"
    assert utils.cwe312.cwe312_word("ab") == "ab"
    assert utils.cwe312.cwe312_word("abc") == "abc"
    assert utils.cwe312.cwe312_word("abcd") == "abcd"
    assert utils.cwe312.cwe312_word("abcd", force=True) == "a...d"

    assert utils.cwe312.cwe312_word("abc--d") == "abc--d"
    assert utils.cwe312.cwe312_word("a-domain.ca") == "a...a"

    # Variances to still catch domain
    assert (
        utils.cwe312.cwe312_word("a-domain.ca", advanced=False)
        == "a-domain.ca"
    )
    assert (
        utils.cwe312.cwe312_word("a-domain.ca", threshold=6) == "a-domain.ca"
    )


def test_cwe312_url():
    """utils: cwe312_url() testing"""
    assert utils.cwe312.cwe312_url(None) is None
    assert utils.cwe312.cwe312_url(42) == 42
    assert utils.cwe312.cwe312_url("http://") == "http://"
    assert utils.cwe312.cwe312_url("discord://") == "discord://"
    assert utils.cwe312.cwe312_url("path") == "http://path"
    assert utils.cwe312.cwe312_url("path/") == "http://path/"

    # Now test http:// private data
    assert (
        utils.cwe312.cwe312_url("http://user:pass123@localhost")
        == "http://user:p...3@localhost"
    )
    assert (
        utils.cwe312.cwe312_url("http://user@localhost")
        == "http://user@localhost"
    )
    assert (
        utils.cwe312.cwe312_url("http://user@localhost?password=abc123")
        == "http://user@localhost?password=a...3"
    )
    assert (
        utils.cwe312.cwe312_url("http://user@localhost?secret=secret-.12345")
        == "http://user@localhost?secret=s...5"
    )

    assert (
        utils.cwe312.cwe312_url(
            "slack://mybot@xoxb-43598234231-3248932482278"
            "-BZK5Wj15B9mPh1RkShJoCZ44"
            "/lead2gold@gmail.com"
        )
        == "slack://mybot@x...4/l...m"
    )
    assert (
        utils.cwe312.cwe312_url(
            "slack://test@B4QP3WWB4/J3QWT41JM/XIl2ffpqXkzkwMXrJdevi7W3/#random"
        )
        == "slack://test@B...4/J...M/X...3/"
    )


@pytest.mark.parametrize(
    "name",
    [
        # The whole name matches
        *("apikey", "auth", "id", "key", "pass", "password", "sid", "to"),
        "webhook",
        # Part of the name matches
        *("token", "bot_token", "topic_auth_token", "tokens"),
        *("secret", "oauth_secret", "secret_value"),
        *("api_key", "api-key", "master_key", "app_id", "bot-id"),
        *("x-apikey", "myapikey", "x-password", "x-auth", "smtp_auth"),
        *("x-pin", "sim_pin", "x-pass", "smtp_pass"),
        *("cookie", "set-cookie", "session_cookies"),
    ],
)
def test_cwe312_url_secret_options(name):
    """utils: cwe312_url() hides options named like a secret"""
    assert (
        utils.cwe312.cwe312_url(f"json://localhost?{name}=abcd")
        == f"json://localhost?{name}=a...d"
    )


@pytest.mark.parametrize(
    "option",
    [
        # Common options
        *("format=text", "retry=3", "verify=no", "overflow=split"),
        # Options of a service
        *("mode=bot", "footer=yes", "priority=high", "method=PUT"),
        *("from=Chris", "tags=warning"),
        # Names that only contain a short secret name
        *("video=yes", "width=wide", "keyword=abcd", "keepalive=yes"),
        *("passive=yes", "topic=news", "author=Chris", "grid_idle=yes"),
        *("x-spin=yes", "to_pine=yes", "by-pass-all=yes"),
    ],
)
def test_cwe312_url_shown_options(option):
    """utils: cwe312_url() keeps other options readable"""
    url = f"json://localhost?{option}"
    assert utils.cwe312.cwe312_url(url) == url


@pytest.mark.parametrize("prefix", ["+", "-", ":"])
def test_cwe312_url_custom_options(prefix):
    """utils: cwe312_url() treats headers and custom options by name too"""
    url = f"json://localhost?{prefix}{{}}={{}}"
    for name in ("x-api-key", "authorization", "x-token", "key", "id"):
        assert utils.cwe312.cwe312_url(url.format(name, "abcd")) == url.format(
            name, "a...d"
        )

    # Any other name is readable
    for name in ("x-mode", "color", "video"):
        shown = url.format(name, "abcd")
        assert utils.cwe312.cwe312_url(shown) == shown

    # A value that looks like a secret is still hidden under any name
    assert utils.cwe312.cwe312_url(
        url.format("x-mode", "aB3dE5fG7hJ9kL1m")
    ) == url.format("x-mode", "a...m")


def test_cwe312_loggable():
    """utils: cwe312_loggable() testing"""

    # A url carrying credentials is masked
    assert (
        utils.cwe312.cwe312_loggable("http://user:pass123@localhost")
        == "http://user:p...3@localhost"
    )
    assert (
        utils.cwe312.cwe312_loggable(
            "https://user:pass123@example.com/private_key.pem"
        )
        == "https://user:p...3@example.com/p...m"
    )

    # Masking can be switched off, which is what secure_logging=False does
    assert (
        utils.cwe312.cwe312_loggable(
            "http://user:pass123@localhost", secure=False
        )
        == "http://user:pass123@localhost"
    )

    # Keep local paths readable so failures identify the affected file.
    for path in (
        "/etc/apprise/private_key.pem",
        "~/keys/private_key.pem",
        "./subscriptions.json",
        "subscriptions.json",
        "private_key.pem",
        "C:\\keys\\private.pem",
    ):
        assert utils.cwe312.cwe312_loggable(path) == path
        assert utils.cwe312.cwe312_loggable(path, secure=False) == path

    # A URL that follows other text is masked too
    for text, expected in (
        (" json://user:pass123@localhost", "json://user:p...3@localhost"),
        ("ab json://user:pass123@localhost", "ab json://user:p...3@localhost"),
        ("ab json://:pass123", "ab json://..."),
    ):
        assert utils.cwe312.cwe312_loggable(text) == expected

    # Nothing to print reads as a placeholder rather than 'None'
    assert utils.cwe312.cwe312_loggable(None) == "(none)"
    assert utils.cwe312.cwe312_loggable("") == "(none)"
    assert utils.cwe312.cwe312_loggable(0) == "(none)"
    assert utils.cwe312.cwe312_loggable(None, secure=False) == "(none)"

    # Anything that is not a string is turned into one rather than raising
    assert utils.cwe312.cwe312_loggable(42) == "42"
    assert utils.cwe312.cwe312_loggable(4.2) == "4.2"

    # Dictionaries remain available for administrator-facing diagnostics.
    details = {"password": "pass123"}
    assert utils.cwe312.cwe312_loggable(details) == str(details)
    assert utils.cwe312.cwe312_loggable(details, secure=False) == str(details)

    # Mask by default when the caller omits the setting.
    url = "http://user:pass123@localhost"
    assert utils.cwe312.cwe312_loggable(url) != url

    # Malformed URLs fail closed instead of returning credentials unchanged.
    for url in (
        "http://user:pass123@[",
        "http://user:pass123@example.com:bad",
        "http://user:pass123@example.com\nforged",
    ):
        result = utils.cwe312.cwe312_loggable(url)
        assert "pass123" not in result
        assert "\n" not in result

    assert (
        utils.cwe312.cwe312_loggable("http://user:pass123@[") == "http://..."
    )
    assert (
        utils.cwe312.cwe312_loggable("http://user:pass123@example.com:bad")
        == "http://..."
    )


def test_base64_encode_decode():
    """Utils:Base64:URLEncode & Decode."""
    assert utils.base64.base64_urlencode(None) is None
    assert utils.base64.base64_urlencode(42) is None
    assert utils.base64.base64_urlencode(object) is None
    assert utils.base64.base64_urlencode({}) is None
    assert utils.base64.base64_urlencode("") is None
    assert utils.base64.base64_urlencode("abc") is None
    assert utils.base64.base64_urlencode(b"") == ""
    assert utils.base64.base64_urlencode(b"abc") == "YWJj"

    assert utils.base64.base64_urldecode(None) is None
    assert utils.base64.base64_urldecode(42) is None
    assert utils.base64.base64_urldecode(object) is None
    assert utils.base64.base64_urldecode({}) is None

    assert utils.base64.base64_urldecode("abc") == b"i\xb7"
    assert utils.base64.base64_urldecode("") == b""
    assert utils.base64.base64_urldecode("YWJj") == b"abc"


def test_dict_base64_codec(tmpdir):
    """Test encoding/decoding of base64 content."""
    original = {
        "int": 1,
        "float": 2.3,
    }

    encoded, needs_decoding = utils.base64.encode_b64_dict(original)
    assert encoded == {"int": "b64:MQ==", "float": "b64:Mi4z"}
    assert needs_decoding is True
    decoded = utils.base64.decode_b64_dict(encoded)
    assert decoded == original

    # Values whose encoding holds the URL-safe "-" and "_" decode back too
    original_url_safe = {"dict": {"k": "???>>>"}}
    encoded, needs_decoding = utils.base64.encode_b64_dict(original_url_safe)
    assert encoded == {"dict": "b64:eyJrIjogIj8_Pz4-PiJ9"}
    assert utils.base64.decode_b64_dict(encoded) == original_url_safe

    # Values whose encoding holds "-" only or "_" only, with no padding,
    # "=" or "==", also round trip
    samples = {
        "dash": [">?", 1],
        "dash_pad2": [">>>"],
        "underscore": ["??"],
        "underscore_pad1": {"k": "~?"},
        "underscore_pad2": ["???"],
    }
    encoded, needs_decoding = utils.base64.encode_b64_dict(samples)
    assert needs_decoding is True
    assert encoded == {
        "dash": "b64:WyI-PyIsIDFd",
        "dash_pad2": "b64:WyI-Pj4iXQ==",
        "underscore": "b64:WyI_PyJd",
        "underscore_pad1": "b64:eyJrIjogIn4_In0=",
        "underscore_pad2": "b64:WyI_Pz8iXQ==",
    }
    assert utils.base64.decode_b64_dict(encoded) == samples

    # The standard "+" and "/" alphabet still decodes
    assert (
        utils.base64.decode_b64_dict({"dict": "b64:eyJrIjogIj8/Pz4+PiJ9"})
        == original_url_safe
    )

    # Missing padding is still refused, so the value is left as it was
    unpadded = {"dict": "b64:eyJhIjoxLCJiIjoyfQ"}
    assert utils.base64.decode_b64_dict(unpadded) == unpadded

    with mock.patch("json.dumps", side_effect=TypeError()):
        encoded, needs_decoding = utils.base64.encode_b64_dict(original)
        # we failed
        assert needs_decoding is False
        assert encoded == {
            "int": "1",
            "float": "2.3",
        }


def test_dir_size(tmpdir):
    """Test dir size tool."""

    # Nothing to find/see
    size, errors = utils.disk.dir_size(str(tmpdir))
    assert size == 0
    assert len(errors) == 0

    # Write a file in our root directory
    tmpdir.join("root.psdata").write("0" * 1024 * 1024)

    # Prepare some more directories
    namespace_1 = tmpdir.mkdir("abcdefg")
    namespace_2 = tmpdir.mkdir("defghij")
    namespace_2.join("cache.psdata").write("0" * 1024 * 1024)
    size, errors = utils.disk.dir_size(str(tmpdir))
    assert size == 1024 * 1024 * 2
    assert len(errors) == 0

    # Write another file
    namespace_1.join("cache.psdata").write("0" * 1024 * 1024)
    size, errors = utils.disk.dir_size(str(tmpdir))
    assert size == 1024 * 1024 * 3
    assert len(errors) == 0

    size, errors = utils.disk.dir_size(str(namespace_1))
    assert size == 1024 * 1024
    assert len(errors) == 0

    # Create a directory insde one of our namespaces
    subspace_1 = namespace_1.mkdir("zyx")
    size, errors = utils.disk.dir_size(str(namespace_1))
    assert size == 1024 * 1024

    subspace_1.join("cache.psdata").write("0" * 1024 * 1024)
    size, errors = utils.disk.dir_size(str(tmpdir))
    assert size == 1024 * 1024 * 4
    assert len(errors) == 0

    # Recursion limit reduced... no change at 2 as we can go 2
    # diretories deep no problem
    size, errors = utils.disk.dir_size(str(tmpdir), max_depth=2)
    assert size == 1024 * 1024 * 4
    assert len(errors) == 0

    size, errors = utils.disk.dir_size(str(tmpdir), max_depth=1)
    assert size == 1024 * 1024 * 3
    # we can't get into our subspace_1
    assert len(errors) == 1
    assert str(subspace_1) in errors

    size, errors = utils.disk.dir_size(str(tmpdir), max_depth=0)
    assert size == 1024 * 1024
    # we can't get into our namespace directories
    assert len(errors) == 2
    assert str(namespace_1) in errors
    assert str(namespace_2) in errors

    # Let's cause problems now and test the output
    size, errors = utils.disk.dir_size("invalid-directory", missing_okay=True)
    assert size == 0
    assert len(errors) == 0

    size, errors = utils.disk.dir_size("invalid-directory", missing_okay=False)
    assert size == 0
    assert len(errors) == 1
    assert "invalid-directory" in errors

    with mock.patch("os.scandir", side_effect=OSError()):
        size, errors = utils.disk.dir_size(str(tmpdir), missing_okay=True)
        assert size == 0
        assert len(errors) == 1
        assert str(tmpdir) in errors

    with mock.patch("os.scandir") as mock_scandir:
        mock_entry = mock.MagicMock()
        mock_entry.is_file.side_effect = OSError()
        mock_entry.path = "/test/path"
        # Mock the scandir return value to yield the mock entry
        mock_scandir.return_value.__enter__.return_value = [mock_entry]

        size, errors = utils.disk.dir_size(str(tmpdir))
        assert size == 0
        assert len(errors) == 1
        assert mock_entry.path in errors

    with mock.patch("os.scandir") as mock_scandir:
        mock_entry = mock.MagicMock()
        mock_entry.is_file.return_value = False
        mock_entry.is_dir.side_effect = OSError()
        mock_entry.path = "/test/path"
        # Mock the scandir return value to yield the mock entry
        mock_scandir.return_value.__enter__.return_value = [mock_entry]
        size, errors = utils.disk.dir_size(str(tmpdir))
        assert len(errors) == 1
        assert mock_entry.path in errors

    with mock.patch("os.scandir") as mock_scandir:
        mock_entry = mock.MagicMock()
        mock_entry.is_file.return_value = False
        mock_entry.is_dir.return_value = False
        # Mock the scandir return value to yield the mock entry
        mock_scandir.return_value.__enter__.return_value = [mock_entry]
        size, errors = utils.disk.dir_size(str(tmpdir))
        assert size == 0
        assert len(errors) == 0

    with mock.patch("os.scandir") as mock_scandir:
        mock_entry = mock.MagicMock()
        mock_entry.is_file.side_effect = FileNotFoundError()
        mock_entry.path = "/test/path"
        # Mock the scandir return value to yield the mock entry
        mock_scandir.return_value.__enter__.return_value = [mock_entry]

        size, errors = utils.disk.dir_size(str(tmpdir))
        assert size == 0
        # No file isn't a problem, we're calculating disksize anyway,
        # one less thing to calculate
        assert len(errors) == 0


def _read(path):
    """Return the bytes stored at ``path``."""
    with open(path, "rb") as f:
        return f.read()


def test_atomic_write_replaces_a_file_in_one_step(tmpdir):
    """The new content takes the place of the old and nothing is left over."""
    path = os.path.join(str(tmpdir), "data.json")
    with open(path, "wb") as f:
        f.write(b"old")

    with (
        mock.patch("os.fsync", wraps=os.fsync) as fsync,
        utils.disk.atomic_write(path) as f,
    ):
        f.write(b"new")

        # Readers still see the old content until the block ends
        assert _read(path) == b"old"

    assert _read(path) == b"new"
    assert os.listdir(str(tmpdir)) == ["data.json"]

    # Both the file and the folder holding it were put on disk.  Windows
    # can't sync a folder, so only the file is.
    assert fsync.call_count == (1 if platform.system() == "Windows" else 2)

    # Text is written too
    with utils.disk.atomic_write(path, "w", encoding="utf-8") as f:
        f.write("vault: ボールト")

    assert _read(path).decode("utf-8") == "vault: ボールト"


def test_atomic_write_keeps_a_backup_of_the_old_file(tmpdir):
    """The file being replaced is kept as the backup, if there is one."""
    path = os.path.join(str(tmpdir), "data")
    backup = os.path.join(str(tmpdir), "data.bak")

    # A new file has nothing to keep
    with utils.disk.atomic_write(path, backup=backup) as f:
        f.write(b"first")

    assert not os.path.exists(backup)

    with utils.disk.atomic_write(path, backup=backup) as f:
        f.write(b"second")

    assert _read(path) == b"second"
    assert _read(backup) == b"first"

    # Only the newest old copy is kept
    with utils.disk.atomic_write(path, backup=backup) as f:
        f.write(b"third")

    assert _read(path) == b"third"
    assert _read(backup) == b"second"

    # A file system without hard links gets a copy instead
    with (
        mock.patch("os.link", side_effect=OSError(errno.EPERM, "no links")),
        utils.disk.atomic_write(path, backup=backup) as f,
    ):
        f.write(b"fourth")

    assert _read(path) == b"fourth"
    assert _read(backup) == b"third"


def test_atomic_write_leaves_the_old_file_when_saving_fails(tmpdir):
    """A failed save leaves the old content and no temporary file."""
    path = os.path.join(str(tmpdir), "data")
    with open(path, "wb") as f:
        f.write(b"old")

    # The block raises halfway through
    with pytest.raises(ValueError), utils.disk.atomic_write(path) as f:
        f.write(b"half")
        raise ValueError()

    assert _read(path) == b"old"
    assert os.listdir(str(tmpdir)) == ["data"]

    # The content can't be put on disk
    with (
        mock.patch("os.fsync", side_effect=OSError(errno.EIO, "I/O error")),
        pytest.raises(OSError),
        utils.disk.atomic_write(path) as f,
    ):
        f.write(b"new")

    assert _read(path) == b"old"
    assert os.listdir(str(tmpdir)) == ["data"]

    # The swap fails
    with (
        mock.patch("os.replace", side_effect=OSError(errno.EACCES, "no")),
        mock.patch("os.unlink", side_effect=OSError(errno.EACCES, "no")),
        pytest.raises(OSError),
        utils.disk.atomic_write(path) as f,
    ):
        f.write(b"new")

    # Removing the temporary file was refused as well, so it is left beside
    # the untouched original
    assert _read(path) == b"old"
    assert len(os.listdir(str(tmpdir))) == 2


def test_atomic_write_saves_when_no_backup_can_be_kept(tmpdir):
    """A backup that can't be kept (such as on a share) never stops a save."""
    path = os.path.join(str(tmpdir), "data")
    backup = path + ".bak"
    with open(path, "wb") as f:
        f.write(b"old")

    with (
        mock.patch("os.link", side_effect=OSError(errno.EPERM, "no links")),
        mock.patch("shutil.copy2", side_effect=OSError(errno.EACCES, "no")),
        utils.disk.atomic_write(path, backup=backup) as f,
    ):
        f.write(b"new")

    assert _read(path) == b"new"
    assert not os.path.exists(backup)


def test_atomic_write_removes_temp_files_left_behind(tmpdir):
    """Old temporary files a stopped save left behind are removed."""
    folder = str(tmpdir)
    path = os.path.join(folder, "data")

    def make(name, age):
        # A file last changed ``age`` seconds ago
        full = os.path.join(folder, name)
        with open(full, "wb") as f:
            f.write(b"x")

        when = time.time() - age
        os.utime(full, (when, when))
        return name

    stale = make("data.abc123.tmp", utils.disk.STALE_TEMP_AGE + 60)
    fresh = make("data.def456.tmp", 5)
    other = make("other.ghi789.tmp", utils.disk.STALE_TEMP_AGE + 60)
    keep = make("data.keep", utils.disk.STALE_TEMP_AGE + 60)

    with utils.disk.atomic_write(path) as f:
        f.write(b"new")

    # Only the stale one of ours went; a save may still be writing the
    # fresh one, and the rest are not ours
    assert sorted(os.listdir(folder)) == sorted(["data", fresh, other, keep])
    assert stale not in os.listdir(folder)


def test_sweep_temp_files_never_raises(tmpdir):
    """Temporary files that can't be looked at or removed are left be."""
    folder = str(tmpdir)
    name = "data.abc123.tmp"
    with open(os.path.join(folder, name), "wb"):
        pass

    with mock.patch.object(utils.disk, "STALE_TEMP_AGE", -60):
        # The folder can't be read
        with mock.patch("os.listdir", side_effect=OSError()):
            utils.disk.sweep_temp_files(folder, "data.")

        # The file can't be removed
        with mock.patch("os.unlink", side_effect=OSError()):
            utils.disk.sweep_temp_files(folder, "data.")

        assert os.listdir(folder) == [name]

        # Removed once it can be
        utils.disk.sweep_temp_files(folder, "data.")

    assert os.listdir(folder) == []

    # A folder that is gone is not an error
    utils.disk.sweep_temp_files(os.path.join(folder, "missing"), "data.")


def test_atomic_write_leaves_nothing_open_on_a_bad_mode(tmpdir):
    """A mode open() refuses leaves no file and no open handle behind."""
    folder = str(tmpdir)
    fds = "/proc/self/fd"
    before = len(os.listdir(fds)) if os.path.isdir(fds) else None

    with (
        pytest.raises(ValueError),
        utils.disk.atomic_write(os.path.join(folder, "data"), mode="bad"),
    ):
        pass

    assert os.listdir(folder) == []
    if before is not None:
        # Where open handles can be counted, none was left open
        assert len(os.listdir(fds)) == before


def test_atomic_write_uses_the_temporary_folder_given(tmpdir):
    """The temporary file is made in ``temp_dir`` when one is given."""
    path = os.path.join(str(tmpdir), "data")
    temp = str(tmpdir.mkdir("tmp"))

    with (
        mock.patch("tempfile.mkstemp", wraps=tempfile.mkstemp) as mkstemp,
        utils.disk.atomic_write(path, temp_dir=temp) as f,
    ):
        f.write(b"data")

    assert mkstemp.call_args.kwargs["dir"] == temp
    assert _read(path) == b"data"
    assert os.listdir(temp) == []


def test_sync_file_skips_file_systems_that_cannot_sync(tmpdir):
    """Only a real write error is raised by sync_file()."""
    with open(os.path.join(str(tmpdir), "data"), "wb") as f:
        f.write(b"data")
        utils.disk.sync_file(f.fileno())

        for code in utils.disk.UNSUPPORTED_SYNC_ERRORS:
            with mock.patch("os.fsync", side_effect=OSError(code, "no")):
                utils.disk.sync_file(f.fileno())

        with (
            mock.patch("os.fsync", side_effect=OSError(errno.EIO, "I/O")),
            pytest.raises(OSError),
        ):
            utils.disk.sync_file(f.fileno())


@pytest.mark.skipif(
    platform.system() == "Windows", reason="Windows can't sync a folder"
)
def test_sync_dir_skips_folders_that_cannot_sync(tmpdir):
    """Only a real write error is raised by sync_dir()."""
    utils.disk.sync_dir(str(tmpdir))

    # A file system that can't sync a folder is not an error
    for code in utils.disk.UNSUPPORTED_SYNC_ERRORS:
        with mock.patch("os.fsync", side_effect=OSError(code, "no")):
            utils.disk.sync_dir(str(tmpdir))

    # A real write error is
    with (
        mock.patch("os.fsync", side_effect=OSError(errno.EIO, "I/O")),
        pytest.raises(OSError),
    ):
        utils.disk.sync_dir(str(tmpdir))

    # So is a folder that can't be opened
    with pytest.raises(OSError):
        utils.disk.sync_dir(os.path.join(str(tmpdir), "missing"))


def test_sync_dir_skipped_on_windows(tmpdir):
    """Windows never opens the folder, since it can't sync one."""
    with (
        mock.patch("platform.system", return_value="Windows"),
        mock.patch("os.open", side_effect=AssertionError("not opened")),
    ):
        utils.disk.sync_dir(str(tmpdir))


def test_atomic_write_reports_a_folder_that_was_not_saved(tmpdir):
    """A folder that fails to reach the disk is reported as an error."""
    path = os.path.join(str(tmpdir), "file")
    with (
        mock.patch.object(
            utils.disk, "sync_dir", side_effect=OSError(errno.EIO, "I/O")
        ),
        pytest.raises(OSError),
        utils.disk.atomic_write(path) as f,
    ):
        f.write(b"data")


def test_atomic_write_saves_a_bare_file_name(tmpdir, monkeypatch):
    """A file name without a folder is saved in the current folder."""
    monkeypatch.chdir(str(tmpdir))
    with utils.disk.atomic_write("state.json") as f:
        f.write(b"data")

    assert _read(os.path.join(str(tmpdir), "state.json")) == b"data"


def test_atomic_write_can_count_a_save_whose_folder_was_not_synced(tmpdir):
    """With strict off, a save readers already see is kept and logged."""
    path = os.path.join(str(tmpdir), "file")
    utils.disk.UNSYNCED_DIRS.clear()
    with (
        mock.patch.object(
            utils.disk, "sync_dir", side_effect=OSError(errno.EIO, "I/O")
        ),
        mock.patch.object(utils.disk.logger, "log") as log,
    ):
        for content in (b"one", b"two"):
            with utils.disk.atomic_write(path, strict=False) as f:
                f.write(content)

            assert _read(path) == content

    # A warning the first time, then debug for the same folder
    assert [c.args[0] for c in log.call_args_list] == [
        logging.WARNING,
        logging.DEBUG,
    ]

    # A full list of folders starts over
    with (
        mock.patch.object(utils.disk, "MAX_UNSYNCED_DIRS", 1),
        mock.patch.object(
            utils.disk, "sync_dir", side_effect=OSError(errno.EIO, "I/O")
        ),
        utils.disk.atomic_write(path, strict=False) as f,
    ):
        f.write(b"three")

    assert list(utils.disk.UNSYNCED_DIRS) == [str(tmpdir)]


def test_bytes_to_str():
    """Test Bytes to String representation."""
    # Garbage Entry
    assert utils.disk.bytes_to_str(None) is None
    assert utils.disk.bytes_to_str("") is None
    assert utils.disk.bytes_to_str("GARBAGE") is None

    # Good Entries
    assert utils.disk.bytes_to_str(0) == "0.00B"
    assert utils.disk.bytes_to_str(1) == "1.00B"
    assert utils.disk.bytes_to_str(1.1) == "1.10B"
    assert utils.disk.bytes_to_str(1024) == "1.00KB"
    assert utils.disk.bytes_to_str(1024 * 1024) == "1.00MB"
    assert utils.disk.bytes_to_str(1024 * 1024 * 1024) == "1.00GB"
    assert utils.disk.bytes_to_str(1024 * 1024 * 1024 * 1024) == "1.00TB"

    # Support strings too
    assert utils.disk.bytes_to_str("0") == "0.00B"
    assert utils.disk.bytes_to_str("1024") == "1.00KB"


def test_time_zoneinfo():
    """utils: zoneinfo() testing"""

    # Some valid strings
    assert isinstance(utils.time.zoneinfo("UTC"), tzinfo)
    assert isinstance(utils.time.zoneinfo("z"), tzinfo)
    assert isinstance(utils.time.zoneinfo("gmt"), tzinfo)
    assert isinstance(utils.time.zoneinfo("utc"), tzinfo)
    assert isinstance(utils.time.zoneinfo("Toronto"), tzinfo)
    assert isinstance(utils.time.zoneinfo("America/Toronto"), tzinfo)
    assert isinstance(utils.time.zoneinfo("america/toronto"), tzinfo)

    # Edge Case with time also supported:
    tz = utils.time.zoneinfo("America/Argentina/Cordoba")
    isinstance(tz, tzinfo)
    assert isinstance(utils.time.zoneinfo("Argentina/Cordoba"), tzinfo)
    assert utils.time.zoneinfo("Argentina/Cordoba").key == tz.key
    # "America/Cordoba" has been obsoleted by IANA in facor of
    #  "America/Argentina/Cordoba", however the IANA database
    #  instance used is system-dependent, so these tests have
    #  different results depending on the system running them
    if utils.time.zoneinfo("Cordoba") is not None:
        # the system has the obsolete "America/Cordoba" entry
        assert isinstance(utils.time.zoneinfo("Cordoba"), tzinfo)
        assert utils.time.zoneinfo("Cordoba").key == "America/Cordoba"
    else:
        assert utils.time.zoneinfo("Cordoba") is None
        # the utils helper should still resolve this abbreviated (and
        #  lowercase) form
        assert (
            utils.time.zoneinfo("argentina/cordoba").key
            == "America/Argentina/Cordoba"
        )

    # Too ambiguous
    assert utils.time.zoneinfo("Argentina") is None

    # bad data
    assert utils.time.zoneinfo(object) is None
    assert utils.time.zoneinfo(None) is None
    assert utils.time.zoneinfo(1) is None
    assert utils.time.zoneinfo("") is None
    assert utils.time.zoneinfo("invalid") is None


def test_time_zoneinfo_path_not_searched():
    """A file path is refused without searching every timezone."""
    with mock.patch("zoneinfo.available_timezones") as scan:
        assert utils.time.zoneinfo("/etc/passwd") is None
        assert utils.time.zoneinfo("../../etc/passwd") is None
    assert scan.call_count == 0

    # A file path is never a timezone, and is never read
    assert utils.time.zoneinfo("/etc/passwd") is None
    assert utils.time.zoneinfo("../../etc/passwd") is None


def test_formataddr():
    """A display name and address are written as one sender."""
    # The name is quoted where email needs it
    assert (
        utils.parse.formataddr(("Doe, J", "a@test.example"))
        == '"Doe, J" <a@test.example>'
    )

    # An accented address is joined as written instead of raising
    assert (
        utils.parse.formataddr(("Me", "é@test.example"))
        == "Me <é@test.example>"
    )

    # Its name is still quoted or encoded the way email needs
    assert (
        utils.parse.formataddr(("Doe, J", "é@test.example"))
        == '"Doe, J" <é@test.example>'
    )

    # An accented name is encoded (as base64 or quoted-printable, whichever
    # the email module is set up for) and reads back as written
    named = utils.parse.formataddr(("Jöhn", "é@test.example"))
    name, address = named.rsplit(" ", 1)
    assert name.startswith("=?utf-8?")
    assert str(make_header(decode_header(name))) == "Jöhn"
    assert address == "<é@test.example>"

    # Without a name, the address is given alone
    assert (
        utils.parse.formataddr((False, "é@test.example")) == "é@test.example"
    )


def test_parse_phone_no_long_digits():
    """A very long run of digits is refused without slowing to a crawl."""
    # This takes about a second.  Time that grew with the square of the
    # length would take hours, so the limit is generous for slow machines.
    start = time.monotonic()
    result = utils.parse.parse_phone_no("0" * 500000)
    assert time.monotonic() - start < 30.0

    # None of what was found can be used as a phone number
    assert not any(utils.parse.is_phone_no(entry) for entry in result)


def test_is_phone_no_long_spaces():
    """A very long run of spaces is checked without slowing to a crawl."""
    spaces = " " * 500000

    # This takes a fraction of a second.  Time that grew with the square of
    # the length would take many minutes.
    start = time.monotonic()
    assert utils.parse.is_phone_no(f"15555550100{spaces}x") is False
    assert utils.parse.is_phone_no(f"15555550100{spaces}")
    assert time.monotonic() - start < 30.0


def test_parse_phone_no_space_separated():
    """utils: parse_phone_no() splits complete numbers joined by a space"""
    numbers = ["18005551234", "18005559999", "18005550000"]

    # Any kind and amount of white space separates complete numbers
    for space in (" ", "   ", "\t", "\r\n"):
        assert utils.parse.parse_phone_no(space.join(numbers)) == numbers

    # Only one of the numbers has to start with a plus
    assert utils.parse.parse_phone_no("+18005551234 800-555-9999") == [
        "+18005551234",
        "800-555-9999",
    ]

    # The same holds when prefixes are accepted
    assert (
        utils.parse.parse_phone_no(" ".join(numbers), prefix=True) == numbers
    )

    # Groups of one number stay together
    for number in ("1 800 555 1234", "+49 123 123 123", "+1 (800) 555-1234"):
        assert utils.parse.parse_phone_no(number) == [number]

    # Text is left whole when one of its parts is not a complete number
    assert utils.parse.parse_phone_no("18005551234 911") == ["18005551234 911"]


def test_parse_phone_no_space_separated_prefixes():
    """utils: parse_phone_no() keeps every prefixed number"""
    # Each number may have its own prefix, with or without a plus
    for entries in (
        ["w:18005551234", "w:18005559999", "sms:18005550000"],
        ["w:+18005551234", "w:+18005559999", "sms:+18005550000"],
        ["w:+18005551234", "18005559999", "sms:(800)555-0000"],
        ["18005551234", "w:18005559999", "18005550000"],
    ):
        assert (
            utils.parse.parse_phone_no(" ".join(entries), prefix=True)
            == entries
        )

    # Groups of one number stay together beside another number
    assert utils.parse.parse_phone_no(
        "w:+1 (800) 555-1234 w:1 800 555 9999", prefix=True
    ) == ["w:+1 (800) 555-1234", "w:1 800 555 9999"]


def test_parse_phone_no_plus_starts_number():
    """utils: parse_phone_no() starts a new number at every plus"""
    # Complete numbers are split even if the one after them holds spaces
    assert utils.parse.parse_phone_no(
        "18005551234 18005559999 +1 800 555 0000 +44 (0)20 7946 0018"
    ) == [
        "18005551234",
        "18005559999",
        "+1 800 555 0000",
        "+44 (0)20 7946 0018",
    ]

    # The plus may follow a prefix
    assert utils.parse.parse_phone_no(
        "18005551234 18005559999 w:+1 800 555 0000", prefix=True
    ) == ["18005551234", "18005559999", "w:+1 800 555 0000"]

    # A prefix starts a new number too, so the one before it is never cut
    # short
    for number in ("4420794600 18", "4420794600 18)", "(4420794600 18)"):
        assert utils.parse.parse_phone_no(
            f"w:{number} sms:18005551234", prefix=True
        ) == [f"w:{number}", "sms:18005551234"]

        # The prefixes are left out unless they are asked for
        assert utils.parse.parse_phone_no(f"w:{number} sms:18005551234") == [
            number,
            "18005551234",
        ]

        # Dashes and any amount of spaces can sit between the two
        for gap in (" - ", "- ", "-", " " * 50):
            assert utils.parse.parse_phone_no(
                f"{number}{gap}+18005551234"
            ) == [number, "+18005551234"]
            assert utils.parse.parse_phone_no(
                f"w:{number}{gap}sms:{' ' * 50}18005551234", prefix=True
            ) == [f"w:{number}", "18005551234"]

        # The next number can sit inside of brackets
        for gap in (" ", "", " - "):
            for following in (
                "(+18005551234)",
                "( +18005551234)",
                "((+1) 800 555 1234)",
            ):
                assert utils.parse.parse_phone_no(
                    f"w:{number}{gap}{following}", prefix=True
                ) == [f"w:{number}", following]
                assert utils.parse.parse_phone_no(
                    f"{number}{gap}{following}"
                ) == [number, following]

    # Complete numbers can follow any of them.  A prefix is not kept if it is
    # written apart from its number.
    text = "tel: 18005551234 18005559999 w:18005550000 18005558888"
    numbers = ["18005551234", "18005559999", "18005550000", "18005558888"]
    assert utils.parse.parse_phone_no(text) == numbers
    numbers[2] = "w:18005550000"
    assert utils.parse.parse_phone_no(text, prefix=True) == numbers

    # Short numbers are not joined together
    for text in ("1234567 +7654321", "1234567+7654321"):
        assert utils.parse.parse_phone_no(text) == ["1234567", "+7654321"]


def test_parse_phone_no_agrees_with_is_phone_no():
    """utils: parse_phone_no() keeps what is_phone_no() accepts whole"""
    for number in (
        "(1 800 555 1234)",
        "(+1 800 555 1234)",
        "1 800 555 1234)",
        "1 800 555 1234 -",
        # Longer than most, due to its spacing
        "+1   (  800  )   -   555   -   12   34",
    ):
        assert utils.parse.is_phone_no(number)
        assert utils.parse.parse_phone_no(number) == [number]

        # The same holds behind a prefix
        assert utils.parse.parse_phone_no(f"w:{number}", prefix=True) == [
            f"w:{number}"
        ]


def test_parse_phone_no_partial_numbers():
    """utils: parse_phone_no() never uses part of a number as a recipient"""
    # 4420794600 18 is one number, but its first group is long enough to be
    # mistaken for a number of its own
    for text, expected in (
        (
            "2025550100 2025550101 4420794600 18",
            ["2025550100-2025550101-4420794600"],
        ),
        (
            "2025550100 2025550101 2025550102 4420794600 18",
            ["2025550100-2025550101-2025550102", "4420794600 18"],
        ),
        (
            "4420794600 18 2025550100 2025550101",
            ["4420794600 18 2025550100", "2025550101"],
        ),
        # A comma makes it clear, so every number is found
        (
            "2025550100 2025550101, 4420794600 18",
            ["2025550100", "2025550101", "4420794600 18"],
        ),
    ):
        for prefix in (False, True):
            results = utils.parse.parse_phone_no(text, prefix=prefix)
            assert results == expected

            # A URL is parsed again each time it is loaded, so what was
            # returned has to read the same
            assert (
                utils.parse.parse_phone_no(results, prefix=prefix) == expected
            )

    # Any amount of complete numbers is still split
    numbers = [f"20255501{no:02}" for no in range(50)]
    assert utils.parse.parse_phone_no(" ".join(numbers)) == numbers


def test_parse_phone_no_formats():
    """utils: parse_phone_no() reads the many ways a number is written"""
    # Every mix of country code, area code, space and dash
    formats = [
        f"{country}{gap}{area}{gap}555{dash}1234"
        for country in ("", "1", "+1", "+ 1", "44", "+44", "353", "+971")
        for area in ("800", "(800)", "( 800 )", "(0)800")
        for gap in ("", " ", "-", " - ", "  ")
        for dash in ("", " ", "-")
    ]

    for number in formats:
        # Our number without the spaces around it
        number = number.strip(" -")
        digits = "".join(filter(str.isdigit, number))

        for prefix in (False, True):
            # A number on its own is returned exactly as it was written
            assert utils.parse.parse_phone_no(number, prefix=prefix) == [
                number
            ]
            assert utils.parse.is_phone_no(number)["full"] == digits

            # It is not changed by the numbers listed around it
            for delimiter in (",", ", ", ";"):
                assert utils.parse.parse_phone_no(
                    delimiter.join(("18005550000", number, "+4420794600")),
                    prefix=prefix,
                ) == ["18005550000", number, "+4420794600"]

        # Its prefix stays with it
        assert utils.parse.parse_phone_no(f"sms:{number}", prefix=True) == [
            f"sms:{number}"
        ]

        # Written without spaces, it can sit next to another number
        solid = "".join(number.split())
        assert utils.parse.parse_phone_no(f"{solid} 18005550000") == [
            solid,
            "18005550000",
        ]


def test_parse_phone_no_long_prefixed_text():
    """Long text that looks like prefixed numbers is read quickly."""
    size = 200000

    # Each takes about a second or less.  Time that grew with the square of
    # the length would take hours, so the limit is generous.
    for text in (
        # Little or nothing here can be read as a number
        "111" + " " * size + "x",
        "111" + " " * size + "a:" + " " * size + "x",
        "111 " + "a" * size,
        "111" + "+(" * (size // 2) + "a:x",
        "a:" + " " * size + "x",
        # Numbers are found throughout
        "111 a:" * (size // 6) + "111",
        "18005551234 " * (size // 12),
        "w: 18005551234 " * (size // 15),
        "+18005551234 " * (size // 13),
        "1" + " " * size + "+",
        "1" + " -" * (size // 2) + "x",
        "1 a:" + "( " * (size // 2) + "x",
        "1 a:( " * (size // 6) + "x",
        "1 " + "( " * (size // 2) + "x",
        "1(" * (size // 2) + "x",
        "18005551234 " * (size // 12) + "x",
    ):
        start = time.monotonic()
        utils.parse.parse_phone_no(text, prefix=True)
        assert time.monotonic() - start < 30.0
