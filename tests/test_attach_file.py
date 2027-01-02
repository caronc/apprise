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

# Disable logging for a cleaner testing output
import asyncio
from concurrent.futures import ThreadPoolExecutor
import gc
import logging
import ntpath
import os
from os.path import dirname, join
import re
import time
from unittest import mock
import urllib
import weakref

import pytest

from apprise import AppriseAttachment, exception
from apprise.attachment.base import AttachBase
from apprise.attachment.file import AttachFile
from apprise.common import ContentLocation

logging.disable(logging.CRITICAL)

TEST_VAR_DIR = join(dirname(__file__), "var")


def test_attach_file_parse_url():
    """
    API: AttachFile().parse_url()

    """

    # bad entry
    assert AttachFile.parse_url("garbage://") is None

    # no file path specified
    assert AttachFile.parse_url("file://") is None


def test_attach_file_url_slashes():
    """A Windows path is written to its URL with forward slashes."""
    # Load the paths the way Windows would read them
    with (
        mock.patch("os.path.normpath", ntpath.normpath),
        mock.patch("os.sep", "\\"),
    ):
        absolute = AttachFile("/tmp/keyfile.json")
        drive = AttachFile("C:\\tmp\\keyfile.json")

    # No %5C (an encoded backslash) is ever written
    assert absolute.url() == "file:///tmp/keyfile.json"
    assert drive.url() == "file://C%3A/tmp/keyfile.json"

    # The URL still loads back to a usable path
    assert AttachFile.parse_url(drive.url())["path"] == "C:/tmp/keyfile.json"


def test_file_expiry(tmpdir):
    """
    API: AttachFile Expiry
    """
    path = join(TEST_VAR_DIR, "apprise-test.gif")
    image = tmpdir.mkdir("apprise_file").join("test.jpg")
    with open(path, "rb") as data:
        image.write(data)

    aa = AppriseAttachment.instantiate(str(image), cache=30)

    # Our file is now available
    assert aa.exists()

    # Our second call has the file already downloaded, but now compares
    # it's date against when we consider it to have expire.  We're well
    # under 30 seconds here (our set value), so this will succeed
    assert aa.exists()

    with mock.patch("time.time", return_value=time.time() + 31):
        # This will force a re-download as our cache will have
        # expired
        assert aa.exists()

    with mock.patch("time.time", side_effect=OSError):
        # We will throw an exception
        assert aa.exists()


def test_attach_open_missing(tmpdir):
    """A file that disappears after being checked raises an OSError."""
    path = tmpdir.join("gone.txt")
    path.write("content")

    attach = AppriseAttachment.instantiate(str(path))
    assert attach

    # The file goes away between the check and the open
    path.remove()

    with pytest.raises(exception.AppriseFileNotFound) as error:
        attach.open()

    # Plugins catch OSError around open(), so they handle this too
    assert isinstance(error.value, OSError)

    # base64() reports it the same way
    with pytest.raises(exception.AppriseFileNotFound):
        attach.base64()


def test_attach_mimetype():
    """
    API: AttachFile MimeType()

    """
    # Simple gif test
    path = join(TEST_VAR_DIR, "apprise-test.gif")
    response = AppriseAttachment.instantiate(path)
    assert isinstance(response, AttachFile)
    assert response.path == path
    assert response.name == "apprise-test.gif"
    assert response.mimetype == "image/gif"

    # Force mimetype
    response._mimetype = None
    response.detected_mimetype = None

    assert response.mimetype == "image/gif"

    # The type is unknown without a filename to work it out from
    response.detected_mimetype = None
    response.detected_name = None
    assert response.mimetype == "application/octet-stream"


