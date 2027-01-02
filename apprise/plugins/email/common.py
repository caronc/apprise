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


import dataclasses
from email.header import Header
from email.message import Message
from hashlib import sha256
import re
from typing import Optional
from urllib.parse import quote, unquote

from ...exception import ApprisePluginException
from ...utils.parse import formataddr
from .smtp import SMTP_DEFAULT_PORTS, SMTPSecureMode


class AppriseEmailException(ApprisePluginException):
    """Raised when an email cannot be prepared."""

    def __init__(self, message, error_code=601):
        super().__init__(message, error_code=error_code)


class WebBaseLogin:
    """Identify the login format expected by an email provider."""

    # User Login must be Email Based
    EMAIL = "Email"

    # Login must use a user ID
    USERID = "UserID"


# Keep the established email name as an alias for the shared SMTP modes.
SecureMailMode = SMTPSecureMode

# Preserve the existing mode-to-default-port format for email callers.
SECURE_MODES = {
    mode: {"default_port": port} for mode, port in SMTP_DEFAULT_PORTS.items()
}


@dataclasses.dataclass
class EmailMessage:
    """Prepared email payload and recipients."""

    recipient: str
    to_addrs: list[str]
    body: str


# Mail servers refuse lines longer than this (RFC 5322 2.1.1)
MAX_LINE_LENGTH = 998

# Headers are wrapped at this width, the most RFC 2047 allows for a line that
# holds encoded text
HEADER_WIDTH = 76

# The room for one address, next to the longest header name and a comma
ADDRESS_WIDTH = HEADER_WIDTH - len("Reply-To: ,")

# How much of a long attachment name is placed on each line
FILENAME_CHUNK_WIDTH = 50

# A longer file name is not used to identify an inline attachment
CONTENT_ID_LIMIT = 150

# The characters a file name can hold to be used as is
CONTENT_ID_RE = re.compile(r"[\w .,()+=@~-]+", re.ASCII)

# The most unknown references to warn about, and how much of each is shown. The
# body can come from anyone, so it must not be able to fill the logs
MAX_MISSING_WARNINGS = 10
MISSING_REF_LIMIT = 255

# The parts of an HTML body that can refer to an attachment: a whole <style>
# block, or a tag with its attributes.  The text people read is not included.
# The {0,500} limits keep the memory used small, no matter what the body holds
HTML_TAG_RE = re.compile(
    r"<style\b[^<]*(?:<(?!/style)[^<]*){0,500}"
    r"|<[a-z][^<>\"']*(?:(?:\"[^\"]*\"|'[^']*')[^<>\"']*){0,500}",
    re.IGNORECASE,
)

# Finds the references to attachments inside of those parts:
# - Descriptions and the ?query of other URLs are matched first, without a
#   name, so that they are skipped
# - The name can hold brackets, except in url(cid:name) where one ends it
# - A comma after the name separates it from the next image of a srcset
CID_REF_RE = re.compile(
    r"\b(?:alt|title|aria-label)\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s\"'>]+)"
    r"|\?[^\s\"'>]*"
    r"|url\(\s*cid:([^\s\"'>)]*[^\s\"'>),])"
    r"|(?<![\w/])cid:([^\s\"'>]*[^\s\"'>,])",
    re.IGNORECASE,
)


def clean_text(text: str) -> str:
    """Replace broken characters, such as half of an emoji, with a ``?``.

    An email can not be written with these in it.  They are left behind when
    text is cut short in the middle of a character.
    """
    return text.encode("utf-8", errors="replace").decode("utf-8")


def one_line(value: str) -> str:
    """Join the lines of a header value, as a header must be one line."""
    return " ".join(clean_text(value).splitlines())


def email_header(
    name: str, value: Optional[str], charset: Optional[str] = None
) -> Header:
    """Return a header value that can be wrapped to fit an email.

    - Line breaks become spaces, so a value can not add headers of its own.
    - Plain text is sent as it is, unless a ``charset`` is given.  Encoding it
      without a reason can trigger spam filters such as Rspamd's
      ``SUBJ_EXCESS_QP`` rule.
    - Plain text only wraps at its spaces.  When a line would still be too
      long for a mail server (such as a single long word or a long run of
      spaces or tabs), the value is encoded, since encoded text wraps anywhere.
    """
    value = one_line(value or "")
    if not charset and not value.isascii():
        charset = "utf-8"

    # The name is passed so its length counts towards the first line
    header = Header(value, charset, header_name=name)
    if not charset and len(f"{name}: {value}") > MAX_LINE_LENGTH:
        # Wrap it the way it will be sent, to see if every line fits
        wrapped = f"{name}: {header.encode(maxlinelen=HEADER_WIDTH)}"
        if max(len(line) for line in wrapped.splitlines()) > MAX_LINE_LENGTH:
            # A line is still too long, so encode the text instead
            header = Header(value, "utf-8", header_name=name)

    return header


