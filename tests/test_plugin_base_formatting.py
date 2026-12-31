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

import json

# Disable logging for a cleaner testing output
import logging
from random import choice
import re
from string import ascii_uppercase as str_alpha, digits as str_num
from time import process_time
from unittest import mock

import pytest
import requests

from apprise import (
    Apprise,
    AppriseAsset,
    NotifyBase,
    NotifyFormat,
    OverflowMode,
)
from apprise.exception import AppriseImproperlyConfigured

logging.disable(logging.CRITICAL)


def assert_body(
    source: str,
    offset: int,
    chunk_body: str,
) -> int:
    """
    Assert that `chunk_body` comes from `source` starting at `offset`,
    accounting for leading/trailing vertical whitespace that _apply_overflow
    trims away. Returns the updated offset.
    """
    segment = source[offset : offset + len(chunk_body)]
    ws_diff = len(segment) - len(segment.lstrip("\r\n\x0b\x0c").rstrip())

    assert (
        source[offset : offset + len(chunk_body) + ws_diff]
        .lstrip("\r\n\x0b\x0c")
        .rstrip()
        == chunk_body
    )

    return offset + len(chunk_body) + ws_diff


def test_notify_overflow_truncate_with_amalgamation():
    """
    API: Overflow With Amalgamation Truncate Functionality Testing

    """
    #
    # A little preparation
    #

    # Number of characters per line
    row = 24

    # Some variables we use to control the data we work with
    body_len = 1024
    title_len = 1024

    # Create a large body and title with random data
    body = "".join(choice(str_alpha + str_num + " ") for _ in range(body_len))
    body = "\r\n".join([body[i : i + row] for i in range(0, len(body), row)])

    # the new lines add a large amount to our body; lets force the content
    # back to being 1024 characters.
    body = body[0:1024]

    # Create our title using random data
    title = "".join(choice(str_alpha + str_num) for _ in range(title_len))

    #
    # First Test: Truncated Title
    #
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 10

        # With amalgamation
        overflow_amalgamate_title = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # We should throw an exception because our specified overflow is wrong.
    with pytest.raises(AppriseImproperlyConfigured):
        # Load our object
        obj = TestNotification(overflow="invalid")

    # Load our object
    obj = TestNotification(overflow=OverflowMode.TRUNCATE)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title, overflow=None)
    chunks = obj._apply_overflow(body="", title="", overflow=None)
    chunks = obj._apply_overflow(body=body, title="", overflow=None)
    chunks = obj._apply_overflow(body=body, title=title, overflow=None)
    chunks = obj._apply_overflow(
        body=body, title=title, overflow=OverflowMode.SPLIT
    )
    assert len(chunks) == 1
    assert body.lstrip("\r\n\x0b\x0c").rstrip() == chunks[0].get("body")
    assert title[0 : obj.title_maxlen] == chunks[0].get("title")

    #
    # Next Test: Line Count Control
    #

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 5

        # Maximum number of lines
        body_max_line_count = 5

        # With amalgamation
        overflow_amalgamate_title = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.TRUNCATE)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    assert len(chunks[0].get("body").split("\n")) == obj.body_max_line_count
    assert title[0 : obj.title_maxlen] == chunks[0].get("title")

    #
    # Next Test: Truncated body
    #

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = title_len

        # Enforce a body length of just 10
        body_maxlen = 10

        # With amalgamation
        overflow_amalgamate_title = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.TRUNCATE)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    # Body is lost as the title prevails over everything
    assert chunks[0].get("body") == ""
    # Title is not longer then the maximum size the body can be due to
    # amalgamationflag:
    assert title[: obj.body_maxlen] == chunks[0].get("title")

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = title_len

        # Enforce a body length of just 10
        body_maxlen = 10

        # With amalgamation
        overflow_amalgamate_title = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.TRUNCATE)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1

    assert chunks[0].get("body") == ""
    # body_maxlen prevails due to it being smaller and amalgamation flag set
    assert title[0 : obj.body_maxlen] == chunks[0].get("title")

    #
    # Next Test: Append title to body + Truncated body
    #

    class TestNotification(NotifyBase):
        # Enforce no title
        title_maxlen = 0

        # Enforce a body length of just 100
        body_maxlen = 100

        # With amalgamation
        overflow_amalgamate_title = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.TRUNCATE)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched

    obj.notify_format = NotifyFormat.HTML
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1

    obj.notify_format = NotifyFormat.MARKDOWN
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1

    obj.notify_format = NotifyFormat.TEXT
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1

    # The below line should be read carefully... We're actually testing to see
    # that our title is matched against our body. Behind the scenes, the title
    # was appended to the body. The body was then truncated to the maxlen.
    # The thing is, since the title is so large, all of the body was lost
    # and a good chunk of the title was too.  The message sent will just be a
    # small portion of the title
    assert len(chunks[0].get("body")) == obj.body_maxlen
    assert title[0 : obj.body_maxlen] == chunks[0].get("body")


def test_notify_overflow_truncate_no_amalgamation():
    """
    API: Overflow No Amalgamation Truncate Functionality Testing

    """
    #
    # A little preparation
    #

    # Number of characters per line
    row = 24

    # Some variables we use to control the data we work with
    body_len = 1024
    title_len = 1024

    # Create a large body and title with random data
    body = "".join(choice(str_alpha + str_num + " ") for _ in range(body_len))
    body = "\r\n".join([body[i : i + row] for i in range(0, len(body), row)])

    # the new lines add a large amount to our body; lets force the content
    # back to being 1024 characters.
    body = body[0:1024]

    # Create our title using random data
    title = "".join(choice(str_alpha + str_num) for _ in range(title_len))

    #
    # First Test: Truncated Title
    #
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 10

        # No amalgamation
        overflow_amalgamate_title = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # We should throw an exception because our specified overflow is wrong.
    with pytest.raises(AppriseImproperlyConfigured):
        # Load our object
        obj = TestNotification(overflow="invalid")

    # Load our object
    obj = TestNotification(overflow=OverflowMode.TRUNCATE)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title, overflow=None)
    chunks = obj._apply_overflow(body="", title="", overflow=None)
    chunks = obj._apply_overflow(body=body, title="", overflow=None)
    chunks = obj._apply_overflow(body=body, title=title, overflow=None)
    chunks = obj._apply_overflow(
        body=body, title=title, overflow=OverflowMode.SPLIT
    )
    assert len(chunks) == 1
    assert body.lstrip("\r\n\x0b\x0c").rstrip() == chunks[0].get("body")
    assert title[0 : obj.title_maxlen] == chunks[0].get("title")

    #
    # Next Test: Line Count Control
    #

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 5

        # Maximum number of lines
        body_max_line_count = 5

        # No amalgamation
        overflow_amalgamate_title = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.TRUNCATE)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    assert len(chunks[0].get("body").split("\n")) == obj.body_max_line_count
    assert title[0 : obj.title_maxlen] == chunks[0].get("title")

    #
    # Next Test: Truncated body
    #

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = title_len

        # Enforce a body length of just 10
        body_maxlen = 10

        # No amalgamation
        overflow_amalgamate_title = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.TRUNCATE)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    assert body[0 : obj.body_maxlen].lstrip("\r\n\x0b\x0c").rstrip() == chunks[
        0
    ].get("body")
    assert title == chunks[0].get("title")

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = title_len

        # Enforce a body length of just 10
        body_maxlen = 10

        # No amalgamation
        overflow_amalgamate_title = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.TRUNCATE)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    # No amalgamation set so our body aligns in size (no -2 like previous
    # test)
    assert body[0 : obj.body_maxlen].lstrip("\r\n\x0b\x0c").rstrip() == chunks[
        0
    ].get("body")
    assert title == chunks[0].get("title")

    #
    # Next Test: Append title to body + Truncated body
    #

    class TestNotification(NotifyBase):
        # Enforce no title
        title_maxlen = 0

        # Enforce a body length of just 100
        body_maxlen = 100

        # No amalgamation
        overflow_amalgamate_title = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.TRUNCATE)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched

    obj.notify_format = NotifyFormat.HTML
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1

    obj.notify_format = NotifyFormat.MARKDOWN
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1

    obj.notify_format = NotifyFormat.TEXT
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1

    # The below line should be read carefully... We're actually testing to see
    # that our title is matched against our body. Behind the scenes, the title
    # was appended to the body. The body was then truncated to the maxlen.
    # The thing is, since the title is so large, all of the body was lost
    # and a good chunk of the title was too.  The message sent will just be a
    # small portion of the title
    assert len(chunks[0].get("body")) == obj.body_maxlen
    assert title[0 : obj.body_maxlen] == chunks[0].get("body")


def test_notify_overflow_split_with_amalgamation():
    """
    API: Overflow With Amalgamation Splits Functionality Testing

    """

    #
    # A little preparation
    #

    # Number of characters per line
    row = 24

    # Some variables we use to control the data we work with
    body_len = 1024
    title_len = 1024

    # Create a large body and title with random data
    body = "".join(choice(str_alpha + str_num) for _ in range(body_len))
    body = "\r\n".join([body[i : i + row] for i in range(0, len(body), row)])

    # the new lines add a large amount to our body; lets force the content
    # back to being 1024 characters.
    body = body[0:1024]

    # Create our title using random data
    title = "".join(choice(str_alpha + str_num) for _ in range(title_len))

    #
    # First Test: Truncated Title
    #
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 10

        # With amalgamation
        overflow_amalgamate_title = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    assert body.lstrip("\r\n\x0b\x0c").rstrip() == chunks[0].get("body")
    assert title[0 : obj.title_maxlen] == chunks[0].get("title")

    #
    # Next Test: Line Count Control
    #

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 5

        # Maximum number of lines
        body_max_line_count = 5

        # With amalgamation
        overflow_amalgamate_title = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    assert len(chunks[0].get("body").split("\n")) == obj.body_max_line_count
    assert title[0 : obj.title_maxlen] == chunks[0].get("title")

    #
    # Next Test: Split body
    #

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = title_len

        # Enforce a body length. Make sure it's an int.
        body_maxlen = int(body_len / 4)

        # With amalgamation
        overflow_amalgamate_title = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # No counter is displayed because our title is so enormous
        # We switch to a display title on first message only
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # The length of the body prevails our title due to it being
            # so much smaller then our title length
            assert len(chunk.get("title")) == obj.body_maxlen
            assert title[: obj.body_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    # Another edge case where the title just isn't that long leaving
    # a lot of space for the [xx/xx] entries (no truncation needed)
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title[:20])
    c_len = len(" [X/X]")

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has a counter added to it
        assert title[:20] == chunk.get("title")[:-c_len]
        assert chunk.get("title")[-c_len:] == f" [{idx:01}/{len(chunks):01}]"

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    #
    # Test forcing overflow_display_title_once
    #
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = title_len

        # Enforce a body length. Make sure it's an int.
        body_maxlen = int(body_len / 4)

        # With amalgamation
        overflow_amalgamate_title = True

        #  Only display title once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # The body length prevails due to our amalgamation flag
            assert len(chunk.get("title")) == obj.body_maxlen
            assert title[: obj.body_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    # Test larger messages
    # and that the body remains untouched
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 150

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 400

        # With amalgamation
        overflow_amalgamate_title = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    new_body = body * 500
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)
    c_len = len(" [XXXX/XXXX]")

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has a counter added to it
        assert (
            title[: obj.title_maxlen][:-c_len] == chunk.get("title")[:-c_len]
        )
        assert chunk.get("title")[-c_len:] == f" [{idx:04}/{len(chunks):04}]"

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    # Body chunk is beyond 4 digits, so [XXXX/XXXX] is turned off
    new_body = body * 2500
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)

    offset = 0
    for _idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    # Test larger messages
    # and that the body remains untouched
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 150

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 150

        # With amalgamation
        overflow_amalgamate_title = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    new_body = body * 5
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # Because 150 is what we set the title limit to
            assert len(chunk.get("title")) == obj.title_maxlen
            assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    #
    # Next Test: Append title to body + split body
    #

    class TestNotification(NotifyBase):
        # Enforce no title
        title_maxlen = 0

        # Enforce a body length based on the title. Make sure it's an int.
        body_maxlen = int(title_len / 4)

        # With amalgamation
        overflow_amalgamate_title = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    # Our final product is that our title has been appended to our body to
    # create one great big body. As a result we'll get quite a few lines back
    # now.
    offset = 0

    # Our body will look like this in small chunks at the end of the day
    bulk = title + "\r\n" + body

    # Due to the new line added to the end
    assert len(chunks) == (
        # wrap division in int() so Python 3 doesn't convert it to a float on
        # us
        int(len(bulk) / obj.body_maxlen)
        + (1 if len(bulk) % obj.body_maxlen else 0)
    )

    for chunk in chunks:
        # Verification
        assert len(chunk.get("title")) == 0
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title is empty every time
        assert chunk.get("title") == ""

        # Our body is only broken up; not lost
        offset = assert_body(
            bulk,
            offset,
            chunk.get("body"),
        )

    #
    # Test case where our title_len is shorter then the value
    # that would otherwise trigger the [XX/XX] elements
    #

    class TestNotification(NotifyBase):
        # Set a small title length
        title_maxlen = 100

        # Enforce a body length. Make sure it's an int.
        body_maxlen = int(body_len / 4)

        # With amalgamation
        overflow_amalgamate_title = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for _idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title is truncated and no counter added
        assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    #
    # Scenario where the title length is larger than the body
    #

    class TestNotification(NotifyBase):
        # Set a small title length
        title_maxlen = 100

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 50

        # With amalgamation
        overflow_amalgamate_title = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it due to it's length
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # Because 150 is what we set the title limit to 50 due
            # to amalamation.  The lowest value always prevails
            assert len(chunk.get("title")) == obj.body_maxlen
            assert title[: obj.body_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )


