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
import logging
import re
import urllib

import pytest

from apprise import AppriseAttachment, exception
from apprise.attachment.base import AttachBase
from apprise.attachment.memory import AttachMemory
from apprise.common import ContentLocation
from apprise.exception import AppriseImproperlyConfigured

logging.disable(logging.CRITICAL)


def test_attach_memory_parse_url():
    """
    API: AttachMemory().parse_url()

    """

    # Bad Entry
    assert AttachMemory.parse_url(object) is None

    # Our filename is detected automatically
    assert AttachMemory.parse_url("memory://")

    # pass our content in as a string
    mem = AttachMemory(content="string")
    # it loads a string type by default
    assert mem.mimetype == "text/plain"
    # Our filename is automatically generated (with .txt)
    assert re.match(r"^[a-z0-9-]+\.txt$", mem.name, re.I)

    # open our file
    with mem as fp:
        assert fp.getbuffer().nbytes == len(mem)

    # pass our content in as a string
    mem = AttachMemory(
        content="<html/>", name="test.html", mimetype="text/html"
    )
    # it loads a string type by default
    assert mem.mimetype == "text/html"
    assert mem.name == "test.html"

    # Stub function
    assert mem.download()

    with pytest.raises(AppriseImproperlyConfigured):
        # garbage in, garbage out
        AttachMemory(content=3)

    # Bytes-like content (e.g. a bytearray buffer or a memoryview over
    # an mmap) is accepted and copied, so later mutation of the
    # caller's buffer does not change the attachment
    buffer = bytearray(b"binary-data")
    mem_bytes_like = AttachMemory(content=buffer, name="raw.dat")
    buffer[:] = b"changed-data"
    with mem_bytes_like.open() as fp:
        assert fp.read() == b"binary-data"

    mem_bytes_like = AttachMemory(
        content=memoryview(b"binary-data"), name="raw.dat"
    )
    with mem_bytes_like.open() as fp:
        assert fp.read() == b"binary-data"

    # Each open call returns an independent pointer to our data.
    first = mem.open()
    second = mem.open()
    assert first is not second
    assert first.read(1) == b"<"
    assert second.read() == b"<html/>"

    # Closing one pointer does not affect another or the attachment.
    with first:
        assert first.read() == b"html/>"
    assert first.closed is True
    assert second.closed is False
    assert second.read() == b""

    # The attachment remains readable after its prior pointers are closed.
    second.close()
    with mem.open() as pointer:
        assert pointer.read() == b"<html/>"
    assert pointer.closed is True
    with mem.open() as pointer:
        assert pointer.read() == b"<html/>"

    # pass our content in as a string
    mem = AttachMemory(content=b"binary-data", name="raw.dat")
    # it loads a string type by default
    assert mem.mimetype == "application/octet-stream"
    assert mem.name == "raw.dat"

    # pass our content in as a string
    mem = AttachMemory(content=b"binary-data")
    # it loads a string type by default
    assert mem.mimetype == "application/octet-stream"
    # Our filename is automatically generated (with .dat)
    assert re.match(r"^[a-z0-9-]+\.dat$", mem.name, re.I)


