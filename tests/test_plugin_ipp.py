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
import os
import re
from unittest import mock

from helpers import (
    IPP_NOT_FOUND,
    IPP_OK,
    AppriseURLTester,
    ipp_decode,
)
import requests

from apprise import Apprise, AppriseAttachment
from apprise.plugins.ipp import NotifyIPP

logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")

# IPP replies: version 1.1, a status code, request id 1, end of attributes
IPP_UNMAPPED = b"\x01\x01\x04\x20\x00\x00\x00\x01\x03"

# Our Testing URLs
apprise_url_tests = (
    (
        "ipp://",
        {
            "instance": None,
        },
    ),
    (
        "ipps://",
        {
            "instance": None,
        },
    ),
    (
        "ipp://:@/",
        {
            "instance": None,
        },
    ),
    (
        "ipp://printer",
        {
            "instance": NotifyIPP,
            "requests_response_text": IPP_OK,
            # The IPP Everywhere path is written out
            "privacy_url": "ipp://printer/ipp/print",
        },
    ),
    (
        "ipp://printer:631/",
        {
            "instance": NotifyIPP,
            "requests_response_text": IPP_OK,
            # The default port is left out
            "privacy_url": "ipp://printer:631/ipp/print",
        },
    ),
    (
        "ipps://user:pass@printer:8631/printers/office",
        {
            "instance": NotifyIPP,
            "requests_response_text": IPP_OK,
            "privacy_url": "ipps://user:****@printer:8631/printers/office",
        },
    ),
    (
        "ipp://user@printer/ipp/print",
        {
            "instance": NotifyIPP,
            "requests_response_text": IPP_OK,
            "privacy_url": "ipp://user@printer/ipp/print",
        },
    ),
    (
        # The printer refused the job with a status we can explain
        "ipp://printer",
        {
            "instance": NotifyIPP,
            "requests_response_text": IPP_NOT_FOUND,
            "response": False,
            # HTTP worked, but the IPP reply did not
            "requests_response_code": requests.codes.ok,
        },
    ),
    (
        # The printer refused the job with a status we have no text for
        "ipp://printer",
        {
            "instance": NotifyIPP,
            "requests_response_text": IPP_UNMAPPED,
            "response": False,
            # HTTP worked, but the IPP reply did not
            "requests_response_code": requests.codes.ok,
        },
    ),
    (
        # A reply that echoes another request id is not ours
        "ipp://printer",
        {
            "instance": NotifyIPP,
            "requests_response_text": b"\x01\x01\x00\x00\x00\x00\x00\x02\x03",
            "response": False,
            "requests_response_code": requests.codes.ok,
        },
    ),
    (
        # A reply without an end of attributes tag is not IPP
        "ipp://printer",
        {
            "instance": NotifyIPP,
            "requests_response_text": b"\x01\x01\x00\x00\x00\x00\x00\x01",
            "response": False,
            "requests_response_code": requests.codes.ok,
        },
    ),
    (
        # Four zero bytes look like a success code, but are not IPP
        "ipp://printer",
        {
            "instance": NotifyIPP,
            "requests_response_text": b"\x00\x00\x00\x00",
            "response": False,
            "requests_response_code": requests.codes.ok,
        },
    ),
    (
        # An IPP version that does not exist
        "ipp://printer",
        {
            "instance": NotifyIPP,
            "requests_response_text": b"\x09\x01\x00\x00\x00\x00\x00\x01\x03",
            "response": False,
            "requests_response_code": requests.codes.ok,
        },
    ),
    (
        # The reply is too short to be IPP
        "ipp://printer",
        {
            "instance": NotifyIPP,
            "requests_response_text": "",
            "response": False,
            # HTTP worked, but the IPP reply did not
            "requests_response_code": requests.codes.ok,
        },
    ),
    (
        "ipp://printer",
        {
            "instance": NotifyIPP,
            "response": False,
            "requests_response_code": requests.codes.internal_server_error,
        },
    ),
    (
        "ipp://printer",
        {
            "instance": NotifyIPP,
            "response": False,
            "requests_response_code": 999,
        },
    ),
    (
        "ipp://printer",
        {
            "instance": NotifyIPP,
            "test_requests_exceptions": True,
        },
    ),
)