def header_address(name: Optional[str], address: str) -> str:
    """Return a name and address written for an email header.

    A name is encoded as several short words when it has non-ASCII characters,
    or when wrapping the header would otherwise break it:
    - A name in double quotes that does not fit on one line
    - A very long name, as it may have no space to wrap at
    """
    name = one_line(name or "")
    if name.isascii():
        plain = formataddr((name, address), charset="utf-8")
        if len(plain) <= ADDRESS_WIDTH:
            return plain

        # Without quotes, a name wraps at its spaces. Half of the line limit
        # is far longer than a real name, and leaves room for the address
        if not plain.startswith('"') and len(name) <= MAX_LINE_LENGTH // 2:
            return plain

    # Leave room for the longest header name these are placed in
    words = Header(
        name, "utf-8", maxlinelen=HEADER_WIDTH, header_name="Reply-To"
    )
    return "{} <{}>".format(" ".join(words.encode().split()), address)


def join_addresses(addresses: list[str]) -> str:
    """Return a header value that lists one address on each line.

    Left on one line, a name such as "Doe, Jane" could be wrapped at its comma.
    """
    return ",\n ".join(addresses)


def content_id(filename: str) -> str:
    """Return the ID that an HTML body uses to show an inline attachment.

    - This is the file name when it is short and made of plain letters, digits,
      spaces and common punctuation.  Spaces are written as %20, since an ID
      can not hold any.
    - A short ID is made up for any other name, as the HTML and the header
      could each read it differently.
    """
    if len(filename) <= CONTENT_ID_LIMIT and CONTENT_ID_RE.fullmatch(filename):
        return filename.replace(" ", "%20")

    return sha256(filename.encode("utf-8")).hexdigest()[:32]


def link_inline(
    html: str, ids: dict[str, str]
) -> tuple[str, set[str], set[str]]:
    """Point the cid: references in an HTML body at their attachments.

    - ``ids`` holds the ID of each attachment, by file name.
    - A reference is a file name, which can be URL encoded (my%20file.png).
    - Returns the new body, the IDs it uses, and the references that match no
      attachment.  Those are left as they are.
    """
    used = set()
    missing = set()

    def link(match: re.Match) -> str:
        """Return the text that takes the place of one match."""
        if not match.lastindex:
            # No name was found, so this is not a reference
            return match[0]

        # Try the decoded name first, then the name exactly as written
        ref = match[match.lastindex]
        for name in (unquote(ref), ref):
            if name in ids:
                used.add(ids[name])
                # Keep what is ahead of the name, such as "url( cid:"
                return match[0][: -len(ref)] + ids[name]

        # Nothing by this name is attached
        missing.add(ref)
        return match[0]

    # Look inside of each tag, and leave the text between them alone
    html = HTML_TAG_RE.sub(lambda tag: CID_REF_RE.sub(link, tag[0]), html)
    return html, used, missing


def add_disposition(part: Message, disposition: str, filename: str) -> None:
    """Add the Content-Disposition header that names an attachment.

    A name too long for one line is split into numbered pieces (RFC 2231).
    The line breaks are part of the value because signed content is never
    wrapped later on.
    """
    header = "Content-Disposition"
    filename = one_line(filename)

    # Passed as a parameter, quotes are escaped and accents are encoded
    part.add_header(header, disposition, filename=filename)

    # A long name would be wrapped at one of its spaces, which leaves a line
    # break in it.  The encoded form has no spaces
    param = part[header][len(disposition) + 1 :]
    if len(param) > HEADER_WIDTH and len(param.split()) > 1:
        del part[header]
        part.add_header(header, disposition, filename=("utf-8", "", filename))

    elif len(f"{header}: {part[header]}") > HEADER_WIDTH:
        # The name fits on a line of its own
        part.replace_header(header, f"{disposition};\n{param}")

    if len(f"{header}: {part[header]}") <= MAX_LINE_LENGTH:
        return

    # Work one character at a time so none is cut in half
    chunks = ["utf-8''"]
    for char in filename:
        encoded = quote(char, safe="")
        if len(chunks[-1]) + len(encoded) > FILENAME_CHUNK_WIDTH:
            chunks.append("")
        chunks[-1] += encoded

    pieces = [f"filename*{no}*={chunk}" for no, chunk in enumerate(chunks)]
    part.replace_header(header, ";\n ".join([disposition, *pieces]))


def email_as_string(message: Message) -> str:
    """Return the email as text with its long headers wrapped.

    Do not use this on content about to be signed.  Python never wraps the
    headers of signed parts, so the text sent would not match the signature.
    """
    return message.as_string(maxheaderlen=HEADER_WIDTH)
