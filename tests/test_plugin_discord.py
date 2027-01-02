# BSD 2-Clause License
#
# Apprise - Push Notification Library.
# Copyright (c) 2027, Chris Caron <lead2gold@gmail.com>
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

from datetime import datetime, timedelta, timezone
from json import loads

# Disable logging for a cleaner testing output
import logging
import os
from random import choice
from string import ascii_uppercase as str_alpha, digits as str_num
import time
from unittest import mock

from helpers import AppriseURLTester
import pytest
import requests

from apprise import (
    Apprise,
    AppriseAsset,
    AppriseAttachment,
    NotifyFormat,
    NotifyType,
)
from apprise.common import OverflowMode
from apprise.exception import AppriseImproperlyConfigured
from apprise.plugins.discord import NotifyDiscord

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# Our Testing URLs
apprise_url_tests = (
    (
        "discord://",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # An invalid url
    (
        "discord://:@/",
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # No webhook_token specified
    (
        "discord://%s" % ("i" * 24),
        {
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # Provide both an webhook id and a webhook token
    (
        "discord://{}/{}".format("i" * 24, "t" * 64),
        {
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
        },
    ),
    # Provide a temporary username
    (
        "discord://l2g@{}/{}".format("i" * 24, "t" * 64),
        {
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
        },
    ),
    # test image= field
    (
        "discord://{}/{}?format=markdown&footer=Yes&image=Yes&ping=Joe".format(
            "i" * 24, "t" * 64
        ),
        {
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
            # don't include an image by default
            "include_image": False,
        },
    ),
    (
        "discord://{}/{}?format=markdown&footer=Yes&image=No&fields=no".format(
            "i" * 24, "t" * 64
        ),
        {
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
        },
    ),
    (
        "discord://jack@{}/{}?format=markdown&footer=Yes&image=Yes".format(
            "i" * 24, "t" * 64
        ),
        {
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
            "privacy_url": "discord://jack@i...i/t...t/",
        },
    ),
    (
        "https://discord.com/api/webhooks/{}/{}".format("0" * 10, "B" * 40),
        {
            # Native URL Support, support the provided discord URL from their
            # webpage.
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
        },
    ),
    (
        "https://discordapp.com/api/webhooks/{}/{}".format("0" * 10, "B" * 40),
        {
            # Legacy Native URL Support, support the older URL (to be
            # decomissioned on Nov 7th 2020)
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
        },
    ),
    (
        "https://discordapp.com/api/webhooks/{}/{}?footer=yes".format(
            "0" * 10, "B" * 40
        ),
        {
            # Native URL Support with arguments
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
            "privacy_url": "discord://0...0/B...B/",
        },
    ),
    (
        "https://discordapp.com/api/webhooks/{}/{}?footer=yes&botname=joe".format(
            "0" * 10, "B" * 40
        ),
        {
            # Native URL Support with arguments
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
            "privacy_url": "discord://joe@0...0/B...B/",
        },
    ),
    (
        "discord://{}/{}?format=markdown&avatar=No&footer=No".format(
            "i" * 24, "t" * 64
        ),
        {
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
        },
    ),
    (
        "discord://{}/{}?flags=1".format("i" * 24, "t" * 64),
        {
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
        },
    ),
    (
        "discord://{}/{}?flags=-1".format("i" * 24, "t" * 64),
        {
            # invalid flags specified (variation 1)
            "instance": AppriseImproperlyConfigured,
        },
    ),
    (
        "discord://{}/{}?flags=invalid".format("i" * 24, "t" * 64),
        {
            # invalid flags specified (variation 2)
            "instance": AppriseImproperlyConfigured,
        },
    ),
    # different format support
    (
        "discord://{}/{}?format=markdown".format("i" * 24, "t" * 64),
        {
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
        },
    ),
    # Thread ID
    (
        "discord://{}/{}?format=markdown&thread=abc123".format(
            "i" * 24, "t" * 64
        ),
        {
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
        },
    ),
    (
        "discord://{}/{}?format=text".format("i" * 24, "t" * 64),
        {
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
        },
    ),
    # Test with href (title link)
    (
        "discord://{}/{}?hmarkdown=true&ref=http://localhost".format(
            "i" * 24, "t" * 64
        ),
        {
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
        },
    ),
    # Test with url (title link) - Alias of href
    (
        "discord://{}/{}?markdown=true&url=http://localhost".format(
            "i" * 24, "t" * 64
        ),
        {
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
        },
    ),
    # Test with avatar URL
    (
        "discord://{}/{}?avatar_url=http://localhost/test.jpg".format(
            "i" * 24, "t" * 64
        ),
        {
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
        },
    ),
    # Test without image set
    (
        "discord://{}/{}".format("i" * 24, "t" * 64),
        {
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
            # don't include an image by default
            "include_image": False,
        },
    ),
    # Test batch attachment mode enabled (default)
    (
        "discord://{}/{}?batch=yes".format("i" * 24, "t" * 64),
        {
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
        },
    ),
    # Test batch attachment mode disabled (legacy one-per-message)
    (
        "discord://{}/{}?batch=no".format("i" * 24, "t" * 64),
        {
            "instance": NotifyDiscord,
            "requests_response_code": requests.codes.no_content,
        },
    ),
    (
        "discord://{}/{}/".format("a" * 24, "b" * 64),
        {
            "instance": NotifyDiscord,
            # force a failure
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "discord://{}/{}/".format("a" * 24, "b" * 64),
        {
            "instance": NotifyDiscord,
            # throw a bizarre code forcing us to fail to look it up
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "discord://{}/{}/".format("a" * 24, "b" * 64),
        {
            "instance": NotifyDiscord,
            # Throws a series of i/o exceptions with this flag
            # is set and tests that we gracefully handle them
            "test_requests_exceptions": True,
        },
    ),
)


def test_plugin_discord_urls():
    """NotifyDiscord() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_discord_notifications(mock_post):
    """NotifyDiscord() Notifications/Ping Support."""

    # Initialize some generic (but valid) tokens
    webhook_id = "A" * 24
    webhook_token = "B" * 64

    # Prepare Mock
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    # Test our header parsing when not lead with a header
    body = """
    # Heading
    @everyone and @admin, wake and meet our new user <@123>; <@&456>"
    """

    results = NotifyDiscord.parse_url(
        f"discord://{webhook_id}/{webhook_token}/?format=markdown"
    )

    assert isinstance(results, dict)
    assert results["user"] is None
    assert results["webhook_id"] == webhook_id
    assert results["webhook_token"] == webhook_token
    assert results["password"] is None
    assert results["port"] is None
    assert results["host"] == webhook_id
    assert results["fullpath"] == f"/{webhook_token}/"
    assert results["path"] == f"/{webhook_token}/"
    assert results["query"] is None
    assert results["schema"] == "discord"
    assert results["url"] == f"discord://{webhook_id}/{webhook_token}/"

    instance = NotifyDiscord(**results)
    assert isinstance(instance, NotifyDiscord)

    # Direct send() bypasses notify(), so pass the URL-resolved format.
    response = instance.send(
        body=body, body_format=instance.resolve_format(None)
    )
    assert response is True
    assert mock_post.call_count == 1

    details = mock_post.call_args_list[0]
    assert (
        details[0][0]
        == f"https://discord.com/api/webhooks/{webhook_id}/{webhook_token}"
    )

    payload = loads(details[1]["data"])

    assert "allow_mentions" in payload
    assert "users" in payload["allow_mentions"]
    assert len(payload["allow_mentions"]["users"]) == 1
    assert "123" in payload["allow_mentions"]["users"]
    assert "roles" in payload["allow_mentions"]
    assert len(payload["allow_mentions"]["roles"]) == 1
    assert "456" in payload["allow_mentions"]["roles"]
    assert "parse" in payload["allow_mentions"]
    assert len(payload["allow_mentions"]["parse"]) == 2
    assert "everyone" in payload["allow_mentions"]["parse"]
    assert "admin" in payload["allow_mentions"]["parse"]

    # Reset our object
    mock_post.reset_mock()

    results = NotifyDiscord.parse_url(
        f"discord://{webhook_id}/{webhook_token}/?format=text"
    )

    assert isinstance(results, dict)
    assert results["user"] is None
    assert results["webhook_id"] == webhook_id
    assert results["webhook_token"] == webhook_token
    assert results["password"] is None
    assert results["port"] is None
    assert results["host"] == webhook_id
    assert results["fullpath"] == f"/{webhook_token}/"
    assert results["path"] == f"/{webhook_token}/"
    assert results["query"] is None
    assert results["schema"] == "discord"
    assert results["url"] == f"discord://{webhook_id}/{webhook_token}/"

    instance = NotifyDiscord(**results)
    assert isinstance(instance, NotifyDiscord)

    response = instance.send(body=body)
    assert response is True
    assert mock_post.call_count == 1

    details = mock_post.call_args_list[0]
    assert (
        details[0][0]
        == f"https://discord.com/api/webhooks/{webhook_id}/{webhook_token}"
    )

    payload = loads(details[1]["data"])

    # text mode does not ping unless ping is explicitly set to someone
    assert "allow_mentions" not in payload

    # Reset our object
    mock_post.reset_mock()

    # Test our header parsing when not lead with a header
    body = """ """

    results = NotifyDiscord.parse_url(
        # & -> %26 for role otherwise & separates our URL from further parsing
        f"discord://{webhook_id}/{webhook_token}/?ping=@joe,<@321>,<@%26654>"
    )

    assert isinstance(results, dict)
    assert results["user"] is None
    assert results["webhook_id"] == webhook_id
    assert results["webhook_token"] == webhook_token
    assert results["password"] is None
    assert results["port"] is None
    assert results["host"] == webhook_id
    assert results["fullpath"] == f"/{webhook_token}/"
    assert results["path"] == f"/{webhook_token}/"
    assert results["query"] is None
    assert results["schema"] == "discord"
    assert results["url"] == f"discord://{webhook_id}/{webhook_token}/"
    instance = NotifyDiscord(**results)
    assert isinstance(instance, NotifyDiscord)

    response = instance.send(body=body)
    assert response is True
    assert mock_post.call_count == 1

    details = mock_post.call_args_list[0]
    assert (
        details[0][0]
        == f"https://discord.com/api/webhooks/{webhook_id}/{webhook_token}"
    )

    payload = loads(details[1]["data"])

    assert "allow_mentions" in payload
    assert len(payload["allow_mentions"]["users"]) == 1
    assert "321" in payload["allow_mentions"]["users"]
    assert "<@321>" in payload["content"]
    assert len(payload["allow_mentions"]["roles"]) == 1
    assert "654" in payload["allow_mentions"]["roles"]
    assert "<@&654>" in payload["content"]
    assert len(payload["allow_mentions"]["parse"]) == 1
    assert "joe" in payload["allow_mentions"]["parse"]
    assert "@joe" in payload["content"]

    # Reset our object
    mock_post.reset_mock()

    # Test our body in text mode, with ping=set
    body = """
    # Heading
    @everyone and @admin, wake and meet our new user <@123>; <@&456>"
    """

    results = NotifyDiscord.parse_url(
        # & -> %26 for role otherwise & separates our URL from further parsing
        f"discord://{webhook_id}/{webhook_token}/?ping=@joe,<@321>,<@%26654>"
        "&format=text"
    )

    assert isinstance(results, dict)
    assert results["user"] is None
    assert results["webhook_id"] == webhook_id
    assert results["webhook_token"] == webhook_token
    assert results["password"] is None
    assert results["port"] is None
    assert results["host"] == webhook_id
    assert results["fullpath"] == f"/{webhook_token}/"
    assert results["path"] == f"/{webhook_token}/"
    assert results["query"] is None
    assert results["schema"] == "discord"
    assert results["url"] == f"discord://{webhook_id}/{webhook_token}/"

    instance = NotifyDiscord(**results)
    assert isinstance(instance, NotifyDiscord)

    response = instance.send(body=body)
    assert response is True
    assert mock_post.call_count == 1

    details = mock_post.call_args_list[0]
    assert (
        details[0][0]
        == f"https://discord.com/api/webhooks/{webhook_id}/{webhook_token}"
    )

    payload = loads(details[1]["data"])

    # Payload only includes elements on ping= line with text mode
    assert "allow_mentions" in payload
    assert "users" in payload["allow_mentions"]
    assert len(payload["allow_mentions"]["users"]) == 1
    assert "321" in payload["allow_mentions"]["users"]
    assert "roles" in payload["allow_mentions"]
    assert len(payload["allow_mentions"]["roles"]) == 1
    assert "654" in payload["allow_mentions"]["roles"]
    assert "parse" in payload["allow_mentions"]
    assert len(payload["allow_mentions"]["parse"]) == 1
    assert "joe" in payload["allow_mentions"]["parse"]


@mock.patch("requests.post")
@mock.patch("time.sleep")
def test_plugin_discord_general(mock_sleep, mock_post):
    """NotifyDiscord() General Checks."""

    # Prevent throttling
    mock_sleep.return_value = True

    # Turn off clock skew for local testing
    NotifyDiscord.clock_skew = timedelta(seconds=0)

    # Epoch time:
    epoch = datetime.fromtimestamp(0, timezone.utc)

    # Initialize some generic (but valid) tokens
    webhook_id = "A" * 24
    webhook_token = "B" * 64

    # Prepare Mock
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok
    mock_post.return_value.content = ""
    mock_post.return_value.headers = {
        "X-RateLimit-Reset": (
            (datetime.now(timezone.utc) - epoch).total_seconds()
        ),
        "X-RateLimit-Remaining": 1,
    }

    # Invalid webhook id
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyDiscord(webhook_id=None, webhook_token=webhook_token)
    # Invalid webhook id (whitespace)
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyDiscord(webhook_id="  ", webhook_token=webhook_token)

    # Invalid webhook token
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyDiscord(webhook_id=webhook_id, webhook_token=None)
    # Invalid webhook token (whitespace)
    with pytest.raises(AppriseImproperlyConfigured):
        NotifyDiscord(webhook_id=webhook_id, webhook_token="   ")

    obj = NotifyDiscord(
        webhook_id=webhook_id,
        webhook_token=webhook_token,
        footer=True,
        thumbnail=False,
    )
    assert obj.ratelimit_remaining == 1

    # Test that we get a string response
    assert isinstance(obj.url(), str) is True

    # This call includes an image with it's payload:
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # Force a case where there are no more remaining posts allowed
    mock_post.return_value.headers = {
        "X-RateLimit-Reset": (
            (datetime.now(timezone.utc) - epoch).total_seconds()
        ),
        "X-RateLimit-Remaining": 0,
    }

    # This call includes an image with it's payload:
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # behind the scenes, it should cause us to update our rate limit
    assert obj.send(body="test") is True
    assert obj.ratelimit_remaining == 0

    # This should cause us to block
    mock_post.return_value.headers = {
        "X-RateLimit-Reset": (
            (datetime.now(timezone.utc) - epoch).total_seconds()
        ),
        "X-RateLimit-Remaining": 10,
    }
    assert obj.send(body="test") is True
    assert obj.ratelimit_remaining == 10

    # Reset our variable back to 1
    mock_post.return_value.headers = {
        "X-RateLimit-Reset": (
            (datetime.now(timezone.utc) - epoch).total_seconds()
        ),
        "X-RateLimit-Remaining": 1,
    }
    # Handle cases where our epoch time is wrong
    del mock_post.return_value.headers["X-RateLimit-Reset"]
    assert obj.send(body="test") is True

    # Return our object, but place it in the future forcing us to block
    mock_post.return_value.headers = {
        "X-RateLimit-Reset": (
            (datetime.now(timezone.utc) - epoch).total_seconds() + 1
        ),
        "X-RateLimit-Remaining": 0,
    }

    obj.ratelimit_remaining = 0
    assert obj.send(body="test") is True

    # Test 429 error response
    mock_post.return_value.status_code = requests.codes.too_many_requests

    # The below will attempt a second transmission and fail (because we didn't
    # set up a second post request to pass) :)
    assert obj.send(body="test") is False

    # Return our object, but place it in the future forcing us to block
    mock_post.return_value.status_code = requests.codes.ok
    mock_post.return_value.headers = {
        "X-RateLimit-Reset": (
            (datetime.now(timezone.utc) - epoch).total_seconds() - 1
        ),
        "X-RateLimit-Remaining": 0,
    }
    assert obj.send(body="test") is True

    # Return our limits to always work
    obj.ratelimit_remaining = 1

    # Return our headers to normal
    mock_post.return_value.headers = {
        "X-RateLimit-Reset": (
            (datetime.now(timezone.utc) - epoch).total_seconds()
        ),
        "X-RateLimit-Remaining": 1,
    }

    # This call includes an image with it's payload:
    assert (
        bool(
            obj.notify(body="body", title="title", notify_type=NotifyType.INFO)
        )
        is True
    )

    # Simple Markdown Single line of text
    test_markdown = "body"
    desc, results = obj.extract_markdown_sections(test_markdown)
    assert isinstance(results, list) is True
    assert len(results) == 0

    # Test our header parsing when not lead with a header
    test_markdown = """
    A section of text that has no header at the top.
    It also has a hash tag # <- in the middle of a
    string.

    ## Heading 1
    body

    # Heading 2

    more content
    on multi-lines
    """

    desc, results = obj.extract_markdown_sections(test_markdown)
    # we have a description
    assert isinstance(desc, str) is True
    assert desc.startswith("A section of text that has no header at the top.")
    assert desc.endswith("string.")

    assert isinstance(results, list) is True
    assert len(results) == 2
    assert results[0]["name"] == "Heading 1"
    assert results[0]["value"] == "```md\nbody\n```"
    assert results[1]["name"] == "Heading 2"
    assert (
        results[1]["value"] == "```md\nmore content\n    on multi-lines\n```"
    )

    # Test our header parsing
    test_markdown = (
        "## Heading one\nbody body\n\n"
        + "# Heading 2 ##\n\nTest\n\n"
        + "more content\n"
        + "even more content  \t\r\n\n\n"
        + "# Heading 3 ##\n\n\n"
        + "normal content\n"
        + "# heading 4\n"
        + "#### Heading 5"
    )

    desc, results = obj.extract_markdown_sections(test_markdown)
    assert isinstance(results, list) is True
    # No desc details filled out
    assert isinstance(desc, str) is True
    assert not desc

    # We should have 5 sections (since there are 5 headers identified above)
    assert len(results) == 5
    assert results[0]["name"] == "Heading one"
    assert results[0]["value"] == "```md\nbody body\n```"
    assert results[1]["name"] == "Heading 2"
    assert (
        results[1]["value"]
        == "```md\nTest\n\nmore content\neven more content\n```"
    )
    assert results[2]["name"] == "Heading 3"
    assert results[2]["value"] == "```md\nnormal content\n```"
    assert results[3]["name"] == "heading 4"
    assert results[3]["value"] == "```\n```"
    assert results[4]["name"] == "Heading 5"
    assert results[4]["value"] == "```\n```"

    # A section holding its own code block is not wrapped in another one,
    # since Discord would end the outer block at the inner ```
    fenced_md = '# Heading\nOutput:\n```python\nprint("hi")\n```\n'
    desc, results = obj.extract_markdown_sections(fenced_md)
    assert isinstance(results, list) is True
    assert len(results) == 1
    assert results[0]["name"] == "Heading"
    assert results[0]["value"] == 'Output:\n```python\nprint("hi")\n```'

    # Inline code cannot end a code block, so it is still wrapped
    inline_md = "# Heading\nRun `ls` or ``a`b``\n"
    desc, results = obj.extract_markdown_sections(inline_md)
    assert len(results) == 1
    assert results[0]["value"] == "```md\nRun `ls` or ``a`b``\n```"

    # Create an apprise instance
    a = Apprise()

    # Our processing is slightly different when we aren't using markdown
    # as we do not pre-parse content during our notifications
    assert (
        a.add(
            f"discord://{webhook_id}/{webhook_token}/"
            "?format=markdown&footer=Yes"
        )
        is True
    )

    # This call includes an image with it's payload:
    NotifyDiscord.discord_max_fields = 1

    assert (
        bool(
            a.notify(
                body=test_markdown,
                title="title",
                notify_type=NotifyType.INFO,
                body_format=NotifyFormat.TEXT,
            )
        )
        is True
    )

    # Throw an exception on the forth call to requests.post()
    # This allows to test our batch field processing
    response = mock.Mock()
    response.content = ""
    response.status_code = requests.codes.ok
    mock_post.return_value = response
    mock_post.side_effect = [
        response,
        response,
        response,
        requests.RequestException(),
    ]

    # Test our markdown
    obj = Apprise.instantiate(
        f"discord://{webhook_id}/{webhook_token}/?format=markdown"
    )
    assert isinstance(obj, NotifyDiscord)
    assert (
        bool(
            obj.notify(
                body=test_markdown, title="title", notify_type=NotifyType.INFO
            )
        )
        is False
    )
    mock_post.side_effect = None

    # Empty String
    desc, results = obj.extract_markdown_sections("")
    assert isinstance(results, list) is True
    assert len(results) == 0

    # No desc details filled out
    assert isinstance(desc, str) is True
    assert not desc

    # String without Heading
    test_markdown = (
        "Just a string without any header entries.\n" + "A second line"
    )
    desc, results = obj.extract_markdown_sections(test_markdown)
    assert isinstance(results, list) is True
    assert len(results) == 0

    # No desc details filled out
    assert isinstance(desc, str) is True
    assert (
        desc == "Just a string without any header entries.\n" + "A second line"
    )

    # Use our test markdown string during a notification
    assert (
        bool(
            obj.notify(
                body=test_markdown, title="title", notify_type=NotifyType.INFO
            )
        )
        is True
    )

    # Create an apprise instance
    a = Apprise()

    # Our processing is slightly different when we aren't using markdown
    # as we do not pre-parse content during our notifications
    assert (
        a.add(
            f"discord://{webhook_id}/{webhook_token}/"
            "?format=markdown&footer=Yes"
        )
        is True
    )

    # This call includes an image with it's payload:
    assert (
        bool(
            a.notify(
                body=test_markdown,
                title="title",
                notify_type=NotifyType.INFO,
                body_format=NotifyFormat.TEXT,
            )
        )
        is True
    )

    assert (
        bool(
            a.notify(
                body=test_markdown,
                title="title",
                notify_type=NotifyType.INFO,
                body_format=NotifyFormat.MARKDOWN,
            )
        )
        is True
    )

    # Toggle our logo availability
    a.asset.image_url_logo = None
    assert (
        bool(a.notify(body="body", title="title", notify_type=NotifyType.INFO))
        is True
    )

    # Create an apprise instance
    a = Apprise()

    # Reset our object
    mock_post.reset_mock()

    # Test our threading
    assert (
        a.add(f"discord://{webhook_id}/{webhook_token}/?thread=12345") is True
    )

    # This call includes an image with it's payload:
    assert bool(a.notify(body="test", title="title")) is True

    assert mock_post.call_count == 1
    response = mock_post.call_args_list[0][1]
    assert "params" in response
    assert response["params"].get("thread_id") == "12345"


@mock.patch("requests.post")
def test_plugin_discord_overflow(mock_post):
    """NotifyDiscord() Overflow Checks."""

    # Initialize some generic (but valid) tokens
    webhook_id = "A" * 24
    webhook_token = "B" * 64

    # Prepare Mock
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    # Some variables we use to control the data we work with
    body_len = 8000
    title_len = 1024

    # Number of characters per line
    row = 24

    # Create a large body and title with random data
    body = "".join(choice(str_alpha + str_num + " ") for _ in range(body_len))
    body = "\r\n".join([body[i : i + row] for i in range(0, len(body), row)])

    # Create our title using random data
    title = "".join(choice(str_alpha + str_num) for _ in range(title_len))

    results = NotifyDiscord.parse_url(
        f"discord://{webhook_id}/{webhook_token}/?overflow=split"
    )

    assert isinstance(results, dict)
    assert results["user"] is None
    assert results["webhook_id"] == webhook_id
    assert results["webhook_token"] == webhook_token
    assert results["password"] is None
    assert results["port"] is None
    assert results["host"] == webhook_id
    assert results["fullpath"] == f"/{webhook_token}/"
    assert results["path"] == f"/{webhook_token}/"
    assert results["query"] is None
    assert results["schema"] == "discord"
    assert results["url"] == f"discord://{webhook_id}/{webhook_token}/"

    instance = NotifyDiscord(**results)
    assert isinstance(instance, NotifyDiscord)

    results = instance._apply_overflow(
        body, title=title, overflow=OverflowMode.SPLIT
    )

    # Ensure we never exceed 2000 characters
    for entry in results:
        assert len(entry["title"]) <= instance.title_maxlen
        assert len(entry["title"]) + len(entry["body"]) <= instance.body_maxlen


@mock.patch("requests.post")
def test_plugin_discord_markdown_extra(mock_post):
    """NotifyDiscord() Markdown Extra Checks."""

    # Initialize some generic (but valid) tokens
    webhook_id = "A" * 24
    webhook_token = "B" * 64

    # Prepare Mock
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    # Reset our apprise object
    a = Apprise()

    # We want to further test our markdown support to accommodate bug rased on
    # 2022.10.25; see https://github.com/caronc/apprise/issues/717
    assert (
        a.add(
            f"discord://{webhook_id}/{webhook_token}/"
            "?format=markdown&footer=Yes"
        )
        is True
    )

    test_markdown = "[green-blue](https://google.com)"

    # This call includes an image with it's payload:
    assert (
        bool(
            a.notify(
                body=test_markdown,
                title="title",
                notify_type=NotifyType.INFO,
                body_format=NotifyFormat.TEXT,
            )
        )
        is True
    )

    assert (
        bool(a.notify(body="body", title="title", notify_type=NotifyType.INFO))
        is True
    )


@mock.patch("requests.post")
def test_plugin_discord_attachments(mock_post):
    """NotifyDiscord() Attachment Checks."""

    # Initialize some generic (but valid) tokens
    webhook_id = "C" * 24
    webhook_token = "D" * 64

    # Prepare a good response
    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = b""

    # Prepare a bad response
    bad_response = mock.Mock()
    bad_response.status_code = requests.codes.internal_server_error
    bad_response.content = b""

    # Prepare Mock return object
    mock_post.return_value = response

    # Test our markdown
    obj = Apprise.instantiate(
        f"discord://{webhook_id}/{webhook_token}/?format=markdown"
    )

    # attach our content
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))

    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is True
    )

    # Test our call count
    assert mock_post.call_count == 2
    assert (
        mock_post.call_args_list[0][0][0]
        == f"https://discord.com/api/webhooks/{webhook_id}/{webhook_token}"
    )
    assert (
        mock_post.call_args_list[1][0][0]
        == f"https://discord.com/api/webhooks/{webhook_id}/{webhook_token}"
    )

    # Reset our object
    mock_post.reset_mock()

    # Test notifications with mentions and attachments in it
    assert (
        bool(
            obj.notify(
                body="Say hello to <@1234>!",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is True
    )

    # Test our call count
    assert mock_post.call_count == 2
    assert (
        mock_post.call_args_list[0][0][0]
        == f"https://discord.com/api/webhooks/{webhook_id}/{webhook_token}"
    )
    assert (
        mock_post.call_args_list[1][0][0]
        == f"https://discord.com/api/webhooks/{webhook_id}/{webhook_token}"
    )

    # Reset our object
    mock_post.reset_mock()

    # An invalid attachment will cause a failure
    path = os.path.join(TEST_VAR_DIR, "/invalid/path/to/an/invalid/file.jpg")
    attach = AppriseAttachment(path)
    assert (
        bool(
            obj.notify(
                body="body",
                title="title",
                notify_type=NotifyType.INFO,
                attach=path,
            )
        )
        is False
    )

    # update our attachment to be valid
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))

    mock_post.return_value = None
    # Throw an exception on the first call to requests.post()
    for side_effect in (requests.RequestException(), OSError(), bad_response):
        mock_post.side_effect = [side_effect]

        # We'll fail now because of our error handling
        assert obj.send(body="test", attach=attach) is False

    # Throw an exception on the second call to requests.post()
    for side_effect in (requests.RequestException(), OSError(), bad_response):
        mock_post.side_effect = [response, side_effect]

        # We'll fail now because of our error handling
        assert obj.send(body="test", attach=attach) is False

    # handle a bad response
    bad_response = mock.Mock()
    bad_response.content = b""
    bad_response.headers = {}
    bad_response.status_code = requests.codes.internal_server_error
    mock_post.side_effect = [response, bad_response]

    # We'll fail now because of an internal exception
    assert obj.send(body="test", attach=attach) is False


@mock.patch("requests.post")
def test_plugin_discord_markdown_fields_batches_exactly(mock_post):
    webhook_id = "A" * 24
    webhook_token = "B" * 64

    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = ""
    response.headers = {}
    mock_post.return_value = response

    # Force tiny batches
    NotifyDiscord.discord_max_fields = 1

    body = "# H1\nv1\n# H2\nv2\n# H3\nv3\n"
    obj = Apprise.instantiate(
        f"discord://{webhook_id}/{webhook_token}/?format=markdown&fields=yes"
    )
    assert isinstance(obj, NotifyDiscord)

    # Direct send() bypasses notify(), so pass the URL-resolved format.
    assert obj.send(body=body, body_format=obj.resolve_format(None)) is True

    # H1, H2, H3 => 3 fields => 3 posts (since max_fields=1)
    assert mock_post.call_count == 3


@mock.patch("requests.post")
def test_plugin_discord_markdown_ping_is_additive(mock_post):
    webhook_id = "A" * 24
    webhook_token = "B" * 64

    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    body = "Body pings <@111> and <@&222> @everyone"
    results = NotifyDiscord.parse_url(
        f"discord://{webhook_id}/{webhook_token}/"
        "?format=markdown"
        "&ping=<@333>,<@%26444>,@joe"
    )
    obj = NotifyDiscord(**results)

    # Direct send() bypasses notify(), so pass the URL-resolved format.
    assert obj.send(body=body, body_format=obj.resolve_format(None)) is True
    assert mock_post.call_count == 1

    payload = loads(mock_post.call_args_list[0][1]["data"])

    assert "allow_mentions" in payload
    # union
    assert set(payload["allow_mentions"]["users"]) == {"111", "333"}
    assert set(payload["allow_mentions"]["roles"]) == {"222", "444"}
    assert set(payload["allow_mentions"]["parse"]) == {"everyone", "joe"}
    assert payload["content"].startswith("👉 ")


@mock.patch("requests.post")
def test_plugin_discord_html_ping_is_exclusive(mock_post):
    webhook_id = "A" * 24
    webhook_token = "B" * 64

    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    body = "Body includes <@111> <@&222> @everyone but must be ignored"
    results = NotifyDiscord.parse_url(
        f"discord://{webhook_id}/{webhook_token}/"
        "?format=html"
        "&ping=<@333>,<@%26444>,@joe"
    )
    obj = NotifyDiscord(**results)

    assert obj.send(body=body) is True
    payload = loads(mock_post.call_args_list[0][1]["data"])

    assert set(payload["allow_mentions"]["users"]) == {"333"}
    assert set(payload["allow_mentions"]["roles"]) == {"444"}
    assert set(payload["allow_mentions"]["parse"]) == {"joe"}


@mock.patch("requests.post")
def test_plugin_discord_markdown_no_mentions_has_no_allow_mentions(mock_post):
    webhook_id = "A" * 24
    webhook_token = "B" * 64

    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    results = NotifyDiscord.parse_url(
        f"discord://{webhook_id}/{webhook_token}/?format=markdown"
    )
    obj = NotifyDiscord(**results)

    # Direct send() bypasses notify(), so pass the URL-resolved format.
    assert (
        obj.send(body="Hello world", body_format=obj.resolve_format(None))
        is True
    )
    payload = loads(mock_post.call_args_list[0][1]["data"])

    assert "allow_mentions" not in payload
    assert "content" not in payload


@pytest.mark.parametrize("fmt", ["text", "markdown"])
@pytest.mark.parametrize(
    ("ping", "expected"),
    [
        ("", {"parse": [], "users": [], "roles": []}),
        ("@joe", {"parse": [], "users": [], "roles": []}),
        ("@here", {"parse": ["everyone"], "users": [], "roles": []}),
        (
            "@everyone,<@333>,<@%26444>",
            {"parse": ["everyone"], "users": ["333"], "roles": ["444"]},
        ),
    ],
)
@mock.patch("requests.post")
def test_plugin_discord_parse_off(mock_post, ping, expected, fmt):
    """Only those listed in ping= are pinged when parse=no."""
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    obj = Apprise.instantiate(
        f"discord://{'A' * 24}/{'B' * 64}/?parse=no&format={fmt}&ping={ping}"
    )

    # The option survives a round trip
    assert "parse=no" in obj.url()
    obj = Apprise.instantiate(obj.url())
    assert obj.parse is False

    assert obj.notify(body="@everyone <@111>") is True
    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["allowed_mentions"] == expected
    assert "allow_mentions" not in payload

    # An embed never copies the mentions of the message to the ping line
    if fmt == "markdown":
        assert "<@111>" not in payload.get("content", "")


@pytest.mark.parametrize("fmt", ["text", "markdown"])
@mock.patch("requests.post")
def test_plugin_discord_parse_default(mock_post, fmt):
    """Discord is left to ping every mention unless parse=no."""
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    obj = Apprise.instantiate(
        f"discord://{'A' * 24}/{'B' * 64}/?format={fmt}&ping=<@333>"
    )
    assert obj.parse is True
    assert "parse=yes" in obj.url()
    assert NotifyDiscord("A" * 24, "B" * 64, parse="no").parse is False

    assert obj.notify(body="@everyone <@111>") is True
    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert "allowed_mentions" not in payload
    for mention in ("@everyone", "<@111>", "<@333>"):
        assert mention in payload["content"]


@mock.patch("requests.post")
def test_plugin_discord_parse_template(mock_post, tmpdir):
    """A template follows parse=no unless it sets its own rules."""
    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok

    template = tmpdir.join("template.json")
    url = (
        f"discord://{'A' * 24}/{'B' * 64}/"
        f"?template={template!s}&ping=<@333>&parse="
    )

    # Sends a message and returns the mentions Discord may ping
    def allowed(parse):
        mock_post.reset_mock()
        assert Apprise.instantiate(url + parse).notify(body="@everyone")
        payload = loads(mock_post.call_args_list[0][1]["data"])
        return payload.get("allowed_mentions")

    template.write('{"content": "{{app_body}}"}')
    assert allowed("yes") is None
    assert allowed("no") == {"parse": [], "users": ["333"], "roles": []}

    # The rules of the template win
    template.write(
        '{"content": "{{app_body}}", "allowed_mentions": {"parse": ["roles"]}}'
    )
    assert allowed("no") == {"parse": ["roles"]}


@mock.patch("requests.post")
def test_plugin_discord_markdown_single_field_posts_once(mock_post):
    webhook_id = "A" * 24
    webhook_token = "B" * 64

    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = ""
    response.headers = {}
    mock_post.return_value = response

    NotifyDiscord.discord_max_fields = 10

    body = "# H1\nv1\n"
    obj = Apprise.instantiate(
        f"discord://{webhook_id}/{webhook_token}/?format=markdown&fields=yes"
    )
    assert obj.send(body=body) is True
    assert mock_post.call_count == 1


@mock.patch("requests.post")
def test_plugin_discord_attach_memory(mock_post):
    """Regression: AttachMemory must be sendable without OSError."""
    from apprise.attachment.memory import AttachMemory

    webhook_id = "C" * 24
    webhook_token = "D" * 64

    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = b""
    mock_post.return_value = response

    obj = Apprise.instantiate(f"discord://{webhook_id}/{webhook_token}/")

    mem = AttachMemory(
        content=b"<html><body><h1>Test</h1></body></html>",
        name="report.html",
        mimetype="text/html",
    )

    assert bool(obj.notify(body="Test", attach=mem)) is True
    assert mock_post.call_count >= 1


@mock.patch("requests.post")
def test_plugin_discord_html_to_markdown_format(mock_post):
    """NotifyDiscord(): HTML body is converted to Markdown."""

    webhook_id = "A" * 24
    webhook_token = "B" * 64

    mock_post.return_value = requests.Request()
    mock_post.return_value.status_code = requests.codes.ok
    mock_post.return_value.content = ""
    mock_post.return_value.headers = {}

    # Instantiate a Discord plugin in Markdown mode with fields
    # disabled so the body lands in embeds[0]["description"] directly
    obj = Apprise.instantiate(
        f"discord://{webhook_id}/{webhook_token}/?format=markdown&fields=no"
    )

    aobj = Apprise()
    aobj.add(obj)

    # Notify with an HTML body; the framework should convert it
    # to Markdown before dispatching to Discord
    assert (
        bool(
            aobj.notify(
                body="<b>hello</b> <i>world</i>",
                body_format=NotifyFormat.HTML,
            )
        )
        is True
    )
    assert mock_post.call_count == 1

    # The body must arrive in the embed description as Markdown,
    # not as stripped plain text
    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["embeds"][0]["description"] == "**hello** *world*"


@mock.patch("requests.post")
def test_plugin_discord_template_content(mock_post, tmpdir):
    """NotifyDiscord() template with 'content' field."""

    webhook_id = "A" * 24
    webhook_token = "B" * 64

    # Prepare a good mock response
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        content=b"",
        headers={},
    )

    # Write a minimal Discord webhook template to disk
    template = tmpdir.join("discord.json")
    template.write('{"content": "{{app_body}}"}')

    # Instantiate via URL with template path
    obj = Apprise.instantiate(
        "discord://{}/{}/".format(webhook_id, webhook_token)
        + "?template={}".format(str(template))
    )
    assert isinstance(obj, NotifyDiscord)

    # Verify the template was loaded
    assert obj.template

    # Notification must succeed
    assert (
        bool(
            obj.notify(
                body="hello", title="world", notify_type=NotifyType.INFO
            )
        )
        is True
    )
    assert mock_post.called is True

    # Verify the payload sent - content field contains the body
    posted = loads(mock_post.call_args_list[0][1]["data"])
    assert posted["content"] == "hello"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
@mock.patch("requests.post")
def test_plugin_discord_template_utf8(mock_post, encoding, tmpdir):
    """NotifyDiscord() reads a UTF-8 template whatever the locale encoding."""

    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        content=b"",
        headers={},
    )

    # Non-ASCII text, with and without a byte order mark
    template = tmpdir.join("discord.json")
    template.write_binary(
        '{"content": "Łukasz ✨ {{app_body}}"}'.encode(encoding)
    )

    obj = Apprise.instantiate(
        "discord://{}/{}/".format("A" * 24, "B" * 64)
        + "?template={}".format(str(template))
    )
    assert isinstance(obj, NotifyDiscord)
    assert (
        bool(
            obj.notify(
                body="hello", title="world", notify_type=NotifyType.INFO
            )
        )
        is True
    )

    posted = loads(mock_post.call_args_list[0][1]["data"])
    assert posted["content"] == "Łukasz ✨ hello"


@pytest.mark.parametrize("encoding", ["utf-8", "not-a-codec"])
@mock.patch("requests.post")
def test_plugin_discord_template_not_utf8(mock_post, encoding, tmpdir):
    """NotifyDiscord() fails cleanly on a template it cannot decode."""

    # Latin-1 bytes are not valid UTF-8, and an unknown codec
    # cannot read anything at all
    template = tmpdir.join("discord.json")
    template.write_binary('{"content": "café {{app_body}}"}'.encode("latin-1"))

    obj = Apprise.instantiate(
        "discord://{}/{}/".format("A" * 24, "B" * 64)
        + "?template={}".format(str(template)),
        asset=AppriseAsset(encoding=encoding),
    )
    assert isinstance(obj, NotifyDiscord)
    assert bool(obj.notify(body="hello", title="world")) is False

    # Nothing was sent
    assert mock_post.call_count == 0


@mock.patch("requests.post")
def test_plugin_discord_template_asset_encoding(mock_post, tmpdir):
    """NotifyDiscord() reads a template in the asset encoding."""
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok, content=b"", headers={}
    )

    # A Korean template saved in a legacy Windows code page
    template = tmpdir.join("discord.json")
    template.write_binary(
        ('{"content": "안녕하세요 {{app_body}}"}').encode("cp949")
    )

    obj = Apprise.instantiate(
        "discord://{}/{}/".format("A" * 24, "B" * 64)
        + "?template={}".format(str(template)),
        asset=AppriseAsset(encoding="cp949"),
    )
    assert isinstance(obj, NotifyDiscord)
    assert bool(obj.notify(body="hello", title="world")) is True

    posted = loads(mock_post.call_args_list[0][1]["data"])
    assert posted["content"] == "안녕하세요 hello"


@mock.patch("requests.post")
def test_plugin_discord_template_embeds(mock_post, tmpdir):
    """NotifyDiscord() template with 'embeds' field."""

    webhook_id = "A" * 24
    webhook_token = "B" * 64

    # Prepare a good mock response
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        content=b"",
        headers={},
    )

    # Write a template that uses the embeds structure
    template = tmpdir.join("embeds.json")
    template.write(
        '{"embeds": [{"title": "{{app_title}}", '
        '"description": "{{app_body}}"}]}'
    )

    # Instantiate via URL with template path
    obj = Apprise.instantiate(
        "discord://{}/{}/".format(webhook_id, webhook_token)
        + "?template={}".format(str(template))
    )
    assert isinstance(obj, NotifyDiscord)
    assert obj.template

    # Notification must succeed
    assert (
        bool(
            obj.notify(
                body="my body", title="my title", notify_type=NotifyType.INFO
            )
        )
        is True
    )
    assert mock_post.called is True

    # Verify the embed payload
    posted = loads(mock_post.call_args_list[0][1]["data"])
    assert "embeds" in posted
    assert posted["embeds"][0]["title"] == "my title"
    assert posted["embeds"][0]["description"] == "my body"


def test_plugin_discord_template_tokens(tmpdir):
    """NotifyDiscord() template tokens and URL round-trip."""

    webhook_id = "A" * 24
    webhook_token = "B" * 64

    # Write a minimal content template to disk
    template = tmpdir.join("discord.json")
    template.write('{"content": "{{app_body}}"}')

    # Instantiate with explicit tokens dict
    obj = NotifyDiscord(
        webhook_id=webhook_id,
        webhook_token=webhook_token,
        template=str(template),
        tokens={"mykey": "myval", "count": "42"},
    )
    assert obj.template
    assert obj.tokens["mykey"] == "myval"
    assert obj.tokens["count"] == "42"

    # Round-trip through url() and parse_url()
    url = obj.url()
    result = NotifyDiscord.parse_url(url)
    assert result is not None
    assert "mykey" in result["tokens"]
    assert result["tokens"]["mykey"] == "myval"

    obj2 = NotifyDiscord(**result)
    assert obj2.template
    assert obj2.tokens.get("mykey") == "myval"
    assert obj2.url_identifier == obj.url_identifier


def test_plugin_discord_template_token_invalid():
    """NotifyDiscord() rejects template tokens that are not a dictionary."""

    webhook_id = "A" * 24
    webhook_token = "B" * 64

    with pytest.raises(AppriseImproperlyConfigured):
        NotifyDiscord(
            webhook_id=webhook_id,
            webhook_token=webhook_token,
            tokens="not-a-dict",
        )


def test_plugin_discord_template_add_failure():
    """NotifyDiscord() rejects a template attachment it cannot add."""

    webhook_id = "A" * 24
    webhook_token = "B" * 64

    # Force add() to report failure so len(self.template) == 0
    with (
        mock.patch(
            "apprise.plugins.discord.AppriseAttachment.add",
            return_value=False,
        ),
        pytest.raises(AppriseImproperlyConfigured),
    ):
        NotifyDiscord(
            webhook_id=webhook_id,
            webhook_token=webhook_token,
            template="file:///some/template.json",
        )


@mock.patch("requests.post")
def test_plugin_discord_template_inaccessible(mock_post, tmpdir):
    """NotifyDiscord() inaccessible template fails gracefully."""

    webhook_id = "A" * 24
    webhook_token = "B" * 64

    # Prepare a mock response (should never be called)
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        content=b"",
        headers={},
    )

    # Create the template so that add() succeeds during init
    template = tmpdir.join("discord.json")
    template.write('{"content": "{{app_body}}"}')

    obj = Apprise.instantiate(
        "discord://{}/{}/".format(webhook_id, webhook_token)
        + "?template={}".format(str(template))
    )
    assert isinstance(obj, NotifyDiscord)

    # Remove the file so the template becomes inaccessible
    os.remove(str(template))

    # Notification must fail; no HTTP call should be made
    assert (
        bool(obj.notify(body="test", title="t", notify_type=NotifyType.INFO))
        is False
    )
    assert mock_post.called is False


@mock.patch("requests.post")
def test_plugin_discord_template_oserror(mock_post, tmpdir):
    """NotifyDiscord() OSError during template read fails gracefully."""

    webhook_id = "A" * 24
    webhook_token = "B" * 64

    # Prepare a mock response (should never be called)
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        content=b"",
        headers={},
    )

    # Write a file so the attachment resolves but open() will be mocked
    template = tmpdir.join("discord.json")
    template.write('{"content": "hello"}')

    obj = Apprise.instantiate(
        "discord://{}/{}/".format(webhook_id, webhook_token)
        + "?template={}".format(str(template))
    )
    assert isinstance(obj, NotifyDiscord)

    # Patch open() to raise OSError when the template is read
    with mock.patch("builtins.open", side_effect=OSError):
        assert (
            bool(
                obj.notify(body="test", title="t", notify_type=NotifyType.INFO)
            )
            is False
        )
    assert mock_post.called is False


@mock.patch("requests.post")
def test_plugin_discord_template_invalid_json(mock_post, tmpdir):
    """NotifyDiscord() invalid JSON template fails gracefully."""

    webhook_id = "A" * 24
    webhook_token = "B" * 64

    # Prepare a mock response (should never be called)
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        content=b"",
        headers={},
    )

    # Write a syntactically invalid JSON file
    template = tmpdir.join("bad.json")
    template.write("{ not valid json }")

    obj = Apprise.instantiate(
        "discord://{}/{}/".format(webhook_id, webhook_token)
        + "?template={}".format(str(template))
    )
    assert isinstance(obj, NotifyDiscord)

    # Notification must fail due to parse error
    assert (
        bool(obj.notify(body="test", title="t", notify_type=NotifyType.INFO))
        is False
    )
    assert mock_post.called is False


@mock.patch("requests.post")
def test_plugin_discord_template_not_dict(mock_post, tmpdir):
    """NotifyDiscord() template root must be a JSON object, not array."""

    webhook_id = "A" * 24
    webhook_token = "B" * 64

    # Prepare a mock response (should never be called)
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        content=b"",
        headers={},
    )

    # Write a JSON array instead of an object
    template = tmpdir.join("array.json")
    template.write('[{"content": "hello"}]')

    obj = Apprise.instantiate(
        "discord://{}/{}/".format(webhook_id, webhook_token)
        + "?template={}".format(str(template))
    )
    assert isinstance(obj, NotifyDiscord)

    # Notification must fail because the root is not a dict
    assert (
        bool(obj.notify(body="test", title="t", notify_type=NotifyType.INFO))
        is False
    )
    assert mock_post.called is False


@mock.patch("requests.post")
def test_plugin_discord_template_payload_validation(mock_post, tmpdir):
    """NotifyDiscord() template payload field validation cases."""

    webhook_id = "A" * 24
    webhook_token = "B" * 64

    # Prepare a mock response (should never be called during failures)
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        content=b"",
        headers={},
    )

    template = tmpdir.join("t.json")

    # Case 1: no content and no embeds
    template.write('{"username": "bot"}')
    obj = Apprise.instantiate(
        "discord://{}/{}/".format(webhook_id, webhook_token)
        + "?template={}".format(str(template))
    )
    assert isinstance(obj, NotifyDiscord)
    assert (
        bool(obj.notify(body="test", title="t", notify_type=NotifyType.INFO))
        is False
    )
    assert mock_post.called is False

    # Case 2: content is an empty string
    template.write('{"content": ""}')
    obj = Apprise.instantiate(
        "discord://{}/{}/".format(webhook_id, webhook_token)
        + "?template={}".format(str(template))
    )
    assert isinstance(obj, NotifyDiscord)
    assert (
        bool(obj.notify(body="test", title="t", notify_type=NotifyType.INFO))
        is False
    )

    # Case 3: embeds is an empty list
    template.write('{"embeds": []}')
    obj = Apprise.instantiate(
        "discord://{}/{}/".format(webhook_id, webhook_token)
        + "?template={}".format(str(template))
    )
    assert isinstance(obj, NotifyDiscord)
    assert (
        bool(obj.notify(body="test", title="t", notify_type=NotifyType.INFO))
        is False
    )
    assert mock_post.called is False


@mock.patch("requests.post")
def test_plugin_discord_template_bad_embeds(mock_post, tmpdir):
    """NotifyDiscord() template embeds containing non-dict entries fails."""

    webhook_id = "A" * 24
    webhook_token = "B" * 64

    # Prepare a mock response (should never be called)
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        content=b"",
        headers={},
    )

    # Write a template where embeds contains a non-dict entry
    template = tmpdir.join("bad_embeds.json")
    template.write('{"embeds": ["not-a-dict"]}')

    obj = Apprise.instantiate(
        "discord://{}/{}/".format(webhook_id, webhook_token)
        + "?template={}".format(str(template))
    )
    assert isinstance(obj, NotifyDiscord)

    # Notification must fail because the embed entry is not a dict
    assert (
        bool(obj.notify(body="test", title="t", notify_type=NotifyType.INFO))
        is False
    )
    assert mock_post.called is False


@mock.patch("requests.post")
def test_plugin_discord_template_send_failure(mock_post, tmpdir):
    """NotifyDiscord() HTTP failure in template mode."""

    webhook_id = "A" * 24
    webhook_token = "B" * 64

    # Write a valid template
    template = tmpdir.join("discord.json")
    template.write('{"content": "hello"}')

    obj = Apprise.instantiate(
        "discord://{}/{}/".format(webhook_id, webhook_token)
        + "?template={}".format(str(template))
    )
    assert isinstance(obj, NotifyDiscord)

    # Simulate an HTTP error response
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.internal_server_error,
        content=b"",
        headers={},
    )
    assert (
        bool(obj.notify(body="test", title="t", notify_type=NotifyType.INFO))
        is False
    )
    assert mock_post.called is True


@mock.patch("requests.post")
def test_plugin_discord_template_with_attachments(mock_post, tmpdir):
    """NotifyDiscord() template mode still sends attachments."""

    webhook_id = "C" * 24
    webhook_token = "D" * 64

    # Write a valid template
    template = tmpdir.join("discord.json")
    template.write('{"content": "{{app_body}}"}')

    obj = Apprise.instantiate(
        "discord://{}/{}/".format(webhook_id, webhook_token)
        + "?template={}".format(str(template))
    )
    assert isinstance(obj, NotifyDiscord)

    # Prepare a good mock response for both the template call and attachment
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        content=b"",
        headers={},
    )

    # Attach a test file
    attach = AppriseAttachment(os.path.join(TEST_VAR_DIR, "apprise-test.gif"))
    assert (
        bool(
            obj.notify(
                body="test",
                title="t",
                notify_type=NotifyType.INFO,
                attach=attach,
            )
        )
        is True
    )

    # Both the template message and the attachment should have been posted
    assert mock_post.call_count == 2


@mock.patch("requests.post")
def test_plugin_discord_attach_multi_batch(mock_post):
    """NotifyDiscord() multi-attachment batching."""

    webhook_id = "C" * 24
    webhook_token = "D" * 64

    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = b""
    response.headers = {}
    mock_post.return_value = response

    obj = Apprise.instantiate(
        f"discord://{webhook_id}/{webhook_token}/?format=markdown"
    )
    assert isinstance(obj, NotifyDiscord)
    assert obj.batch is True

    # Three test attachments
    gif = os.path.join(TEST_VAR_DIR, "apprise-test.gif")
    png = os.path.join(TEST_VAR_DIR, "apprise-test.png")
    jpg = os.path.join(TEST_VAR_DIR, "apprise-test.jpeg")
    attach = AppriseAttachment([gif, png, jpg])

    # Default batch mode: all 3 files go in one POST (plus 1 for the message)
    assert obj.send(body="test", attach=attach) is True
    assert mock_post.call_count == 2
    mock_post.reset_mock()

    # Reduce max per batch to 1: each file gets its own POST (4 calls total)
    obj.discord_max_attachments = 1
    assert obj.send(body="test", attach=attach) is True
    assert mock_post.call_count == 4
    mock_post.reset_mock()
    obj.discord_max_attachments = 10

    # Size-based split: force a tiny per-batch byte budget
    obj.discord_max_attach_bytes = 1
    assert obj.send(body="test", attach=attach) is True
    assert mock_post.call_count == 4
    mock_post.reset_mock()
    obj.discord_max_attach_bytes = 25 * 1024 * 1024

    # batch=False: reverts to legacy one-per-message regardless of max
    obj_no_batch = Apprise.instantiate(
        f"discord://{webhook_id}/{webhook_token}/?batch=no"
    )
    assert isinstance(obj_no_batch, NotifyDiscord)
    assert obj_no_batch.batch is False
    assert obj_no_batch.send(body="test", attach=attach) is True
    assert mock_post.call_count == 4
    mock_post.reset_mock()

    # URL round-trip preserves batch flag
    url_on = NotifyDiscord(
        webhook_id=webhook_id,
        webhook_token=webhook_token,
        batch=True,
    ).url()
    assert "batch=yes" in url_on
    url_off = NotifyDiscord(
        webhook_id=webhook_id,
        webhook_token=webhook_token,
        batch=False,
    ).url()
    assert "batch=no" in url_off
    parsed = NotifyDiscord.parse_url(url_off)
    assert parsed["batch"] is False

    # Guard 1: inaccessible file causes failure; body POST still goes out
    with mock.patch("os.path.isfile", return_value=False):
        assert obj.send(body="test", attach=attach) is False
    assert mock_post.call_count == 1
    mock_post.reset_mock()

    # Guard 2: OSError on open causes failure; body POST still goes out
    with mock.patch("builtins.open", side_effect=OSError()):
        assert obj.send(body="test", attach=attach) is False
    assert mock_post.call_count == 1
    mock_post.reset_mock()

    # HTTP error on the attachment batch POST; body POST succeeds
    bad_response = mock.Mock()
    bad_response.status_code = requests.codes.internal_server_error
    bad_response.content = b""
    bad_response.headers = {}
    mock_post.side_effect = [response, bad_response]
    assert obj.send(body="test", attach=attach) is False
    mock_post.side_effect = None
    mock_post.reset_mock()

    # RequestException on the attachment batch POST
    mock_post.side_effect = [response, requests.RequestException()]
    assert obj.send(body="test", attach=attach) is False
    mock_post.side_effect = None
    mock_post.reset_mock()

    # OSError raised by requests.post() during attachment send
    mock_post.side_effect = [response, OSError()]
    assert obj.send(body="test", attach=attach) is False
    mock_post.side_effect = None
    mock_post.reset_mock()

    # Partial batch failure: first batch (files 0+1) succeeds, second fails.
    # Set max=2 so 3 files split into [gif, png] and [jpg].
    obj.discord_max_attachments = 2
    mock_post.side_effect = [response, response, bad_response]
    assert obj.send(body="test", attach=attach) is False
    assert mock_post.call_count == 3
    mock_post.side_effect = None
    obj.discord_max_attachments = 10


def test_plugin_discord_botname_round_trip():
    """NotifyDiscord() bot names survive a URL round trip."""

    webhook_id = "A" * 24
    webhook_token = "B" * 64

    for botname in ("App 1", "a/b:c", "you&me"):
        obj = Apprise.instantiate(
            f"discord://{NotifyDiscord.quote(botname, safe='')}"
            f"@{webhook_id}/{webhook_token}/"
        )
        assert isinstance(obj, NotifyDiscord)
        assert obj.user == botname

        # Our generated URL can be loaded back with the bot name intact
        obj2 = Apprise.instantiate(obj.url())
        assert isinstance(obj2, NotifyDiscord)
        assert obj2.user == botname
        assert obj.url_identifier == obj2.url_identifier


def test_plugin_discord_emojis_round_trip():
    """NotifyDiscord() emojis= survives a URL round trip."""

    webhook_id = "A" * 24
    webhook_token = "B" * 64

    for value, expected in (("no", False), ("yes", True)):
        obj = Apprise.instantiate(
            f"discord://{webhook_id}/{webhook_token}/?emojis={value}"
        )
        assert isinstance(obj, NotifyDiscord)
        assert obj.interpret_emojis is expected

        # Our generated URL keeps the emojis= setting
        obj2 = Apprise.instantiate(obj.url())
        assert isinstance(obj2, NotifyDiscord)
        assert obj2.interpret_emojis is expected

    # Left unset, nothing is added to the URL
    obj = Apprise.instantiate(f"discord://{webhook_id}/{webhook_token}/")
    assert obj.interpret_emojis is None
    assert "emojis=" not in obj.url()

    # With emojis on by default, only emojis=no needs writing back
    asset = AppriseAsset(interpret_emojis=True)
    obj = Apprise.instantiate(
        f"discord://{webhook_id}/{webhook_token}/?emojis=yes", asset=asset
    )
    assert obj.interpret_emojis is True
    assert "emojis=" not in obj.url()

    obj = Apprise.instantiate(
        f"discord://{webhook_id}/{webhook_token}/?emojis=no", asset=asset
    )
    assert obj.interpret_emojis is False
    obj2 = Apprise.instantiate(obj.url(), asset=asset)
    assert obj2.interpret_emojis is False


@mock.patch("requests.post")
def test_plugin_discord_markdown_content(mock_post):
    """Markdown input uses embeds only when markdown was requested."""

    response = mock.Mock()
    response.content = ""
    response.status_code = requests.codes.ok
    response.headers = {}
    mock_post.return_value = response

    webhook_id = "A" * 24
    webhook_token = "B" * 64
    body = "## Summary\nAll **good** <@123>"

    # A plain URL posts markdown input as regular content, which Discord
    # renders as markdown on its own; no pings are pulled from the body
    aobj = Apprise()
    aobj.add(f"discord://{webhook_id}/{webhook_token}/")
    assert aobj.notify(
        title="Build", body=body, body_format=NotifyFormat.MARKDOWN
    )
    assert mock_post.call_count == 1
    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert "embeds" not in payload
    assert "allow_mentions" not in payload
    assert payload["content"] == f"Build\r\n{body}"

    # Asking for markdown (directly, or through ?url= or ?thread=)
    # switches over to embeds
    for extra in ("format=markdown", "url=https://a.ca", "thread=12345"):
        mock_post.reset_mock()
        aobj = Apprise()
        aobj.add(f"discord://{webhook_id}/{webhook_token}/?{extra}")
        assert aobj.notify(
            title="Build", body=body, body_format=NotifyFormat.MARKDOWN
        )
        assert mock_post.call_count == 1
        payload = loads(mock_post.call_args_list[0][1]["data"])
        assert payload["embeds"][0]["title"] == "Build"
        assert payload["embeds"][0]["fields"][0]["name"] == "Summary"
        assert payload["allow_mentions"]["users"] == ["123"]


@mock.patch("requests.post")
def test_plugin_discord_emoji_escape(mock_post):
    """Emoji names are escaped only when emoji support is turned off."""

    response = mock.Mock()
    response.content = ""
    response.status_code = requests.codes.ok
    response.headers = {}
    mock_post.return_value = response

    webhook_id = "A" * 24
    webhook_token = "B" * 64
    body = (
        "Peer 2001:db8:100::1 :smile: `00:ab:cd` <t:1700000000:R> "
        "<:party:123> https://[fe80::1:2]/ a\\:b:"
    )
    escaped = (
        "Peer 2001\\:db8\\:100::1 \\:smile: `00:ab:cd` <t:1700000000:R> "
        "<:party:123> https://[fe80::1:2]/ a\\:b:"
    )

    # Text and markdown content are both escaped, title included
    for fmt in (NotifyFormat.TEXT, NotifyFormat.MARKDOWN):
        mock_post.reset_mock()
        aobj = Apprise()
        aobj.add(f"discord://{webhook_id}/{webhook_token}/?emojis=no")
        assert aobj.notify(title="MAC 00:ab:cd:", body=body, body_format=fmt)
        payload = loads(mock_post.call_args_list[0][1]["data"])
        assert payload["content"] == f"MAC 00\\:ab\\:cd:\r\n{escaped}"

    # Embeds are escaped the same way
    mock_post.reset_mock()
    aobj = Apprise()
    aobj.add(
        f"discord://{webhook_id}/{webhook_token}/?format=markdown&emojis=no"
    )
    assert aobj.notify(
        title="MAC 00:ab:cd:", body=body, body_format=NotifyFormat.MARKDOWN
    )
    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["embeds"][0]["title"] == "MAC 00\\:ab\\:cd:"
    assert payload["embeds"][0]["description"] == escaped

    # Left unset, everything goes to Discord as it always has
    mock_post.reset_mock()
    aobj = Apprise()
    aobj.add(f"discord://{webhook_id}/{webhook_token}/")
    assert aobj.notify(
        title="MAC 00:ab:cd:", body=body, body_format=NotifyFormat.TEXT
    )
    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["content"] == f"MAC 00:ab:cd:\r\n{body}"

    # With emoji turned on, Apprise converts what it knows and leaves the
    # rest for Discord, as before
    mock_post.reset_mock()
    aobj = Apprise()
    aobj.add(f"discord://{webhook_id}/{webhook_token}/?emojis=yes")
    assert aobj.notify(
        body=":smile: :not_an_apprise_emoji:", body_format=NotifyFormat.TEXT
    )
    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["content"] == "😄 :not_an_apprise_emoji:"

    # Content with no declared format is relayed untouched
    mock_post.reset_mock()
    aobj = Apprise()
    aobj.add(f"discord://{webhook_id}/{webhook_token}/?emojis=no")
    assert aobj.notify(title="MAC 00:ab:cd:", body=body, body_format=None)
    payload = loads(mock_post.call_args_list[0][1]["data"])
    assert payload["content"] == f"MAC 00:ab:cd:\r\n{body}"

    # A message full of names still fits once its escapes are added
    mock_post.reset_mock()
    aobj = Apprise()
    aobj.add(
        f"discord://{webhook_id}/{webhook_token}/?overflow=split&emojis=no"
    )
    assert aobj.notify(body=":a" * 1500 + ":", body_format=NotifyFormat.TEXT)
    contents = [
        loads(c[1]["data"])["content"] for c in mock_post.call_args_list
    ]
    assert len(contents) > 1
    assert all(len(c) <= NotifyDiscord.body_maxlen for c in contents)
    assert "".join(contents).replace("\\:", ":") == ":a" * 1500 + ":"


@pytest.mark.parametrize(
    "text, expected",
    (
        # Addresses and times lose the emoji Discord would draw
        ("2001:db8:100::1", "2001\\:db8\\:100::1"),
        ("00:ab:cd:ef:12:34", "00\\:ab\\:cd\\:ef\\:12:34"),
        ("12:30:45", "12\\:30:45"),
        # Every name is escaped, including back to back ones
        (":smile:", "\\:smile:"),
        (":smile::smile:", "\\:smile:\\:smile:"),
        (":a:b:", "\\:a\\:b:"),
        ("ok:smile:ok", "ok\\:smile:ok"),
        (":+1: :-1:", "\\:+1: \\:-1:"),
        # Markdown around a name still works
        ("**:fire:**", "**\\:fire:**"),
        ("_:fire:_", "_\\:fire:_"),
        ("# Title :fire:", "# Title \\:fire:"),
        ("> quote :fire:", "> quote \\:fire:"),
        ("- item :fire:", "- item \\:fire:"),
        # Inline code is left alone
        ("`2001:db8:100::1`", "`2001:db8:100::1`"),
        ("``a:b:c``", "``a:b:c``"),
        ("x `:a:` :b: `:c:`", "x `:a:` \\:b: `:c:`"),
        # Code blocks are left alone, text after them is not
        ("```\n:smile:\n```", "```\n:smile:\n```"),
        (
            "```py\nx = {'a:b:': 1}\n```\n:c:",
            "```py\nx = {'a:b:': 1}\n```\n\\:c:",
        ),
        # An unclosed backtick is plain text
        ("`:smile:", "`\\:smile:"),
        # Discord tokens are left alone
        ("<:party:123>", "<:party:123>"),
        ("<a:wave:456>", "<a:wave:456>"),
        ("<t:1700000000:R>", "<t:1700000000:R>"),
        ("<@123> <@&456> <#789> </cmd:9>", "<@123> <@&456> <#789> </cmd:9>"),
        # A loose angle bracket does not hide what follows
        ("a < b :c: > d", "a < b \\:c: > d"),
        # Links are left alone
        ("https://[fe80::1:2]/x:y:", "https://[fe80::1:2]/x:y:"),
        ("HTTP://a.ca/:b:", "HTTP://a.ca/:b:"),
        ("http://host:8080/", "http://host:8080/"),
        ("<https://a.ca/:b:>", "<https://a.ca/:b:>"),
        ("[link](https://a.ca/:b:) :c:", "[link](https://a.ca/:b:) \\:c:"),
        # Existing escapes are not doubled
        ("\\:smile:", "\\:smile:"),
        ("\\\\:smile:", "\\\\\\:smile:"),
        # Colons that cannot open a name are left alone
        ("time: 5", "time: 5"),
        ("a::b", "a::b"),
        (":AB:", ":AB:"),
        (":", ":"),
        ("", ""),
    ),
)
def test_plugin_discord_emoji_escape_cases(text, expected):
    """Escaping changes only the colons Discord would draw as emoji."""
    obj = NotifyDiscord(webhook_id="A" * 24, webhook_token="B" * 64)

    # Unset leaves everything to Discord
    assert obj.dialect_convert(text) == text

    # Turned off escapes the names
    obj.interpret_emojis = False
    assert obj.dialect_convert(text) == expected

    # Turned on leaves the rest to Discord
    obj.interpret_emojis = True
    assert obj.dialect_convert(text) == text


@pytest.mark.parametrize(
    "prefix, piece, count",
    (
        ("", "`x", 100000),
        ("", "``x", 70000),
        ("``", "x", 200000),
        ("", "<a:b:", 40000),
        ("http://", ":a", 100000),
        ("", "a:", 100000),
        ("", ":", 200000),
        ("", "\\", 200000),
        ("", "`a:b\\:<", 30000),
    ),
)
def test_plugin_discord_emoji_escape_speed(prefix, piece, count):
    """Hostile input is escaped quickly, without slowing to a crawl."""
    obj = NotifyDiscord(
        webhook_id="A" * 24, webhook_token="B" * 64, emojis=False
    )

    # Build the text here so the test name stays short.  Windows limits
    # the length of the name pytest stores while a test runs.
    text = prefix + piece * count

    # Each of these takes well under 0.1s.  A pattern that rereads the
    # text over and over would take minutes, so this limit is generous
    # for busy build servers while still catching that.
    start = time.perf_counter()
    obj.dialect_convert(text)
    assert time.perf_counter() - start < 2.0


def test_plugin_discord_long_fields():
    """Long markdown sections are split to fit embed field limits."""

    # A section made of many short lines breaks on line boundaries
    lines = "\n".join(f"line {i:04d} of output" for i in range(200))
    desc, fields = NotifyDiscord.extract_markdown_sections("## Log\n" + lines)
    assert desc == ""
    assert len(fields) > 1
    for field in fields:
        assert field["name"] == "Log"
        assert len(field["value"]) <= NotifyDiscord.discord_field_value_maxlen
        assert field["value"].startswith("```md\n")
        assert field["value"].endswith("\n```")

    # Nothing is lost or reordered when the pieces are put back together
    assert "\n".join(f["value"][6:-4] for f in fields) == lines

    # A single line longer than a field is hard-split, and a very long
    # heading is trimmed to the field name limit
    desc, fields = NotifyDiscord.extract_markdown_sections(
        "# " + "n" * 300 + "\n" + "x" * 2500
    )
    assert len(fields) == 3
    assert fields[0]["name"] == "n" * NotifyDiscord.discord_field_name_maxlen
    assert all(
        len(f["value"]) <= NotifyDiscord.discord_field_value_maxlen
        for f in fields
    )
    assert "".join(f["value"][6:-4] for f in fields) == "x" * 2500


@mock.patch("requests.post")
def test_plugin_discord_retry_skips_sent(mock_post, tmpdir):
    """A retry only re-posts the pieces that did not arrive."""

    good = mock.Mock()
    good.content = ""
    good.status_code = requests.codes.ok
    good.headers = {}

    bad = mock.Mock()
    bad.content = ""
    bad.status_code = requests.codes.internal_server_error
    bad.headers = {}

    def answer(*args, **kwargs):
        # Messages arrive, attachment uploads always fail
        return bad if kwargs.get("files") else good

    mock_post.side_effect = answer

    webhook_id = "A" * 24
    webhook_token = "B" * 64

    aobj = Apprise()
    aobj.add(f"discord://{webhook_id}/{webhook_token}/?retry=2&wait=0")
    assert not aobj.notify(
        body="hello",
        attach=os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
    )

    # The message is posted once; the upload is tried on every attempt
    texts = [c for c in mock_post.call_args_list if not c[1].get("files")]
    uploads = [c for c in mock_post.call_args_list if c[1].get("files")]
    assert len(texts) == 1
    assert len(uploads) == 3

    # Extra messages of embed fields are tracked one by one too
    mock_post.reset_mock()
    calls = []

    def fields_answer(*args, **kwargs):
        # The third message (the second message of extra fields) fails
        calls.append(kwargs)
        return bad if len(calls) == 3 else good

    mock_post.side_effect = fields_answer

    aobj = Apprise()
    aobj.add(
        f"discord://{webhook_id}/{webhook_token}/"
        "?format=markdown&retry=1&wait=0"
    )
    body = "\n".join(f"# Heading {i}\nvalue {i}" for i in range(25))
    with mock.patch.object(NotifyDiscord, "discord_max_fields", 10):
        assert aobj.notify(body=body)

    # Three messages of fields, then only the failed one again
    assert len(calls) == 4
    assert calls[2]["data"] == calls[3]["data"]

    # A template message is only posted once as well
    mock_post.reset_mock()
    mock_post.side_effect = answer
    aobj = Apprise()
    template = tmpdir.join("discord.json")
    template.write('{"content": "{{app_body}}"}')
    aobj.add(
        f"discord://{webhook_id}/{webhook_token}/?retry=1&wait=0"
        f"&template={template!s}"
    )
    assert not aobj.notify(
        body="hello",
        attach=os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
    )
    texts = [c for c in mock_post.call_args_list if not c[1].get("files")]
    assert len(texts) == 1

    # Attachment batches that already arrived are not uploaded again
    mock_post.reset_mock()

    def upload_answer(*args, **kwargs):
        # Only the upload of the png file fails
        files = kwargs.get("files") or []
        return bad if any(f[1][0].endswith(".png") for f in files) else good

    mock_post.side_effect = upload_answer
    aobj = Apprise()
    aobj.add(f"discord://{webhook_id}/{webhook_token}/?batch=no&retry=1")
    assert not aobj.notify(
        body="hello",
        attach=(
            os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
            os.path.join(TEST_VAR_DIR, "apprise-test.png"),
        ),
    )
    names = [
        c[1]["files"][0][1][0]
        for c in mock_post.call_args_list
        if c[1].get("files")
    ]
    assert names == [
        "apprise-test.gif",
        "apprise-test.png",
        "apprise-test.png",
    ]


@mock.patch.object(NotifyDiscord, "clock_skew", timedelta(seconds=10))
@mock.patch("requests.post")
def test_plugin_discord_429_rate_limit(mock_post):
    """Verify 429 Retry-After, fallback delay, and warning log seconds."""
    webhook_id = "A" * 10
    webhook_token = "B" * 64

    r200 = mock.MagicMock(
        status_code=requests.codes.ok, headers={}, content=b""
    )

    # 1. 429 with Retry-After and no X-RateLimit-Reset
    obj = NotifyDiscord(webhook_id=webhook_id, webhook_token=webhook_token)
    r429_retry_after = mock.MagicMock(
        status_code=requests.codes.too_many_requests,
        headers={"Retry-After": "5"},
        content=b"",
    )
    mock_post.side_effect = [r429_retry_after, r200]
    with (
        mock.patch.object(obj, "throttle") as mock_throttle,
        mock.patch.object(obj.logger, "warning") as mock_warn,
    ):
        assert obj.notify(body="hello") is True
        assert mock_throttle.call_args_list[0] == mock.call(wait=None)
        # Retry-After plus the plugin's clock skew allowance
        retry_wait = mock_throttle.call_args_list[1].kwargs["wait"]
        assert retry_wait == pytest.approx(15.0, abs=0.5)
        assert mock_warn.call_args[0][1] == pytest.approx(retry_wait, abs=0.1)

    # 2. 429 with missing or invalid Retry-After falls back to 1s delay
    for headers in ({}, {"Retry-After": "invalid"}):
        obj = NotifyDiscord(webhook_id=webhook_id, webhook_token=webhook_token)
        r429_fallback = mock.MagicMock(
            status_code=requests.codes.too_many_requests,
            headers=headers,
            content=b"",
        )
        mock_post.side_effect = [r429_fallback, r200]
        with (
            mock.patch.object(obj, "throttle") as mock_throttle,
            mock.patch.object(obj.logger, "warning") as mock_warn,
        ):
            assert obj.notify(body="hello") is True
            retry_wait = mock_throttle.call_args_list[1].kwargs["wait"]
            assert retry_wait == pytest.approx(11.0, abs=0.5)
            assert mock_warn.call_args[0][1] == pytest.approx(
                retry_wait, abs=0.1
            )

    # 3. 429 with X-RateLimit-Remaining=0 and future X-RateLimit-Reset
    obj = NotifyDiscord(webhook_id=webhook_id, webhook_token=webhook_token)
    future_reset = int(
        (datetime.now(timezone.utc) + timedelta(seconds=4)).timestamp()
    )
    r429_reset = mock.MagicMock(
        status_code=requests.codes.too_many_requests,
        headers={
            "X-RateLimit-Remaining": "0",
            "X-RateLimit-Reset": str(future_reset),
        },
        content=b"",
    )
    mock_post.side_effect = [r429_reset, r200]
    with (
        mock.patch.object(obj, "throttle") as mock_throttle,
        mock.patch.object(obj.logger, "warning") as mock_warn,
    ):
        assert obj.notify(body="hello") is True
        retry_wait = mock_throttle.call_args_list[1].kwargs["wait"]
        assert retry_wait >= 12.5
        assert mock_warn.call_args[0][1] == pytest.approx(retry_wait, abs=0.1)

    # 4. A shared limit 429 still has requests left, so Retry-After wins
    obj = NotifyDiscord(webhook_id=webhook_id, webhook_token=webhook_token)
    r429_shared = mock.MagicMock(
        status_code=requests.codes.too_many_requests,
        headers={
            "Retry-After": "3",
            "X-RateLimit-Remaining": "9",
            "X-RateLimit-Reset": str(future_reset),
            "X-RateLimit-Scope": "shared",
        },
        content=b"",
    )
    mock_post.side_effect = [r429_shared, r200]
    with (
        mock.patch.object(obj, "throttle") as mock_throttle,
        mock.patch.object(obj.logger, "warning") as mock_warn,
    ):
        assert obj.notify(body="hello") is True
        retry_wait = mock_throttle.call_args_list[1].kwargs["wait"]
        assert retry_wait == pytest.approx(13.0, abs=0.5)
        assert mock_warn.call_args[0][1] == pytest.approx(retry_wait, abs=0.1)


@pytest.mark.parametrize("overflow", ["split", "truncate"])
def test_plugin_discord_title_and_code_limit(mocker, overflow):
    """A title and a long code block stay within Discord's limit."""
    response = mock.Mock()
    response.content = b""
    response.status_code = requests.codes.ok
    response.headers = {}
    mock_post = mocker.patch("requests.post", return_value=response)

    aobj = Apprise()
    aobj.add(f"discord://{'1' * 18}/{'t' * 64}/?overflow={overflow}")
    assert aobj.notify(
        title="T" * 100,
        body="```\n" + "a_b.c*d " * 900 + "\n```",
        body_format=NotifyFormat.MARKDOWN,
    )

    assert mock_post.call_count >= 1
    for call in mock_post.call_args_list:
        assert len(loads(call.kwargs["data"])["content"]) <= 2000


@pytest.mark.parametrize(
    ("value", "expected"),
    [("", True), ("garbage", True), ("yes", True), ("no", False)],
)
def test_plugin_discord_parse_values(value, expected):
    """parse= is read the same way from a URL and from Python."""
    webhook_id, webhook_token = "A" * 24, "B" * 64
    obj = Apprise.instantiate(
        f"discord://{webhook_id}/{webhook_token}/?parse={value}"
    )
    assert obj.parse is expected
    obj = NotifyDiscord(webhook_id, webhook_token, parse=value)
    assert obj.parse is expected


@mock.patch("requests.post")
def test_plugin_discord_extra_fields_ping_once(mock_post):
    """Only the first message pings when fields span several messages."""
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok, headers={}, content=b""
    )
    webhook_id, webhook_token = "A" * 24, "B" * 64
    obj = Apprise.instantiate(
        f"discord://{webhook_id}/{webhook_token}/?format=markdown&ping=<@333>"
    )
    body = "# H1\nv1\n# H2\nv2\n# H3\nv3\n"
    with (
        mock.patch.object(NotifyDiscord, "discord_max_fields", 1),
        mock.patch.object(obj, "throttle"),
    ):
        assert obj.send(body=body) is True

    sent = [loads(c[1]["data"]) for c in mock_post.call_args_list]
    assert [p.get("content") for p in sent] == ["👉 <@333>", None, None]
    assert all(p["embeds"][0]["fields"] for p in sent)


@pytest.mark.parametrize("value", ["inf", "nan", "1e12"])
@mock.patch("requests.post")
def test_plugin_discord_retry_after_out_of_range(mock_post, value):
    """An unusable wait time falls back to one second."""
    webhook_id, webhook_token = "A" * 24, "B" * 64
    obj = NotifyDiscord(webhook_id, webhook_token)
    mock_post.side_effect = [
        mock.Mock(
            status_code=requests.codes.too_many_requests,
            headers={"Retry-After": value},
            content=b"",
        ),
        mock.Mock(status_code=requests.codes.ok, headers={}, content=b""),
    ]
    with (
        mock.patch.object(obj, "clock_skew", timedelta()),
        mock.patch.object(obj, "throttle") as mock_throttle,
        mock.patch(
            "apprise.plugins.discord.datetime", wraps=datetime
        ) as clock,
    ):
        # Time stands still, so the wait is exact
        clock.now.return_value = datetime.now(timezone.utc)
        assert obj.send(body="test") is True

    wait = mock_throttle.call_args_list[1].kwargs["wait"]
    assert wait == 1.0


@mock.patch("requests.post")
def test_plugin_discord_reset_time_out_of_range(mock_post):
    """A delivered message is a success, even with an unusable reset time."""
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok,
        headers={"X-RateLimit-Remaining": "5", "X-RateLimit-Reset": "9" * 30},
        content=b"",
    )
    assert NotifyDiscord("A" * 24, "B" * 64).send(body="test") is True


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("support@everyone.example", None),
        ("bob@gmail.com and 1@123.com", None),
        ("(@here)", "👉 @here"),
        ("_@everyone_", "👉 @everyone"),
        ("hi<@12>", "👉 <@12>"),
        ("hi<@&34>", "👉 <@&34>"),
    ],
)
def test_plugin_discord_mention_boundaries(text, expected):
    """An email address is not mistaken for a mention."""
    obj = NotifyDiscord("A" * 24, "B" * 64)
    assert obj.ping_payload(text).get("content") == expected


@pytest.mark.parametrize("parse", ["yes", "no"])
@pytest.mark.parametrize("fmt", ["text", "markdown"])
@mock.patch("requests.post")
def test_plugin_discord_split_message_pings_once(mock_post, fmt, parse):
    """A split message does not repeat its pings.

    - ping= is only added to the first part.
    - A mention in the message pings from the part it is written in.
    """
    mock_post.return_value = mock.Mock(
        status_code=requests.codes.ok, headers={}, content=b""
    )
    webhook_id, webhook_token = "A" * 24, "B" * 64
    obj = Apprise.instantiate(
        f"discord://{webhook_id}/{webhook_token}/"
        f"?overflow=split&ping=<@333>&format={fmt}&parse={parse}"
    )
    with mock.patch.object(obj, "throttle"):
        assert obj.notify(body="word " * 1800 + "<@111>") is True

    sent = [loads(c[1]["data"]) for c in mock_post.call_args_list]
    others = len(sent) - 1
    assert others > 0

    content = [p.get("content", "") for p in sent]
    assert ["<@333>" in c for c in content] == [True] + [False] * others

    if parse == "yes":
        assert ["<@111>" in c for c in content] == [False] * others + [True]

    else:
        # The last part may show the mention, but nobody is pinged by it
        assert sent[0]["allowed_mentions"]["users"] == ["333"]
        for part in sent[1:]:
            assert not any(part["allowed_mentions"].values())