def test_notify_overflow_split_with_amalgamation_force_title_always():
    """
    API: Overflow With Amalgamation (title alaways Split Functionality Testing

    """

    #
    # A little preparation
    #

    # Number of characters per line
    row = 24

    # Some variables we use to control the data we work with
    body_len = 1024
    title_len = 1024

    # Create a large body and title with random data
    body = "".join(choice(str_alpha + str_num) for _ in range(body_len))
    body = "\r\n".join([body[i : i + row] for i in range(0, len(body), row)])

    # the new lines add a large amount to our body; lets force the content
    # back to being 1024 characters.
    body = body[0:1024]

    # Create our title using random data
    title = "".join(choice(str_alpha + str_num) for _ in range(title_len))

    #
    # First Test: Truncated Title
    #
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 10

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    assert body.lstrip("\r\n\x0b\x0c").rstrip() == chunks[0].get("body")
    assert title[0 : obj.title_maxlen] == chunks[0].get("title")

    #
    # Next Test: Line Count Control
    #

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 5

        # Maximum number of lines
        body_max_line_count = 5

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    assert len(chunks[0].get("body").split("\n")) == obj.body_max_line_count
    assert title[0 : obj.title_maxlen] == chunks[0].get("title")

    #
    # Next Test: Split body
    #

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = title_len

        # Enforce a body length. Make sure it's an int.
        body_maxlen = int(body_len / 4)

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # No counter is displayed because our title is so enormous
        # We switch to a display title on first message only
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # The length of the body prevails our title due to it being
            # so much smaller then our title length
            assert len(chunk.get("title")) == obj.body_maxlen
            assert title[: obj.body_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    # Another edge case where the title just isn't that long leaving
    # a lot of space for the [xx/xx] entries (no truncation needed)
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title[:20])
    offset = 0
    c_len = len(" [X/X]")
    assert len(chunks) == 5
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has a counter added to it
        assert title[:20] == chunk.get("title")[:-c_len]
        assert chunk.get("title")[-c_len:] == f" [{idx:01}/{len(chunks):01}]"

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    #
    # Test forcing overflow_display_title_once
    #
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = title_len

        # Enforce a body length. Make sure it's an int.
        body_maxlen = int(body_len / 4)

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # The body length prevails due to our amalgamation flag
            assert len(chunk.get("title")) == obj.body_maxlen
            assert title[: obj.body_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    # Test larger messages
    # and that the body remains untouched
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 150

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 400

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    new_body = body * 500
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)
    c_len = len(" [XXXX/XXXX]")

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has a counter added to it
        assert (
            title[: obj.title_maxlen][:-c_len] == chunk.get("title")[:-c_len]
        )
        assert chunk.get("title")[-c_len:] == f" [{idx:04}/{len(chunks):04}]"

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    # Body chunk is beyond 4 digits, so [XXXX/XXXX] is turned off
    new_body = body * 2500
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)

    offset = 0
    for _idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    # Test larger messages
    # and that the body remains untouched
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 150

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 150

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    new_body = body * 5
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)

    # overflow_display_title_once whle set to False is still ignored
    # because our title_maxlen > body_maxlen and a full title was
    # provided
    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # Because 150 is what we set the title limit to
            assert len(chunk.get("title")) == obj.title_maxlen
            assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    chunks = obj._apply_overflow(body=new_body, title=title)
    offset = 0
    # overflow_display_title_once whle set to False is still ignored
    # because our title_maxlen > body_maxlen and a full title was
    # provided
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # Because 150 is what we set the title limit to
            assert len(chunk.get("title")) == obj.title_maxlen
            assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    #
    # Run again but with a smaller title
    #
    chunks = obj._apply_overflow(body=new_body, title=title[:30])
    # overflow_display_title_once whle set to False is still ignored
    # because our body_maxlen (after title has been calculated with it)
    # is less then the overflow_display_count_threshold; hence a message
    # must be a certain minimum size in order to kick in
    offset = 0
    for _idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title doesn't change
        assert len(chunk.get("title")) == 30
        assert title[:30] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    #
    # Next Test: Append title to body + split body
    #

    class TestNotification(NotifyBase):
        # Enforce no title
        title_maxlen = 0

        # Enforce a body length based on the title. Make sure it's an int.
        body_maxlen = int(title_len / 4)

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    # Our final product is that our title has been appended to our body to
    # create one great big body. As a result we'll get quite a few lines back
    # now.
    offset = 0

    # Our body will look like this in small chunks at the end of the day
    bulk = title + "\r\n" + body

    # Due to the new line added to the end
    assert len(chunks) == (
        # wrap division in int() so Python 3 doesn't convert it to a float on
        # us
        int(len(bulk) / obj.body_maxlen)
        + (1 if len(bulk) % obj.body_maxlen else 0)
    )

    for chunk in chunks:
        # Verification
        assert len(chunk.get("title")) == 0
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title is empty every time
        assert chunk.get("title") == ""

        # Our body is only broken up; not lost
        offset = assert_body(
            bulk,
            offset,
            chunk.get("body"),
        )

    #
    # Test case where our title_len is shorter then the value
    # that would otherwise trigger the [XX/XX] elements
    #

    class TestNotification(NotifyBase):
        # Set a small title length
        title_maxlen = 100

        # Enforce a body length. Make sure it's an int.
        body_maxlen = int(body_len / 4)

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for _idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title is truncated and no counter added
        assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    #
    # Scenario where the title length is larger than the body
    #

    class TestNotification(NotifyBase):
        # Set a small title length
        title_maxlen = 100

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 50

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0

    # overflow_display_title_once whle set to False is still ignored
    # because our title_maxlen > body_maxlen and a full title was
    # provided
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it due to it's length
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # Because 150 is what we set the title limit to 50 due
            # to amalamation.  The lowest value always prevails
            assert len(chunk.get("title")) == obj.body_maxlen
            assert title[: obj.body_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )


def test_notify_overflow_split_with_amalgamation_force_title_once():
    """
    API: Overflow With Amalgamation (title once) Split Functionality Testing

    """

    #
    # A little preparation
    #

    # Number of characters per line
    row = 24

    # Some variables we use to control the data we work with
    body_len = 1024
    title_len = 1024

    # Create a large body and title with random data
    body = "".join(choice(str_alpha + str_num) for _ in range(body_len))
    body = "\r\n".join([body[i : i + row] for i in range(0, len(body), row)])

    # the new lines add a large amount to our body; lets force the content
    # back to being 1024 characters.
    body = body[0:1024]

    # Create our title using random data
    title = "".join(choice(str_alpha + str_num) for _ in range(title_len))

    #
    # First Test: Truncated Title
    #
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 10

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    assert body.lstrip("\r\n\x0b\x0c").rstrip() == chunks[0].get("body")
    assert title[0 : obj.title_maxlen] == chunks[0].get("title")

    #
    # Next Test: Line Count Control
    #

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 5

        # Maximum number of lines
        body_max_line_count = 5

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    assert len(chunks[0].get("body").split("\n")) == obj.body_max_line_count
    assert title[0 : obj.title_maxlen] == chunks[0].get("title")

    #
    # Next Test: Split body
    #

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = title_len

        # Enforce a body length. Make sure it's an int.
        body_maxlen = int(body_len / 4)

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # No counter is displayed because our title is so enormous
        # We switch to a display title on first message only
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # The length of the body prevails our title due to it being
            # so much smaller then our title length
            assert len(chunk.get("title")) == obj.body_maxlen
            assert title[: obj.body_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    # Another edge case where the title just isn't that long leaving
    # a lot of space for the [xx/xx] entries (no truncation needed)
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title[:20])
    offset = 0
    assert len(chunks) == 5
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""

        else:
            # The body length prevails due to our amalgamation flag
            assert len(chunk.get("title")) == 20
            assert title[:20] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    #
    # Test forcing overflow_display_title_once
    #
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = title_len

        # Enforce a body length. Make sure it's an int.
        body_maxlen = int(body_len / 4)

        # With amalgamation
        overflow_amalgamate_title = True

        #  Only display title once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # The body length prevails due to our amalgamation flag
            assert len(chunk.get("title")) == obj.body_maxlen
            assert title[: obj.body_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    # Test larger messages
    # and that the body remains untouched
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 150

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 400

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    new_body = body * 500
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # The body length prevails due to our amalgamation flag
            assert len(chunk.get("title")) == obj.title_maxlen
            assert title[: obj.title_maxlen] == chunk.get("title")
        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    # Body chunk is beyond 4 digits, so [XXXX/XXXX] is turned off
    new_body = body * 2500
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # The body length prevails due to our amalgamation flag
            assert len(chunk.get("title")) == obj.title_maxlen
            assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    # Test larger messages
    # and that the body remains untouched
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 150

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 150

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    new_body = body * 5
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # Because 150 is what we set the title limit to
            assert len(chunk.get("title")) == obj.title_maxlen
            assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    #
    # Next Test: Append title to body + split body
    #

    class TestNotification(NotifyBase):
        # Enforce no title
        title_maxlen = 0

        # Enforce a body length based on the title. Make sure it's an int.
        body_maxlen = int(title_len / 4)

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    # Our final product is that our title has been appended to our body to
    # create one great big body. As a result we'll get quite a few lines back
    # now.
    offset = 0

    # Our body will look like this in small chunks at the end of the day
    bulk = title + "\r\n" + body

    # Due to the new line added to the end
    assert len(chunks) == (
        # wrap division in int() so Python 3 doesn't convert it to a float on
        # us
        int(len(bulk) / obj.body_maxlen)
        + (1 if len(bulk) % obj.body_maxlen else 0)
    )

    for chunk in chunks:
        # Verification
        assert len(chunk.get("title")) == 0
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title is empty every time
        assert chunk.get("title") == ""

        # Our body is only broken up; not lost
        offset = assert_body(
            bulk,
            offset,
            chunk.get("body"),
        )

    #
    # Test case where our title_len is shorter then the value
    # that would otherwise trigger the [XX/XX] elements
    #

    class TestNotification(NotifyBase):
        # Set a small title length
        title_maxlen = 100

        # Enforce a body length. Make sure it's an int.
        body_maxlen = int(body_len / 4)

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # The body length prevails due to our amalgamation flag
            assert len(chunk.get("title")) == obj.title_maxlen
            assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    #
    # Scenario where the title length is larger than the body
    #

    class TestNotification(NotifyBase):
        # Set a small title length
        title_maxlen = 100

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 50

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it due to it's length
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # Because 150 is what we set the title limit to 50 due
            # to amalamation.  The lowest value always prevails
            assert len(chunk.get("title")) == obj.body_maxlen
            assert title[: obj.body_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )


def test_notify_overflow_split_no_amalgamation():
    """
    API: Overflow No Amalgamation Splits Functionality Testing

    """

    #
    # A little preparation
    #

    # Number of characters per line
    row = 24

    # Some variables we use to control the data we work with
    body_len = 1024
    title_len = 1024

    # Create a large body and title with random data
    body = "".join(choice(str_alpha + str_num) for _ in range(body_len))
    body = "\r\n".join([body[i : i + row] for i in range(0, len(body), row)])

    # the new lines add a large amount to our body; lets force the content
    # back to being 1024 characters.
    body = body[0:1024]

    # Create our title using random data
    title = "".join(choice(str_alpha + str_num) for _ in range(title_len))

    #
    # First Test: Truncated Title
    #
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 10

        # No amalgamation
        overflow_amalgamate_title = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    assert body.lstrip("\r\n\x0b\x0c").rstrip() == chunks[0].get("body")
    assert title[0 : obj.title_maxlen] == chunks[0].get("title")

    #
    # Next Test: Line Count Control
    #

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 5

        # Maximum number of lines
        body_max_line_count = 5

        # No amalgamation
        overflow_amalgamate_title = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    assert len(chunks[0].get("body").split("\n")) == obj.body_max_line_count
    assert title[0 : obj.title_maxlen] == chunks[0].get("title")

    #
    # Next Test: Split body
    #

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = title_len

        # Enforce a body length. Make sure it's an int.
        body_maxlen = int(body_len / 4)

        # No amalgamation
        overflow_amalgamate_title = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    c_len = len(" [X/X]")

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has a counter added to it
        assert title[:-c_len] == chunk.get("title")[:-c_len]
        assert chunk.get("title")[-c_len:] == f" [{idx:01}/{len(chunks):01}]"

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    # Another edge case where the title just isn't that long leaving
    # a lot of space for the [xx/xx] entries (no truncation needed)
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title[:20])

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has a counter added to it
        assert title[:20] == chunk.get("title")[:-c_len]
        assert chunk.get("title")[-c_len:] == f" [{idx:01}/{len(chunks):01}]"

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    # Test larger messages
    # and that the body remains untouched
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 150

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 400

        # No amalgamation
        overflow_amalgamate_title = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    new_body = body * 500
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)
    c_len = len(" [XXXX/XXXX]")

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen
        # Our title has a counter added to it
        assert (
            title[: obj.title_maxlen][:-c_len] == chunk.get("title")[:-c_len]
        )
        assert chunk.get("title")[-c_len:] == f" [{idx:04}/{len(chunks):04}]"

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    # Body chunk is beyond 4 digits, so [XXXX/XXXX] is turned off
    new_body = body * 4500
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)

    offset = 0
    for _idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    # Test larger messages
    # and that the body remains untouched
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 150

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 150

        # No amalgamation
        overflow_amalgamate_title = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    new_body = body * 5
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)
    c_len = len(" [XX/XX]")

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has a counter added to it
        assert (
            title[: obj.title_maxlen][:-c_len] == chunk.get("title")[:-c_len]
        )
        assert chunk.get("title")[-c_len:] == f" [{idx:02}/{len(chunks):02}]"

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    #
    # Next Test: Append title to body + split body
    #

    class TestNotification(NotifyBase):
        # Enforce no title
        title_maxlen = 0

        # Enforce a body length based on the title. Make sure it's an int.
        body_maxlen = int(title_len / 4)

        # No Amalgamation
        overflow_amalgamate_title = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    # Our final product is that our title has been appended to our body to
    # create one great big body. As a result we'll get quite a few lines back
    # now.
    offset = 0

    # Our body will look like this in small chunks at the end of the day
    bulk = title + "\r\n" + body

    # Due to the new line added to the end
    assert len(chunks) == (
        # wrap division in int() so Python 3 doesn't convert it to a float on
        # us
        int(len(bulk) / obj.body_maxlen)
        + (1 if len(bulk) % obj.body_maxlen else 0)
    )

    for chunk in chunks:
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title is empty every time
        assert chunk.get("title") == ""

        # Our body is only broken up; not lost
        offset = assert_body(
            bulk,
            offset,
            chunk.get("body"),
        )

    #
    # Test case where our title_len is shorter then the value
    # that would otherwise trigger the [XX/XX] elements
    #

    class TestNotification(NotifyBase):
        # Set a small title length
        title_maxlen = 100

        # Enforce a body length. Make sure it's an int.
        body_maxlen = int(body_len / 4)

        # No Amalgamation
        overflow_amalgamate_title = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for _idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title is truncated and no counter added
        assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    #
    # Scenario where the title length is larger than the body
    #

    class TestNotification(NotifyBase):
        # Set a small title length
        title_maxlen = 100

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 50

        # No Amalgamation
        overflow_amalgamate_title = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for _idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title is truncated and no counter added
        assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )


def test_notify_overflow_split_no_amalgamation_force_title_always():
    """
    API: Overflow No Amalgamation (title always) Split Functionality Testing

    """

    #
    # A little preparation
    #

    # Number of characters per line
    row = 24

    # Some variables we use to control the data we work with
    body_len = 1024
    title_len = 1024

    # Create a large body and title with random data
    body = "".join(choice(str_alpha + str_num) for _ in range(body_len))
    body = "\r\n".join([body[i : i + row] for i in range(0, len(body), row)])

    # the new lines add a large amount to our body; lets force the content
    # back to being 1024 characters.
    body = body[0:1024]

    # Create our title using random data
    title = "".join(choice(str_alpha + str_num) for _ in range(title_len))

    #
    # First Test: Truncated Title
    #
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 10

        # No amalgamation
        overflow_amalgamate_title = False

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    assert body.lstrip("\r\n\x0b\x0c").rstrip() == chunks[0].get("body")
    assert title[0 : obj.title_maxlen] == chunks[0].get("title")

    #
    # Next Test: Line Count Control
    #

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 5

        # Maximum number of lines
        body_max_line_count = 5

        # No amalgamation
        overflow_amalgamate_title = False

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    assert len(chunks[0].get("body").split("\n")) == obj.body_max_line_count
    assert title[0 : obj.title_maxlen] == chunks[0].get("title")

    #
    # Next Test: Split body
    #

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = title_len

        # Enforce a body length. Make sure it's an int.
        body_maxlen = int(body_len / 4)

        # No amalgamation
        overflow_amalgamate_title = False

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    c_len = len(" [X/X]")

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has a counter added to it
        assert title[:-c_len] == chunk.get("title")[:-c_len]
        assert chunk.get("title")[-c_len:] == f" [{idx:01}/{len(chunks):01}]"

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    # Another edge case where the title just isn't that long leaving
    # a lot of space for the [xx/xx] entries (no truncation needed)
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title[:20])

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has a counter added to it
        assert title[:20] == chunk.get("title")[:-c_len]
        assert chunk.get("title")[-c_len:] == f" [{idx:01}/{len(chunks):01}]"

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    # Test larger messages
    # and that the body remains untouched
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 150

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 400

        # No amalgamation
        overflow_amalgamate_title = False

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    new_body = body * 500
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)
    c_len = len(" [XXXX/XXXX]")

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen
        # Our title has a counter added to it
        assert (
            title[: obj.title_maxlen][:-c_len] == chunk.get("title")[:-c_len]
        )
        assert chunk.get("title")[-c_len:] == f" [{idx:04}/{len(chunks):04}]"

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    # Body chunk is beyond 4 digits, so [XXXX/XXXX] is turned off
    new_body = body * 4500
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)

    offset = 0
    for _idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    # Test larger messages
    # and that the body remains untouched
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 150

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 150

        # No amalgamation
        overflow_amalgamate_title = False

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    new_body = body * 5
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)
    c_len = len(" [XX/XX]")

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has a counter added to it
        assert (
            title[: obj.title_maxlen][:-c_len] == chunk.get("title")[:-c_len]
        )
        assert chunk.get("title")[-c_len:] == f" [{idx:02}/{len(chunks):02}]"

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    #
    # Next Test: Append title to body + split body
    #

    class TestNotification(NotifyBase):
        # Enforce no title
        title_maxlen = 0

        # Enforce a body length based on the title. Make sure it's an int.
        body_maxlen = int(title_len / 4)

        # No Amalgamation
        overflow_amalgamate_title = False

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    # Our final product is that our title has been appended to our body to
    # create one great big body. As a result we'll get quite a few lines back
    # now.
    offset = 0

    # Our body will look like this in small chunks at the end of the day
    bulk = title + "\r\n" + body

    # Due to the new line added to the end
    assert len(chunks) == (
        # wrap division in int() so Python 3 doesn't convert it to a float on
        # us
        int(len(bulk) / obj.body_maxlen)
        + (1 if len(bulk) % obj.body_maxlen else 0)
    )

    for chunk in chunks:
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title is empty every time
        assert chunk.get("title") == ""

        # Our body is only broken up; not lost
        offset = assert_body(
            bulk,
            offset,
            chunk.get("body"),
        )

    #
    # Test case where our title_len is shorter then the value
    # that would otherwise trigger the [XX/XX] elements
    #

    class TestNotification(NotifyBase):
        # Set a small title length
        title_maxlen = 100

        # Enforce a body length. Make sure it's an int.
        body_maxlen = int(body_len / 4)

        # No Amalgamation
        overflow_amalgamate_title = False

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for _idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title is truncated and no counter added
        assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    #
    # Scenario where the title length is larger than the body
    #

    class TestNotification(NotifyBase):
        # Set a small title length
        title_maxlen = 100

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 50

        # No Amalgamation
        overflow_amalgamate_title = False

        # Force title to be displayed always
        overflow_display_title_once = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for _idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title is truncated and no counter added
        assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )


def test_notify_overflow_split_no_amalgamation_force_title_once():
    """
    API: Overflow No Amalgamation (title once) Split Functionality Testing

    """

    #
    # A little preparation
    #

    # Number of characters per line
    row = 24

    # Some variables we use to control the data we work with
    body_len = 1024
    title_len = 1024

    # Create a large body and title with random data
    body = "".join(choice(str_alpha + str_num) for _ in range(body_len))
    body = "\r\n".join([body[i : i + row] for i in range(0, len(body), row)])

    # the new lines add a large amount to our body; lets force the content
    # back to being 1024 characters.
    body = body[0:1024]

    # Create our title using random data
    title = "".join(choice(str_alpha + str_num) for _ in range(title_len))

    #
    # First Test: Truncated Title
    #
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 10

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    assert body.lstrip("\r\n\x0b\x0c").rstrip() == chunks[0].get("body")
    assert title[0 : obj.title_maxlen] == chunks[0].get("title")

    #
    # Next Test: Line Count Control
    #

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 5

        # Maximum number of lines
        body_max_line_count = 5

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    assert len(chunks[0].get("body").split("\n")) == obj.body_max_line_count
    assert title[0 : obj.title_maxlen] == chunks[0].get("title")

    #
    # Next Test: Split body
    #

    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = title_len

        # Enforce a body length. Make sure it's an int.
        body_maxlen = int(body_len / 4)

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # No counter is displayed because our title is so enormous
        # We switch to a display title on first message only
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # The length of the body prevails our title due to it being
            # so much smaller then our title length
            assert len(chunk.get("title")) == obj.body_maxlen
            assert title[: obj.body_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    # Another edge case where the title just isn't that long leaving
    # a lot of space for the [xx/xx] entries (no truncation needed)
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title[:20])
    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # No counter is displayed because our title is so enormous
        # We switch to a display title on first message only
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # The length of the body prevails our title due to it being
            # so much smaller then our title length
            assert len(chunk.get("title")) == 20
            assert title[:20] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    #
    # Test forcing overflow_display_title_once
    #
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = title_len

        # Enforce a body length. Make sure it's an int.
        body_maxlen = int(body_len / 4)

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # The body length prevails due to our amalgamation flag
            assert len(chunk.get("title")) == obj.body_maxlen
            assert title[: obj.body_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            body,
            offset,
            chunk.get("body"),
        )

    # Test larger messages
    # and that the body remains untouched
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 150

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 400

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    new_body = body * 500
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # No counter is displayed because our title is so enormous
        # We switch to a display title on first message only
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # The length of the body prevails our title due to it being
            # so much smaller then our title length
            assert len(chunk.get("title")) == obj.title_maxlen
            assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    # Body chunk is beyond 4 digits, so [XXXX/XXXX] is turned off
    new_body = body * 2500
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # No counter is displayed because our title is so enormous
        # We switch to a display title on first message only
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # The length of the body prevails our title due to it being
            # so much smaller then our title length
            assert len(chunk.get("title")) == obj.title_maxlen
            assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    # Test larger messages
    # and that the body remains untouched
    class TestNotification(NotifyBase):
        # Test title max length
        title_maxlen = 150

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 150

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    new_body = body * 5
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=new_body, title="")
    chunks = obj._apply_overflow(body=new_body, title=title)
    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # Because 150 is what we set the title limit to
            assert len(chunk.get("title")) == obj.title_maxlen
            assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    #
    # Next Test: Append title to body + split body
    #

    class TestNotification(NotifyBase):
        # Enforce no title
        title_maxlen = 0

        # Enforce a body length based on the title. Make sure it's an int.
        body_maxlen = int(title_len / 4)

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    # Our final product is that our title has been appended to our body to
    # create one great big body. As a result we'll get quite a few lines back
    # now.
    offset = 0

    # Our body will look like this in small chunks at the end of the day
    bulk = title + "\r\n" + body

    # Due to the new line added to the end
    assert len(chunks) == (
        # wrap division in int() so Python 3 doesn't convert it to a float on
        # us
        int(len(bulk) / obj.body_maxlen)
        + (1 if len(bulk) % obj.body_maxlen else 0)
    )

    for chunk in chunks:
        # Verification
        assert len(chunk.get("title")) == 0
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title is empty every time
        assert chunk.get("title") == ""

        # Our body is only broken up; not lost
        offset = assert_body(
            bulk,
            offset,
            chunk.get("body"),
        )

    #
    # Test case where our title_len is shorter then the value
    # that would otherwise trigger the [XX/XX] elements
    #

    class TestNotification(NotifyBase):
        # Set a small title length
        title_maxlen = 100

        # Enforce a body length. Make sure it's an int.
        body_maxlen = int(body_len / 4)

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # No counter is displayed because our title is so enormous
        # We switch to a display title on first message only
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # The length of the body prevails our title due to it being
            # so much smaller then our title length
            assert len(chunk.get("title")) == obj.title_maxlen
            assert title[: obj.title_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )

    #
    # Scenario where the title length is larger than the body
    #

    class TestNotification(NotifyBase):
        # Set a small title length
        title_maxlen = 100

        # Enforce a body length. Make sure it's an int.
        body_maxlen = 50

        # With amalgamation
        overflow_amalgamate_title = True

        # Force title displayed once
        overflow_display_title_once = True

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestNotification(overflow=OverflowMode.SPLIT)
    assert obj is not None

    # Verify that we break the title to a max length of our title_max
    # and that the body remains untouched
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)

    offset = 0
    for idx, chunk in enumerate(chunks, start=1):
        # Verification
        assert len(chunk.get("title")) <= obj.title_maxlen
        assert len(chunk.get("body")) <= obj.body_maxlen

        # Our title has no counter added to it due to it's length
        if idx > 1:
            # Empty (no title displayed on following entries
            assert chunk.get("title") == ""
        else:
            # Because 150 is what we set the title limit to 50 due
            # to amalamation.  The lowest value always prevails
            assert len(chunk.get("title")) == obj.body_maxlen
            assert title[: obj.body_maxlen] == chunk.get("title")

        # Our body is only broken up; not lost
        offset = assert_body(
            new_body,
            offset,
            chunk.get("body"),
        )


def test_notify_dialect_overflow_repeat_title():
    """NotifyBase(): Preserve repeated titles after dialect splitting."""

    class GrowingDialect(NotifyBase):
        # Small enough that a tripled chunk needs a further dialect split.
        body_maxlen = 8
        title_maxlen = 10
        overflow_amalgamate_title = False

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)
            # Record every piece that would have gone out over the wire.
            self.sent = []

        def dialect_convert(self, body, body_format=None, *args, **kwargs):
            # Triple every character so a chunk that fit before conversion
            # overflows body_maxlen after conversion, forcing a re-split.
            return "".join(c * 3 for c in body)

        def send(self, body, title="", notify_type=None, **kwargs):
            self.sent.append((body, title))
            return True

    # Repeat mode keeps the title on every dialect-resplit piece.
    obj = GrowingDialect(overflow=OverflowMode.SPLIT)
    obj.overflow_display_title_once = False
    # Declaring the format enables dialect conversion.
    assert (
        obj.notify(
            body="abcdefghijklmnop",
            title="Alert",
            body_format=NotifyFormat.TEXT,
        )
        is True
    )
    # Tripling forces another split after the initial overflow split.
    assert len(obj.sent) > 2
    assert all(title == "Alert" for _, title in obj.sent)

    # Show-once mode keeps the title only on the first physical piece.
    obj = GrowingDialect(overflow=OverflowMode.SPLIT)
    obj.overflow_display_title_once = True
    # Declaring the format enables dialect conversion.
    assert (
        obj.notify(
            body="abcdefghijklmnop",
            title="Alert",
            body_format=NotifyFormat.TEXT,
        )
        is True
    )
    assert len(obj.sent) > 2
    assert obj.sent[0][1] == "Alert"
    assert all(title == "" for _, title in obj.sent[1:])


def test_notify_overflow_payload_max_size():
    """NotifyBase(): Apply the optional payload cap before overflow."""

    class TestNotification(NotifyBase):
        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            return True

    body = "x" * 100

    # The default cap is disabled in every overflow mode.
    obj = TestNotification(overflow=OverflowMode.UPSTREAM)
    chunks = obj._apply_overflow(body=body, title="")
    assert chunks[0].get("body") == body

    # Turn the cap on and set it smaller than the combined title + body.
    asset = AppriseAsset(payload_max_size=20)
    obj = TestNotification(asset=asset, overflow=OverflowMode.UPSTREAM)
    chunks = obj._apply_overflow(body=body, title="")
    assert len(chunks[0].get("body")) == 20

    # The configured cap also applies in UPSTREAM mode.
    assert chunks[0].get("body") == body[:20]

    # Keep a short title whole when the body minimum still fits.
    guarantee_asset = AppriseAsset(payload_max_size=40)
    title = "T" * 9
    obj = TestNotification(
        asset=guarantee_asset, overflow=OverflowMode.UPSTREAM
    )
    chunks = obj._apply_overflow(body=body, title=title)
    assert chunks[0].get("title") == title
    assert len(chunks[0].get("body")) == 31

    # Otherwise, share the cap proportionally.
    title = "T" * 20
    obj = TestNotification(asset=asset, overflow=OverflowMode.UPSTREAM)
    chunks = obj._apply_overflow(body="B" * 18, title=title)
    assert len(chunks[0].get("title")) == 10
    assert len(chunks[0].get("body")) == 10

    # Long title and body values share the cap proportionally.
    long_body = "x" * 950
    proportional_asset = AppriseAsset(payload_max_size=100)
    title = "T" * 50
    obj = TestNotification(
        asset=proportional_asset, overflow=OverflowMode.UPSTREAM
    )
    chunks = obj._apply_overflow(body=long_body, title=title)
    assert len(chunks[0].get("title")) == 5
    assert len(chunks[0].get("body")) == 95

    # A proportional split keeps at least one title character when its
    # share would otherwise round down to zero.
    title = "T" * 11
    obj = TestNotification(
        asset=proportional_asset, overflow=OverflowMode.UPSTREAM
    )
    chunks = obj._apply_overflow(body="x" * 2200, title=title)
    assert chunks[0].get("title") == "T"
    assert len(chunks[0].get("body")) == 99

    # A body that already fits within the cap is left untouched.
    small_asset = AppriseAsset(payload_max_size=1000)
    obj = TestNotification(asset=small_asset, overflow=OverflowMode.UPSTREAM)
    chunks = obj._apply_overflow(body=body, title="")
    assert chunks[0].get("body") == body


def test_notify_markdown_general():
    """
    API: Markdown General Testing

    """

    #
    # A little preparation
    #

    #
    # First Test: Truncated Title
    #
    class TestMarkdownNotification(NotifyBase):
        # Force our title to wrap
        title_maxlen = 0

        # Default Notify Format
        notify_format = NotifyFormat.MARKDOWN

        def __init__(self, *args, **kwargs):
            super().__init__(**kwargs)

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    # Load our object
    obj = TestMarkdownNotification()
    assert obj is not None

    # A bad header
    title = " # "
    body = "**Test Body**"

    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(body=body, title=title)
    assert len(chunks) == 1
    # whitspace is trimmed
    assert chunks[0].get("body") == "#\r\n**Test Body**"
    assert chunks[0].get("title") == ""

    # If we know our input is text however, we perform manipulation
    chunks = obj._apply_overflow(body="", title=title)
    chunks = obj._apply_overflow(body="", title="")
    chunks = obj._apply_overflow(body=body, title="")
    chunks = obj._apply_overflow(
        body=body, title=title, body_format=NotifyFormat.TEXT
    )
    assert len(chunks) == 1
    # Our title get's stripped off since it's not of valid markdown
    assert body.lstrip("\r\n\x0b\x0c").rstrip() == chunks[0].get("body")
    assert chunks[0].get("title") == ""

    # Declared Markdown turns a real title into a heading.
    real_title = "My Title"
    chunks = obj._apply_overflow(
        body=body,
        title=real_title,
        body_format=NotifyFormat.MARKDOWN,
    )
    assert len(chunks) == 1
    assert chunks[0].get("body") == f"# {real_title}\n{body}"
    assert chunks[0].get("title") == ""

    # Undeclared input keeps the title literal.
    chunks = obj._apply_overflow(body=body, title=real_title)
    assert len(chunks) == 1
    assert chunks[0].get("body") == f"{real_title}\r\n{body}"
    assert chunks[0].get("title") == ""

    # Repair a bold span left open by Markdown truncation.
    obj.body_maxlen = 6
    chunks = obj._apply_overflow(
        body="**bold text**",
        title="",
        overflow=OverflowMode.TRUNCATE,
        body_format=NotifyFormat.MARKDOWN,
    )
    assert len(chunks) == 1
    # The closing marker counts towards the limit
    assert chunks[0].get("body") == "**bo**"

    # Escape an unmatched opener when the discarded tail has no closer.
    # The added backslash counts towards the limit.
    obj.body_maxlen = 5
    chunks = obj._apply_overflow(
        body="*_a_ and a literal * elsewhere",
        title="",
        overflow=OverflowMode.TRUNCATE,
        body_format=NotifyFormat.MARKDOWN,
    )
    assert len(chunks) == 1
    assert chunks[0].get("body") == "\\*_a_"

    # Truncating a large body must use bounded lookahead.
    obj.body_maxlen = 100
    huge_body = "hello world " * 200000
    start = process_time()
    chunks = obj._apply_overflow(
        body=huge_body,
        title="",
        overflow=OverflowMode.TRUNCATE,
        body_format=NotifyFormat.MARKDOWN,
    )
    elapsed = process_time() - start
    assert len(chunks) == 1
    assert len(chunks[0].get("body")) <= 100
    assert elapsed < 10.0


