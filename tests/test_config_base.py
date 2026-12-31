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

from datetime import datetime, timezone as _tz, tzinfo
from inspect import cleandoc

# Disable logging for a cleaner testing output
import logging
import sys
import time
import tracemalloc
from typing import Any
from unittest import mock
from unittest.mock import Mock

import pytest
from pytest_mock import MockerFixture
import requests
import yaml

from apprise import (
    Apprise,
    AppriseAsset,
    AppriseConfig,
    ConfigFormat,
    NotifyFormat,
    NotifyImageSize,
    NotifyType,
)
from apprise.config import ConfigBase
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.email import NotifyEmail
from apprise.plugins.slack import NotifySlack
from apprise.utils.time import zoneinfo
from apprise.utils.yaml import numbers_to_text

logging.disable(logging.CRITICAL)


@pytest.fixture
def requests_remote_config(mocker: MockerFixture) -> Mock:
    """
    Patch requests.Session.post globally.

    The config loader will still go through its normal HTTP logic, but all
    outbound GETs will receive controlled in-memory responses.
    """

    def fake_post(url: str, *args: Any, **kwargs: Any) -> requests.Response:
        if url == "http://localhost:8000/get/test-001":
            body = cleandoc("""
                json://localhost
                form://localhost
                """)
        elif url == "http://localhost:8000/get/test-002":
            body = cleandoc("""
                xml://localhost
                """)
        else:
            pytest.fail(f"Unexpected URL fetched: {url!r}")

        resp = requests.Response()
        resp.status_code = requests.codes.ok
        resp.url = url
        resp._content = body.encode("utf-8")  # type: ignore[attr-defined]
        # The body is already in memory, so streaming hands it back
        resp._content_consumed = True  # type: ignore[attr-defined]
        resp.encoding = "utf-8"
        return resp

    # Patch the session post that ConfigHTTP uses internally
    mock_post: Mock = mocker.patch(
        "requests.Session.post", side_effect=fake_post
    )
    return mock_post


def test_config_base():
    """
    API: ConfigBase() object

    """

    # invalid types throw exceptions
    with pytest.raises(AppriseImproperlyConfigured):
        ConfigBase(**{"format": "invalid"})

    # Config format types are not the same as ConfigBase ones
    with pytest.raises(AppriseImproperlyConfigured):
        ConfigBase(**{"format": "markdown"})

    cb = ConfigBase(**{"format": "yaml"})
    assert isinstance(cb, ConfigBase)

    cb = ConfigBase(**{"format": "text"})
    assert isinstance(cb, ConfigBase)

    # Set encoding
    cb = ConfigBase(encoding="utf-8", format="text")
    assert isinstance(cb, ConfigBase)

    # read is not supported in the base object; only the children
    assert cb.read() is None

    # There are no services loaded on a freshly created object
    assert len(cb.services()) == 0

    # Unsupported URLs are not parsed
    assert ConfigBase.parse_url(url="invalid://") is None

    # Valid URL & Valid Format
    results = ConfigBase.parse_url(
        url="file://relative/path?format=yaml&encoding=latin-1"
    )
    assert isinstance(results, dict)
    # These are moved into the root
    assert results.get("format") == "yaml"
    assert results.get("encoding") == "latin-1"

    # But they also exist in the qsd location
    assert isinstance(results.get("qsd"), dict)
    assert results["qsd"].get("encoding") == "latin-1"
    assert results["qsd"].get("format") == "yaml"

    # Valid URL & Invalid Format
    results = ConfigBase.parse_url(
        url="file://relative/path?format=invalid&encoding=latin-1"
    )
    assert isinstance(results, dict)
    # Only encoding is moved into the root
    assert "format" not in results
    assert results.get("encoding") == "latin-1"

    # But they will always exist in the qsd location
    assert isinstance(results.get("qsd"), dict)
    assert results["qsd"].get("encoding") == "latin-1"
    assert results["qsd"].get("format") == "invalid"


def test_config_base_detect_config_format():
    """
    API: ConfigBase.detect_config_format

    """

    # Garbage Handling
    for garbage in (object(), None, 42):
        # A response is always correctly returned
        assert ConfigBase.detect_config_format(garbage) is None

    # Empty files are valid
    assert ConfigBase.detect_config_format("") is ConfigFormat.TEXT

    # Valid Text Configuration
    assert (
        ConfigBase.detect_config_format("""
    # A comment line over top of a URL
    mailto://userb:pass@gmail.com
    """)
        is ConfigFormat.TEXT
    )

    # A text file that has semi-colon as comment characters
    # is valid too
    assert (
        ConfigBase.detect_config_format("""
    ; A comment line over top of a URL
    mailto://userb:pass@gmail.com
    """)
        is ConfigFormat.TEXT
    )

    # Valid YAML Configuration
    assert (
        ConfigBase.detect_config_format("""
    # A comment line over top of a URL
    version: 1
    """)
        is ConfigFormat.YAML
    )

    # Just a whole lot of blank lines...
    assert ConfigBase.detect_config_format("\n\n\n") is ConfigFormat.TEXT

    # A tag group assignment carries tags instead of a URL, but it is still
    # TEXT format; detection must not stop at the first one it encounters
    assert (
        ConfigBase.detect_config_format("""
    # A group lets one name stand for several others
    family=me,wife,kids
    me=mailto://userb:pass@gmail.com
    """)
        is ConfigFormat.TEXT
    )

    # A group assignment that carries a priority prefixed tag
    assert (
        ConfigBase.detect_config_format("""
    1:alerts,me=ntfy://ntfy.sh/chris-phone
    """)
        is ConfigFormat.TEXT
    )

    # A colon in the key still identifies YAML when no URL or tag list
    # follows it
    assert (
        ConfigBase.detect_config_format("""
    version: 1
    """)
        is ConfigFormat.YAML
    )

    # Invalid Config
    assert ConfigBase.detect_config_format("3") is None

    # YAML document structure must not disqualify otherwise valid YAML;
    # the explicit document start marker is part of the YAML spec
    assert (
        ConfigBase.detect_config_format("""
    ---
    urls:
      - json://localhost
    """)
        is ConfigFormat.YAML
    )

    # A leading comment followed by the document start marker
    assert (
        ConfigBase.detect_config_format("""
    # A comment line over top of our YAML file
    ---
    version: 1
    """)
        is ConfigFormat.YAML
    )

    # A YAML directive header is valid YAML file structure as well
    assert (
        ConfigBase.detect_config_format("""
    %YAML 1.1
    ---
    version: 1
    """)
        is ConfigFormat.YAML
    )

    # A UTF-8 BOM is invisible file structure and must not disqualify YAML
    assert (
        ConfigBase.detect_config_format("\ufeffurls:\n  - json://localhost\n")
        is ConfigFormat.YAML
    )

    # The end-of-document marker does not change an already detectable file
    assert (
        ConfigBase.detect_config_format("urls:\n  - json://localhost\n...\n")
        is ConfigFormat.YAML
    )

    # A document start marker may carry trailing spaces or a comment
    assert (
        ConfigBase.detect_config_format("--- \nurls:\n  - json://localhost\n")
        is ConfigFormat.YAML
    )
    assert (
        ConfigBase.detect_config_format(
            "--- # notifications\nurls:\n  - json://localhost\n"
        )
        is ConfigFormat.YAML
    )

    # A UTF-8 BOM ahead of a TEXT configuration is detected as TEXT
    assert (
        ConfigBase.detect_config_format("﻿json://localhost\n")
        is ConfigFormat.TEXT
    )


def test_config_base_config_parse():
    """
    API: ConfigBase.config_parse

    """

    # Garbage Handling
    for garbage in (object(), None, 42):
        # A response is always correctly returned
        result = ConfigBase.config_parse(garbage)
        # response is a tuple...
        assert isinstance(result, tuple)
        # containing 2 items (plugins, config)
        assert len(result) == 2
        # In the case of garbage in, we get garbage out; both lists are empty
        assert result == ([], [])

    # Valid Text Configuration
    result = ConfigBase.config_parse(
        """
    # A comment line over top of a URL
    mailto://userb:pass@gmail.com
    """,
        asset=AppriseAsset(),
    )
    # We expect to parse 1 entry from the above
    assert isinstance(result, tuple)
    assert len(result) == 2
    # The first element is the number of notification services processed
    assert len(result[0]) == 1
    # If we index into the item, we can check to see the tags associate
    # with it
    assert len(result[0][0].tags) == 0

    # The second is the number of configuration include lines parsed
    assert len(result[1]) == 0

    # Valid Configuration
    result = ConfigBase.config_parse(
        """
# if no version is specified then version 1 is presumed
version: 1

#
# Define your notification urls:
#
urls:
  - pbul://o.gn5kj6nfhv736I7jC3cj3QLRiyhgl98b
  - mailto://test:password@gmail.com
  - json://localhost:
      - tag: devops, admin
    """,
        asset=AppriseAsset(),
    )

    # We expect to parse 2 entries from the above
    assert isinstance(result, tuple)
    assert len(result) == 2
    assert isinstance(result[0], list)
    assert len(result[0]) == 3
    assert len(result[0][0].tags) == 0
    assert len(result[0][1].tags) == 0
    assert len(result[0][2].tags) == 2

    # Test case where we pass in a bad format
    result = ConfigBase.config_parse(
        """
    ; A comment line over top of a URL
    mailto://userb:pass@gmail.com
    """,
        config_format="invalid-format",
    )

    # This is not parseable despite the valid text
    assert isinstance(result, tuple)
    assert isinstance(result[0], list)
    assert len(result[0]) == 0

    result, _ = ConfigBase.config_parse(
        """
    ; A comment line over top of a URL
    mailto://userb:pass@gmail.com
    """,
        config_format=ConfigFormat.TEXT,
    )

    # Parseable
    assert isinstance(result, list)
    assert len(result) == 1


def test_config_base_discord_bug_report_01():
    """
    API: ConfigBase.config_parse user feedback

    A Discord report that a tag was not correctly assigned to a URL when
    presented in the following format
       urls:
         - json://myhost:
           - tag: test
             userid: test
    """
    result, config = ConfigBase.config_parse(
        """
    urls:
      - json://myhost:
        - tag: test
          userid: test
    """,
        asset=AppriseAsset(),
    )

    # We expect to parse 4 entries from the above
    assert isinstance(result, list)
    assert isinstance(config, list)
    assert len(result) == 1
    assert len(result[0].tags) == 1
    assert "test" in result[0].tags


def test_config_base_config_parse_text():
    """
    API: ConfigBase.config_parse_text object

    """

    # Garbage Handling
    for garbage in (object(), None, 42):
        # A response is always correctly returned
        result = ConfigBase.config_parse_text(garbage)
        # response is a tuple...
        assert isinstance(result, tuple)
        # containing 2 items (plugins, config)
        assert len(result) == 2
        # In the case of garbage in, we get garbage out; both lists are empty
        assert result == ([], [])

    # Valid Configuration
    result, config = ConfigBase.config_parse_text(
        """
    # A completely invalid token on json string (it gets ignored)
    # but the URL is still valid
    json://localhost?invalid-token=nodashes

    # A comment line over top of a URL
    mailto://userb:pass@gmail.com

    # Test a URL using it's native format; in this case Ryver
    https://apprise.ryver.com/application/webhook/ckhrjW8w672m6HG

    # Invalid URL as it's not associated with a plugin
    # or a native url
    https://not.a.native.url/

    # A line with mulitiple tag assignments to it
    taga,tagb=kde://

    # An include statement to Apprise API with trailing spaces:
    include http://localhost:8080/notify/apprise

    # A relative include statement (with trailing spaces)
    include apprise.cfg     """,
        asset=AppriseAsset(),
    )

    # We expect to parse 4 entries from the above
    assert isinstance(result, list)
    assert isinstance(config, list)
    assert len(result) == 4
    assert len(result[0].tags) == 0

    # Our last element will have 2 tags associated with it
    assert len(result[-1].tags) == 2
    assert "taga" in result[-1].tags
    assert "tagb" in result[-1].tags

    assert len(config) == 2
    assert "http://localhost:8080/notify/apprise" in config
    assert "apprise.cfg" in config

    # Here is a similar result set however this one has an invalid line
    # in it which invalidates the entire file
    result, config = ConfigBase.config_parse_text("""
    # A comment line over top of a URL
    mailto://userc:pass@gmail.com

    # A line with mulitiple tag assignments to it
    taga,tagb=windows://

    I am an invalid line that does not follow any of the Apprise file rules!
    """)

    # We expect to parse 0 entries from the above because the invalid line
    # invalidates the entire configuration file. This is for security reasons;
    # we don't want to point at files load content in them just because they
    # resemble an Apprise configuration.
    assert isinstance(result, list)
    assert len(result) == 0

    # There were no include entries defined
    assert len(config) == 0

    # More invalid data
    result, config = ConfigBase.config_parse_text("""
    # An invalid URL
    invalid://user:pass@gmail.com

    # A tag without a url
    taga=

    # A very poorly structured url
    sns://:@/

    # Just 1 token provided
    sns://T1JJ3T3L2/

    # Even with the above invalid entries, we can still
    # have valid include lines
    include file:///etc/apprise.cfg

    # An invalid include (nothing specified afterwards)
    include

    # An include of a config type we don't support
    include invalid://
    """)

    # We expect to parse 0 entries from the above
    assert isinstance(result, list)
    assert len(result) == 0

    # There were no include entries defined
    assert len(config) == 0

    # Test case where a comment is on it's own line with nothing else
    result, config = ConfigBase.config_parse_text("#")
    # We expect to parse 0 entries from the above
    assert isinstance(result, list)
    assert len(result) == 0

    # There were no include entries defined
    assert len(config) == 0

    # Verify our tagging works when multiple tags are provided
    result, config = ConfigBase.config_parse_text("""
    tag1, tag2, tag3=json://user:pass@localhost
    """)

    assert isinstance(result, list)
    assert len(result) == 1
    assert len(result[0].tags) == 3
    assert "tag1" in result[0].tags
    assert "tag2" in result[0].tags
    assert "tag3" in result[0].tags

    # A UTF-8 BOM (saved by some editors) does not hide the first URL
    result, config = ConfigBase.config_parse_text(
        "﻿json://localhost\nxml://localhost\n"
    )
    assert len(result) == 2
    assert len(config) == 0


def test_config_base_config_tag_groups_text():
    """
    API: ConfigBase.config_tag_groups_text object

    """

    # Valid Configuration
    result, config = ConfigBase.config_parse_text(
        """
    # Tag assignments
    groupA, groupB = tagB, tagC

    # groupB doubles down as it takes the entries initialized above
    # plus the added ones defined below
    groupB = tagA, tagB, tagD
    groupC = groupA, groupB, groupC, tagE

    # Tag that recursively looks to more tags
    groupD = groupC

    # Assigned ourselves
    groupX = groupX

    # Set up a recursive loop
    groupE = groupF
    groupF = groupE

    # Set up a larger recursive loop
    groupG = groupH
    groupH = groupI
    groupI = groupJ
    groupJ = groupK
    groupK = groupG

    # Bad assignments
    groupM = , , ,
     , ,   = , , ,

    # int's and floats are okay
    1 = 2
    a = 5

    # A comment line over top of a URL
    4, groupB = mailto://userb:pass@gmail.com

    # Tag Assignments
    tagA,groupB=json://localhost

    # More Tag Assignments
    tagC,groupB=xml://localhost

    # More Tag Assignments
    groupD=form://localhost

    """,
        asset=AppriseAsset(),
    )

    # We expect to parse 4 entries from the above
    assert isinstance(result, list)
    assert isinstance(config, list)
    assert len(result) == 4

    # Our first element is our group tags
    assert len(result[0].tags) == 2
    assert "groupb" in result[0].tags
    assert "4" in result[0].tags

    # No additional configuration is loaded
    assert len(config) == 0

    apobj = Apprise()
    assert apobj.add(result)
    # We match against 1 entry
    assert len(list(apobj.find("tagA"))) == 1
    assert len(list(apobj.find("tagB"))) == 0
    assert len(list(apobj.find("groupA"))) == 1
    assert len(list(apobj.find("groupB"))) == 3
    assert len(list(apobj.find("groupC"))) == 2
    assert len(list(apobj.find("groupD"))) == 3

    # Invalid Assignment
    result, config = ConfigBase.config_parse_text("""
    # Must have something to equal or it's a bad line
    group =

    # A tag Assignments that is never gotten to as the line
    # above is bad
    groupD=form://localhost
    """)

    # We expect to parse 0 entries from the above
    assert isinstance(result, list)
    assert isinstance(config, list)
    assert len(result) == 0
    assert len(config) == 0

    # Invalid Assignment
    result, config = ConfigBase.config_parse_text("""
    # Rundant assignment
    group = group

    # Our group assignment
    group=windows://

    """)

    # the redundant assignment does us no harm; but it doesn't grant us any
    # value either
    assert isinstance(result, list)
    assert len(result) == 1

    # Our first element is our group tags
    assert len(result[0].tags) == 1
    assert "group" in result[0].tags

    # There were no include entries defined
    assert len(config) == 0

    # More invalid data
    result, config = ConfigBase.config_parse_text("""
    # A tag without a url or group assignment
    taga=

    """)

    # We expect to parse 0 entries from the above
    assert isinstance(result, list)
    assert len(result) == 0

    # There were no include entries defined
    assert len(config) == 0

    result, config = ConfigBase.config_parse_text("""
    # A tag without a url or group assignment
    taga= %%INVALID
    """)

    # We expect to parse 0 entries from the above
    assert isinstance(result, list)
    assert len(result) == 0

    # There were no include entries defined
    assert len(config) == 0