def _ok(content=IPP_OK):
    """Return a mocked HTTP 200 reply holding ``content``."""
    response = mock.Mock()
    response.status_code = requests.codes.ok
    response.content = content
    return response


def test_plugin_ipp_urls():
    """NotifyIPP() Apprise URLs."""

    # Run our general tests
    AppriseURLTester(tests=apprise_url_tests).run_all()


@mock.patch("requests.post")
def test_plugin_ipp_print_job(mock_post):
    """NotifyIPP() builds a valid Print-Job request."""
    mock_post.return_value = _ok()

    obj = Apprise.instantiate("ipps://alice:secret@printer.local:8631/")
    assert isinstance(obj, NotifyIPP)
    assert obj.notify(title="Disk & <Space>", body="Running (low)") is True

    # One job was posted over https to the default printer path
    assert mock_post.call_count == 1
    url = mock_post.call_args[0][0]
    assert url == "https://printer.local:8631/ipp/print"

    kwargs = mock_post.call_args[1]
    assert kwargs["auth"] == ("alice", "secret")
    assert kwargs["headers"]["Content-Type"] == "application/ipp"

    # Version 1.1, Print-Job, request id 1, operation attributes
    payload = kwargs["data"]
    assert payload[:9] == b"\x01\x01\x00\x02\x00\x00\x00\x01\x01"

    attributes, document = ipp_decode(payload)
    assert attributes == {
        "attributes-charset": "utf-8",
        "attributes-natural-language": "en",
        "printer-uri": "ipps://printer.local:8631/ipp/print",
        "requesting-user-name": "alice",
        "job-name": "Disk & <Space>",
        "document-format": "application/pdf",
    }

    # The document is a PDF holding the escaped text
    assert document.startswith(b"%PDF-1.4\n")
    assert document.endswith(b"%%EOF\n")
    assert b"/F2 10 Tf (Disk & <Space>) '" in document
    assert b"/F1 10 Tf (Running \\(low\\)) '" in document

    # Without a user, Apprise names itself and the job
    mock_post.reset_mock()
    obj = Apprise.instantiate("ipp://printer.local/printers/My%20Office")
    assert obj.notify(body="body only") is True

    url = mock_post.call_args[0][0]
    assert url == "http://printer.local:631/printers/My%20Office"
    assert mock_post.call_args[1]["auth"] is None

    attributes, _ = ipp_decode(mock_post.call_args[1]["data"])
    assert attributes["printer-uri"] == (
        "ipp://printer.local:631/printers/My%20Office"
    )
    assert attributes["requesting-user-name"] == obj.app_id
    assert attributes["job-name"] == obj.app_id


@mock.patch("requests.post")
def test_plugin_ipp_job_name(mock_post):
    """NotifyIPP() trims job names to 255 bytes."""
    mock_post.return_value = _ok()

    obj = Apprise.instantiate("ipp://printer")

    # Each character is 3 bytes, so the cut falls inside one
    assert obj.notify(title="€" * 200, body="body") is True

    attributes, _ = ipp_decode(mock_post.call_args[1]["data"])
    assert attributes["job-name"] == "€" * 85


@mock.patch("requests.post")
def test_plugin_ipp_attachments(mock_post):
    """NotifyIPP() prints each attachment as its own job."""
    mock_post.return_value = _ok()

    path = os.path.join(TEST_VAR_DIR, "apprise-test.png")
    with open(path, "rb") as f:
        png = f.read()

    obj = Apprise.instantiate("ipp://printer")
    attach = AppriseAttachment(path)

    # The message prints first, then the attachment as it is
    assert obj.notify(body="see attached", attach=attach) is True
    assert mock_post.call_count == 2

    attributes, document = ipp_decode(mock_post.call_args_list[0][1]["data"])
    assert attributes["document-format"] == "application/pdf"

    attributes, document = ipp_decode(mock_post.call_args_list[1][1]["data"])
    assert attributes["document-format"] == "image/png"
    assert attributes["job-name"] == "apprise-test.png"
    assert document == png

    # Only the attachment prints when there is no message
    mock_post.reset_mock()
    assert obj.notify(body="", attach=attach) is True
    assert mock_post.call_count == 1

    # A refused attachment fails the notification
    mock_post.reset_mock()
    mock_post.side_effect = (_ok(), _ok(IPP_NOT_FOUND))
    assert obj.notify(body="see attached", attach=attach) is False
    assert mock_post.call_count == 2
    mock_post.side_effect = None

    # An attachment that cannot be accessed stops before any printing
    mock_post.reset_mock()
    with mock.patch("os.path.isfile", return_value=False):
        assert obj.notify(body="see attached", attach=attach) is False
    assert mock_post.call_count == 0

    # A file that fails while being read is only found once the message
    # has printed, and nothing after it is sent
    with mock.patch("builtins.open", side_effect=OSError):
        assert (
            obj.notify(body="see attached", attach=AppriseAttachment(path))
            is False
        )
    assert mock_post.call_count == 1

    # A file removed just before it is opened fails the same way
    mock_post.reset_mock()
    with mock.patch("builtins.open", side_effect=TypeError):
        assert (
            obj.notify(body="see attached", attach=AppriseAttachment(path))
            is False
        )
    assert mock_post.call_count == 1