@pytest.mark.parametrize(
    "notify_format, body_format, expected",
    [
        (
            NotifyFormat.HTML,
            NotifyFormat.HTML,
            "<b>Title</b><br />\r\nBody text",
        ),
        (NotifyFormat.MARKDOWN, NotifyFormat.MARKDOWN, "# Title\nBody text"),
        (NotifyFormat.MARKDOWN, None, "Title\r\nBody text"),
        (NotifyFormat.TEXT, NotifyFormat.TEXT, "Title\r\nBody text"),
    ],
)
def test_notify_title_merge_separator(notify_format, body_format, expected):
    """A title merged into the body always ends with a line break."""

    class TestNotification(NotifyBase):
        # Force the title to merge into the body
        title_maxlen = 0

        def notify(self, *args, **kwargs):
            # Pretend everything is okay
            return True

    obj = TestNotification()
    obj.notify_format = notify_format

    chunks = obj._apply_overflow(
        body="Body text", title="Title", body_format=body_format
    )
    assert len(chunks) == 1
    assert chunks[0]["title"] == ""
    assert chunks[0]["body"] == expected


@mock.patch("requests.request")
def test_notify_emoji_general(mock_request):
    """
    API: Emoji General Testing

    """

    # Prepare our response
    response = requests.Request()
    response.status_code = requests.codes.ok

    # Prepare Mock
    mock_request.return_value = response

    # Set up our emojis
    title = ":smile:"
    body = ":grin:"

    # general reference used below (using default values)
    asset = AppriseAsset()

    #
    # Test default emoji asset value
    #

    # Load our object
    ap_obj = Apprise(asset=asset)
    ap_obj.add("json://localhost")
    assert len(ap_obj) == 1

    assert bool(ap_obj.notify(title=title, body=body)) is True
    assert mock_request.call_count == 1

    details = mock_request.call_args_list[0]
    assert details[0][0] == "POST"
    dataset = json.loads(details[1]["data"])

    # No changes
    assert dataset["title"] == title
    assert dataset["message"] == body

    mock_request.reset_mock()

    #
    # Test URL over-ride while default value set in asset
    #

    # Load our object
    ap_obj = Apprise(asset=asset)
    ap_obj.add("json://localhost?emojis=no")
    assert len(ap_obj) == 1

    assert bool(ap_obj.notify(title=title, body=body)) is True
    assert mock_request.call_count == 1

    details = mock_request.call_args_list[0]
    assert details[0][0] == "POST"
    dataset = json.loads(details[1]["data"])

    # No changes
    assert dataset["title"] == title
    assert dataset["message"] == body

    mock_request.reset_mock()

    #
    # Test URL over-ride while default value set in asset pt 2
    #

    # Load our object
    ap_obj = Apprise(asset=asset)
    ap_obj.add("json://localhost?emojis=yes")
    assert len(ap_obj) == 1

    assert bool(ap_obj.notify(title=title, body=body)) is True
    assert mock_request.call_count == 1

    details = mock_request.call_args_list[0]
    assert details[0][0] == "POST"
    dataset = json.loads(details[1]["data"])

    # Emoji's are displayed
    assert dataset["title"] == "😄"
    assert dataset["message"] == "😃"

    mock_request.reset_mock()

    #
    # Test URL over-ride while default value set in asset pt 2
    #

    # Load our object
    ap_obj = Apprise(asset=asset)
    ap_obj.add("json://localhost?emojis=no")
    assert len(ap_obj) == 1

    assert bool(ap_obj.notify(title=title, body=body)) is True
    assert mock_request.call_count == 1

    details = mock_request.call_args_list[0]
    assert details[0][0] == "POST"
    dataset = json.loads(details[1]["data"])

    # No changes
    assert dataset["title"] == title
    assert dataset["message"] == body

    mock_request.reset_mock()

    #
    # Test Default Emoji settings
    #

    # Set our interpret emoji's flag
    asset = AppriseAsset(interpret_emojis=True)

    # Re-create our object
    ap_obj = Apprise(asset=asset)

    # Load our object
    ap_obj.add("json://localhost")
    assert len(ap_obj) == 1

    assert bool(ap_obj.notify(title=title, body=body)) is True
    assert mock_request.call_count == 1

    details = mock_request.call_args_list[0]
    assert details[0][0] == "POST"
    dataset = json.loads(details[1]["data"])

    # emoji's are displayed
    assert dataset["title"] == "😄"
    assert dataset["message"] == "😃"

    mock_request.reset_mock()

    #
    # With Emoji's turned on by default, the user can optionally turn them
    # off.
    #

    # Re-create our object
    ap_obj = Apprise(asset=asset)

    ap_obj.add("json://localhost?emojis=no")
    assert len(ap_obj) == 1

    assert bool(ap_obj.notify(title=title, body=body)) is True
    assert mock_request.call_count == 1

    details = mock_request.call_args_list[0]
    assert details[0][0] == "POST"
    dataset = json.loads(details[1]["data"])

    # No changes
    assert dataset["title"] == title
    assert dataset["message"] == body

    mock_request.reset_mock()

    #
    # With Emoji's turned on by default, there is no change when emojis
    # flag is set to on
    #

    # Re-create our object
    ap_obj = Apprise(asset=asset)

    ap_obj.add("json://localhost?emojis=yes")
    assert len(ap_obj) == 1

    assert bool(ap_obj.notify(title=title, body=body)) is True
    assert mock_request.call_count == 1

    details = mock_request.call_args_list[0]
    assert details[0][0] == "POST"
    dataset = json.loads(details[1]["data"])

    # emoji's are displayed
    assert dataset["title"] == "😄"
    assert dataset["message"] == "😃"

    mock_request.reset_mock()

    #
    # Enforce the disabling of emojis
    #

    # Set our interpret emoji's flag
    asset = AppriseAsset(interpret_emojis=False)

    # Re-create our object
    ap_obj = Apprise(asset=asset)

    # Load our object
    ap_obj.add("json://localhost")
    assert len(ap_obj) == 1

    assert bool(ap_obj.notify(title=title, body=body)) is True
    assert mock_request.call_count == 1

    details = mock_request.call_args_list[0]
    assert details[0][0] == "POST"
    dataset = json.loads(details[1]["data"])

    # Disabled - no emojis
    assert dataset["title"] == title
    assert dataset["message"] == body

    mock_request.reset_mock()

    #
    # Enforce the disabling of emojis
    #

    # Set our interpret emoji's flag
    asset = AppriseAsset(interpret_emojis=False)

    # Re-create our object
    ap_obj = Apprise(asset=asset)

    # Load our object
    ap_obj.add("json://localhost?emojis=yes")
    assert len(ap_obj) == 1

    assert bool(ap_obj.notify(title=title, body=body)) is True
    assert mock_request.call_count == 1

    details = mock_request.call_args_list[0]
    assert details[0][0] == "POST"
    dataset = json.loads(details[1]["data"])

    # Disabled - no emojis
    assert dataset["title"] == title
    assert dataset["message"] == body

    mock_request.reset_mock()


def _format_recorder(fmt, title_maxlen=250, body_maxlen=2000, **kwargs):
    """Build a plugin of format ``fmt`` that records every send()."""

    class RecordingNotification(NotifyBase):
        notify_format = fmt

        def __init__(self, **kw):
            super().__init__(**kw)
            self.sent = []

        def url(self, *args, **kw):
            return "recorder://"

        def send(self, body, title="", notify_type=None, **kw):
            self.sent.append(
                {
                    "title": title,
                    "body": body,
                    "body_format": kw.get("body_format"),
                }
            )
            return True

    RecordingNotification.title_maxlen = title_maxlen
    RecordingNotification.body_maxlen = body_maxlen
    return RecordingNotification(**kwargs)


def test_emojis_and_escapes_apply_before_format_conversion():
    """Emoji shortcodes and escapes survive TEXT -> MARKDOWN escaping."""

    md = _format_recorder(NotifyFormat.MARKDOWN, emojis=True)
    md_notitle = _format_recorder(
        NotifyFormat.MARKDOWN, title_maxlen=0, emojis=True
    )
    html = _format_recorder(NotifyFormat.HTML, emojis=True)

    ap_obj = Apprise()
    ap_obj.add(md)
    ap_obj.add(md_notitle)
    ap_obj.add(html)

    assert ap_obj.notify(
        title="Hi :+1:",
        body="ok :+1: :white_check_mark: a\\nb. AT&T",
        body_format=NotifyFormat.TEXT,
        interpret_escapes=True,
    )

    # Emojis and a real newline arrive; remaining punctuation is escaped.
    assert md.sent[0]["title"] == "Hi \U0001f44d"
    assert md.sent[0]["body"] == "ok \U0001f44d ✅ a\nb\\. AT&T"

    # A title blended into the body is converted the same way.
    assert md_notitle.sent[0]["body"] == (
        "# Hi \U0001f44d\nok \U0001f44d ✅ a\nb\\. AT&T"
    )

    # HTML targets now see the real newline and turn it into a break.
    assert html.sent[0]["body"] == (
        "ok&nbsp;\U0001f44d&nbsp;✅&nbsp;a<br/>b.&nbsp;AT&amp;T"
    )


def test_markdown_overflow_keeps_escape_with_its_character():
    """Split and truncate never strand an escaping backslash."""

    body = "x" * 19 + ">quoted"

    # SPLIT moves the backslash into the next chunk with its character.
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=20, overflow=OverflowMode.SPLIT
    )
    ap_obj = Apprise()
    ap_obj.add(obj)
    assert ap_obj.notify(body=body, body_format=NotifyFormat.TEXT)
    assert [s["body"] for s in obj.sent] == ["x" * 19, "\\>quoted"]

    # TRUNCATE drops the backslash that lost its character.
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=20, overflow=OverflowMode.TRUNCATE
    )
    ap_obj = Apprise()
    ap_obj.add(obj)
    assert ap_obj.notify(body=body, body_format=NotifyFormat.TEXT)
    assert [s["body"] for s in obj.sent] == ["x" * 19]

    # A complete escaped backslash pair is kept when truncating.
    ap_obj.notify(body="x" * 18 + "\\" + "y" * 5, body_format="text")
    assert obj.sent[-1]["body"] == "x" * 18 + "\\\\"