def test_config_base_config_parse_text_with_url():
    """
    API: ConfigBase.config_parse_text object_with_url

    """
    # Here is a similar result set however this one has an invalid line
    # in it which invalidates the entire file
    result, config = ConfigBase.config_parse_text("""
    # Test a URL that has a URL as an argument
    json://user:pass@localhost?+arg=http://example.com?arg2=1&arg3=3
    """)

    # No tag is parsed, but our URL successfully parses as is

    assert isinstance(result, list)
    assert len(result) == 1
    assert len(result[0].tags) == 0

    # Verify our URL is correctly captured
    assert "%2Barg=http://example.com%3Farg2%3D1" in result[0].url()
    assert "json://user:pass@localhost/" in result[0].url()

    # There were no include entries defined
    assert len(config) == 0

    # Pass in our configuration again
    result, config = ConfigBase.config_parse_text(result[0].url())

    # Verify that our results repeat themselves
    assert isinstance(result, list)
    assert len(result) == 1
    assert len(result[0].tags) == 0
    assert "%2Barg=http://example.com%3Farg2%3D1" in result[0].url()
    assert "json://user:pass@localhost/" in result[0].url()

    assert len(config) == 0


def test_config_base_config_parse_yaml():
    """
    API: ConfigBase.config_parse_yaml object

    """

    # general reference used below
    asset = AppriseAsset()

    # Garbage Handling
    for garbage in (object(), None, "", 42):
        # A response is always correctly returned
        result = ConfigBase.config_parse_yaml(garbage)
        # response is a tuple...
        assert isinstance(result, tuple)
        # containing 2 items (plugins, config)
        assert len(result) == 2
        # In the case of garbage in, we get garbage out; both lists are empty
        assert result == ([], [])

    # Invalid Version
    result, config = ConfigBase.config_parse_yaml("version: 2a", asset=asset)

    # Invalid data gets us an empty result set
    assert isinstance(result, list)
    assert len(result) == 0

    # There were no include entries defined
    assert len(config) == 0

    # Invalid Syntax (throws a ScannerError)
    result, config = ConfigBase.config_parse_yaml(
        """
# if no version is specified then version 1 is presumed
version: 1

urls
""",
        asset=asset,
    )

    # Invalid data gets us an empty result set
    assert isinstance(result, list)
    assert len(result) == 0

    # There were no include entries defined
    assert len(config) == 0

    # Missing url token
    result, config = ConfigBase.config_parse_yaml(
        """
# if no version is specified then version 1 is presumed
version: 1

""",
        asset=asset,
    )

    # Invalid data gets us an empty result set
    assert isinstance(result, list)
    assert len(result) == 0

    # There were no include entries defined
    assert len(config) == 0

    # No urls defined
    result, config = ConfigBase.config_parse_yaml(
        """
# if no version is specified then version 1 is presumed
version: 1

urls:
""",
        asset=asset,
    )

    # Invalid data gets us an empty result set
    assert isinstance(result, list)
    assert len(result) == 0

    # There were no include entries defined
    assert len(config) == 0

    # Invalid url defined
    result, config = ConfigBase.config_parse_yaml(
        """
# if no version is specified then version 1 is presumed
version: 1

# Invalid URL definition; yet the answer to life at the same time
urls: 43
""",
        asset=asset,
    )

    # Invalid data gets us an empty result set
    assert isinstance(result, list)
    assert len(result) == 0

    # There were no include entries defined
    assert len(config) == 0

    # Invalid url/schema
    result, config = ConfigBase.config_parse_yaml(
        """
# if no version is specified then version 1 is presumed
version: 1

urls:
  - invalid://

""",
        asset=asset,
    )

    # Invalid data gets us an empty result set
    assert isinstance(result, list)
    assert len(result) == 0

    # There were no include entries defined
    assert len(config) == 0

    # Invalid url/schema
    result, config = ConfigBase.config_parse_yaml(
        """
# if no version is specified then version 1 is presumed
version: 1

urls:
  - invalid://:
    - a: b

""",
        asset=asset,
    )

    # Invalid data gets us an empty result set
    assert isinstance(result, list)
    assert len(result) == 0

    # There were no include entries defined
    assert len(config) == 0

    # Invalid url/schema
    result, config = ConfigBase.config_parse_yaml(
        """
# Include entry with nothing associated with it
include:

urls:
  - just some free text that isn't valid:
    - a garbage entry to go with it

""",
        asset=asset,
    )

    # Invalid data gets us an empty result set
    assert isinstance(result, list)
    assert len(result) == 0

    # There were no include entries defined
    assert len(config) == 0

    # Invalid url/schema
    result, config = ConfigBase.config_parse_yaml(
        """
# if no version is specified then version 1 is presumed
version: 1

urls:
  - not even a proper url

""",
        asset=asset,
    )

    # Invalid data gets us an empty result set
    assert isinstance(result, list)
    assert len(result) == 0

    # There were no include entries defined
    assert len(config) == 0

    # Invalid url/schema
    result, config = ConfigBase.config_parse_yaml(
        """
urls:
  # a very invalid sns entry
  - sns://T1JJ3T3L2/
  - sns://:@/:
    - invalid: test
  - sns://T1JJ3T3L2/:
    - invalid: test
    - _invalid: Token can not start with an underscore

  # some strangeness
  -
    -
      - test

""",
        asset=asset,
    )

    # Invalid data gets us an empty result set
    assert isinstance(result, list)
    assert len(result) == 0

    # There were no include entries defined
    assert len(config) == 0

    # Valid Configuration
    result, config = ConfigBase.config_parse_yaml(
        """
# if no version is specified then version 1 is presumed
version: 1

# Including by dict
include:
  # File includes
  - file:///absolute/path/
  - relative/path
  # Trailing colon shouldn't disrupt include
  - http://test.com:

  # invalid (numeric)
  - 4

  # some strangeness
  -
    -
      - test

#
# Define your notification urls:
#
urls:
  - pbul://o.gn5kj6nfhv736I7jC3cj3QLRiyhgl98b
  - mailto://test:password@gmail.com
  - https://apprise.ryver.com/application/webhook/ckhrjW8w672m6HG
  - https://not.a.native.url/

    # A completely invalid token on json string (it gets ignored)
    # but the URL is still valid
  - json://localhost?invalid-token=nodashes

""",
        asset=asset,
    )

    # We expect to parse 4 entries from the above
    # The Ryver one is in a native form and the 4th one is invalid
    assert isinstance(result, list)
    assert len(result) == 4
    assert len(result[0].tags) == 0

    # There were 3 include entries
    assert len(config) == 3
    assert "file:///absolute/path/" in config
    assert "relative/path" in config
    assert "http://test.com" in config

    # Valid Configuration
    result, config = ConfigBase.config_parse_yaml(
        """
# A single line include is supported
include: http://localhost:8080/notify/apprise

urls:
  # The following generates 1 service
  - json://localhost:
       tag: my-custom-tag, my-other-tag

  # The following also generates 1 service
  - json://localhost:
    - tag: my-custom-tag, my-other-tag

  # How to stack multiple entries (this generates 2):
  - mailto://user:123abc@yahoo.ca:
    - to: test@examle.com
    - to: test2@examle.com

      # This is an illegal entry; the schema can not be changed
      schema: json

  # accidently left a colon at the end of the url; no problem
  # we'll accept it
  - mailto://oscar:pass@gmail.com:

  # A Ryver URL (using Native format); still accepted
  - https://apprise.ryver.com/application/webhook/ckhrjW8w672m6HG:

  # An invalid URL with colon (ignored)
  - https://not.a.native.url/:

  # A telegram entry (returns a None in parse_url())
  - tgram://invalid

""",
        asset=asset,
    )

    # We expect to parse 6 entries from the above because the tgram:// entry
    # would have failed to be loaded
    assert isinstance(result, list)
    assert len(result) == 6
    assert len(result[0].tags) == 2

    # Our single line included
    assert len(config) == 1
    assert "http://localhost:8080/notify/apprise" in config

    # Global Tags
    result, config = ConfigBase.config_parse_yaml(
        """
# Global Tags stacked as a list
tag:
  - admin
  - devops

urls:
  - json://localhost
  - dbus://
""",
        asset=asset,
    )

    # We expect to parse 2 entries from the above
    assert isinstance(result, list)
    assert len(result) == 2

    # There were no include entries defined
    assert len(config) == 0

    # all entries will have our global tags defined in them
    for entry in result:
        assert "admin" in entry.tags
        assert "devops" in entry.tags

    # Global Tags
    result, config = ConfigBase.config_parse_yaml(
        """
# Global Tags
tag: admin, devops

urls:
  # The following tags will get added to the global set
  - json://localhost:
    - tag: string-tag, my-other-tag, text

  # Tags can be presented in this list format too:
  - dbus://:
    - tag:
      - list-tag
      - dbus
""",
        asset=asset,
    )

    # all entries will have our global tags defined in them
    for entry in result:
        assert "admin" in entry.tags
        assert "devops" in entry.tags

    # We expect to parse 2 entries from the above
    assert isinstance(result, list)
    assert len(result) == 2

    # json:// has 2 globals + 3 defined
    assert len(result[0].tags) == 5
    assert "text" in result[0].tags

    # json:// has 2 globals + 2 defined
    assert len(result[1].tags) == 4
    assert "list-tag" in result[1].tags

    # There were no include entries defined
    assert len(config) == 0

    # An invalid set of entries
    result, config = ConfigBase.config_parse_yaml(
        """
urls:
  # The following tags will get added to the global set
  - json://localhost:
    -
      -
        - entry
""",
        asset=asset,
    )

    # We expect to parse 0 entries from the above
    assert isinstance(result, list)
    assert len(result) == 0

    # There were no include entries defined
    assert len(config) == 0

    # An asset we'll manipulate; set some system flags
    asset = AppriseAsset(_uid="abc123", _recursion=1)

    # Global Tags
    result, config = ConfigBase.config_parse_yaml(
        """
# Test the creation of our apprise asset object
asset:
  app_id: AppriseTest
  app_desc: Apprise Test Notifications
  app_url: http://nuxref.com
  async_mode: no

  # System flags should never get set
  _uid: custom_id
  _recursion: 100

  # Support setting empty values
  image_url_mask:
  image_url_logo:

  image_path_mask: tmp/path

  # Timezone (supports tz keyword too)
  tz: America/Montreal

  # invalid entry
  theme:
    -
      -
        - entry

  # Now for some invalid entries
  invalid: entry
  __init__: can't be over-ridden
  nolists:
    - we don't support these entries
    - in the apprise object

urls:
  - json://localhost:
""",
        asset=asset,
    )

    # We expect to parse 1 entries from the above
    assert isinstance(result, list)
    assert len(result) == 1

    # There were no include entries defined
    assert len(config) == 0

    assert asset.app_id == "AppriseTest"
    assert asset.app_desc == "Apprise Test Notifications"
    assert asset.app_url == "http://nuxref.com"

    # Verify our system flags retain only the value they were initialized to
    assert asset._uid == "abc123"
    assert asset._recursion == 1

    # Boolean types stay boolean
    assert asset.async_mode is False

    # Our TimeZone
    assert isinstance(asset.tzinfo, tzinfo)
    assert asset.tzinfo.key == zoneinfo("America/Montreal").key

    # the theme was not updated and remains the same as it was
    assert asset.theme == AppriseAsset().theme

    # Empty string assignment
    assert isinstance(asset.image_url_mask, str)
    assert asset.image_url_mask == ""
    assert isinstance(asset.image_url_logo, str)
    assert asset.image_url_logo == ""

    # Local file paths can not be set from a configuration
    assert asset.image_path_mask == AppriseAsset().image_path_mask

    # For on-lookers looking through this file; here is a perfectly formatted
    # YAML configuration file for your reference so you can see it without
    # all of the errors like the ones identified above
    result, config = ConfigBase.config_parse_yaml(
        """
# if no version is specified then version 1 is presumed. Thus this is a
# completely optional field. It's a good idea to just add this line because it
# will help with future ambiguity (if it ever occurs).
version: 1

# Define an Asset object if you wish (Optional)
asset:
  app_id: AppriseTest
  app_desc: Apprise Test Notifications
  app_url: http://nuxref.com

  # An invalid timezone
  timezone: invalid

# Optionally define some global tags to associate with ALL of your
# urls below.
tag: admin, devops

# Define your URLs (Mandatory!)
urls:
  # Either on-line each entry like this:
  - json://localhost

  # Or add a colon to the end of the URL where you can optionally provide
  # over-ride entries.  One of the most likely entry to be used here
  # is the tag entry.  This gets extended to the global tag (if defined)
  # above
  - xml://localhost:
    - tag: customer

  # The more elements you specify under a URL the more times the URL will
  # get replicated and used. Hence this entry actually could be considered
  # 2 URLs being called with just the destination email address changed:
  - mailto://george:password@gmail.com:
     - to: jason@hotmail.com
     - to: fred@live.com

  # Again... to re-iterate, the above mailto:// would actually fire two (2)
  # separate emails each with a different destination address specified.
  # Be careful when defining your arguments and differentiating between
  # when to use the dash (-) and when not to.  Each time you do, you will
  # cause another instance to be created.

  # Defining more then 1 element to a muti-set is easy, it looks like this:
  - mailto://jackson:abc123@hotmail.com:
     - to: jeff@gmail.com
       tag: jeff, customer

     - to: chris@yahoo.com
       tag: chris, customer
""",
        asset=asset,
    )

    # okay, here is how we get our total based on the above (read top-down)
    # +1  json:// entry
    # +1  xml:// entry
    # +2  mailto:// entry to jason@hotmail.com and fred@live.com
    # +2  mailto:// entry to jeff@gmail.com and chris@yahoo.com
    # = 6
    assert len(result) == 6

    # all six entries will have our global tags defined in them
    for entry in result:
        assert "admin" in entry.tags
        assert "devops" in entry.tags

    # Entries can be directly accessed as they were added

    # our json:// had no additional tags added; so just the global ones
    # So just 2; admin and devops (these were already validated above in the
    # for loop
    assert len(result[0].tags) == 2

    # our xml:// object has 1 tag added (customer)
    assert len(result[1].tags) == 3
    assert "customer" in result[1].tags

    # You get the idea, here is just a direct mapping to the remaining entries
    # in the same order they appear above
    assert len(result[2].tags) == 2
    assert len(result[3].tags) == 2

    assert len(result[4].tags) == 4
    assert "customer" in result[4].tags
    assert "jeff" in result[4].tags

    assert len(result[5].tags) == 4
    assert "customer" in result[5].tags
    assert "chris" in result[5].tags

    # There were no include entries defined
    assert len(config) == 0

    # Valid Configuration (multi inline configuration entries)
    result, config = ConfigBase.config_parse_yaml(
        """
# A configuration file that contains 2 includes separated by a comma and/or
# space:
include: http://localhost:8080/notify/apprise, http://localhost/apprise/cfg

""",
        asset=asset,
    )

    # We will have loaded no results
    assert isinstance(result, list)
    assert len(result) == 0

    # But our two configuration files will be present:
    assert len(config) == 2
    assert "http://localhost:8080/notify/apprise" in config
    assert "http://localhost/apprise/cfg" in config

    # Valid Configuration (another way of specifying more then one include)
    result, config = ConfigBase.config_parse_yaml(
        """
# A configuration file that contains 4 includes on their own
# lines beneath the keyword `include`:
include:
   http://localhost:8080/notify/apprise
   http://localhost/apprise/cfg01
   http://localhost/apprise/cfg02
   http://localhost/apprise/cfg03

""",
        asset=asset,
    )

    # We will have loaded no results
    assert isinstance(result, list)
    assert len(result) == 0

    # But our 4 configuration files will be present:
    assert len(config) == 4
    assert "http://localhost:8080/notify/apprise" in config
    assert "http://localhost/apprise/cfg01" in config
    assert "http://localhost/apprise/cfg02" in config
    assert "http://localhost/apprise/cfg03" in config

    # Test a configuration with an invalid schema with options
    result, config = ConfigBase.config_parse_yaml(
        """
    urls:
      - invalid://:
          tag: 'invalid'
          :name: 'Testing2'
          :body: 'test body2'
          :title: 'test title2'
""",
        asset=asset,
    )

    # We will have loaded no results
    assert isinstance(result, list)
    assert len(result) == 0

    # Valid Configuration (we allow comma separated entries for
    # each defined bullet)
    result, config = ConfigBase.config_parse_yaml(
        """
# A configuration file that contains 4 includes on their own
# lines beneath the keyword `include`:
include:
   - http://localhost:8080/notify/apprise, http://localhost/apprise/cfg01
     http://localhost/apprise/cfg02
   - http://localhost/apprise/cfg03

""",
        asset=asset,
    )

    # We will have loaded no results
    assert isinstance(result, list)
    assert len(result) == 0

    # But our 4 configuration files will be present:
    assert len(config) == 4
    assert "http://localhost:8080/notify/apprise" in config
    assert "http://localhost/apprise/cfg01" in config
    assert "http://localhost/apprise/cfg02" in config
    assert "http://localhost/apprise/cfg03" in config