@mock.patch("requests.post")
def test_plugin_ipp_attach_removed(mock_post, tmp_path):
    """NotifyIPP() fails cleanly when a file goes while the message prints."""
    path = tmp_path / "report.pdf"
    path.write_bytes(b"%PDF-1.4\n")

    def _reply(*args, **kwargs):
        # The file is deleted while the message is printing
        path.unlink()
        return _ok()

    mock_post.side_effect = _reply
    obj = Apprise.instantiate("ipp://printer")
    assert (
        obj.notify(body="see attached", attach=AppriseAttachment(str(path)))
        is False
    )

    # Only the message was sent
    assert mock_post.call_count == 1


@mock.patch("requests.post")
def test_plugin_ipp_percent_path(mock_post):
    """NotifyIPP() keeps a literal % in the path across a round trip."""
    mock_post.return_value = _ok()

    # The printer is really called e%41, not eA
    obj = Apprise.instantiate("ipp://printer/printers/e%2541")
    assert obj.path == "/printers/e%41"
    assert "/printers/e%2541" in obj.url()

    copy = Apprise.instantiate(obj.url())
    assert copy.path == obj.path

    # The request and the printer it names agree with the saved URL
    assert copy.notify(body="test") is True
    url = mock_post.call_args[0][0]
    assert url == "http://printer:631/printers/e%2541"
    attributes, _ = ipp_decode(mock_post.call_args[1]["data"])
    assert attributes["printer-uri"] == "ipp://printer:631/printers/e%2541"


@mock.patch("apprise.apprise.time.sleep")
@mock.patch("requests.post")
def test_plugin_ipp_retry(mock_post, mock_sleep):
    """NotifyIPP() never reprints a job that already came out."""
    printed = []

    # How many more times each job is refused
    refuse = {"apprise-test.gif": 99}

    def _reply(url, data=None, **kwargs):
        # Keep the order jobs arrive in, and refuse the chosen ones
        name = ipp_decode(data)[0]["job-name"]
        printed.append(name)
        if refuse.get(name):
            refuse[name] -= 1
            return _ok(IPP_NOT_FOUND)

        return _ok()

    mock_post.side_effect = _reply
    attach = AppriseAttachment(
        [
            os.path.join(TEST_VAR_DIR, "apprise-test.png"),
            os.path.join(TEST_VAR_DIR, "apprise-test.gif"),
            os.path.join(TEST_VAR_DIR, "apprise-test.jpeg"),
        ]
    )

    apobj = Apprise()
    apobj.add("ipp://printer?retry=2")

    # The middle attachment always fails, so later jobs wait for it and
    # nothing that printed is printed again
    assert not apobj.notify(title="Alert", body="body", attach=attach)
    assert printed == [
        "Alert",
        "apprise-test.png",
        "apprise-test.gif",
        "apprise-test.gif",
        "apprise-test.gif",
    ]

    # When it only fails once, the retry carries on from that job
    printed.clear()
    refuse["apprise-test.gif"] = 1
    assert apobj.notify(title="Alert", body="body", attach=attach)
    assert printed == [
        "Alert",
        "apprise-test.png",
        "apprise-test.gif",
        "apprise-test.gif",
        "apprise-test.jpeg",
    ]