@pytest.mark.parametrize(
    "overflow", [OverflowMode.SPLIT, OverflowMode.TRUNCATE]
)
@pytest.mark.parametrize("separator", [" ", "\n"])
def test_markdown_overflow_preserves_literal_stars(overflow, separator):
    """A star after whitespace cannot close emphasis in the previous piece."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=12, overflow=overflow
    )
    assert obj.notify(
        body=f"see *.c and{separator}*.h", body_format=NotifyFormat.MARKDOWN
    )
    expected = [r"see \*.c and"]
    if overflow == OverflowMode.SPLIT:
        expected.append(r"\*.h")
    assert [s["body"] for s in obj.sent] == expected


@pytest.mark.parametrize(
    "link",
    [
        "[Release(v3)](https://example.com/docs)",
        "[wiki](https://example.com/ACME_(tool))",
        "![report](https://example.com/build_(v2)/summary.png)",
        r"[guide](https://example.com/a\)b)",
        # A lone parenthesis in a title or an <address> is not counted
        '[a](https://example.com/x "see (")',
        "[a](https://example.com/x 'see (')",
        "[a](<https://example.com/a(b>)",
        "[a](<https://example.com/a)b>)",
        # An escaped bracket, or one inside code, does not end the label
        r"[a\](b](https://example.com/x)",
        "[`a](b`](https://example.com/x)",
        # Brackets inside the label are part of it
        "[a[b]c](https://example.com/x_(v))",
        # An <address> may have a title too
        '[a](<https://example.com/a(b)> "Report")',
    ],
)
def test_markdown_split_keeps_parentheses_in_links(link):
    """A closing parenthesis inside a label or URL does not end the link."""
    body = "Build:" + link
    obj = _format_recorder(
        NotifyFormat.MARKDOWN,
        body_maxlen=len(body) - 1,
        overflow=OverflowMode.SPLIT,
    )
    assert obj.notify(body=body, body_format=NotifyFormat.MARKDOWN)
    assert [part["body"] for part in obj.sent] == ["Build:", link]


@pytest.mark.parametrize(
    "link",
    [
        "[a[b]c](https://example.com/x)",
        '[a](https://example.com/x "Title")',
        '[a](<https://example.com/x> "Title")',
    ],
)
def test_markdown_split_formats_text_after_link(link):
    """Text after a link keeps its style, even when a cut divides it."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=50, overflow=OverflowMode.SPLIT
    )
    body = f"{link}\n\n**one** two\n\n" + "**" + "word " * 12 + "end**"
    assert obj.notify(body=body, body_format=NotifyFormat.MARKDOWN)

    sent = [part["body"] for part in obj.sent]
    assert sent[0] == f"{link}\n\n**one** two"
    # Bold text that is cut in two is closed, and nothing is escaped
    assert sent[1].startswith("**word") and sent[1].endswith("word**")
    assert not any("\\" in body for body in sent)


@pytest.mark.parametrize(
    "title", ["", ' "Report"', " 'Report'", " (Report)", ' "' + "note " * 15]
)
def test_markdown_split_formats_text_after_long_link(title):
    """Text keeps its style after a link too long for one message."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=50, overflow=OverflowMode.SPLIT
    )
    end = '")' if title.endswith("note ") else ")"

    # Each size cuts the link in a different place
    for size in range(60, 116):
        obj.sent.clear()
        link = "[a](<" + "x" * size + ">" + title + end
        body = f"{link}\n\n**one** two\n\n" + "word " * 12 + "\n\n**end**"
        assert obj.notify(body=body, body_format=NotifyFormat.MARKDOWN)

        sent = [part["body"] for part in obj.sent]
        assert all(len(part) <= 50 for part in sent)
        assert "**one** two" in "\n".join(sent)
        assert sent[-1].endswith("**end**")

        # Nothing is lost but the "<" of the address, which is no longer a
        # link, and the spaces and line breaks at each cut
        plain = "".join("".join(sent).replace("\\", "").split())
        assert plain == "".join(body.replace("<", "").split())


@pytest.mark.parametrize(
    "title",
    [
        '"see [details](https://example.com) now"',
        '"it`s **new** and *"',
        "'say \"hi\" [x](y)'",
        "(see [x] and `y)",
    ],
)
def test_markdown_split_long_link_title_is_text(title):
    """Markup in the title of a link that was cut stays plain text."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=50, overflow=OverflowMode.SPLIT
    )
    for size in range(60, 116):
        obj.sent.clear()
        link = "[a](<" + "x" * size + "> " + title + ")"
        assert obj.notify(
            body=f"{link}\n\n**one** two", body_format=NotifyFormat.MARKDOWN
        )
        joined = "\n".join(part["body"] for part in obj.sent)

        # Only the text after the link still has markup
        before, found, _ = joined.partition("**one** two")
        assert found
        assert not re.search(r"(?<!\\)[`*\[]", before[1:])

        # The title is all there
        plain = "".join(before.replace("\\", "").split())
        assert plain.endswith("".join(f"{title})".split()))


def test_markdown_split_long_label_title_is_text():
    """A cut anywhere in the start of a long link leaves its title as text."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=50, overflow=OverflowMode.SPLIT
    )
    for size in range(40, 60):
        obj.sent.clear()
        link = "[" + "x" * size + '](<url> "see [d](y) `now")'
        assert obj.notify(
            body=f"{link}\n\n**one** two", body_format=NotifyFormat.MARKDOWN
        )
        joined = "\n".join(part["body"] for part in obj.sent)
        before, found, _ = joined.partition("**one** two")
        assert found

        # Only the "[" of the label may be left as it was
        assert not re.search(r"(?<!^)(?<!\\)[`\[]", before)


def test_markdown_split_code_does_not_end_bold():
    """Stars in code that was cut do not end the bold text before it."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=16, overflow=OverflowMode.SPLIT
    )
    # The first piece ends after "aa", inside the code
    body = "**not bold `aa bb** y` end\n\n**one** two"
    assert obj.notify(body=body, body_format=NotifyFormat.MARKDOWN)

    sent = [part["body"] for part in obj.sent]
    assert sent[0] == "\\*\\*not bold aa"
    assert sent[-1] == "**one** two"


@pytest.mark.parametrize("link", ['[r](<u> "never', "[r](<never", "[r](<u>"])
@pytest.mark.parametrize("fill", range(8, 13))
def test_markdown_split_unfinished_link_ends_with_paragraph(fill, link):
    """A link that is never finished does not affect later paragraphs."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=50, overflow=OverflowMode.SPLIT
    )
    words = "word " * fill
    body = f"{link}\n\n{words}\n\n**one** two\n\n{words}\n\n**end**"
    assert obj.notify(body=body, body_format=NotifyFormat.MARKDOWN)

    joined = "\n".join(part["body"] for part in obj.sent)
    assert "**one** two" in joined
    assert joined.endswith("**end**")


@pytest.mark.parametrize("body_format", [NotifyFormat.MARKDOWN, None])
def test_markdown_split_link_after_title(body_format):
    """A link too long to share a message with the title moves to the next."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN,
        title_maxlen=4,
        body_maxlen=14,
        overflow=OverflowMode.SPLIT,
    )
    obj.overflow_amalgamate_title = True

    # The title leaves room for 10 characters in the first message
    assert obj.notify(
        title="abcd", body="Hi:[x](abc_(v))", body_format=body_format
    )
    assert [part["body"] for part in obj.sent] == ["Hi:", "[x](abc_(v))"]
    assert [part["title"] for part in obj.sent] == ["abcd", ""]


def test_markdown_split_closes_emphasis_across_space():
    """A real closing star after a word still closes the first piece."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=13, overflow=OverflowMode.SPLIT
    )
    assert obj.notify(
        body="see *foo and bar*", body_format=NotifyFormat.MARKDOWN
    )
    assert [s["body"] for s in obj.sent] == ["see *foo and*", "bar"]


def test_markdown_split_looks_past_an_intraword_underscore():
    """An underscore at the lookahead limit may still be inside a word."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=7, overflow=OverflowMode.SPLIT
    )
    assert obj.notify(
        body="_hi xx abcdef_ghi", body_format=NotifyFormat.MARKDOWN
    )
    assert obj.sent[0]["body"] == r"\_hi xx"


@pytest.mark.parametrize(
    "body",
    [
        # A plain list
        "* item one\n* item two\n* item three",
        # Nested, quoted and numbered lists
        "* item one\n  * item two\n  * item three",
        "> * item one\n> * item two\n> * item three",
        "1. * item one\n2. * item two\n3. * item three",
        # A blank line between the items
        "* item one\n\n* item two\n\n* item three",
        # Emphasis inside an item
        "* *item* one\n* **item** two\n* item *three*",
    ],
)
def test_markdown_overflow_keeps_bullets(body):
    """Bullets written with a star survive a split and a truncation."""
    for overflow in (OverflowMode.SPLIT, OverflowMode.TRUNCATE):
        obj = _format_recorder(
            NotifyFormat.MARKDOWN, body_maxlen=28, overflow=overflow
        )
        assert obj.notify(body=body, body_format=NotifyFormat.MARKDOWN)
        sent = [s["body"] for s in obj.sent]

        # No star is escaped, and no text is lost by a split
        assert "\\" not in "".join(sent)
        assert body.startswith(sent[0])
        if overflow == OverflowMode.SPLIT:
            assert len(sent) > 1
            assert " ".join(sent).split() == body.split()


def test_markdown_split_bullet_inside_prefix():
    """A cut between an outer marker and its bullet does not lose it."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=8, overflow=OverflowMode.SPLIT
    )
    assert obj.notify(
        body="abcde\n> * longword", body_format=NotifyFormat.MARKDOWN
    )
    assert [s["body"] for s in obj.sent] == ["abcde", "> *", "longword"]

    # The bullet itself is what comes after the cut here
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=3, overflow=OverflowMode.SPLIT
    )
    assert obj.notify(body="> * ab", body_format=NotifyFormat.MARKDOWN)
    assert [s["body"] for s in obj.sent] == [">", "*", "ab"]


@pytest.mark.parametrize(
    "body, body_maxlen, expected",
    [
        # The number of a list is cut from its ending
        ("ab\n12345. * c", 5, ["ab", "12345", ". * c"]),
        ("ab\n12345) * c", 5, ["ab", "12345", ") * c"]),
        # A new line that begins with "." still ends the open style
        ("*hello\n. >* tail", 8, ["*hello*", ". >", "tail"]),
    ],
)
def test_markdown_split_number_ending(body, body_maxlen, expected):
    """A "." only leads up to a bullet when a list number came before it."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN,
        body_maxlen=body_maxlen,
        overflow=OverflowMode.SPLIT,
    )
    assert obj.notify(body=body, body_format=NotifyFormat.MARKDOWN)
    assert [s["body"] for s in obj.sent] == expected


@pytest.mark.parametrize(
    "between",
    [
        "\n>* item\n",
        "\n> * item\n",
        "\n- item\n",
        "\n2. item\n",
        "\n# title\n",
        "\n\n",
    ],
)
def test_markdown_new_block_ends_emphasis(between):
    """A list item, heading or blank line ends a style opened before it."""
    body = f"*hello world{between}*separate*"
    for body_maxlen in (14, 20):
        for overflow in (OverflowMode.SPLIT, OverflowMode.TRUNCATE):
            obj = _format_recorder(
                NotifyFormat.MARKDOWN,
                body_maxlen=body_maxlen,
                overflow=overflow,
            )
            assert obj.notify(body=body, body_format=NotifyFormat.MARKDOWN)
            sent = [s["body"] for s in obj.sent]
            assert sent[0].startswith("\\*hello")

            if overflow == OverflowMode.SPLIT:
                # The style that follows keeps both of its markers
                assert sent[-1].endswith("*separate*")