@pytest.mark.parametrize(
    "include, expected",
    [
        # A folder or file name may hold spaces
        ("- /srv/my config/home.yml", ["/srv/my config/home.yml"]),
        ("- my config/home alerts.yml", ["my config/home alerts.yml"]),
        (
            "- C:\\Users\\Pat Doe\\home.yml",
            ["C:\\Users\\Pat Doe\\home.yml"],
        ),
        ("/srv/my config/home.yml", ["/srv/my config/home.yml"]),
        # Several paths may still share an entry
        (
            "- /srv/my config/a.yml, /srv/b.yml /srv/c d.yml",
            ["/srv/my config/a.yml", "/srv/b.yml", "/srv/c d.yml"],
        ),
        ("- a.yml, b c.yml; d.yml", ["a.yml", "b c.yml", "d.yml"]),
        (
            "- a.yml b.YAML my config/c.conf",
            ["a.yml", "b.YAML", "my config/c.conf"],
        ),
        ("a.yml\n  b.cfg\n  sub/c.txt", ["a.yml", "b.cfg", "sub/c.txt"]),
        # URLs are split the same as before
        (
            "- http://localhost/a,b file:///srv/my config/c.yml",
            ["http://localhost/a,b", "file:///srv/my config/c.yml"],
        ),
    ],
)
def test_yaml_include_keeps_spaces_in_paths(include, expected):
    """A space inside an included path does not cut the path in two."""
    _, configs = ConfigBase.config_parse_yaml(f"include:\n  {include}\n")
    assert configs == expected


@pytest.mark.parametrize(
    "name, content",
    [
        ("main.cfg", "include {path}\n"),
        ("main.yml", "include:\n  - {path}\n"),
        ("main.yml", "include: {path}\n"),
    ],
)
@pytest.mark.parametrize("relative", [True, False])
def test_include_from_folder_with_spaces(tmp_path, name, content, relative):
    """TEXT and YAML both load a file from a folder with a space in it."""
    folder = tmp_path / "my config"
    folder.mkdir()
    child = folder / "home alerts.yml"
    child.write_text("urls:\n  - json://localhost\n", encoding="utf-8")

    path = child.relative_to(tmp_path) if relative else child
    main = tmp_path / name
    main.write_text(content.format(path=path), encoding="utf-8")

    config = AppriseConfig(paths=str(main), recursion=1)
    assert [s.url() for s in config.services()] == [
        Apprise.instantiate("json://localhost").url()
    ]


def test_config_base_yaml_includes(
    requests_remote_config: Mock,
) -> None:
    """
    API: ConfigBase.config_parse_yaml_includes

    Verify that HTTP include entries are fetched via requests.get and that
    the remote config bodies are parsed into json:// and xml:// notifiers.
    """

    # general reference used below
    asset = AppriseAsset()

    # Initialize our apprise configuration
    ac = AppriseConfig(asset=asset, recursion=1)

    # Add our entry
    ac.add_config(
        cleandoc("""
        # Include our Apprise Configuration from 2 locations
        include:
           - http://localhost:8000/get/test-001
           - http://localhost:8000/get/test-002

        # no further URLs defined
    """)
    )

    # Force a fresh parse and get the loaded plugin
    services = ac.services()

    # the following will return
    assert len(services) == 3

    # representation for NotifyBase subclasses.
    urls = {n.url() for n in services}

    # The *exact* URL string may include extra params depending on defaults,
    # so we check using containment instead of strict equality.
    assert any(u.startswith("json://localhost") for u in urls)
    assert any(u.startswith("xml://localhost") for u in urls)
    assert any(u.startswith("form://localhost") for u in urls)


def test_yaml_vs_text_tagging():
    """
    API: ConfigBase YAML vs TEXT tagging
    """

    yaml_result, _ = ConfigBase.config_parse_yaml("""
    urls:
      - mailtos://lead2gold:yesqbrulvaelyxve@gmail.com:
         tag: mytag
    """)
    assert yaml_result

    text_result, _ = ConfigBase.config_parse_text("""
    mytag=mailtos://lead2gold:yesqbrulvaelyxve@gmail.com
    """)
    assert text_result

    # Now we compare our results and verify they are the same
    assert len(yaml_result) == len(text_result)
    assert isinstance(yaml_result[0], NotifyEmail)
    assert isinstance(text_result[0], NotifyEmail)
    assert "mytag" in text_result[0]
    assert "mytag" in yaml_result[0]


@pytest.mark.parametrize(
    "parse, content",
    [
        (
            ConfigBase.config_parse_text,
            """
    team = tagA
    everyone = team

    1:tagA = json://first
    2:tagA = json://second
    tagA = json://plain
    2:other = json://other
    """,
        ),
        (
            ConfigBase.config_parse_yaml,
            """
groups:
  - team: tagA
  - everyone: team
  - backup: "2:tagA"

urls:
  - json://first:
      tag: "1:tagA"
  - json://second:
      tag: "2:tagA"
  - json://plain:
      tag: tagA
  - json://other:
      tag: "2:other"
""",
        ),
    ],
)
def test_config_base_tag_groups_with_priority(parse, content):
    """
    API: ConfigBase tag groups include the tags that have a priority

    """
    services, _ = parse(content)
    apobj = Apprise()
    for service in services:
        apobj.add(service)

    def hosts(tag):
        return [service.host for service in apobj.find(tag)]

    assert hosts("team") == ["first", "second", "plain"]
    assert hosts("everyone") == ["first", "second", "plain"]

    # The priority of the tag itself is kept
    assert hosts("2:tagA") == ["second"]

    if parse is ConfigBase.config_parse_yaml:
        # A group may still list a single priority
        assert hosts("backup") == ["second"]


@pytest.mark.parametrize(
    "parse, content",
    [
        (
            ConfigBase.config_parse_text,
            """
    1:team = tagA
    2:team = tagB
    everyone = team

    tagA = json://first
    3:tagB = json://second
    1:team = json://direct
    """,
        ),
        (
            ConfigBase.config_parse_yaml,
            """
groups:
  - "1:team": tagA
  - "2:team": tagB
  - everyone: team

urls:
  - json://first:
      tag: tagA
  - json://second:
      tag: "3:tagB"
  - json://direct:
      tag: "1:team"
""",
        ),
    ],
)
def test_config_base_nested_priority_groups(parse, content):
    """A group with a priority still belongs to the groups that list it."""
    services, _ = parse(content)
    apobj = Apprise()
    for service in services:
        apobj.add(service)

    def hosts(tag):
        return [service.host for service in apobj.find(tag)]

    # Each group keeps its own priority
    assert hosts("1:team") == ["first", "direct"]
    assert hosts("2:team") == ["second"]
    assert hosts("team") == ["first", "second", "direct"]

    # The outer group reaches the services of both
    assert {"first", "second"} <= set(hosts("everyone"))


def test_config_base_config_tag_groups_yaml_01():
    """
    API: ConfigBase.config_tag_groups_yaml #1 object

    """

    # general reference used below
    asset = AppriseAsset()

    # Valid Configuration
    result, config = ConfigBase.config_parse_yaml(
        """
# if no version is specified then version 1 is presumed
version: 1

groups:
  - group1: tagB, tagC, tagNotAssigned
  - group2:
      - tagA
      - tagC
  - group3:
      - tagD: optional comment
      - tagA: optional comment #2

  # No assignment
  - group4

  # No assignment type 2
  - group5:

  # Integer assignment
  - group6: 3
  - group6: 3, 4, 5, test
  - group6: 3.5, tagC

  # Recursion
  - groupA: groupB
  - groupB: groupA
  # And Again... (just because)
  - groupA: groupB
  - groupB: groupA

  # Self assignment
  - groupX: groupX

  # Set up a larger recursive loop
  - groupG: groupH
  - groupH: groupI, groupJ
  - groupI: groupJ, groupG
  - groupJ: groupK, groupH, groupI
  - groupK: groupG

  # No tags assigned
  - groupK: ",,  , ,"
  - " , ": ",, , ,"

  # Multi Assignments
  - groupL, groupM: tagD, tagA
  - 4, groupN:
     - tagD
     - tagE, TagA

  # Add one more tag to groupL making it different then GroupM by 1
  - groupL: tagB
#
# Define your notification urls:
#
urls:
  - form://localhost:
     - tag: tagA
  - mailto://test:password@gmail.com:
     - tag: tagB
  - xml://localhost:
     - tag: tagC
  - json://localhost:
     - tag: tagD, tagA

""",
        asset=asset,
    )

    # We expect to parse 4 entries from the above
    assert isinstance(result, list)
    assert isinstance(config, list)
    assert len(result) == 4

    # Our first element is our group tags
    assert len(result[0].tags) == 5
    assert "group2" in result[0].tags
    assert "group3" in result[0].tags
    assert "groupl" in result[0].tags
    assert "groupm" in result[0].tags
    assert "taga" in result[0].tags

    # No additional configuration is loaded
    assert len(config) == 0

    apobj = Apprise()
    assert apobj.add(result)
    # We match against 1 entry
    assert len(list(apobj.find("tagA"))) == 2
    assert len(list(apobj.find("tagB"))) == 1
    assert len(list(apobj.find("tagC"))) == 1
    assert len(list(apobj.find("tagD"))) == 1
    assert len(list(apobj.find("group1"))) == 2
    assert len(list(apobj.find("group2"))) == 3
    assert len(list(apobj.find("group3"))) == 2
    assert len(list(apobj.find("group4"))) == 0
    assert len(list(apobj.find("group5"))) == 0
    # json:// -- group6 -> 4 -> TagA
    # xml://  -- group6 -> TagC
    assert len(list(apobj.find("group6"))) == 2
    assert len(list(apobj.find("4"))) == 1
    assert len(list(apobj.find("groupN"))) == 1


def test_config_base_config_tag_groups_yaml_02():
    """
    API: ConfigBase.config_tag_groups_yaml #2 object

    """

    # general reference used below
    asset = AppriseAsset()

    # Valid Configuration
    result, config = ConfigBase.config_parse_yaml(
        """
# if no version is specified then version 1 is presumed
version: 1

groups:
  group1: tagB, tagC, tagNotAssigned
  group2:
    - tagA
    - tagC
  group3:
    - tagD: optional comment
    - tagA: optional comment #2

  # No assignment type 2
  group5:

  # Integer assignment (since it's not a list, the last element prevails
  # and replaces the above); '4' does not get appended as it would in
  # the event this was a list instead
  group6: 3
  group6: 3, 4, 5, test
  group6: 3.5, tagC

  # Recursion
  groupA: groupB
  groupB: groupA
  # And Again... (just because)
  groupA: groupB
  groupB: groupA

  # Self assignment
  groupX: groupX

  # Set up a larger recursive loop
  groupG: groupH
  groupH: groupI, groupJ
  groupI: groupJ, groupG
  groupJ: groupK, groupH, groupI
  groupK: groupG

  # No tags assigned
  groupK: ",,  , ,"
  " , ": ",, , ,"

  # Multi Assignments
  groupL, groupM: tagD, tagA
  4, groupN:
   - tagD
   - tagE, TagA

  # Add one more tag to groupL making it different then GroupM by 1
  groupL: tagB
#
# Define your notification urls:
#
urls:
  - form://localhost:
     - tag: tagA
  - mailto://test:password@gmail.com:
     - tag: tagB
  - xml://localhost:
     - tag: tagC
  - json://localhost:
     - tag: tagD, tagA

""",
        asset=asset,
    )

    # We expect to parse 4 entries from the above
    assert isinstance(result, list)
    assert isinstance(config, list)
    assert len(result) == 4

    # Our first element is our group tags
    assert len(result[0].tags) == 5
    assert "group2" in result[0].tags
    assert "group3" in result[0].tags
    assert "groupl" in result[0].tags
    assert "groupm" in result[0].tags
    assert "taga" in result[0].tags

    # No additional configuration is loaded
    assert len(config) == 0

    apobj = Apprise()
    assert apobj.add(result)
    # We match against 1 entry
    assert len(list(apobj.find("tagA"))) == 2
    assert len(list(apobj.find("tagB"))) == 1
    assert len(list(apobj.find("tagC"))) == 1
    assert len(list(apobj.find("tagD"))) == 1
    assert len(list(apobj.find("group1"))) == 2
    assert len(list(apobj.find("group2"))) == 3
    assert len(list(apobj.find("group3"))) == 2
    assert len(list(apobj.find("group4"))) == 0
    assert len(list(apobj.find("group5"))) == 0
    # NOT json:// -- group6 -> 4 -> TagA (not appended because dict storage)
    #                          ^
    #                          |
    #            See: test_config_base_config_tag_groups_yaml_01 (above)
    #                 dict storage (as this tests for) causes last entry to
    #                 prevail; previous assignments are lost
    #
    # xml://  -- group6 -> TagC
    assert len(list(apobj.find("group6"))) == 1
    assert len(list(apobj.find("4"))) == 1
    assert len(list(apobj.find("groupN"))) == 1
    assert len(list(apobj.find("groupK"))) == 0


def test_config_base_config_parse_yaml_globals():
    """
    API: ConfigBase.config_parse_yaml globals

    """

    # general reference used below
    asset = AppriseAsset()

    # Invalid Syntax (throws a ScannerError)
    results, config = ConfigBase.config_parse_yaml(
        cleandoc("""
    urls:
      - jsons://localhost1:
         - to: jeff@gmail.com
           tag: jeff, customer
           cto: 30
           rto: 30
           verify: no

      - jsons://localhost2?cto=30&rto=30&verify=no:
         - to: json@gmail.com
           tag: json, customer
    """),
        asset=asset,
    )

    # Invalid data gets us an empty result set
    assert isinstance(results, list)

    # Our results loaded
    assert len(results) == 2
    assert len(config) == 0

    # Now verify that our global variables correctly initialized
    for entry in results:
        assert entry.verify_certificate is False
        assert entry.socket_read_timeout == 30
        assert entry.socket_connect_timeout == 30


