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

import logging

from apprise.logger import LogCapture
from apprise.utils import email as email_utils

# An image part, which is always sent on as a file
GIF = b"Content-Type: image/gif\r\n\r\nGIF"


def build(*parts: bytes) -> bytes:
    """Return a multipart email holding the given parts."""
    return (
        b'Content-Type: multipart/mixed; boundary="m"\r\n\r\n'
        + b"".join(b"--m\r\n" + part + b"\r\n" for part in parts)
        + b"--m--\r\n"
    )


def test_email_uncomment():
    """Comments are taken out of a header, but text in quotes is not."""
    uncomment = email_utils.email_uncomment
    assert uncomment("base64(note)") == "base64 "
    assert uncomment("(a (b) c) inline") == "  inline"
    assert uncomment("(a \\( b \\) c) x") == "  x"
    assert uncomment('a; n="r (1).pdf"') == 'a; n="r (1).pdf"'
    assert uncomment('a; n="x\\"(y)" (z)') == 'a; n="x\\"(y)"  '


def test_email_attach_max():
    """At most attach_max files are returned, and 0 returns none."""
    logging.disable(logging.NOTSET)
    count = email_utils.EMAIL_ATTACH_MAX + 1
    raw = build(*[GIF] * count)

    # The default limit
    with LogCapture(level=logging.TRACE) as stream:
        _, body, files = email_utils.email_to_notification(raw)

    assert len(files) == email_utils.EMAIL_ATTACH_MAX
    assert body.endswith("\n\n(1 more attachment was not sent.)")
    assert (
        "Left out 1 of the email's attachments, since at most "
        f"{email_utils.EMAIL_ATTACH_MAX} are sent." in stream.getvalue()
    )

    # Zero sends none, which is not a problem worth a warning
    with LogCapture(level=logging.TRACE) as stream:
        _, body, files = email_utils.email_to_notification(raw, attach_max=0)

    assert not files
    assert body.endswith(f"\n\n({count} attachments were not sent.)")
    assert (
        f"INFO - Left out the email's {count} attachment(s), since none are "
        "sent." in stream.getvalue()
    )
    assert "WARNING" not in stream.getvalue()

    # A limit of its own
    _, body, files = email_utils.email_to_notification(raw, attach_max=3)
    assert len(files) == 3
    assert body.endswith(f"\n\n({count - 3} more attachments were not sent.)")


def test_email_long_filename():
    """A file name too long to decode quickly gets a plain name."""
    limit = email_utils.EMAIL_FILENAME_MAXLEN
    for size, kept in ((limit, True), (limit + 1, False)):
        name = "a" * (size - 4) + ".pdf"
        raw = build(
            b"Content-Type: application/pdf\r\n"
            b'Content-Disposition: attachment; filename="'
            + name.encode()
            + b'"\r\n\r\n%PDF'
        )
        _, _, files = email_utils.email_to_notification(raw)
        assert files == [(name if kept else None, "application/pdf", b"%PDF")]


def test_email_logging():
    """What was read, and every file left out, is logged."""
    # Other test modules switch logging off when they load
    logging.disable(logging.NOTSET)

    raw = b"Subject: hi\r\n" + build(
        b"Content-Type: text/plain\r\n\r\nhello",
        b"Content-Type: image/png\r\n\r\n",
        GIF,
        GIF,
    )
    with LogCapture(level=logging.TRACE) as stream:
        _, body, files = email_utils.email_to_notification(raw, attach_max=1)

    assert len(files) == 1
    assert body.endswith("\n\n(2 more attachments were not sent.)")
    logs = stream.getvalue()
    for line in (
        "Email part 'multipart/mixed' (disposition None) holds other parts.",
        "Email part 'image/gif' (disposition None) is shown in place.",
        "The email's body is taken from its 'text/plain' part.",
        "An empty email attachment ('image/png') was left out.",
        "Email attachment 1: None ('image/gif', 3 bytes)",
        "Left out 1 of the email's attachments, since at most 1 are sent.",
        "Email read: 5 part(s), 1 attachment(s) to send, 2 left out.",
    ):
        assert line in logs

    # An email without any text says so
    with LogCapture(level=logging.TRACE) as stream:
        email_utils.email_to_notification(build(GIF))

    assert "The email holds no text, so its body is empty." in (
        stream.getvalue()
    )


def test_email_logging_keeps_one_line():
    """A header the sender wrote can not start a new line in the log."""
    logging.disable(logging.NOTSET)

    # A folded disposition, and an escape code in the content type
    raw = build(
        b"Content-Type: image/g\x1bif\r\n"
        b"Content-Disposition: fake\r\n ERROR - forged\r\n\r\nGIF"
    )
    with LogCapture(level=logging.TRACE) as stream:
        _, _, files = email_utils.email_to_notification(raw)

    assert len(files) == 1
    lines = stream.getvalue().splitlines()
    assert not [line for line in lines if line.lstrip().startswith("ERROR")]
    assert not [line for line in lines if "\x1b" in line]
    assert "'fake\\r\\n error - forged'" in stream.getvalue()


def test_email_attachments_unknown_type(tmpdir):
    """A content type Apprise does not know is guessed, and logged safely."""
    logging.disable(logging.NOTSET)

    with LogCapture(level=logging.TRACE) as stream:
        attachments = email_utils.email_attachments(
            str(tmpdir), [(None, "image/g\x1bif", b"GIF")]
        )

    assert [a.name for a in attachments] == ["attachment-1.dat"]
    assert "\x1b" not in stream.getvalue()
    assert "('image/g\\x1bif')" in stream.getvalue()