def test_markdown_split_trimmed_line_break():
    """A bullet is kept when the line break before it is trimmed."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=3, overflow=OverflowMode.SPLIT
    )
    assert obj.notify(body="a- \r*", body_format=NotifyFormat.MARKDOWN)
    assert [s["body"] for s in obj.sent] == ["a-", "*"]


def test_markdown_split_star_inside_line():
    """A star inside a sentence does not become a bullet at a cut."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=8, overflow=OverflowMode.SPLIT
    )
    assert obj.notify(body="total 5 * 3 is", body_format=NotifyFormat.MARKDOWN)
    assert [s["body"] for s in obj.sent] == ["total 5", r"\* 3 is"]


@pytest.mark.parametrize(
    "body, body_maxlen, expected",
    [
        # The cut lands between the backslash and the star it escapes
        (r"*foo ba\* baz qux", 9, r"\*foo ba"),
        (r"x **foo bar\*\* baz", 12, r"x \*\*foo ba"),
        (r"_foo ba\_ baz qux", 9, r"\_foo ba"),
        # A real closing star further along still closes the text
        (r"*foo ba\* baz* qux", 9, "*foo ba*"),
        # Only the first star is escaped, so the second one is real
        (r"**foo ba\** baz", 10, r"\**foo ba*"),
        # Two backslashes are a complete pair, so the star after them is real
        (r"*foo ba\\* baz qux", 10, r"*foo ba\\*"),
    ],
)
def test_markdown_truncate_escaped_marker(body, body_maxlen, expected):
    """Only a real marker past the cut closes emphasis."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN,
        body_maxlen=body_maxlen,
        overflow=OverflowMode.TRUNCATE,
    )
    assert obj.notify(body=body, body_format=NotifyFormat.MARKDOWN)
    assert [s["body"] for s in obj.sent] == [expected]


@pytest.mark.parametrize(
    "body, expected",
    [
        # Emphasis, a bullet, code and a link after a backslash line break
        ("foo bar\\\n*baz qux*", ["foo bar\\", "*baz qux*"]),
        ("foo bar\\\n* baz qux", ["foo bar\\", "* baz qux"]),
        ("foo bar\\\n`baz qux`", ["foo bar\\", "`baz qux`"]),
        ("foo bar\\\n[a](b)", ["foo bar\\", "[a](b)"]),
        # A Windows line break, and a backslash before a space
        ("foo bar\\\r\n*baz qux*", ["foo bar\\", "*baz qux*"]),
        ("foo bar\\ *baz qux*", ["foo bar\\", "*baz qux*"]),
        # An escaped star stays literal in the next piece
        ("foo bar \\*baz qux", ["foo bar", "\\*baz qux"]),
    ],
)
def test_markdown_split_after_backslash(body, expected):
    """A backslash at a cut does not change how the next piece displays."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=10, overflow=OverflowMode.SPLIT
    )
    assert obj.notify(body=body, body_format=NotifyFormat.MARKDOWN)
    assert [s["body"] for s in obj.sent] == expected


def test_markdown_split_keeps_unfinished_escape():
    """An escape cut in half still applies to the next piece."""
    obj = _format_recorder(
        NotifyFormat.MARKDOWN, body_maxlen=1, overflow=OverflowMode.SPLIT
    )
    assert obj.notify(body=r"\*a", body_format=NotifyFormat.MARKDOWN)
    assert [s["body"] for s in obj.sent] == ["\\", "*", "a"]


def test_overflow_split_leading_whitespace():
    """Split mode does not send a piece that is only whitespace."""

    # A CRLF line break straddles the 10 character limit, and the line
    # after it is longer than the limit
    body = "a" * 9 + "\r\n" + "b" * 15
    obj = _format_recorder(
        NotifyFormat.TEXT, body_maxlen=10, overflow=OverflowMode.SPLIT
    )
    ap_obj = Apprise()
    ap_obj.add(obj)
    assert ap_obj.notify(body=body)
    assert [s["body"] for s in obj.sent] == ["a" * 9, "b" * 9, "b" * 6]


def test_direct_notify_converts_declared_source_format():
    """A direct plugin call converts its declared source format."""

    # The title field is separate, so only the body is converted.
    obj = _format_recorder(NotifyFormat.HTML)
    assert obj.notify(
        body="x < y", title="A & B", body_format=NotifyFormat.TEXT
    )
    assert obj.sent[-1]["title"] == "A & B"
    assert obj.sent[-1]["body"] == "x&nbsp;&lt;&nbsp;y"
    assert obj.sent[-1]["body_format"] == NotifyFormat.HTML

    # A plain string works too, and a blended title is converted as well.
    obj = _format_recorder(NotifyFormat.MARKDOWN, title_maxlen=0)
    assert obj.notify(body="a*b", title="1. Go", body_format="text")
    assert obj.sent[-1]["body"] == "# 1\\. Go\na\\*b"

    # Without a declared source format nothing is converted.
    obj = _format_recorder(NotifyFormat.HTML)
    assert obj.notify(body="x < y")
    assert obj.sent[-1]["body"] == "x < y"

    # The payload cap is applied to the source before conversion.
    obj = _format_recorder(
        NotifyFormat.HTML, asset=AppriseAsset(payload_max_size=5)
    )
    assert obj.notify(body="<<<<<<<<<<", body_format=NotifyFormat.TEXT)
    assert obj.sent[-1]["body"] == "&lt;" * 5


def test_direct_notify_accepts_plain_string_format():
    """send() dispatch accepts a string, NotifyFormat, or None format."""

    obj = _format_recorder(NotifyFormat.HTML)

    # A plain string with passthrough disabled reaches send() untouched.
    assert (
        obj.notify(body="<b>x</b>", body_format="html", body_passthrough=False)
        is True
    )
    assert obj.sent[-1]["body"] == "<b>x</b>"

    # A plugin's result is returned as-is.
    obj.send = mock.Mock(return_value=False)
    assert (
        obj.notify(body="x", body_format="html", body_passthrough=False)
        is False
    )

    # A format-specific sender is found from a plain string.
    obj.send_html = mock.Mock(return_value=True)
    assert obj.notify(body="x", body_format="html", body_passthrough=False)
    assert obj.send_html.call_count == 1

    # No format at all falls back to send().
    assert obj._timed_send(body="x", title="", body_format=None) is False


@pytest.mark.parametrize("amalgamate", [True, False])
@pytest.mark.parametrize(
    "overflow", [OverflowMode.SPLIT, OverflowMode.TRUNCATE]
)
def test_maxlen_in_bytes(overflow, amalgamate):
    """Titles, counters and bodies are all sized in bytes when asked to."""

    class ByteNotification(NotifyBase):
        title_maxlen = 200
        body_maxlen = 1000
        maxlen_in_bytes = True
        overflow_amalgamate_title = amalgamate

    # Every letter takes two bytes
    obj = ByteNotification()
    chunks = obj._apply_overflow(
        "я" * 1500, title="т" * 150, overflow=overflow
    )

    for chunk in chunks:
        title = len(chunk["title"].encode("utf-8"))
        body = len(chunk["body"].encode("utf-8"))
        assert title <= 200
        assert body + (title if amalgamate else 0) <= 1000

    if overflow == OverflowMode.SPLIT:
        # Nothing is lost, and the counter still fits in the title
        assert "".join(chunk["body"] for chunk in chunks) == "я" * 1500
        assert chunks[0]["title"].endswith(f"[1/{len(chunks)}]")


@pytest.mark.parametrize(
    "fmt", [NotifyFormat.TEXT, NotifyFormat.HTML, NotifyFormat.MARKDOWN]
)
@pytest.mark.parametrize(
    "overflow", [OverflowMode.SPLIT, OverflowMode.TRUNCATE]
)
def test_maxlen_in_bytes_dialect(overflow, fmt):
    """Text that grows in dialect_convert() is sized in bytes again."""
    sent = []

    class ByteDialectNotification(NotifyBase):
        title_maxlen = 0
        body_maxlen = 100
        maxlen_in_bytes = True
        notify_format = fmt

        def dialect_convert(self, body, body_format=None, *args, **kwargs):
            # Every letter becomes two
            return body.replace("я", "яю")

        def send(self, body, **kwargs):
            sent.append(body)
            return True

    obj = ByteDialectNotification()
    assert obj.notify(body="я" * 200, body_format=fmt, overflow=overflow)
    assert all(len(body.encode("utf-8")) <= 100 for body in sent)

    if overflow == OverflowMode.SPLIT:
        assert "".join(sent) == "яю" * 200


@pytest.mark.parametrize("amalgamate", [True, False])
@pytest.mark.parametrize("overflow", list(OverflowMode))
def test_maxlen_in_bytes_same_rules(overflow, amalgamate):
    """Text of one byte per letter is handled the same either way."""

    class CharNotification(NotifyBase):
        title_maxlen = 200
        body_maxlen = 1000
        overflow_amalgamate_title = amalgamate

    class ByteNotification(CharNotification):
        maxlen_in_bytes = True

    body = "The backup is done. " * 200
    for title in ("", "Backup", "Backup " * 50):
        assert ByteNotification()._apply_overflow(
            body, title=title, overflow=overflow
        ) == CharNotification()._apply_overflow(
            body, title=title, overflow=overflow
        )


@pytest.mark.parametrize("in_bytes", [True, False])
@pytest.mark.parametrize("title_once", [True, False])
@pytest.mark.parametrize(
    "overflow", [OverflowMode.SPLIT, OverflowMode.TRUNCATE]
)
@pytest.mark.parametrize(
    "body",
    [
        # Bold text that is closed at the end of every piece
        "**" + "\u044f" * 500 + "**",
        # Several styles open at once
        "**a _" + "word " * 100 + "_ b**",
        # A code block, where repair adds a backslash to each symbol
        "```\n" + "a_b*c " * 100 + "\n```",
    ],
)
def test_markdown_repair_within_limit(body, overflow, title_once, in_bytes):
    """Styles closed around a cut never push a piece past the limit."""

    class MarkdownNotification(NotifyBase):
        title_maxlen = 30
        body_maxlen = 100
        maxlen_in_bytes = in_bytes
        overflow_amalgamate_title = True
        overflow_display_title_once = title_once
        notify_format = NotifyFormat.MARKDOWN

    chunks = MarkdownNotification()._apply_overflow(
        body,
        title="Backup",
        overflow=overflow,
        body_format=NotifyFormat.MARKDOWN,
        body_passthrough=False,
    )
    assert (len(chunks) > 1) is (overflow == OverflowMode.SPLIT)
    for chunk in chunks:
        text = chunk["title"] + chunk["body"]
        assert len(text.encode("utf-8") if in_bytes else text) <= 100

    if overflow == OverflowMode.SPLIT:
        # Only the markup changed; every letter still arrives
        sent = "".join(chunk["body"] for chunk in chunks)
        assert [c for c in sent if c.isalpha()] == [
            c for c in body if c.isalpha()
        ]


@pytest.mark.parametrize(
    "overflow", [OverflowMode.SPLIT, OverflowMode.TRUNCATE]
)
def test_markdown_repair_tiny_limit(overflow):
    """A limit too small for the markup still ends and sends the text."""

    class TinyNotification(NotifyBase):
        title_maxlen = 0
        body_maxlen = 2
        notify_format = NotifyFormat.MARKDOWN

    chunks = TinyNotification()._apply_overflow(
        "***abc***",
        overflow=overflow,
        body_format=NotifyFormat.MARKDOWN,
        body_passthrough=False,
    )
    assert chunks