# This test fails on CentOS 8.x so it was moved into it's own function
# so it could be bypassed. The ability to use lists in YAML files didn't
# appear to happen until later on; it's certainly not available in v3.12
# which was what shipped with CentOS v8 at the time.
@pytest.mark.skipif(
    int(yaml.__version__.split(".")[0]) <= 3,
    reason="requires pyaml v4.x or higher.",
)
def test_config_base_config_parse_yaml_list():
    """
    API: ConfigBase.config_parse_yaml list parsing

    """

    # general reference used below
    asset = AppriseAsset()

    # Invalid url/schema
    result, config = ConfigBase.config_parse_yaml(
        """
# no lists... just no
urls: [milk, pumpkin pie, eggs, juice]

# Including by list is okay
include: [file:///absolute/path/, relative/path, http://test.com]

""",
        asset=asset,
    )

    # Invalid data gets us an empty result set
    assert isinstance(result, list)
    assert len(result) == 0

    # There were 3 include entries
    assert len(config) == 3
    assert "file:///absolute/path/" in config
    assert "relative/path" in config
    assert "http://test.com" in config


def test_yaml_asset_timezone_and_asset_tokens(tmpdir):
    """
    Covers: valid tz, reserved keys, invalid key, bool coercion, None->"",
    invalid type for string, and %z formatting path used later by plugins.
    """
    cfg = tmpdir.join("asset-tz.yml")
    cfg.write(
        """
version: 1
asset:
  tz: "  america/toronto  "     # case-insensitive + whitespace cleanup
  _private: "ignored"           # reserved (starts with _)
  name_: "ignored"              # reserved (ends with _)
  not_a_field: "ignored"        # invalid asset key
  interpret_escapes: "yes"      # string -> bool via parse_bool
  app_id: null                  # None becomes empty string
  app_desc: [ "list" ]          # invalid type for string -> warning path
urls:
  - json://localhost
"""
    )

    ac = AppriseConfig(paths=str(cfg))
    # Force a fresh parse and get the loaded plugin
    services = ac.services()
    assert len(services) == 1

    plugin = services[0]
    asset = plugin.asset

    # tz was accepted and normalised
    # lower() is required since Mac and Window are not case sensitive and will
    # See output as it was passed in and not corrected per IANA
    assert getattr(asset.tzinfo, "key", None).lower() == "america/toronto"
    # boolean coercion applied
    assert asset.interpret_escapes is True
    # None -> ""
    assert asset.app_id == ""


def test_yaml_asset_language(tmpdir):
    """A YAML asset may set the language Apprise presents strings in."""

    def language_for(content):
        """Load ``content`` and return the language of its asset."""
        cfg = tmpdir.join("asset-lang.yml")
        cfg.write(content)
        services = AppriseConfig(paths=str(cfg)).services()
        assert len(services) == 1
        return services[0].asset.language

    # Accepted, and stored in its normalized form
    assert (
        language_for(
            """
version: 1
asset:
  language: "  ES-mx  "
urls:
  - json://localhost
"""
        )
        == "es_MX"
    )

    # lang is accepted as well
    assert (
        language_for(
            """
version: 1
asset:
  lang: fr
urls:
  - json://localhost
"""
        )
        == "fr"
    )

    # language wins when both are present
    assert (
        language_for(
            """
version: 1
asset:
  lang: fr
  language: de
urls:
  - json://localhost
"""
        )
        == "de"
    )

    # Anything we can not work with is ignored, leaving the system language
    for value in ('"garbage"', "null", "[ a, b ]", "42"):
        assert (
            language_for(
                f"""
version: 1
asset:
  lang: {value}
urls:
  - json://localhost
"""
            )
            is None
        )


@pytest.mark.parametrize("source", ["file", "memory"])
def test_yaml_asset_read_only_keys(tmpdir, source):
    """A configuration can not change read-only asset settings."""
    secret = tmpdir.join("secret.key")
    secret.write("top-secret")

    content = cleandoc(f"""
    version: 1
    asset:
      image_path_mask: {secret}
      secure_logging: no
      allow_templates: no
      storage_path: /tmp
      app_id: Custom
    urls:
      - json://localhost
    """)

    ac = AppriseConfig()
    if source == "file":
        cfg = tmpdir.join("host.yml")
        cfg.write(content)
        assert ac.add(str(cfg))

    else:
        assert ac.add_config(content, format=ConfigFormat.YAML)

    services = ac.services()
    assert len(services) == 1
    asset = services[0].asset

    # Other asset keys still apply
    assert asset.app_id == "Custom"

    # The host-only keys keep their defaults
    assert asset.image_path_mask == AppriseAsset().image_path_mask
    assert asset.secure_logging is True

    # Other read-only settings are skipped instead of failing the load
    assert asset.allow_templates is True
    assert asset.storage_path is None

    # The notification icon is never read from the named file
    assert (
        asset.image_raw(NotifyType.INFO, NotifyImageSize.XY_256)
        != b"top-secret"
    )


def test_yaml_asset_clean_values():
    """Asset values with a clean_<key>() check are vetted from YAML."""

    def asset_for(content):
        """Parse ``content`` and return the asset it was applied to."""
        asset = AppriseAsset()
        result, _ = ConfigBase.config_parse_yaml(
            cleandoc(content), asset=asset
        )
        assert len(result) == 1
        return asset

    # Safe values are kept
    asset = asset_for("""
    asset:
      theme: " dark "
      default_extension: .jpeg
    urls:
      - json://localhost
    """)
    assert asset.theme == "dark"
    assert asset.default_extension == ".jpeg"

    # Values that lead to other folders are ignored
    asset = asset_for("""
    asset:
      theme: ../../../etc
      default_extension: /../../../etc/passwd
    urls:
      - json://localhost
    """)
    assert asset.theme == AppriseAsset().theme
    assert asset.default_extension == AppriseAsset().default_extension


def test_yaml_asset_body_format():
    """A configuration may set the input format when none was chosen."""

    def body_format_for(value, asset=None):
        """Parse ``value`` as the asset body_format and return the result."""
        asset = asset if asset is not None else AppriseAsset()
        result, _ = ConfigBase.config_parse_yaml(
            cleandoc(f"""
            asset:
              body_format: {value}
            urls:
              - json://localhost
            """),
            asset=asset,
        )
        assert len(result) == 1
        return asset.body_format

    # Accepted when nothing was set, ignoring case and spaces
    assert body_format_for('"  Markdown "') == NotifyFormat.MARKDOWN
    assert body_format_for("html") == NotifyFormat.HTML

    # A format the program already chose is kept
    assert (
        body_format_for("markdown", AppriseAsset(body_format="html")) == "html"
    )

    # Anything we can not work with is ignored
    for value in ("rtf", '"  "', "null", "[ a, b ]", "42"):
        assert body_format_for(value) is None


def test_yaml_asset_timezone_invalid_and_precedence(tmpdir):
    """
    If 'timezone' is present but invalid, it takes precedence over 'tz'
    and MUST NOT set the asset to the 'tz' value. We assert that London
    was not applied. We deliberately avoid asserting the exact fallback,
    since environments may surface a system tz (datetime.timezone) that
    lacks a `.key` attribute.
    """
    cfg = tmpdir.join("asset-tz-invalid.yml")
    cfg.write(
        """
version: 1
asset:
  timezone: null                # invalid (will be seen as "None")
  tz: Europe/London             # would be valid, but 'timezone' wins
urls:
  - json://localhost
"""
    )

    base_asset = AppriseAsset(timezone="UTC")
    ac = AppriseConfig(paths=str(cfg))
    services = ac.services(asset=base_asset)
    assert len(services) == 1

    tzinfo = services[0].asset.tzinfo

    # The key assertion: 'tz' MUST NOT have been applied
    assert getattr(tzinfo, "key", "").lower() != "europe/london"

    # Sanity check that something sensible is set
    # Compare offsets at a fixed instant instead of object identity
    dt = datetime(2024, 1, 1, 12, 0, tzinfo=_tz.utc)
    assert tzinfo.utcoffset(dt) is not None


@pytest.mark.parametrize(
    "garbage_yaml",
    [
        "123",
        "3.1415",
        "true",
        "[UTC]",
        "{x: UTC}",
    ],
)
def test_yaml_asset_tz_garbage_types_only(tmpdir, garbage_yaml):
    """
    If only 'tz' is present and it is non-string, it is ignored.
    We assert it didn't become a real IANA zone (e.g., Europe/London),
    and that the tzinfo is usable.
    """
    cfg = tmpdir.join("asset-tz-garbage-only.yml")
    cfg.write(
        f"""
version: 1
asset:
  tz: {garbage_yaml}            # non-string -> warning path
urls:
  - json://localhost
"""
    )

    base_asset = AppriseAsset(timezone="UTC")
    ac = AppriseConfig(paths=str(cfg))
    services = ac.services(asset=base_asset)
    assert len(services) == 1

    tzinfo = services[0].asset.tzinfo

    # 1) Did not “accidentally” become a valid IANA from elsewhere.
    assert getattr(tzinfo, "key", "").lower() != "europe/london"

    # 2) tzinfo is usable (offset resolves at a fixed instant).
    dt = datetime(2024, 1, 1, 12, 0, tzinfo=_tz.utc)
    assert tzinfo.utcoffset(dt) is not None
    # also stable tzname resolution
    assert isinstance(tzinfo.tzname(dt), str)


def test_config_base_yaml_missing(monkeypatch):
    """YAML config loads nothing when PyYAML is not installed."""

    # A None entry in sys.modules makes import yaml raise ImportError.
    monkeypatch.setitem(sys.modules, "yaml", None)
    assert ConfigBase.config_parse_yaml("urls:\n  - json://localhost\n") == (
        [],
        [],
    )

    # URLs and text configuration still work.
    assert ConfigBase.config_parse_text("json://localhost")[0]


def test_config_base_yaml_tag_alias_dict(tmpdir):
    """
    API: ConfigBase.parse_yaml_file (#5)

    Validate `tags` is accepted as an alias of `tag` in the dict form:
      - "schema://...":
           tags: a-tag

    Also implicitly verifies `tags` does not leak into plugin kwargs, because
    plugin instantiation would fail if an unexpected kwarg is passed through.
    """
    t = tmpdir.mkdir("tags-alias-dict-form").join("apprise.yml")
    t.write("""urls:
  - pover://nsisxnvnqixq39t0cw54pxieyvtdd9@2jevtmstfg5a7hfxndiybasttxxfku:
      tags: test1
  - pover://rg8ta87qngcrkc6t4qbykxktou0uug@tqs3i88xlufexwl8t4asglt4zp5wfn:
      tags: test2
  - pover://jcqgnlyq2oetea4qg3iunahj8d5ijm@evalvutkhc8ipmz2lcgc70wtsm0qpb:
      tags: test3
""")

    ac = AppriseConfig(paths=str(t))

    # The number of configuration files that exist
    assert len(ac) == 1

    # All entries should load
    assert len(ac.services()) == 3

    a = Apprise()
    assert a.add(services=ac) is True
    assert len(a) == 3

    # Verify tag matching works
    assert sum(1 for _ in a.find("no-match")) == 0
    assert sum(1 for _ in a.find("all")) == 3
    assert sum(1 for _ in a.find("test1")) == 1
    assert sum(1 for _ in a.find("test2")) == 1
    assert sum(1 for _ in a.find("test3")) == 1
    assert sum(1 for _ in a.find("test1, test3")) == 2


def test_config_base_yaml_tag_alias_list(tmpdir):
    """
    API: ConfigBase.parse_yaml_file (#6)

    Validate `tags` is accepted as an alias of `tag` in the list-of-dicts form:
      - "schema://...":
          - tags: a-tag
          - tags: another-tag

    Expected behaviour: expands into multiple entries (one per list item),
    and each is tagged appropriately.
    """
    t = tmpdir.mkdir("tags-alias-list-form").join("apprise.yml")
    t.write("""urls:
  - pover://nsisxnvnqixq39t0cw54pxieyvtdd9@2jevtmstfg5a7hfxndiybasttxxfku:
    - tags: test1
    - tags: test2
  - pover://jcqgnlyq2oetea4qg3iunahj8d5ijm@evalvutkhc8ipmz2lcgc70wtsm0qpb:
    - tags: test3
""")

    ac = AppriseConfig(paths=str(t))

    # The number of configuration files that exist
    assert len(ac) == 1

    # First URL expands to 2, second expands to 1
    assert len(ac.services()) == 3

    a = Apprise()
    assert a.add(services=ac) is True
    assert len(a) == 3

    # Verify tag matching works across expanded entries
    assert sum(1 for _ in a.find("test1")) == 1
    assert sum(1 for _ in a.find("test2")) == 1
    assert sum(1 for _ in a.find("test3")) == 1
    assert sum(1 for _ in a.find("test1, test2")) == 2


def test_config_base_yaml_tag_priority(tmpdir):
    """
    API: ConfigBase.parse_yaml_file (#7)

    Validate priority: when both `tag` and `tags` are present, `tag` wins.

    This must remain true to preserve the original documented behaviour.
    """
    t = tmpdir.mkdir("tag-priority-over-tags").join("apprise.yml")
    t.write("""urls:
  - pover://nsisxnvnqixq39t0cw54pxieyvtdd9@2jevtmstfg5a7hfxndiybasttxxfku:
      tag: primary
      tags: secondary
""")

    ac = AppriseConfig(paths=str(t))

    # The number of configuration files that exist
    assert len(ac) == 1

    # Entry should load successfully
    assert len(ac.services()) == 1

    a = Apprise()
    assert a.add(services=ac) is True
    assert len(a) == 1

    # Tag priority check
    assert sum(1 for _ in a.find("primary")) == 1
    assert sum(1 for _ in a.find("secondary")) == 0


@pytest.mark.parametrize(
    "url",
    (
        "apprise://localhost/mykey?tags=devops",
        "opsgenie://apikey/?tags=devops",
        "pagertree://int_abcdefghij?tags=devops",
        "jira://apikey/?tags=devops",
    ),
)
def test_config_base_yaml_plugin_tags_kept(url):
    """
    API: ConfigBase.config_parse_yaml

    A plugin's own ?tags= reaches the plugin and never becomes a routing tag.
    """
    text_result, _ = ConfigBase.config_parse_text(url)
    yaml_result, _ = ConfigBase.config_parse_yaml(f"urls:\n  - {url}\n")

    assert len(text_result) == len(yaml_result) == 1
    for result in (text_result[0], yaml_result[0]):
        # No routing tag was derived from the URL
        assert not result.tags
        # The plugin kept its own tags
        assert "tags=devops" in result.url()

    # A `tag` key in the YAML sets the routing tag and leaves the plugin's
    # ?tags= alone
    yaml_result, _ = ConfigBase.config_parse_yaml(
        f"urls:\n  - {url}:\n      tag: local\n"
    )
    assert len(yaml_result) == 1
    assert yaml_result[0].tags == {"local"}
    assert "tags=devops" in yaml_result[0].url()

    # The list form behaves the same way for every expanded entry
    yaml_result, _ = ConfigBase.config_parse_yaml(
        f"urls:\n  - {url}:\n    - tag: one\n    - tag: two\n"
    )
    assert len(yaml_result) == 2
    assert {frozenset(r.tags) for r in yaml_result} == {
        frozenset({"one"}),
        frozenset({"two"}),
    }
    assert all("tags=devops" in r.url() for r in yaml_result)

    # Global tags are applied as routing tags only
    yaml_result, _ = ConfigBase.config_parse_yaml(
        f"tag: global\nurls:\n  - {url}\n"
    )
    assert len(yaml_result) == 1
    assert yaml_result[0].tags == {"global"}
    assert "tags=devops" in yaml_result[0].url()


def test_config_base_yaml_tags_key_still_alias():
    """
    API: ConfigBase.config_parse_yaml

    A `tags` key written in the YAML remains an alias of `tag`, even for a
    plugin that has its own `tags` argument.
    """
    yaml_result, _ = ConfigBase.config_parse_yaml(
        "urls:\n  - apprise://localhost/mykey:\n      tags: local\n"
    )
    assert len(yaml_result) == 1
    assert yaml_result[0].tags == {"local"}
    assert "tags=" not in yaml_result[0].url()