def test_attach_file():
    """
    API: AttachFile()

    """
    # Simple gif test
    path = join(TEST_VAR_DIR, "apprise-test.gif")
    response = AppriseAttachment.instantiate(path)
    assert isinstance(response, AttachFile)
    assert response.path == path
    assert response.name == "apprise-test.gif"
    assert response.mimetype == "image/gif"
    # Download is successful and has already been called by now; below pulls
    # results from cache
    assert response.download()

    with mock.patch("os.path.isfile", side_effect=OSError):
        assert response.exists() is False

    with mock.patch("os.path.isfile", return_value=False):
        assert response.exists() is False

    # Test that our file exists
    assert response.exists() is True
    response.cache = True
    # Leverage always-cached flag
    assert response.exists() is True

    # On Windows, it is:
    #  `file://D%3A/a/apprise/apprise/test/var/apprise-test.gif`
    path_in_url = urllib.parse.quote(path.replace(os.sep, "/"))
    assert response.url().startswith(f"file://{path_in_url}")

    # No mime-type and/or filename over-ride was specified, so it
    # won't show up in the generated URL
    assert re.search(r"[?&]mime=", response.url()) is None
    assert re.search(r"[?&]name=", response.url()) is None

    # Test case where location is simply set to INACCESSIBLE
    # Below is a bad example, but it proves the section of code properly works.
    # Ideally a server admin may wish to just disable all File based
    # attachments entirely. In this case, they simply just need to change the
    # global singleton at the start of their program like:
    #
    # import apprise
    # apprise.attachment.AttachFile.location = \
    #       apprise.ContentLocation.INACCESSIBLE
    #
    response = AppriseAttachment.instantiate(path)
    assert isinstance(response, AttachFile)
    response.location = ContentLocation.INACCESSIBLE
    assert response.path is None
    # Downloads just don't work period
    assert response.download() is False

    # File handling (even if image is set to maxium allowable)
    response = AppriseAttachment.instantiate(path)
    assert isinstance(response, AttachFile)
    with mock.patch("os.path.getsize", return_value=AttachBase.max_file_size):
        # It will still work
        assert response.path == path

    # File handling when size is to large
    response = AppriseAttachment.instantiate(path)
    assert isinstance(response, AttachFile)
    with mock.patch(
        "os.path.getsize", return_value=AttachBase.max_file_size + 1
    ):
        # We can't work in this case
        assert response.path is None

    # File handling when image is not available
    response = AppriseAttachment.instantiate(path)
    assert isinstance(response, AttachFile)
    with mock.patch("os.path.isfile", return_value=False):
        # This triggers a full check and will fail the isfile() check
        assert response.path is None

    # The call to AttachBase.path automatically triggers a call to download()
    # but this same is done with a call to AttachBase.name as well.  Above
    # test cases reference 'path' right after instantiation; here we reference
    # 'name'
    response = AppriseAttachment.instantiate(path)
    assert response.name == "apprise-test.gif"
    assert response.path == path
    assert response.mimetype == "image/gif"
    # No mime-type and/or filename over-ride was specified, so therefore it
    # won't show up in the generated URL
    assert re.search(r"[?&]mime=", response.url()) is None
    assert re.search(r"[?&]name=", response.url()) is None

    # continuation to cheking 'name' instead of 'path' first where our call
    # to download() fails
    response = AppriseAttachment.instantiate(path)
    assert isinstance(response, AttachFile)
    with mock.patch("os.path.isfile", return_value=False):
        # This triggers a full check and will fail the isfile() check
        assert response.name is None

    # The call to AttachBase.path automatically triggers a call to download()
    # but this same is done with a call to AttachBase.mimetype as well.  Above
    # test cases reference 'path' right after instantiation; here we reference
    # 'mimetype'
    response = AppriseAttachment.instantiate(path)
    assert response.mimetype == "image/gif"
    assert response.name == "apprise-test.gif"
    assert response.path == path
    # No mime-type and/or filename over-ride was specified, so therefore it
    # won't show up in the generated URL
    assert re.search(r"[?&]mime=", response.url()) is None
    assert re.search(r"[?&]name=", response.url()) is None

    # continuation to cheking 'name' instead of 'path' first where our call
    # to download() fails
    response = AppriseAttachment.instantiate(path)
    assert isinstance(response, AttachFile)
    with mock.patch("os.path.isfile", return_value=False):
        # download() fails so we don't have a mimetpe
        assert response.mimetype is None
        assert response.name is None
        assert response.path is None
        # This triggers a full check and will fail the isfile() check

    # Force a mime-type and new name
    response = AppriseAttachment.instantiate(
        "file://{}?mime={}&name={}".format(path, "image/jpeg", "test.jpeg")
    )
    assert isinstance(response, AttachFile)
    assert response.path == path
    assert response.name == "test.jpeg"
    assert response.mimetype == "image/jpeg"
    assert re.search(r"[?&]mime=image/jpeg", response.url(), re.I)
    assert re.search(r"[?&]name=test\.jpeg", response.url(), re.I)

    # Test hosted configuration and that we can't add a valid file
    aa = AppriseAttachment(location=ContentLocation.HOSTED)
    # No entries defined yet
    assert bool(aa) is False
    assert aa.sync() is False

    # Entry count does not impact sync if told to act that way
    assert aa.sync(abort_if_empty=False) is True
    assert aa.add(path) is False

    response = AppriseAttachment.instantiate(path)
    assert len(response) > 0

    # Get file
    assert response.download()

    # Test the inability to get our file size
    with mock.patch("os.path.getsize", side_effect=(0, OSError)):
        assert len(response) == 0

    # get file again
    assert response.download()
    with mock.patch("os.path.isfile", return_value=True):
        response.cache = True
        with mock.patch("os.path.getsize", side_effect=OSError):
            assert len(response) == 0