@pytest.mark.parametrize("in_bytes", [True, False])
@pytest.mark.parametrize(
    "overflow", [OverflowMode.SPLIT, OverflowMode.TRUNCATE]
)
@pytest.mark.parametrize("title", ["", "Backup", "\u0442" * 20, "T" * 98])
def test_dialect_title_within_limit(title, overflow, in_bytes):
    """Text that grows in dialect_convert() still leaves the title room."""
    sent = []

    class DialectNotification(NotifyBase):
        title_maxlen = 98
        body_maxlen = 100
        maxlen_in_bytes = in_bytes
        overflow_amalgamate_title = True
        notify_format = NotifyFormat.TEXT

        def dialect_convert(self, body, body_format=None, *args, **kwargs):
            # Every letter becomes two
            return body.replace("a", "ab")

        def send(self, body, title="", **kwargs):
            sent.append((title, body))
            return True

    obj = DialectNotification()
    assert obj.notify(
        body="a" * 300,
        title=title,
        body_format=NotifyFormat.TEXT,
        overflow=overflow,
    )

    for title_, body in sent:
        # The title and body are joined by a line break
        text = f"{title_}\r\n{body}" if title_ and body else title_ + body
        size = len(text.encode("utf-8") if in_bytes else text)
        # A title that fills the message leaves the body its own limit
        assert size <= 100 or (len(title_) >= 98 and len(body) <= 100)

    if overflow == OverflowMode.SPLIT:
        assert "".join(body for _, body in sent) == "ab" * 300


@pytest.mark.parametrize(
    "url, code, escaped",
    [
        ("slack://T1JJ3T3L2/A1BRTD4JD/TIiajkdnlazkcOXrIdevi7FQ", "`", "\\`"),
        ("gchat://workspace/key/token", "`", "\\`"),
        ("cliq://zoho.com/general/1001.abc", "`", "`"),
        ("evolution://key@localhost/inst/15551234567", "```", "`"),
        ("whapi://tokentokentokentoken/15551234567", "```", "`"),
        ("waha://key@localhost/15551234567", "```", "`"),
    ],
    ids=["slack", "gchat", "cliq", "evolution", "whapi", "waha"],
)
def test_dialect_code_ends_in_backslash(url, code, escaped):
    """Code keeps a backslash at its end, such as a Windows folder."""
    obj = Apprise.instantiate(url)

    # The backslash is part of the code, and the bold after it still works
    assert (
        obj.dialect_convert(
            "`C:\\Temp\\` **x**", body_format=NotifyFormat.MARKDOWN
        )
        == f"{code}C:\\Temp\\{code} *x*"
    )

    # Escaped backticks outside of code never start any
    assert (
        obj.dialect_convert("\\`a\\` **x**", body_format=NotifyFormat.MARKDOWN)
        == f"{escaped}a{escaped} *x*"
    )


@pytest.mark.parametrize(
    "url",
    [
        "tgram://123456789:abcdefg_hijklmnop/12345/?mdv=v1",
        "tgram://123456789:abcdefg_hijklmnop/12345/?mdv=v2",
        "slack://T1JJ3T3L2/A1BRTD4JD/TIiajkdnlazkcOXrIdevi7FQ",
        "gchat://workspace/key/token",
        "cliq://zoho.com/general/1001.abc",
        "evolution://key@localhost/inst/15551234567",
        "whapi://tokentokentokentoken/15551234567",
        "waha://key@localhost/15551234567",
    ],
    ids=["tgram1", "tgram2", "slack", "gchat", "cliq", "evo", "whapi", "waha"],
)
@pytest.mark.parametrize(
    "body",
    [
        "a ` stray\n\nb \\` **bold**",
        "a ` stray\r\n\r\nb \\` **bold**",
        "a ` stray\r\rb \\` **bold**",
        "a ` stray\nb \\` **bold**",
        "- a ` stray\n- b \\` **bold**",
        "```\necho \\``` x\n```\n**bold**",
    ],
    ids=["paragraph", "crlf", "cr", "line", "list", "fence"],
)
def test_dialect_escaped_backtick_stays_apart(url, body):
    """An escaped backtick never closes code opened on an earlier line."""
    result = Apprise.instantiate(url).dialect_convert(
        body, body_format=NotifyFormat.MARKDOWN
    )
    # Nothing was swallowed, so the bold still ends the message
    assert result.endswith(" *bold*") or result.endswith("\n*bold*")

    # Without a fence there is no code at all
    assert body.startswith("```") or "```" not in result


def test_dialect_signal_code_ends_in_backslash():
    """Signal keeps a closing backslash apart from the end of its code."""
    obj = Apprise.instantiate("signal://localhost/+15551234567/+15557654321")
    assert (
        obj.dialect_convert(
            "`C:\\Temp\\` **x**", body_format=NotifyFormat.MARKDOWN
        )
        == "`C:\\Temp\\\u200b` **x**"
    )


@pytest.mark.parametrize("letter, size", [("a", 1), ("\u4e2d", 3)])
@pytest.mark.parametrize("title", ["", "Home"])
@pytest.mark.parametrize(
    "overflow",
    [OverflowMode.TRUNCATE, OverflowMode.SPLIT, OverflowMode.ATTACH],
)
def test_message_that_fits_is_left_alone(overflow, title, letter, size):
    """A title and body that fill the limit exactly are not changed."""

    class Shared(NotifyBase):
        title_maxlen = 250
        body_maxlen = 1024
        overflow_amalgamate_title = True
        overflow_buffer = 2
        maxlen_in_bytes = True

        def send(self, body, title="", **kwargs):
            sent.append((title, body))
            return True

    # What is left for the body, filled to the last byte
    room = 1024 - (len(title) + 2 if title else 0)
    body = letter * (room // size) + "b" * (room % size)

    sent = []
    obj = Shared(overflow=overflow)
    assert obj.notify(title=title, body=body)
    assert sent == [(title, body)]

    # One more does not fit
    sent.clear()
    assert obj.notify(title=title, body=f"{body}b") is (
        overflow != OverflowMode.ATTACH
    )
    assert (title, f"{body}b") not in sent

    if overflow == OverflowMode.TRUNCATE:
        # Only what does not fit is cut
        assert sent == [(title, body)]


@pytest.mark.parametrize("overflow", ["split", "truncate"])
@pytest.mark.parametrize("title_len", [4, 240, 250])
@pytest.mark.parametrize(
    "url, field",
    [
        ("discord://" + "0" * 24 + "/" + "B" * 64, "content"),
        ("fluxer://" + "0" * 24 + "/" + "B" * 64, "content"),
        ("feishu://" + "a" * 36, "text"),
        ("lark://" + "a" * 36, "text"),
        ("nctalk://user:pass@localhost/room", "message"),
        # Mentions are added to the end of the first message
        ("discord://" + "0" * 24 + "/" + "B" * 64 + "?ping=@here", "content"),
        ("fluxer://" + "0" * 24 + "/" + "B" * 64 + "?ping=<@12>", "content"),
    ],
)
@mock.patch("time.sleep")
@mock.patch("requests.post")
def test_title_and_body_within_limit(
    mock_post, mock_sleep, url, field, title_len, overflow
):
    """What is added to a body never puts a message over its limit."""
    mock_post.return_value = mock.Mock(
        status_code=200, content=b'{"code": 0}', headers={}
    )
    obj = Apprise.instantiate(
        f"{url}{'&' if '?' in url else '?'}overflow={overflow}"
    )
    limit = type(obj).body_maxlen
    assert obj.notify(title="t" * title_len, body="b" * (limit + 50))

    for index, call in enumerate(mock_post.call_args_list):
        payload = call.kwargs.get("data") or call.kwargs.get("json")
        if isinstance(payload, (str, bytes)):
            payload = json.loads(payload)

        text = (
            {**payload, **(payload.get("content") or {})}
            if isinstance(payload.get("content"), dict)
            else payload
        )
        assert len(text[field]) <= limit
        assert ("👉" in text[field]) is ("ping=" in url and index == 0)


def test_split_keeps_text_without_counter_room():
    """The text is still sent when a counter would leave no room for it."""

    class Tiny(NotifyBase):
        title_maxlen = 250
        body_maxlen = 2
        overflow_buffer = 2

    pieces = Tiny()._apply_overflow(
        "abcd", title="title", overflow=OverflowMode.SPLIT
    )
    assert [piece["body"] for piece in pieces] == ["ab", "cd"]
    assert {piece["title"] for piece in pieces} == {"title"}


@pytest.mark.parametrize("schema", ["discord", "fluxer"])
@pytest.mark.parametrize("title", ["", "title", "t" * 250])
@pytest.mark.parametrize("extra", ["", "&emojis=no"])
@pytest.mark.parametrize("body_format", [None, NotifyFormat.MARKDOWN])
@pytest.mark.parametrize("pings", [1, 50, 88, 90])
@mock.patch("requests.post")
def test_mentions_only_use_room_in_first_message(
    mock_post, pings, body_format, extra, title, schema
):
    """A long ping= list does not shorten the messages after the first."""
    mock_post.return_value = mock.Mock(
        status_code=200, content=b"", headers={}
    )
    mentions = [f"<@{10**17 + i}>" for i in range(pings)]
    obj = Apprise.instantiate(
        f"{schema}://{'0' * 24}/{'B' * 64}/"
        f"?overflow=split&ping={','.join(mentions)}{extra}"
    )
    words = [f"w{i:04d}" for i in range(1000)]
    with mock.patch.object(obj, "throttle"):
        assert obj.notify(
            title=title, body=" ".join(words), body_format=body_format
        )

    sent = [
        json.loads(call.kwargs["data"])["content"]
        for call in mock_post.call_args_list
    ]
    assert all(len(text) <= 2000 for text in sent)

    # Every mention is in the first message, and in no other
    assert all(mention in sent[0] for mention in mentions)
    assert not any("<@" in text for text in sent[1:])

    # All of the text arrives, without needing extra messages for it
    assert re.findall(r"w[0-9]{4}", " ".join(sent)) == words
    assert len(sent) <= 5


@pytest.mark.parametrize("schema", ["discord", "fluxer"])
@pytest.mark.parametrize("title", ["", "title"])
@pytest.mark.parametrize("overflow", ["split", "truncate"])
@mock.patch("requests.post")
def test_mentions_over_the_limit(mock_post, overflow, title, schema):
    """A ping= list too long to send does not affect the other messages."""
    mock_post.return_value = mock.Mock(
        status_code=200, content=b"", headers={}
    )
    mentions = [f"<@{10**17 + i}>" for i in range(120)]
    obj = Apprise.instantiate(
        f"{schema}://{'0' * 24}/{'B' * 64}/"
        f"?overflow={overflow}&ping={','.join(mentions)}"
    )
    with mock.patch.object(obj, "throttle"):
        obj.notify(title=title, body="word " * 1200)

    sent = [
        json.loads(call.kwargs["data"])["content"]
        for call in mock_post.call_args_list
    ]

    # The mentions are still sent, so the service can report the problem
    assert all(mention in sent[0] for mention in mentions)
    assert all(len(text) <= 2000 for text in sent[1:])
    assert len(sent) <= (1 if overflow == "truncate" else 5)


@pytest.mark.parametrize("schema", ["discord", "fluxer"])
@pytest.mark.parametrize("overflow", ["truncate", "attach"])
@mock.patch("requests.post")
def test_mentions_leave_room_in_single_message(mock_post, overflow, schema):
    """Mentions count towards the limit when only one message is sent."""
    mock_post.return_value = mock.Mock(
        status_code=200, content=b"", headers={}
    )
    mentions = [f"<@{10**17 + i}>" for i in range(80)]
    obj = Apprise.instantiate(
        f"{schema}://{'0' * 24}/{'B' * 64}/"
        f"?overflow={overflow}&ping={','.join(mentions)}"
    )
    with mock.patch.object(obj, "throttle"):
        assert obj.notify(title="title", body="b" * 500)

    text = json.loads(mock_post.call_args_list[0].kwargs["data"])["content"]
    assert len(text) <= 2000
    assert mentions[-1] in text
    assert mock_post.call_count == (1 if overflow == "truncate" else 2)