def test_yaml_sibling_token_overrides_basic():
    """
    API: ConfigBase - YAML sibling-key token overrides (basic cases).

    Keys at the same indentation level as the schema URL key
    (sibling form) must behave identically to child-indented tokens.
    Both of these forms must load the same plugin with the same attrs:

      # sibling form (same indentation)
      - mailtos://_:
        smtp: smtp.example.com
        from: sender@example.com

      # child form (one level deeper)
      - mailtos://_:
          smtp: smtp.example.com
          from: sender@example.com
    """
    # --- sibling form (the historically broken form) ---
    result_sibling, _ = ConfigBase.config_parse_yaml("""
urls:
  - mailtos://_:
    user: sender@example.com
    password: secret
    smtp: smtp.example.com
    from: sender@example.com
    to: recipient@example.com
    tag: myteam
""")

    # --- child form (always worked) ---
    result_child, _ = ConfigBase.config_parse_yaml("""
urls:
  - mailtos://_:
      user: sender@example.com
      password: secret
      smtp: smtp.example.com
      from: sender@example.com
      to: recipient@example.com
      tag: myteam
""")

    # Both forms must load exactly one plugin instance
    assert len(result_sibling) == 1
    assert len(result_child) == 1

    # Both results must be NotifyEmail instances
    assert isinstance(result_sibling[0], NotifyEmail)
    assert isinstance(result_child[0], NotifyEmail)

    for obj in (result_sibling[0], result_child[0]):
        # SMTP server from sibling/child token
        assert obj.smtp_host == "smtp.example.com"

        # from: maps to from_addr via template_args
        assert obj.from_addr[1] == "sender@example.com"

        # to: maps to targets
        assert any(t[1] == "recipient@example.com" for t in obj.targets)

        # password: sets the credential directly
        assert obj.password == "secret"

        # tag: applies correctly
        assert "myteam" in obj.tags


def test_yaml_sibling_token_priority_over_url():
    """
    API: ConfigBase - sibling tokens override URL-embedded values.

    Priority order (lowest to highest):
      3 - URL path (user:pass@host:port)
      2 - URL query string (?smtp=...)
      1 - YAML sibling/child tokens (highest)
    """
    # URL embeds one smtp server; sibling token overrides it
    result, _ = ConfigBase.config_parse_yaml("""
urls:
  - mailtos://sender@example.com?smtp=old.smtp.example.com:
    smtp: new.smtp.example.com
    to: recipient@example.com
    tag: priority-test
""")

    assert len(result) == 1
    assert isinstance(result[0], NotifyEmail)

    # Sibling token must win over the URL query-string value
    assert result[0].smtp_host == "new.smtp.example.com"
    assert "priority-test" in result[0].tags


def test_yaml_child_token_priority_over_sibling():
    """
    API: ConfigBase - child tokens (indented) override sibling tokens.

    When a URL entry has BOTH a child value (indented under the key)
    AND sibling keys, child tokens take priority on a per-key basis.
    """
    result, _ = ConfigBase.config_parse_yaml("""
urls:
  - mailtos://sender@example.com:
      smtp: child.smtp.example.com
    smtp: sibling.smtp.example.com
    to: recipient@example.com
""")

    assert len(result) == 1
    assert isinstance(result[0], NotifyEmail)

    # Child token (child.smtp.example.com) must beat sibling token
    assert result[0].smtp_host == "child.smtp.example.com"


def test_yaml_sibling_token_with_multiple_targets():
    """
    API: ConfigBase - multiple targets via sibling 'to:' token.

    'to:' in YAML tokens is a kwarg equivalent to ?to= in a URL.
    Multiple recipients must be expressed as a comma-separated string
    or as a YAML list under the 'to:' key -- NOT as multiple YAML
    entries each containing a separate 'to:' (that would create
    multiple plugin instances rather than one plugin with many targets).

    Both the comma-separated and YAML-list forms should resolve to a
    single plugin instance whose 'targets' list contains all recipients.
    """
    # Comma-separated form: equivalent to ?to=user1,user2 in the URL
    result_csv, _ = ConfigBase.config_parse_yaml("""
urls:
  - mailtos://sender@example.com:
    smtp: smtp.example.com
    to: user1@example.com, user2@example.com
    tag: shared
""")

    # YAML list form: same semantics, different syntax
    result_list, _ = ConfigBase.config_parse_yaml("""
urls:
  - mailtos://sender@example.com:
    smtp: smtp.example.com
    to:
      - user1@example.com
      - user2@example.com
    tag: shared
""")

    # Each form must load exactly one plugin instance
    assert len(result_csv) == 1
    assert len(result_list) == 1

    for obj in (result_csv[0], result_list[0]):
        assert isinstance(obj, NotifyEmail)

        # Sibling smtp: applies to the single instance
        assert obj.smtp_host == "smtp.example.com"

        # Both recipients must appear in targets
        assert any(t[1] == "user1@example.com" for t in obj.targets)
        assert any(t[1] == "user2@example.com" for t in obj.targets)

        # Sibling tag: applies correctly
        assert "shared" in obj.tags


def test_yaml_sibling_token_shared_across_list_expansion():
    """
    API: ConfigBase - sibling tokens propagate to every list-expansion entry.

    When the URL key has a YAML list as its child value (each list item
    becomes a separate plugin instance) AND sibling keys supply shared
    settings, the sibling tokens are applied as a base to every instance
    before per-entry overrides are merged.

    This is distinct from 'to: email1, email2' (multiple targets for one
    instance) -- here each list entry is an independent plugin instance
    with its own per-entry settings, all sharing the sibling tokens.
    """
    result, _ = ConfigBase.config_parse_yaml("""
urls:
  - mailtos://sender@example.com:
      - to: manager@example.com
        tag: boss
      - to: coworker@example.com
        tag: team
    smtp: smtp.example.com
""")

    # One plugin instance per list entry
    assert len(result) == 2
    assert all(isinstance(r, NotifyEmail) for r in result)

    # Sibling smtp: must be applied to every instance
    assert result[0].smtp_host == "smtp.example.com"
    assert result[1].smtp_host == "smtp.example.com"

    # Per-entry tags must be respected
    assert "boss" in result[0].tags
    assert "team" in result[1].tags


def test_yaml_sibling_token_per_entry_overrides_sibling():
    """
    API: ConfigBase - per-entry tokens override sibling tokens for same key.

    When a list-expansion entry defines the same key as a sibling token,
    the per-entry value wins for that instance only.  Other instances with
    no per-entry value for that key still receive the sibling fallback.

    Scenario:
      - sibling smtp: smtp1.example.com   (shared fallback for all entries)
      - entry 1: to=manager, tag=boss     (no per-entry smtp -> uses sibling)
      - entry 2: to=coworker, smtp=smtp2, tag=team  (overrides sibling smtp)

    Expected result: 2 instances, each with correct smtp and tags.
    """
    result, _ = ConfigBase.config_parse_yaml("""
urls:
  - mailtos://sender@example.com:
      - to: manager@example.com
        tag: boss
      - to: coworker@example.com
        smtp: smtp2.example.com
        tag: team
    smtp: smtp1.example.com
""")

    # One instance per list entry
    assert len(result) == 2
    assert all(isinstance(r, NotifyEmail) for r in result)

    # Instance 0: no per-entry smtp, so sibling smtp1 is used
    assert any(t[1] == "manager@example.com" for t in result[0].targets)
    assert result[0].smtp_host == "smtp1.example.com"
    assert "boss" in result[0].tags

    # Instance 1: per-entry smtp2 overrides the sibling smtp1
    assert any(t[1] == "coworker@example.com" for t in result[1].targets)
    assert result[1].smtp_host == "smtp2.example.com"
    assert "team" in result[1].tags


def test_yaml_sibling_alias_does_not_overwrite_child_canonical():
    """
    API: ConfigBase - child alias key wins over sibling canonical key.

    When a sibling provides a canonical key ('password') and the child dict
    provides the URL_TOKEN_ALIASES shorthand for the same key ('pass'), the
    child value must win.

    Before the fix, both dicts were merged raw before _special_token_handler()
    ran the URL_TOKEN_ALIASES step.  The combined dict contained both 'pass'
    and 'password', so the alias-conflict branch discarded 'pass' and kept
    the sibling's 'password' -- the wrong winner.

    The fix normalizes sibling and child token dicts separately first, so
    each alias is resolved in the context of its own dict only.  After
    normalization both dicts carry 'password', and the priority merge
    (sibling as base, child overrides) produces the correct winner.
    """
    result, _ = ConfigBase.config_parse_yaml("""
urls:
  - mailtos://sender@example.com:
      pass: child_pass
      to: recipient@example.com
    password: sibling_pass
""")

    # One instance created
    assert len(result) == 1
    assert isinstance(result[0], NotifyEmail)

    # Child 'pass' (alias) must win over sibling 'password' (canonical)
    assert result[0].password == "child_pass"


def test_yaml_alias_populates_null_canonical():
    """
    API: ConfigBase - alias populates canonical when canonical is null.

    """
    # canonical 'password:' is null (no value) + alias 'pass: secret'
    # alias must win because null == not provided
    result, _ = ConfigBase.config_parse_yaml("""
urls:
  - json://user@localhost:
      pass: secret
      password:
""")
    assert len(result) == 1
    assert result[0].password == "secret"

    # Canonical with a real value still wins over the alias
    result2, _ = ConfigBase.config_parse_yaml("""
urls:
  - json://user@localhost:
      pass: alias_val
      password: real_val
""")
    assert len(result2) == 1
    assert result2[0].password == "real_val"


def test_yaml_sibling_token_order_independent():
    """
    API: ConfigBase - sibling tokens are captured regardless of YAML key order.

    YAML does not guarantee mapping key order.  If a sibling token appears
    before the URL key in the mapping dict (e.g. due to editor or template
    quirks), it must still be captured.  The old dict(it) approach only
    captured items *after* the URL key in the iterator; the fix uses the
    full url.items() dict so all non-URL-key items are included.
    """
    # Write the YAML directly so the key order is explicit and no
    # yaml.dump call is required.  smtp appears BEFORE the URL key,
    # to appears AFTER -- both must be captured as sibling tokens.
    content = """
urls:
  - smtp: smtp.example.com
    mailtos://sender@example.com:
    to: recipient@example.com
"""

    result, _ = ConfigBase.config_parse_yaml(content)

    # Both pre-URL (smtp) and post-URL (to) siblings must be applied
    assert len(result) == 1
    assert isinstance(result[0], NotifyEmail)
    assert result[0].smtp_host == "smtp.example.com"
    assert any(t[1] == "recipient@example.com" for t in result[0].targets)


def test_yaml_sibling_password_token():
    """
    API: ConfigBase - 'password' and 'pass' keys both set plugin password.

    YAML tokens bypass parse_url(), so the URL-path shorthand 'pass' must
    be normalized to 'password' by URL_TOKEN_ALIASES inside
    _special_token_handler.  Verify that both spellings work in sibling
    and child indentation forms.
    """
    # --- 'password:' sibling form ---
    result_sibling, _ = ConfigBase.config_parse_yaml("""
urls:
  - json://testhost:
    user: alice
    password: s3cr3t
    tag: pw-test
""")

    # --- 'password:' child form ---
    result_child, _ = ConfigBase.config_parse_yaml("""
urls:
  - json://testhost:
      user: alice
      password: s3cr3t
      tag: pw-test
""")

    # --- 'pass:' sibling form (alias normalization) ---
    result_pass_sibling, _ = ConfigBase.config_parse_yaml("""
urls:
  - json://testhost:
    user: alice
    pass: s3cr3t
    tag: pw-test
""")

    # --- 'pass:' child form (alias normalization) ---
    result_pass_child, _ = ConfigBase.config_parse_yaml("""
urls:
  - json://testhost:
      user: alice
      pass: s3cr3t
      tag: pw-test
""")

    for result in (
        result_sibling,
        result_child,
        result_pass_sibling,
        result_pass_child,
    ):
        assert len(result) == 1

    for obj in (
        result_sibling[0],
        result_child[0],
        result_pass_sibling[0],
        result_pass_child[0],
    ):
        assert obj.user == "alice"
        assert obj.password == "s3cr3t"
        assert "pw-test" in obj.tags

    # When both 'pass:' and 'password:' appear, 'password:' (canonical) wins
    result_both, _ = ConfigBase.config_parse_yaml("""
urls:
  - json://testhost:
      user: alice
      password: canonical
      pass: shorthand
""")
    assert len(result_both) == 1
    assert result_both[0].password == "canonical"


def test_yaml_sibling_no_silent_drop_on_null_child():
    """
    API: ConfigBase - sibling tokens are never silently discarded.

    Previously, when the URL key had a null child value (the common
    case when users used same-level indentation), all sibling keys
    were silently ignored and the URL failed to instantiate.  Confirm
    that the failure mode described in issue #1635 no longer occurs.
    """
    # Mirrors the bug-report YAML (correcting 'rom' typo to 'from')
    result, _ = ConfigBase.config_parse_yaml("""
urls:
  - mailtos://_:
    user: sender@example.com
    password: secret
    smtp: smtp.example.com
    from: sender@example.com
    to: recipient@example.com
    tag:
      - dev
      - prod
""")

    # Must load successfully (previously raised TypeError and returned [])
    assert len(result) == 1
    assert isinstance(result[0], NotifyEmail)

    obj = result[0]
    assert obj.smtp_host == "smtp.example.com"
    assert obj.from_addr[1] == "sender@example.com"
    assert any(t[1] == "recipient@example.com" for t in obj.targets)
    assert "dev" in obj.tags
    assert "prod" in obj.tags


def test_yaml_sibling_token_unknown_schema():
    """
    API: ConfigBase - sibling tokens with an unregistered schema.

    When the schema is not in N_MGR the _special_token_handler call
    inside the 'elif sibling_tokens' branch is skipped (the False arm
    of 'if schema in N_MGR').  The branch still executes fully; it
    just applies sibling tokens as-is.  Because the schema is unknown
    no plugin is instantiated and the result list is empty.
    """
    # 'xyzunknown' is not a registered Apprise plugin, so the
    # 'if schema in N_MGR' guard evaluates to False.
    result, _ = ConfigBase.config_parse_yaml("""
urls:
  - xyzunknown://placeholder:
    mytoken: value
    otherkey: data
""")

    # The sibling branch ran (no exception), but no plugin loaded
    assert isinstance(result, list)
    assert len(result) == 0


@pytest.mark.parametrize(
    "settings",
    [
        # Settings nested below the URL
        """
      to: "#general"
      image: no
      footer: no""",
        # Settings beside the URL
        """
    to: "#general"
    image: no
    footer: no""",
        # Settings in a list
        """
      - to: "#general"
        image: no
        footer: no""",
    ],
)
def test_yaml_settings_below_native_url(settings):
    """
    API: ConfigBase - YAML settings are applied to a native URL.

    The https:// of a native URL is not a registered schema, so the
    settings have to be mapped using the schema of the plugin that
    accepted the URL.
    """
    result, _ = ConfigBase.config_parse_yaml(f"""
urls:
  - https://hooks.slack.com/services/T1JJ3T3L2/A1BRTD4JD/TIiajkdnl:{settings}
""")

    assert len(result) == 1
    assert isinstance(result[0], NotifySlack)
    assert result[0].channels == ["#general"]
    assert result[0].include_image is False
    assert result[0].include_footer is False


def test_yaml_child_dict_schema_key_ignored():
    """
    API: ConfigBase - 'schema' key in a child dict token is stripped.

    The schema that determines which plugin is instantiated comes from the
    URL key itself.  Allowing a child dict to override 'schema' via a
    token would cause the wrong plugin constructor to be called with
    fields parsed for a different URL type, leading to silent failures.

    The list-expansion branch explicitly strips 'schema' from each entry.
    This test verifies the single-child-dict branch does the same.
    """
    result, _ = ConfigBase.config_parse_yaml("""
urls:
  - mailtos://sender@example.com:
      schema: json
      to: recipient@example.com
""")

    # The email plugin must load; the child 'schema: json' must be ignored
    assert len(result) == 1
    assert isinstance(result[0], NotifyEmail)