def test_attach_file_base64():
    """
    API: AttachFile() with base64 encoding

    """

    # Simple gif test
    path = join(TEST_VAR_DIR, "apprise-test.gif")
    response = AppriseAttachment.instantiate(path)
    assert isinstance(response, AttachFile)
    assert response.name == "apprise-test.gif"
    assert response.mimetype == "image/gif"

    # now test our base64 output
    assert isinstance(response.base64(), str)
    # No encoding if we choose
    assert isinstance(response.base64(encoding=None), bytes)

    # Error cases:
    with (
        mock.patch("os.path.isfile", return_value=False),
        pytest.raises(exception.AppriseFileNotFound),
    ):
        response.base64()

    with mock.patch(
        "builtins.open",
        new_callable=mock.mock_open,
        read_data="mocked file content",
    ) as mock_file:
        mock_file.side_effect = FileNotFoundError
        with pytest.raises(exception.AppriseFileNotFound):
            response.base64()

        mock_file.side_effect = OSError
        with pytest.raises(exception.AppriseDiskIOError):
            response.base64()


def test_attach_file_open_handles(tmpdir):
    """Checking a file again never closes handles opened earlier."""
    path = tmpdir.join("old.txt")
    path.write("content")

    # Built directly, so it keeps the default cache of 600 seconds.  The
    # file is older than that, so each lookup checks it again.
    old = time.time() - 3600
    os.utime(str(path), (old, old))
    attach = AttachFile(str(path))

    # One service opens the file, then reads its details
    fp = attach.open()
    assert attach.name == "old.txt"
    assert attach.mimetype == "text/plain"

    # Another service checks the same file for the first time
    assert attach.download() is True

    # The handle opened first can still be read
    assert not fp.closed
    assert fp.read() == b"content"
    fp.close()


def test_attach_file_removed_during_check(tmpdir):
    """A file removed while it is being checked is reported missing."""
    path = tmpdir.join("gone.txt")
    attach = AttachFile(str(path))

    # The file passes the first check, then is gone when sized up
    with mock.patch("os.path.isfile", return_value=True):
        assert attach.download() is False

    assert not attach