def test_attach_memory():
    """
    API: AttachMemory()

    """
    # A url we can test with
    fname = "testfile"
    url = f"memory:///ignored/path/{fname}"

    # Simple gif test
    response = AppriseAttachment.instantiate(url)
    assert isinstance(response, AttachMemory)

    # There is no path yet as we haven't written anything to our memory object
    # yet
    assert response.path is None
    assert bool(response) is False

    with response as memobj:
        memobj.write(b"content")

    # Memory object defaults
    assert response.name == fname
    assert response.path == response.name
    assert response.mimetype == "application/octet-stream"
    assert bool(response) is True

    #
    fname_in_url = urllib.parse.quote(response.name)
    assert response.url().startswith(f"memory://{fname_in_url}")

    # Mime is always part of url
    assert re.search(r"[?&]mime=", response.url()) is not None

    # Test case where location is simply set to INACCESSIBLE
    # Below is a bad example, but it proves the section of code properly works.
    # Ideally a server admin may wish to just disable all File based
    # attachments entirely. In this case, they simply just need to change the
    # global singleton at the start of their program like:
    #
    # import apprise
    # apprise.attachment.AttachMemory.location = \
    #       apprise.ContentLocation.INACCESSIBLE
    #
    response = AppriseAttachment.instantiate(url)
    assert isinstance(response, AttachMemory)
    with response as memobj:
        memobj.write(b"content")

    response.location = ContentLocation.INACCESSIBLE
    assert response.path is None
    # Downloads just don't work period
    assert response.download() is False

    # File handling (even if image is set to maxium allowable)
    response = AppriseAttachment.instantiate(url)
    assert isinstance(response, AttachMemory)
    with response as memobj:
        memobj.write(b"content")

    # Memory handling when size is to large
    response = AppriseAttachment.instantiate(url)
    assert isinstance(response, AttachMemory)
    with response as memobj:
        memobj.write(b"content")

    # Test case where we exceed our defined max_file_size in memory
    prev_value = AttachBase.max_file_size
    AttachBase.max_file_size = len(response) - 1
    # We can't work in this case
    assert response.path is None
    assert response.download() is False

    # Restore our file_size
    AttachBase.max_file_size = prev_value

    response = AppriseAttachment.instantiate(
        "memory://apprise-file.gif?mime=image/gif"
    )
    assert isinstance(response, AttachMemory)
    with response as memobj:
        memobj.write(b"content")

    assert response.name == "apprise-file.gif"
    assert response.path == response.name
    assert response.mimetype == "image/gif"
    # No mime-type and/or filename over-ride was specified, so therefore it
    # won't show up in the generated URL
    assert re.search(r"[?&]mime=", response.url()) is not None
    assert "image/gif" in response.url()

    # Force a mime-type and new name
    response = AppriseAttachment.instantiate(
        "memory://{}?mime={}&name={}".format(
            "ignored.gif", "image/jpeg", "test.jpeg"
        )
    )
    assert isinstance(response, AttachMemory)
    with response as memobj:
        memobj.write(b"content")

    assert response.name == "test.jpeg"
    assert response.path == response.name
    assert response.mimetype == "image/jpeg"
    # We will match on mime type now  (%2F = /)
    assert re.search(r"[?&]mime=image/jpeg", response.url(), re.I)
    assert response.url().startswith("memory://test.jpeg")

    # A memory object the program built itself is still accepted when the
    # deprecated hosted location is set; only text paths are checked
    aa = AppriseAttachment(location=ContentLocation.HOSTED)
    assert aa.add(response) is True

    # now test our base64 output
    assert isinstance(response.base64(), str)
    # No encoding if we choose
    assert isinstance(response.base64(encoding=None), bytes)

    response.invalidate()
    with pytest.raises(exception.AppriseFileNotFound):
        response.base64()


def test_attach_memory_open_reusable():
    """
    API: AttachMemory().open() returns a reusable handle

    """
    mem = AttachMemory(content=b"content")

    # Closing a handle returned by open() (as a `with` block does)
    # must not affect the attachment itself
    with mem.open() as fp:
        assert fp.read() == b"content"

    # The attachment is still usable afterwards
    assert bool(mem) is True
    assert len(mem) == len(b"content")
    assert mem.exists() is True

    # A second open() call still works and returns the full content
    with mem.open() as fp:
        assert fp.read() == b"content"

    # Each call to open() hands back an independent object
    assert mem.open() is not mem.open()


def test_attach_memory_invalidate_closed_buffer():
    """
    API: AttachMemory().invalidate() on an already-closed buffer

    """
    mem = AttachMemory(content=b"content")

    # Simulate our internal buffer already being closed
    mem._data.close()

    # invalidate() must not attempt to truncate a closed buffer
    mem.invalidate()


def test_attach_memory_shared_reads():
    """Readers of one memory attachment never disturb each other."""
    mem = AttachMemory(content=b"0123456789")

    # One service is part way through reading the content
    with mem as fp1:
        assert fp1.read(4) == b"0123"

        # Another service reads it all at the same time
        with mem as fp2:
            assert fp2.read() == b"0123456789"

        assert mem.base64(encoding=None) == b"MDEyMzQ1Njc4OQ=="
        assert mem.base64() == "MDEyMzQ1Njc4OQ=="

        # The first service carries on where it left off
        assert fp2.closed
        assert fp1.read() == b"456789"

    # Each copy is closed when its block ends; the content is kept
    assert fp1.closed
    assert mem


def test_attach_memory_fill_with():
    """An empty memory attachment can be filled through a with block."""
    mem = AttachMemory()
    assert not mem

    with mem as fp:
        fp.write(b"content")

    # What was written is now the attachment's content
    assert mem
    assert mem.base64(encoding=None) == b"Y29udGVudA=="
    with mem.open() as fp:
        assert fp.read() == b"content"


def test_attach_memory_read_while_filling():
    """Reading a memory attachment never moves the writer's position."""
    mem = AttachMemory()

    with mem as fp:
        fp.write(b"abc")

        # Something reads the content part way through filling it
        with mem.open() as reader:
            assert reader.read() == b"abc"

        fp.write(b"def")

    assert mem.base64(encoding=None) == b"YWJjZGVm"


def test_attach_memory_nested_after_invalidate():
    """A nested with block only closes its own reader."""
    mem = AttachMemory(content=b"content")

    with mem as outer:
        # The content is removed while it is still being read
        mem.invalidate()

        with mem as inner:
            inner.write(b"new")

        # The first reader still has its own copy
        assert outer.read() == b"content"

    assert outer.closed
    assert mem.base64(encoding=None) == b"bmV3"