def test_yaml_sibling_before_url_no_spurious_warning():
    """
    API: ConfigBase - sibling tokens before the URL key emit no warning.

    YAML mappings do not guarantee key order.  A sibling token (e.g.
    'smtp:') may appear before the URL key in the serialised YAML.  The
    scan loop that finds the URL key must skip non-schema keys silently;
    it must NOT emit an 'Ignored entry' warning because those keys are
    collected later as valid sibling tokens.
    """
    from unittest import mock as _mock

    with _mock.patch("apprise.config.base.ConfigBase.logger") as mock_log:
        result, _ = ConfigBase.config_parse_yaml("""
urls:
  - smtp: smtp.example.com
    mailtos://sender@example.com:
    to: recipient@example.com
""")

    # Both siblings are applied; no spurious "Ignored entry" warning fired
    assert len(result) == 1
    assert isinstance(result[0], NotifyEmail)
    assert result[0].smtp_host == "smtp.example.com"
    assert any(t[1] == "recipient@example.com" for t in result[0].targets)

    # Confirm no "Ignored entry" warning was logged
    for call_args in mock_log.warning.call_args_list:
        assert "Ignored entry" not in str(call_args)


def test_yaml_token_priority_over_qsd():
    """
    API: ConfigBase - YAML tokens take priority over URL query-string params.

    The documented priority is: YAML tokens > ?key=value qsd > URL path.
    A second call to post_process_parse_url_results() runs after YAML tokens
    are merged.  Without stripping qsd first, that call would re-apply qsd
    overrides and silently overwrite YAML-token values, breaking the
    documented priority.
    """
    # The URL embeds ?pass= in the query string; the YAML sibling token
    # 'password:' should take priority and survive to the plugin.
    result, _ = ConfigBase.config_parse_yaml("""
urls:
  - json://user:urlpass@localhost?pass=qsdpass:
    password: yamlpass
""")
    assert len(result) == 1
    # YAML token must win over qsd ?pass= and URL-path password
    assert result[0].password == "yamlpass"


def test_yaml_token_priority_over_qsd_non_credential_fields():
    """
    API: ConfigBase - YAML tokens take priority over qsd for non-credential
    fields (verify, redirect, etc.).

    post_process_parse_url_results() processes not only user/password but
    also verify, redirect, rto, cto, and port from qsd.  All of these
    must honour the same YAML > qsd > URL-path priority rule.

    The fix strips ALL qsd (not just credential keys) before the second
    post_process call for URLBase-based plugins, so qsd can never
    overwrite any YAML-token value regardless of which field it sets.
    """
    # URL has ?verify=no but the YAML sibling says verify: yes --
    # YAML token must win; the plugin should have verify_certificate=True
    result, _ = ConfigBase.config_parse_yaml("""
urls:
  - json://user:pass@localhost?verify=no:
    verify: yes
""")
    assert len(result) == 1
    assert result[0].verify_certificate is True


def test_yaml_reapply_preserves_tags_and_asset():
    """The final YAML pass must not undo values assembled by ConfigBase.

    Both spellings of tags are normalized into one set and combined with the
    global tags. The asset is supplied by the caller and cannot be replaced by
    a same-named YAML option.
    """
    asset = AppriseAsset()
    result, _ = ConfigBase.config_parse_yaml(
        "tag: global\n"
        "urls:\n"
        "  - json://localhost/:\n"
        "      tags: local\n"
        "      asset: untrusted-value\n",
        asset=asset,
    )

    assert len(result) == 1
    assert result[0].tags == {"global", "local"}
    assert result[0].asset is asset


def test_yaml_priority_all_urlbase_globals_via_plugin_details():
    """
    API: ConfigBase - YAML priority verified dynamically for every
    URLBase-level global arg via plugin.details().

    Verify that the priority sequence (YAML > qsd > URL path)
    is respected for every global arg defined.
    """
    from apprise import plugins
    from apprise.config.base import N_MGR
    from apprise.url import URLBase

    # Discover args via plugin.details() for a minimal URLBase plugin.
    # json:// has no required service credentials and is always available.
    details = plugins.details(N_MGR["json"])

    # Type-driven conflict pairs: (qsd_str, yaml_str).
    # YAML should win -- expected value is derived from yaml_str.
    type_conflict = {
        "bool": ("no", "yes"),
        "float": ("5.0", "10.0"),
        "int": ("5", "10"),
    }

    # Intersect plugin.details() args with URLBase.template_args to
    # isolate the globals shared by every URLBase plugin.
    # _lookup_default is the URLBase instance attribute name for the arg.
    urlbase_meta = URLBase.template_args
    test_cases = []
    for name, arg_meta in details["args"].items():
        if name not in urlbase_meta:
            continue
        arg_type = arg_meta.get("type", "string")
        if arg_type not in type_conflict:
            continue
        attr_name = urlbase_meta[name].get("_lookup_default")
        if not attr_name:
            continue
        qsd_val, yaml_val = type_conflict[arg_type]
        test_cases.append((name, attr_name, arg_type, qsd_val, yaml_val))

    # Guard: the 4 known URLBase globals must always be discovered.
    # If URLBase.template_args loses an entry this fires immediately.
    found = {t[0] for t in test_cases}
    assert found >= {"cto", "redirect", "rto", "verify"}, (
        "Expected URLBase globals cto/redirect/rto/verify in "
        "plugin.details(); got: {}".format(sorted(found))
    )

    # Build a YAML config that sets every global in both qsd AND as a
    # YAML sibling token with a conflicting value so the winner is
    # unambiguous.
    qsd_str = "&".join("{}={}".format(n, qv) for n, _, _, qv, _ in test_cases)
    siblings = "\n    ".join(
        "{}: {}".format(n, yv) for n, _, _, _, yv in test_cases
    )
    yaml_cfg = (
        "urls:\n  - json://user:pass@localhost?{qsd}:\n    {siblings}\n"
    ).format(qsd=qsd_str, siblings=siblings)

    result, _ = ConfigBase.config_parse_yaml(yaml_cfg)
    assert len(result) == 1
    inst = result[0]

    # Verify YAML wins for every global.
    for name, attr_name, arg_type, qsd_val, yaml_val in test_cases:
        actual = getattr(inst, attr_name)
        if arg_type == "bool":
            expected = True  # yaml_val is always "yes"
        elif arg_type == "float":
            expected = float(yaml_val)
        elif arg_type == "int":
            expected = int(yaml_val)
        else:
            expected = yaml_val
        assert actual == expected, (
            "YAML token '{}' should override qsd "
            "(YAML={!r}, qsd={!r}) but got {!r} for '{}'".format(
                name, yaml_val, qsd_val, actual, attr_name
            )
        )


def test_yaml_url_token_map_to():
    """ConfigBase maps named URL parts used as YAML keys."""
    result, _ = ConfigBase.config_parse_yaml("""
urls:
  - discord://1234567890/abcdefghijklmnopqrstuvwxyz/:
      - tag: test1
        botname: App 1
        avatar_url: https://localhost/app1.png
      - tag: test2
        botname: App 2
        avatar_url: https://localhost/app2.png
""")

    assert len(result) == 2
    assert result[0].user == "App 1"
    assert result[0].avatar_url == "https://localhost/app1.png"
    assert result[1].user == "App 2"
    assert result[1].avatar_url == "https://localhost/app2.png"

    # The sibling (non-indented) form works the same way
    result, _ = ConfigBase.config_parse_yaml("""
urls:
  - discord://1234567890/abcdefghijklmnopqrstuvwxyz/:
    botname: App 3
""")

    assert len(result) == 1
    assert result[0].user == "App 3"

    # A YAML key that is neither an argument nor a URL token is left alone
    tokens = ConfigBase._special_token_handler(
        "discord", {"botname": "App 4", "not-a-token": "ignored"}
    )
    assert tokens["user"] == "App 4"
    assert "botname" not in tokens
    assert tokens["not-a-token"] == "ignored"


def test_yaml_token_alias_chains():
    """ConfigBase follows YAML aliases to constructor arguments."""
    # sogs `key` -> `user` (URL token) -> `public_key` (constructor arg)
    tokens = ConfigBase._special_token_handler("sogs", {"key": "abc"})
    assert tokens == {"public_key": "abc"}

    # The URL token name itself resolves to the same place
    tokens = ConfigBase._special_token_handler("sogs", {"user": "abc"})
    assert tokens == {"public_key": "abc"}

    # ringcentral `from_phone` (URL token) -> `source` (constructor arg)
    tokens = ConfigBase._special_token_handler(
        "ringc", {"from_phone": "+15551234567"}
    )
    assert tokens == {"source": "+15551234567"}


def test_yaml_token_multi_alias():
    """ConfigBase skips shortcuts that represent several URL values."""
    tokens = ConfigBase._special_token_handler(
        "slack", {"token": "T1JJ3T3L2/A1BRTD4JD/TIiajkdnlazkcOXrIdevi7FQ"}
    )
    assert tokens == {}

    # The same key in a real configuration does not break the parse
    result, _ = ConfigBase.config_parse_yaml("""
urls:
  - slack://T1JJ3T3L2/A1BRTD4JD/TIiajkdnlazkcOXrIdevi7FQ/#general:
      token: ignored
""")

    assert len(result) == 1


def test_yaml_alias_bomb_is_refused():
    """Aliases that expand into a huge structure are refused quickly."""
    lines = ["version: 1", "_bomb:", "  a0: &a0 [x@example.com]"]
    for i in range(1, 40):
        lines.append(f"  a{i}: &a{i} [*a{i - 1}, *a{i - 1}]")

    for entry in (
        # A global tag
        ["tag: *a39", "urls: [json://localhost]"],
        # A plugin setting
        ["urls:", "  - mailto://user:pass@example.com:", "    - to: *a39"],
        # A value that is turned into text
        ["urls:", "  - json://localhost:", "    - +X-Header: *a39"],
    ):
        result, config = ConfigBase.config_parse_yaml("\n".join(lines + entry))
        assert result == []
        assert config == []


def test_yaml_merge_bomb_is_refused():
    """Merge keys that copy a huge number of entries are refused quickly."""
    lines = ["version: 1", "l0: &l0 {a: 1}"]
    for i in range(1, 21):
        lines.append(f"l{i}: &l{i} {{<<: [*l{i - 1}, *l{i - 1}]}}")
    lines.append("urls: [json://localhost]")

    result, config = ConfigBase.config_parse_yaml("\n".join(lines))
    assert result == []
    assert config == []


def test_yaml_merge_loop_is_refused():
    """A mapping that merges itself is refused."""
    result, config = ConfigBase.config_parse_yaml(
        "version: 1\nx: &a {b: 1, <<: *a}\nurls: [json://localhost]"
    )
    assert result == []
    assert config == []


def test_yaml_merge_keys_still_load():
    """Shared settings pulled in with merge keys still apply."""
    result, _ = ConfigBase.config_parse_yaml(
        cleandoc("""
        version: 1
        shared: &shared
          tag: alerts
          format: markdown
        other: &other
          tag: other
        style: &style
          format: text
        urls:
          - json://first/:
              <<: *shared
          - json://second/:
              <<: [*other, *style]
              format: html
        """)
    )

    assert len(result) == 2
    assert result[0].tags == {"alerts"}
    assert "format=markdown" in result[0].url()
    assert result[1].tags == {"other"}
    assert "format=html" in result[1].url()


@pytest.mark.parametrize(
    "content",
    (
        "tag: &a [*a]\nurls: [json://localhost]",
        "groups:\n  g: &a [*a]\nurls: [json://localhost]",
        "urls:\n  - mailto://user:pass@example.com:\n"
        "    - to: &a [x@example.com, *a]",
    ),
)
def test_yaml_looping_alias_is_refused(content):
    """An alias that points back at itself is refused without crashing."""
    result, config = ConfigBase.config_parse_yaml(f"version: 1\n{content}")
    assert result == []
    assert config == []


def test_yaml_deep_nesting_is_refused():
    """Nesting deeper than PyYAML can handle is refused without crashing."""
    depth = sys.getrecursionlimit() * 3
    result, config = ConfigBase.config_parse_yaml(
        "version: 1\ntag: {}x{}\nurls: [json://localhost]".format(
            "[" * depth, "]" * depth
        )
    )
    assert result == []
    assert config == []


@pytest.mark.parametrize(
    "value",
    ("!!timestamp x", "!!bool x", "!!int ''", "2020-02-30", "\x01"),
)
def test_yaml_value_that_cannot_be_built_is_refused(value):
    """A typed value PyYAML cannot build is refused without crashing."""
    result, config = ConfigBase.config_parse_yaml(
        f"version: 1\ntag: {value}\nurls: [json://localhost]"
    )
    assert result == []
    assert config == []


def test_yaml_shared_alias_still_loads():
    """A list shared between several entries through an alias still works."""
    result, _ = ConfigBase.config_parse_yaml("""
version: 1
people: &people [a@example.com, b@example.com]
urls:
  - mailto://user:pass@example.com:
    - to: *people
  - mailto://user:pass@example.net:
    - to: *people
      tag: *people
""")

    assert len(result) == 2
    assert result[0].targets == result[1].targets
    assert len(result[0].targets) == 2
    assert result[1].tags == {"a@example.com", "b@example.com"}


def test_yaml_alias_depth_is_refused():
    """Aliases placed inside each other can not stack up deep nesting."""
    lines = ["version: 1", "chain:", "  - &a0 x"]
    for i in range(1, 31):
        lines.append(
            "  - &a{} {}*a{}{}".format(i, "[" * 100, i - 1, "]" * 100)
        )
    lines += ["urls:", "  - json://localhost:", "    - to: *a30"]

    result, config = ConfigBase.config_parse_yaml("\n".join(lines))
    assert result == []
    assert config == []

    # Ordinary nesting well inside the limit still loads
    result, _ = ConfigBase.config_parse_yaml(
        "version: 1\nurls:\n  - json://localhost:\n"
        "    - to: [[[[[a@example.com]]]]]\n"
    )
    assert len(result) == 1


@pytest.mark.parametrize(
    "content, services, includes",
    (
        # Spaces around the equal sign
        ("alerts = json://localhost", 1, 0),
        ("alerts =\tjson://localhost", 1, 0),
        ("= json://localhost", 1, 0),
        # Spaces around the line
        ("  json://localhost", 1, 0),
        ("\t alerts = json://localhost \t", 1, 0),
        ("\n\n    2:alerts = json://localhost", 1, 0),
        ("  family = me, wife\u00a0\nme=json://localhost", 1, 0),
        # A priority does not make it YAML
        ("1:alerts = json://localhost", 1, 0),
        ("2:family=me,wife\nme=json://localhost", 1, 0),
        ("1:oncall = me\nme=json://localhost", 1, 0),
        ("1:oncall, 2:team = me\nme=json://localhost", 1, 0),
        # Any kind of space may surround the equal sign
        ("2:family\u00a0=\u00a0me\nme=json://localhost", 1, 0),
        ("family\u00a0=\u00a0me\nme=json://localhost", 1, 0),
        ("alerts\u00a0=\u00a0json://localhost", 1, 0),
        # An include comes first
        ("include /etc/apprise.cfg", 0, 1),
        ("include\thttp://localhost/cfg\njson://localhost", 1, 1),
        ("# comment\n  Include other.cfg\njson://localhost", 1, 1),
    ),
)
def test_config_text_detected_as_parsed(content, services, includes):
    """A first line that TEXT parsing accepts is detected as TEXT."""
    assert ConfigBase.detect_config_format(content) is ConfigFormat.TEXT

    # No format is given here, so it has to be detected
    result, config = ConfigBase.config_parse(content)
    assert len(result) == services
    assert len(config) == includes

    # Raw text can only be added once its format is known
    ac = AppriseConfig()
    assert ac.add_config(content) is True
    assert len(ac.services()) == services


@pytest.mark.parametrize(
    "content, includes",
    (
        ("include other", ["other"]),
        ("  Include\tother  ", ["other"]),
        ("include my other file", ["my other file"]),
        # An equal sign makes it a tag, or a group of tags
        ("include = json://localhost", []),
        ("include other = json://localhost", []),
        ("include other = a, b", []),
        ("group = include other", []),
        # There is nothing to include
        ("include", []),
    ),
)
def test_config_text_include_plain_name(content, includes):
    """An include may be a name without a dot or a slash."""
    _, config = ConfigBase.config_parse_text(content)
    assert config == includes


def test_config_text_include_plain_name_loads(tmpdir):
    """A plain file name is read from beside the file including it."""
    tmpdir.join("other").write("json://localhost")
    main = tmpdir.join("main.cfg")
    main.write("include other")

    ac = AppriseConfig(paths=str(main), recursion=1)
    assert len(ac.services()) == 1