@pytest.mark.skipif(
    not hasattr(os, "symlink") or os.name == "nt",
    reason="Requires symbolic link support",
)
def test_attach_file_link_keeps_name(tmpdir):
    """A file named through a link is sent under the name it was given."""
    target = tmpdir.join("report-2026.log")
    target.write("content")
    link = tmpdir.join("latest.log")
    os.symlink(str(target), str(link))

    attach = AppriseAttachment(str(link))
    assert len(attach) == 1

    # It is read from the file the link leads to, under the link's name
    assert attach[0].path == str(target)
    assert attach[0].name == "latest.log"


def test_attach_file_shared_by_async_tasks(tmpdir):
    """Async tasks only close their own file, in whatever order they end."""
    path = tmpdir.join("file.txt")
    path.write("content")
    attach = AttachFile(str(path), cache=True)

    async def first(entered, leave):
        with attach as fp:
            entered.set()
            await leave.wait()
            assert fp.read() == b"content"

        assert fp.closed

    async def main():
        entered, leave = asyncio.Event(), asyncio.Event()
        task = asyncio.create_task(first(entered, leave))
        await entered.wait()

        # Start second, and still be reading once the first is done
        with attach as fp:
            leave.set()
            await task
            assert fp.read() == b"content"

        assert fp.closed

    asyncio.run(main())


def test_attach_file_with_ended_by_another_thread(tmpdir):
    """A with statement can be ended by another thread without an error."""
    path = tmpdir.join("file.txt")
    path.write("content")
    attach = AttachFile(str(path), cache=True)

    with ThreadPoolExecutor() as pool:
        fp = pool.submit(attach.__enter__).result(timeout=10)

    attach.__exit__(None, None, None)
    assert not fp.closed

    # A file that belongs to a different attachment is left alone
    with AttachFile(str(path)) as other:
        attach.__exit__(None, None, None)
        assert other.read() == b"content"

    assert other.closed

    # The first file is closed along with its attachment
    assert fp.read() == b"content"
    attach.invalidate()
    assert fp.closed


def test_attach_file_details_during_invalidate(tmpdir):
    """Content removed while its details are read is reported missing."""
    path = tmpdir.join("file.txt")
    path.write("content")
    attach = AttachFile(str(path))

    class RemovedPath(str):
        """A path that is cleared right after it is first looked at."""

        def __bool__(self):
            attach.invalidate()
            return True

    for details, expected in (
        (lambda: attach.name, None),
        (lambda: attach.mimetype, None),
        (lambda: len(attach), 0),
    ):
        attach.download_path = RemovedPath(path)
        assert details() == expected


@pytest.mark.parametrize("cache", [False, 0])
@pytest.mark.parametrize("age", [0, -3600])
def test_attach_file_size_checked_without_cache(tmpdir, age, cache):
    """With no cache, a file that grows too large is refused right away."""
    path = tmpdir.join("file.txt")
    path.write("small")
    attach = AttachFile(str(path), cache=cache)
    attach.max_file_size = 10
    attach.open().close()

    # Its date makes no difference, even one that is in the future
    path.write("much too large")
    modified = time.time() - age
    os.utime(str(path), (modified, modified))
    with pytest.raises(exception.AppriseFileNotFound):
        attach.open()


# A recorded warning would hold on to the forgotten file
@pytest.mark.filterwarnings("ignore::ResourceWarning")
def test_attach_file_forgotten_handles_released(tmpdir):
    """Forgotten handles are not kept; open ones are closed for you."""
    path = tmpdir.join("file.txt")
    path.write("content")
    attach = AttachFile(str(path), cache=True)

    # A send that fails part way through can forget to close its file
    fp = attach.open()
    forgotten = weakref.ref(fp)
    del fp
    gc.collect()
    assert forgotten() is None

    # A handle the caller left open is still tracked
    fp = attach.open()
    assert [ref() for ref in attach._AttachBase__pointers] == [fp]

    # ... and is closed when the attachment is released
    attach.invalidate()
    assert fp.closed