@mock.patch("apprise.apprise.time.sleep")
@mock.patch("requests.post")
def test_plugin_ipp_retry_after_file_removed(mock_post, mock_sleep, tmp_path):
    """NotifyIPP() retries a job even if a file that printed is gone."""
    first = tmp_path / "first.txt"
    first.write_text("first")
    second = tmp_path / "second.txt"
    second.write_text("second")

    printed = []

    def _reply(url, data=None, **kwargs):
        name = ipp_decode(data)[0]["job-name"]
        printed.append(name)
        if name == "first.txt":
            # The first file printed and is then removed
            first.unlink()

        elif name == "second.txt" and printed.count(name) == 1:
            # The second file is refused once
            return _ok(IPP_NOT_FOUND)

        return _ok()

    mock_post.side_effect = _reply

    apobj = Apprise()
    apobj.add("ipp://printer?retry=1")
    assert apobj.notify(
        body="",
        attach=AppriseAttachment([str(first), str(second)]),
    )
    assert printed == ["first.txt", "second.txt", "second.txt"]


def test_plugin_ipp_pdf():
    """NotifyIPP() lays text out as a valid, paged PDF."""

    # 60 rows fill one page: the title, a blank line and 58 body lines
    pdf = NotifyIPP._pdf("Title", "\n".join(["line"] * 58))
    assert isinstance(pdf, bytes)
    assert b"/Count 1" in pdf

    # One more row starts a second page
    pdf = NotifyIPP._pdf("Title", "\n".join(["line"] * 59))
    assert b"/Count 2" in pdf

    # Every lookup entry points at the start of its object
    offsets = re.search(rb"xref\n0 (\d+)\n(.*?)trailer", pdf, re.S)
    entries = offsets.group(2).split(b"\n")[1:-1]
    assert len(entries) == int(offsets.group(1)) - 1
    for index, entry in enumerate(entries, start=1):
        assert len(entry) == 19
        start = int(entry[:10])
        assert pdf[start:].startswith(b"%d 0 obj\n" % index)

    # The lookup table itself is where startxref says
    start = int(re.search(rb"startxref\n(\d+)\n", pdf).group(1))
    assert pdf[start:].startswith(b"xref\n")

    # Long lines wrap at 80 columns, blank lines and tabs are kept,
    # backslashes are escaped and unsupported characters become ?
    pdf = NotifyIPP._pdf("", "a" * 85 + "\n\n\tx \\ é 中")
    assert b"(" + b"a" * 80 + b") '" in pdf
    assert b"(aaaaa) '" in pdf
    assert b"/F1 10 Tf () '" in pdf
    assert b"(    x \\\\ \xe9 ?) '" in pdf

    # No title means no bold font is used
    assert b"/F2 10 Tf" not in pdf


@mock.patch("requests.post")
def test_plugin_ipp_url_identifier(mock_post):
    """NotifyIPP() tells printers apart by host, port and path."""
    mock_post.return_value = _ok()

    a = Apprise.instantiate("ipp://printer")
    b = Apprise.instantiate("ipp://printer:631/ipp/print/")
    c = Apprise.instantiate("ipp://printer/printers/lab")
    d = Apprise.instantiate("ipps://printer")

    assert a.url_identifier == b.url_identifier
    assert a.url_identifier != c.url_identifier
    assert a.url_identifier != d.url_identifier

    # A round trip keeps the same printer
    e = Apprise.instantiate(c.url())
    assert e.url_identifier == c.url_identifier
    assert e.printers == ["/printers/lab"]
    assert len(e) == 1


@mock.patch("requests.post")
def test_plugin_ipp_relative_path(mock_post):
    """NotifyIPP() adds the leading slash a configured path left out."""
    mock_post.return_value = _ok()

    obj = NotifyIPP(host="printer", fullpath="printers/office")
    assert obj.path == "/printers/office"

    # The saved URL keeps the same host and path
    copy = Apprise.instantiate(obj.url())
    assert copy.host == "printer"
    assert copy.path == "/printers/office"

    # The request goes to the printer, not a host made from the path
    assert obj.notify(body="test") is True
    assert mock_post.call_args[0][0] == "http://printer:631/printers/office"