@pytest.mark.parametrize(
    "garbage",
    ("this is garbage", "  <html>", '{"a": 1}', "alerts = !", "include"),
)
def test_config_detection_stops_on_garbage(garbage):
    """The first invalid line ends detection, whatever follows it."""
    content = f"# comment\n{garbage}\n" + "a = json://localhost\n" * 3

    with mock.patch.object(ConfigBase.logger, "error") as error:
        assert ConfigBase.detect_config_format(content) is None

    # Only the garbage line was reported
    error.assert_called_once()
    assert "line 2." in error.call_args[0][0]


@pytest.mark.parametrize(
    "content, detected",
    (
        # The YAML keyword is followed by a colon
        ("include: /etc/apprise.cfg", ConfigFormat.YAML),
        ("include:\n  - http://localhost/cfg", ConfigFormat.YAML),
        # A space before the colon does not make it a TEXT include
        ("include : /etc/apprise.cfg", None),
        # There is nothing to include
        ("include", None),
        ("include ", None),
        # Not the include keyword
        ("includes /etc/apprise.cfg", None),
    ),
)
def test_config_include_detection(content, detected):
    """Only a TEXT include line is detected as TEXT."""
    assert ConfigBase.detect_config_format(content) is detected


@pytest.mark.parametrize(
    "content,detected",
    (
        (" " * 131000 + "!", None),
        ("a" + " " * 131000 + "!", None),
        ("a" + " " * 131000 + "=!", None),
        ("a=" + " " * 131000 + "!", None),
        # Read as one blank line
        ("\r" * 131000, ConfigFormat.TEXT),
    ),
)
def test_config_text_whitespace_performance(content, detected):
    """Detecting and reading a TEXT config stays fast on long space runs."""
    start = time.time()
    assert ConfigBase.detect_config_format(content) == detected
    result, config = ConfigBase.config_parse_text(content)
    elapsed = time.time() - start

    assert result == []
    assert config == []
    # The generous limit allows slower CI while catching nonlinear behavior.
    assert elapsed < 5.0


@pytest.mark.parametrize(
    "content",
    (
        # The last character rules out TEXT, but only after every space
        # before it was read
        "include" + " " * 131000 + ":",
        "alerts =" + " " * 131000 + "json:/",
        "alerts = " + "json" * 32000 + ":/",
        "family" + "\u00a0" * 131000 + "=" + "\u00a0" * 131000 + "!",
        "family" + "\u00a0 " * 65000 + "=" + "\u00a0 " * 65000 + "!",
        "family=" + " " * 131000 + "!",
        "family" + "\u00a0" * 131000 + "=json:/",
    ),
)
def test_config_detection_performance(content):
    """Refusing a very long line stays fast."""
    start = time.time()
    assert ConfigBase.detect_config_format(content) is None

    # The generous limit allows slower CI while catching nonlinear behavior.
    assert time.time() - start < 5.0


@pytest.mark.parametrize(
    "content",
    (
        "1:" + "a:" * 65000 + "a=!",
        "1:a" + " " * 131000 + "!",
        "1:a=" + "b " * 65000 + "!",
        "1:a" + "\u00a0" * 131000 + "=" + "\u00a0" * 131000 + "!",
        "1:a" + "\u00a0 " * 65000 + "=" + "\u00a0 " * 65000 + "!",
    ),
)
def test_config_detection_priority_performance(content):
    """Ruling out a very long priority group stays fast."""
    start = time.time()
    assert ConfigBase.detect_config_format(content) is ConfigFormat.YAML
    assert time.time() - start < 5.0


def test_config_text_whitespace_handling():
    """Whitespace around and inside TEXT lines is handled as before."""
    # Windows and stray carriage-return line endings
    content = (
        "  # comment \r\n"
        "\t a  b , c=json://localhost \r\r\n"
        "d=e  f\r\n"
        "   json://localhost/path   "
    )
    assert ConfigBase.detect_config_format(content) == ConfigFormat.TEXT
    result, config = ConfigBase.config_parse_text(content)
    assert config == []
    assert len(result) == 2
    assert result[0].tags == {"a", "b", "c"}
    assert result[1].tags == set()

    # A line that only assigns a URL is TEXT too
    assert (
        ConfigBase.detect_config_format("=json://localhost")
        == ConfigFormat.TEXT
    )

    # Nothing after the equal sign is a bad line, with or without
    # trailing spaces
    for line in ("group =", "group = ", "group =\t"):
        result, config = ConfigBase.config_parse_text(
            f"{line}\njson://localhost"
        )
        assert result == []
        assert config == []


def test_config_group_chain():
    """A long chain of groups is expanded without running out of stack."""
    chain = "\n".join(f"g{i}=g{i + 1}" for i in range(2000))
    result, _ = ConfigBase.config_parse_text(
        f"{chain}\ng2000=t\nt=json://localhost"
    )
    assert len(result) == 1
    assert {"g0", "g1000", "g2000"} <= result[0].tags

    chain = "\n".join(f"  - g{i}: g{i + 1}" for i in range(2000))
    result, _ = ConfigBase.config_parse_yaml(
        f"groups:\n{chain}\n  - g2000: t\n"
        "urls:\n  - json://localhost:\n    - tag: t\n"
    )
    assert len(result) == 1
    assert {"g0", "g1000", "g2000"} <= result[0].tags

    # Ordinary nesting keeps working
    result, _ = ConfigBase.config_parse_text(
        "a=b\nb=c\nc=t\nt=json://localhost"
    )
    assert len(result) == 1
    assert {"a", "b", "c", "t"} <= result[0].tags

    # Each group in a long chain with its own tag must not store a copy of
    # every tag below it; that took over 1GB for 7,000 groups
    chain = "\n".join(f"g{i}=t{i},g{i + 1}" for i in range(5000))
    tracemalloc.start()
    try:
        result, _ = ConfigBase.config_parse_text(
            f"{chain}\ng5000=t5000\nt5000=json://localhost"
        )
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()

    assert {"g0", "g4999", "g5000"} <= result[0].tags
    # About 50MB normally; storing copies needs several hundred
    assert peak < 256 * 1024 * 1024


def test_config_group_membership_limit(monkeypatch):
    """Too many group memberships across all services refuses the config."""
    # Three groups that all list tag t, and a service per tag line
    groups = "a=t\nb=t\nc=t\n"
    monkeypatch.setattr(ConfigBase, "max_group_memberships", 9)

    def yaml_config(count):
        # The same three groups with count services, as YAML
        entries = "".join(
            f"  - json://localhost/{i}:\n    - tag: t\n" for i in range(count)
        )
        return f"groups:\n  a: t\n  b: t\n  c: t\nurls:\n{entries}"

    # Three services joining three groups each is 9; that is allowed
    services = "".join(f"t=json://localhost/{i}\n" for i in range(3))
    result, _ = ConfigBase.config_parse_text(groups + services)
    assert len(result) == 3
    assert all({"a", "b", "c"} <= service.tags for service in result)

    result, _ = ConfigBase.config_parse_yaml(yaml_config(3))
    assert len(result) == 3

    # A fourth service makes 12, so nothing is loaded
    services += "t=json://localhost/3\n"
    result, config = ConfigBase.config_parse_text(groups + services)
    assert result == []
    assert config == []

    result, config = ConfigBase.config_parse_yaml(yaml_config(4))
    assert result == []
    assert config == []


@pytest.mark.parametrize(
    "groups",
    (
        # TEXT
        "a,b=x,y\nc={}\nx=json://localhost",
        # YAML groups as a dictionary, then as a list
        "groups:\n  a,b: x,y\n  c: {}\nurls:\n"
        "  - json://localhost:\n    - tag: x\n",
        "groups:\n  - a,b: [x, y]\n  - c: {}\nurls:\n"
        "  - json://localhost:\n    - tag: x\n",
    ),
)
def test_config_group_assignment_limit(monkeypatch, groups):
    """Too many tags assigned to groups refuses the config."""
    monkeypatch.setattr(ConfigBase, "max_group_assignments", 5)

    # Two groups with two tags each, and a third with one, is 5
    result, _ = ConfigBase.config_parse(groups.format("x"))
    assert len(result) == 1
    assert {"a", "b", "c"} <= result[0].tags

    # One more tag makes 6, so nothing is loaded
    assert ConfigBase.config_parse(groups.format("x,y")) == ([], [])


def test_config_group_assignment_limit_counts_repeats(monkeypatch):
    """Assigning the same tag to a group again counts towards the limit."""
    monkeypatch.setattr(ConfigBase, "max_group_assignments", 3)
    service = "x=json://localhost"

    result, _ = ConfigBase.config_parse_text("a=x\n" * 3 + service)
    assert len(result) == 1
    assert ConfigBase.config_parse_text("a=x\n" * 4 + service) == ([], [])


@pytest.mark.parametrize("prefix", ("  ", "  - "))
@pytest.mark.parametrize("tag", ("x", "y", "z", "5"))
def test_config_yaml_groups_share_tags(prefix, tag):
    """YAML: every group in one entry is given the same tags."""
    result, _ = ConfigBase.config_parse_yaml(
        f"groups:\n{prefix}a,b:\n"
        '      - "x, y": ignored\n        5: ignored\n      - z\n'
        f"urls:\n  - json://localhost:\n    - tag: '{tag}'\n"
    )
    assert len(result) == 1
    assert result[0].tags == {"a", "b", tag}


@pytest.mark.parametrize(
    "assigned, expected",
    (
        # Not quoted, so no tag was set
        ("0", {"0"}),
        ("[0]", {"0"}),
        ("[{0: ignored}]", {"0"}),
        # Quoted, so it is a tag named 0
        ("'0'", {"0", "a"}),
        ("['0']", {"0", "a"}),
        ("[{'0': ignored}]", {"0", "a"}),
    ),
)
def test_config_yaml_groups_zero(assigned, expected):
    """YAML: a bare 0 is not a tag, but a quoted one is."""
    result, _ = ConfigBase.config_parse_yaml(
        f"groups:\n  a: {assigned}\n"
        "urls:\n  - json://localhost:\n    - tag: '0'\n"
    )
    assert len(result) == 1
    assert result[0].tags == expected


@pytest.mark.parametrize(
    "template",
    (
        "{}={}\nt0=json://localhost",
        "groups:\n  ? {}\n  : {}\nurls:\n"
        "  - json://localhost:\n    - tag: t0\n",
    ),
)
def test_config_group_assignment_memory(template, caplog):
    """A short config can not assign its way through all of the memory."""
    # 2,000 groups that each list 2,000 tags is 4 million assignments
    content = template.format(
        ",".join(f"g{i}" for i in range(2000)),
        ",".join(f"t{i}" for i in range(2000)),
    )
    logging.disable(logging.NOTSET)
    tracemalloc.start()
    try:
        with caplog.at_level(logging.ERROR, logger="apprise"):
            assert ConfigBase.config_parse(content) == ([], [])
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
        logging.disable(logging.CRITICAL)

    # The limit is what refused it
    assert "Tag groups assign more than" in caplog.text

    # About 10MB normally; storing every assignment needs several hundred
    assert peak < 64 * 1024 * 1024


def test_config_group_cycles():
    """Every group in a loop reaches every service in that loop."""
    # A ring of groups; each includes the next and has its own service
    names = ["red", "blue", "green", "gold", "pink", "gray"]
    lines = [
        f"{name}=t{i},{names[(i + 1) % len(names)]}"
        for i, name in enumerate(names)
    ]
    lines += [f"t{i}=json://localhost/{i}" for i in range(len(names))]

    result, _ = ConfigBase.config_parse_text("\n".join(lines))
    assert len(result) == len(names)
    for service in result:
        assert set(names) <= service.tags

    # A group outside the loop that includes it reaches all of it too, while
    # the loop does not reach back out to it
    result, _ = ConfigBase.config_parse_text(
        "\n".join(lines) + "\nall=red\nlone=t9\nt9=json://localhost/9"
    )
    for service in result:
        if service.url(privacy=True).startswith("json://localhost/9"):
            assert service.tags == {"t9", "lone"}
        else:
            assert {"all", *names} <= service.tags


@pytest.mark.parametrize(
    "setting, expected",
    [
        ("to: 15555550100", ["15555550100"]),
        ("targets: 15555550100", ["15555550100"]),
        ("to: [15555550100, '15555550101']", ["15555550100", "15555550101"]),
        (
            "targets: [15555550100, '15555550101']",
            ["15555550100", "15555550101"],
        ),
    ],
)
@pytest.mark.parametrize(
    "layout",
    [
        "urls:\n  - {url}:\n      - {setting}\n",
        "urls:\n  - {url}:\n      {setting}\n",
        "urls:\n  - {url}:\n    {setting}\n",
    ],
)
@pytest.mark.parametrize(
    "url", ["d7sms://token@", "tgram://123456789:abcdefg_hijklmnop/"]
)
def test_config_yaml_unquoted_numbers(url, layout, setting, expected):
    """YAML: phone numbers and chat ids work without quotes."""
    services, _ = ConfigBase.config_parse_yaml(
        layout.format(url=url, setting=setting)
    )
    assert len(services) == 1

    # Every recipient is exactly what was written; Telegram pairs each one
    # with an optional topic
    targets = [
        str(target[0] if isinstance(target, tuple) else target)
        for target in services[0].targets
    ]
    assert targets == expected


@pytest.mark.parametrize(
    "settings",
    [
        "to: 15555550100\n      targets: *shared",
        "targets: *shared\n      to: 15555550100",
    ],
)
def test_config_yaml_shared_recipients(settings):
    """YAML: adding a recipient never changes a list other services use."""
    services, _ = ConfigBase.config_parse_yaml(
        "urls:\n"
        "  - d7sms://token@:\n      targets: &shared [15555550101]\n"
        f"  - d7sms://token@:\n      {settings}\n"
        "  - d7sms://token@:\n      targets: *shared\n"
    )
    assert [sorted(service.targets) for service in services] == [
        ["15555550101"],
        ["15555550100", "15555550101"],
        ["15555550101"],
    ]


def test_config_yaml_shared_headers():
    """YAML: adding a header never changes headers other services use."""
    services, _ = ConfigBase.config_parse_yaml(
        "urls:\n"
        "  - json://localhost:\n      headers: &shared {X-One: a}\n"
        "  - json://localhost:\n      headers: *shared\n      +X-Two: b\n"
        "  - json://localhost:\n      headers: *shared\n"
    )
    assert [service.headers for service in services] == [
        {"X-One": "a"},
        {"X-One": "a", "X-Two": "b"},
        {"X-One": "a"},
    ]


def test_config_yaml_leading_zero():
    """YAML: a phone number starting with a zero is not changed."""
    services, _ = ConfigBase.config_parse_yaml(
        "urls:\n  - d7sms://token@:\n      to: [015555550100, 15555550101]\n"
    )
    assert services[0].targets == ["015555550100", "15555550101"]


def test_config_yaml_unquoted_recipients():
    """YAML: a recipient is the same with or without quotes."""
    for target in ("0654", "00654", "0", "007", "+0654", "1_000", "0x1F"):
        services, _ = ConfigBase.config_parse_yaml(
            f"urls:\n  - ntfy://localhost:\n      to: {target}\n"
            f"  - ntfy://localhost:\n      to: '{target}'\n"
        )
        assert services[0].topics == services[1].topics


def test_config_yaml_telegram_topic():
    """YAML: a Telegram chat and topic do not need quotes."""
    services, _ = ConfigBase.config_parse_yaml(
        "urls:\n  - tgram://123456789:abcdefg_hijklmnop/:\n"
        "      to: [123:45, '124:45', -1001234:45, 15:75, 0654]\n"
    )
    # Each target is a chat and its topic
    assert set(services[0].targets) == {
        (123, 45),
        (124, 45),
        (-1001234, 45),
        (15, 75),
        (654, None),
    }


def test_config_yaml_numeric_settings():
    """YAML: a number is only kept as it was written where text is used."""
    services, _ = ConfigBase.config_parse_yaml(
        "urls:\n"
        "  - d7sms://token@:\n"
        "      to: 015555550100\n"
        "      from: 015555550101\n"
        "      retry: 00007\n"
        "      wait: 00010\n"
        "  - json://localhost:\n"
        "      user: 00123\n"
        "      password: 001234\n"
        "      +X-Id: 0012345\n"
    )
    # Recipients and other text
    assert services[0].targets == ["015555550100"]
    assert services[0].source == "015555550101"
    assert services[1].user == "00123"
    assert services[1].password == "001234"
    assert services[1].headers == {"X-Id": "0012345"}

    # Numbers are read the way YAML always has (as octal)
    assert services[0].retry == 7
    assert services[0].wait == 8


def test_config_custom_values_logged(caplog):
    """Custom values named like a secret are hidden; others are readable."""
    url = "json://localhost/?+X-Key=headerval&-page=getval&:token=postval"
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.TRACE, logger="apprise"):
            for config, parse in (
                (f"urls:\n  - {url}\n", ConfigBase.config_parse_yaml),
                (url, ConfigBase.config_parse_text),
            ):
                assert len(parse(config)[0]) == 1

    finally:
        logging.disable(logging.CRITICAL)

    assert "?+x-key=h...l&-page=getval&:token=p...l" in caplog.text
    for value in ("headerval", "postval"):
        assert value not in caplog.text


@pytest.mark.parametrize("secure", [True, False])
def test_config_yaml_numeric_payload_name(secure):
    """YAML: a payload entry can be named with a number."""
    services, _ = ConfigBase.config_parse_yaml(
        "urls:\n  - json://localhost:\n      payload: {123: ordinary}\n",
        asset=AppriseAsset(secure_logging=secure),
    )
    assert len(services) == 1
    assert ":123=ordinary" in services[0].url(privacy=True)


@pytest.mark.parametrize(
    "value",
    [
        "{token: abcd}",
        "[abcd]",
        "[{a: [abcd]}]",
        "!!set {abcd}",
        # This is abcd once decoded
        "!!binary YWJjZA==",
    ],
)
def test_config_yaml_nested_payload_hidden(value):
    """YAML: a payload value that is not simple is hidden as a whole."""
    services, _ = ConfigBase.config_parse_yaml(
        "urls:\n  - json://localhost:\n"
        f"      payload: {{context: {value}, count: 5, mode: fast,"
        " day: 2026-01-02}\n"
    )
    private = services[0].url(privacy=True)
    assert "abcd" not in private
    assert services[0].url_fields(privacy=True)["payload"] == {
        "context": "****",
        "count": "5",
        "mode": "fast",
        "day": "2026-01-02",
    }

    # Nothing is lost from the real URL
    assert "abcd" in services[0].url()


def test_config_yaml_numbers_to_text():
    """YAML: only whole numbers are turned into text."""
    assert numbers_to_text(42) == "42"
    assert numbers_to_text([42, ["a", 7]]) == ["42", ["a", "7"]]
    for value in (True, False, None, 1.5, "text"):
        assert numbers_to_text(value) is value


def test_config_yaml_repeated_text():
    """YAML: aliases can not repeat a long value thousands of times."""
    url = "d7sms://token@"
    for value in ("9" * 4000, f"'{'9' * 4000}'"):
        config = (
            f"urls:\n  - {url}:\n    - from: &a {value}\n"
            f"    - to: [{', '.join(['*a'] * 20000)}]\n"
        )
        assert ConfigBase.config_parse_yaml(config) == ([], [])

    # A long configuration without aliases still loads
    config = "urls:\n  - json://localhost\n"
    config += f"  - json://localhost/?+note={'x' * 1100000}\n"
    services, _ = ConfigBase.config_parse_yaml(config)
    assert len(services) == 2


@pytest.mark.parametrize("name", ["to", "from", "unknown"])
def test_config_yaml_oversized_number(name):
    """YAML: a number too large to become text is refused."""
    config = f"urls:\n  - d7sms://token@:\n    {name}: 0x{'f' * 5000}\n"
    assert ConfigBase.config_parse_yaml(config) == ([], [])


@pytest.mark.parametrize(
    "header, entry",
    [
        # Global tags are copied to every service
        ("tag: ['{shared}']\nurls:\n", "  - json://localhost\n"),
        # Settings beside a URL are copied to every entry below it
        (
            "urls:\n  - to: ['{shared}']\n    d7sms://token@:\n",
            "      - batch: no\n",
        ),
        # So is the URL itself; a long one is written as a "? key"
        (
            "urls:\n  - ? json://localhost/{shared}\n    :\n",
            "      - tag: a\n",
        ),
    ],
)
def test_config_yaml_shared_text(header, entry):
    """YAML: services can not share an excessive amount of text."""
    shared = ",".join(f"1555{i:07}" for i in range(4000))

    # A few services may share a long list
    config = header.format(shared=shared) + entry * 3
    services, _ = ConfigBase.config_parse_yaml(config)
    assert len(services) == 3

    # Thousands of them can not
    config = header.format(shared=shared) + entry * 3000
    assert ConfigBase.config_parse_yaml(config) == ([], [])

    # The limit is applied before any service is prepared
    with mock.patch.object(ConfigBase, "_special_token_handler") as handler:
        assert ConfigBase.config_parse_yaml(config) == ([], [])
    assert handler.call_count == 0

    # Many services sharing a little is fine
    config = header.format(shared="15555550100") + entry * 1000
    services, _ = ConfigBase.config_parse_yaml(config)
    assert len(services) == 1000


@pytest.mark.parametrize(
    "layout",
    [
        # Settings directly below the URL
        "  - json://localhost: &shared\n      schema: a\n      user: b\n",
        # A list of settings below the URL
        "  - json://localhost:\n"
        "    - &shared\n      schema: a\n      user: b\n",
    ],
)
def test_config_yaml_shared_schema(layout):
    """YAML: a schema setting is only ignored where it does not belong."""
    services, _ = ConfigBase.config_parse_yaml(
        f"urls:\n{layout}  - json://localhost:\n      headers: *shared\n"
    )
    assert len(services) == 2
    assert services[0].user == "b"

    # The second service still has everything that was shared with it
    assert services[1].headers == {"schema": "a", "user": "b"}


def test_config_yaml_skipped_children():
    """YAML: nothing is copied for children that are not settings."""

    class Parsed(dict):
        """A parsed URL that counts how often it is copied."""

        copies = 0

        def copy(self):
            self.copies += 1
            return dict(self)

    parsed = Parsed(schema="json", host="localhost")
    config = (
        "urls:\n  - user: a\n    json://localhost:\n"
        "      - ~\n      - 5\n      - text\n      - [a]\n      - tag: b\n"
    )
    with mock.patch("apprise.plugins.url_to_dict", return_value=parsed):
        services, _ = ConfigBase.config_parse_yaml(config)

    # Only the last child is a service, so there was only one copy
    assert parsed.copies == 1
    assert len(services) == 1
    assert services[0].user == "a"
    assert services[0].tags == {"b"}


@pytest.mark.parametrize("entry", ["~", "5", "1.5", "yes", "text", "[a]"])
def test_config_yaml_skipped_entries(entry):
    """YAML: entries that are not services do not count to the limit."""
    config = f"tag: abcd\nurls:\n  - {entry}\n  - json://localhost\n"

    # There is only room for the tags of one service
    with mock.patch("apprise.config.base.YAML_SHARED_TEXT_MAX", 4):
        services, _ = ConfigBase.config_parse_yaml(config)
        assert len(services) == 1

        # A second service is one too many
        config += "  - json://localhost\n"
        assert ConfigBase.config_parse_yaml(config) == ([], [])


def test_config_loaded_url_debug(caplog):
    """The URL of a loaded service is shown when debugging."""
    logging.disable(logging.NOTSET)
    try:
        for level, shown in ((logging.DEBUG, True), (logging.INFO, False)):
            for parse, config in (
                (ConfigBase.config_parse_text, "json://localhost"),
                (ConfigBase.config_parse_yaml, "urls:\n  - json://localhost"),
            ):
                caplog.clear()
                with caplog.at_level(level, logger="apprise"):
                    assert len(parse(config)[0]) == 1

                assert ("Loaded URL: json://localhost" in caplog.text) is shown

                # A service that can not build its URL is refused, whether
                # or not the URL would have been shown
                with (
                    caplog.at_level(level, logger="apprise"),
                    mock.patch(
                        "apprise.plugins.custom_json.NotifyJSON.url",
                        side_effect=TypeError,
                    ),
                ):
                    assert parse(config) == ([], [])

    finally:
        logging.disable(logging.CRITICAL)


@pytest.mark.skipif(
    not hasattr(sys, "set_int_max_str_digits"),
    reason="Requires a Python with an integer digit limit",
)
@pytest.mark.parametrize("name", ["to", "from", "unknown"])
def test_config_yaml_lowered_digit_limit(name):
    """YAML: Python's own limit on the digits of a number is respected."""
    config = f"urls:\n  - d7sms://token@:\n    {name}: 0x{'f' * 1000}\n"
    limit = sys.get_int_max_str_digits()
    try:
        # The lowest limit Python allows
        sys.set_int_max_str_digits(640)
        assert ConfigBase.config_parse_yaml(config) == ([], [])

        # No limit at all; ours still applies
        sys.set_int_max_str_digits(0)
        assert len(ConfigBase.config_parse_yaml(config)[0]) == 1
        config = config.replace("f" * 1000, "f" * 5000)
        assert ConfigBase.config_parse_yaml(config) == ([], [])

    finally:
        sys.set_int_max_str_digits(limit)


def test_config_yaml_nameless_settings():
    """YAML: shared settings are counted even when their names are not text."""
    config = "urls:\n  - json://localhost:\n" + "      - tag: a\n" * 2000
    config += "".join(f"    {i}.5: ''\n" for i in range(1, 2001))
    assert ConfigBase.config_parse_yaml(config) == ([], [])


@pytest.mark.parametrize("value", ["~", "''", "1.5", "[]"])
def test_config_yaml_shared_blanks(value):
    """YAML: sharing many values without any text is limited too."""
    values = ", ".join([value] * 2000)
    config = f"urls:\n  - to: [{values}]\n    d7sms://token@:\n"
    config += "      - tag: a\n" * 2000
    assert ConfigBase.config_parse_yaml(config) == ([], [])


def test_config_yaml_without_url():
    """YAML: settings with no URL are skipped; the rest still loads."""
    services, _ = ConfigBase.config_parse_yaml(
        "urls:\n  - ~: [{a: 1}, {b: 2}]\n  - json://localhost\n"
    )
    assert len(services) == 1


def test_config_yaml_number_overflow():
    """YAML: a number too large for a decimal is refused."""
    config = f"urls:\n  - json://localhost:\n      to: 1{':1' * 400}:1.5\n"
    assert ConfigBase.config_parse_yaml(config) == ([], [])


@pytest.mark.parametrize(
    "config, expected",
    [
        ("version: {url}", "Invalid Apprise YAML version"),
        ("asset:\n  {url}: 1", "Invalid asset key"),
        ("asset:\n  {url}_: 1", "Ignored asset key"),
        ("version: [{url}]", "Invalid Apprise YAML version"),
        ("groups:\n  - {url}", "No assignment for group"),
        ("groups:\n  - [{url}]", "No assignment for group"),
        ("urls:\n  - json//user:hunter2@localhost", "Invalid URL, entry #1"),
        ("urls:\n  - json://localhost:\n    {url}: 1", "unpacked as:"),
        ("urls:\n  - json://localhost:\n      {url}: 1", "unpacked as:"),
        (
            "urls:\n  - json://localhost:\n      ' {url}': 1",
            "Ignoring invalid token (json://",
        ),
        ("urls:\n  - json://localhost:\n      ab {url}: 1", "unpacked as:"),
    ],
)
def test_config_yaml_misplaced_url(caplog, config, expected):
    """YAML: a URL in the wrong place never shows its password."""
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.TRACE, logger="apprise"):
            ConfigBase.config_parse_yaml(
                config.format(url="json://user:hunter2@localhost/")
            )
        assert expected in caplog.text
        assert "hunter2" not in caplog.text

    finally:
        logging.disable(logging.CRITICAL)


@pytest.mark.parametrize(
    "key, name",
    [
        ("tz", "timezone"),
        ("lang", "language"),
        ("body_format", "body_format"),
    ],
)
@pytest.mark.parametrize(
    "value, shown",
    [
        ("Not/Real", "Not/Real"),
        ("[Not/Real]", "['Not/Real']"),
        ("5", "5"),
        ("''", ""),
    ],
)
def test_config_yaml_invalid_asset_value(caplog, key, name, value, shown):
    """YAML: a refused asset setting shows what was written."""
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.WARNING, logger="apprise"):
            services, _ = ConfigBase.config_parse_yaml(
                f"asset:\n  {key}: {value}\nurls:\n  - json://localhost\n"
            )

    finally:
        logging.disable(logging.CRITICAL)

    # The setting is ignored and the rest still loads
    assert len(services) == 1
    assert f'Ignored invalid {name} "{shown}"' in caplog.text


def test_config_yaml_private_logs(caplog):
    """YAML: passwords and recipients are left out of detailed logs."""
    logging.disable(logging.NOTSET)
    good = "urls:\n  - json://user:hunter2@localhost:\n      to: hunter3\n"
    bad = "urls:\n  - json://user:hunter2@localhost\n  bad: [hunter3\n  x"
    try:
        for config, expected in (
            (good, "URL #1, item #1 unpacked as:"),
            (bad, "YAML Exception: ParserError on line"),
        ):
            caplog.clear()
            with caplog.at_level(logging.TRACE, logger="apprise"):
                ConfigBase.config_parse_yaml(config)
            assert expected in caplog.text
            assert "hunter" not in caplog.text

        # Values are shown once secure logging is turned off
        caplog.clear()
        with caplog.at_level(logging.TRACE, logger="apprise"):
            ConfigBase.config_parse_yaml(
                good, asset=AppriseAsset(secure_logging=False)
            )
        assert 'password="hunter2"' in caplog.text

    finally:
        logging.disable(logging.CRITICAL)


def test_config_yaml_tag_and_tags_warning(caplog):
    """YAML: the tag and tags warning never shows a password."""
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.WARNING, logger="apprise"):
            services, _ = ConfigBase.config_parse_yaml(
                "urls:\n  - json://user:hunter2@localhost:\n"
                "      tag: a\n      tags: b\n"
            )
        assert len(services) == 1
        assert "URL #1: json:// contains both 'tag' and 'tags'" in caplog.text
        assert "hunter2" not in caplog.text

    finally:
        logging.disable(logging.CRITICAL)


def test_config_yaml_asset_numeric_key():
    """YAML: an asset setting named with a number is ignored."""
    services, _ = ConfigBase.config_parse_yaml(
        "asset:\n  1: a\n  app_id: Test\nurls:\n  - json://localhost\n"
    )
    assert len(services) == 1
    assert services[0].app_id == "Test"


def test_config_text_invalid_line(caplog):
    """TEXT: a mistyped line is reported without showing its password."""
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.ERROR, logger="apprise"):
            assert ConfigBase.config_parse_text(
                "json://localhost\njunk json://user:hunter2@localhost"
            ) == ([], [])
        assert "on line 2." in caplog.text
        assert "hunter2" not in caplog.text

    finally:
        logging.disable(logging.CRITICAL)


@pytest.mark.parametrize(
    "group, expected",
    (
        ("2:family=me", {"family": 2, "me": 0}),
        ("1:oncall, 2:team = me", {"oncall": 1, "team": 2, "me": 0}),
    ),
)
def test_config_base_priority_group_loads(group, expected):
    """A group keeps its priority when the format is detected."""
    result, _ = ConfigBase.config_parse(f"{group}\nme=json://localhost")
    assert len(result) == 1

    priorities = {str(tag): tag.priority for tag in result[0].tags}
    assert priorities == expected


@pytest.mark.parametrize(
    "entry",
    (
        "1: a=b",
        "1:a: b=c",
        "1:",
        "1:a=b: c",
        # TEXT only separates tags with spaces and tabs
        "tag: ops\u00a0team=json://localhost",
        "tag: ops\u00a0=json://localhost",
        "tag: ops\u00a0 =json://localhost",
    ),
)
def test_config_base_detect_yaml_key(entry):
    """A YAML key is not mistaken for a tag assignment."""
    content = f"{entry}\nurls:\n  - json://localhost\n"
    assert ConfigBase.detect_config_format(content) is ConfigFormat.YAML

    result, _ = ConfigBase.config_parse(content)
    assert len(result) == 1
