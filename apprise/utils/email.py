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

"""Turn an email message (RFC 5322) into an Apprise notification.

- email_to_notification() reads the email and returns its title, body and
  files.
- email_attachments() saves those files to a folder so they can be sent.
"""

import email
from email.errors import HeaderParseError, MessageError
from email.header import decode_header
from email.message import Message
import email.policy
import mimetypes
import os
import re
from typing import Optional

from ..attachment.file import AttachFile
from ..exception import AppriseImproperlyConfigured
from ..logger import logger

# The longest Subject, From or Date header that is decoded.  Decoding slows
# down sharply on huge values, and real headers are far shorter than this.
EMAIL_HEADER_MAXLEN = 16384

# The longest file name that is decoded; a longer one gets a plain name.
# Every file sent has a name to decode, and a hostile one takes about 5 ms
# at this length (but 0.3 seconds at 16 KB).  Real names are far shorter,
# since most systems allow at most 255 characters.
EMAIL_FILENAME_MAXLEN = 2048

# How deeply the parts of an email may be nested.  Python's parser checks
# every line against each section it is inside, so reading slows down as the
# nesting grows.  At this depth the worst 10 MB message (Postfix's default
# size limit) reads in about 11 seconds, and real mail rarely nests past 10.
EMAIL_NESTING_MAX = 20

# The most parts an email may have.  Python builds an object for every part
# before the text is chosen, so a message made of many tiny parts uses far
# more memory than its size suggests.  Real mail has a few dozen at most.
EMAIL_PARTS_MAX = 10000

# The most files sent on from one email unless told otherwise, where 0
# sends none at all.  Some services (such as Telegram) post each file as a
# message of its own, so a limit keeps a large email from becoming many
# messages.
EMAIL_ATTACH_MAX = 50

# Characters taken out of a file name:
# - control characters (such as NUL) and line breaks, including the Unicode
#   line and paragraph separators
# - the ones that flip the direction of text, which can make "fdp.exe" show
#   as "exe.pdf"
EMAIL_FILENAME_STRIP_RE = re.compile(
    "[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028\u2029\u202a-\u202e"
    "\u2066-\u2069]"
)


def email_uncomment(value: object) -> str:
    """Return a header with its comments taken out.

    - Comments are in brackets, and may hold nested or escaped brackets
      (https://www.rfc-editor.org/rfc/rfc5322#section-3.2.2).
    - Text in quotes is kept as written, so a file name such as
      "report (1).pdf" keeps its brackets.
    - The header is read once, one character at a time.
    """
    text = []
    depth = 0
    quoted = False
    escaped = False
    for char in str(value):
        if escaped:
            # The character after a backslash is never special
            escaped = False
            if not depth:
                text.append(char)

        elif char == "\\" and (depth or quoted):
            escaped = True
            if not depth:
                text.append(char)

        elif quoted:
            text.append(char)
            quoted = char != '"'

        elif char == "(":
            # A comment separates the words around it, like a space
            if not depth:
                text.append(" ")

            depth += 1

        elif depth:
            if char == ")":
                depth -= 1

        else:
            text.append(char)
            quoted = char == '"'

    return "".join(text)


class EmailPart(Message):
    """One part of an email, which knows where it sits in the email."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        # How deeply this part is nested
        self.depth = 0

        # The number of parts in the whole email, shared by all of them
        self.total = [0]

        # The headers read so far without their comments, so a long header
        # is only read through once
        self.uncommented = {}

    def attach(self, payload: "EmailPart") -> None:
        """Add a part inside this one, refusing an email too deep or too big.

        The parser adds each part before reading what is inside it, so such
        an email is refused before the slow reading starts.
        """
        payload.depth = self.depth + 1
        payload.total = self.total
        self.total[0] += 1
        if payload.depth > EMAIL_NESTING_MAX:
            raise ValueError(
                f"The email nests its parts more than {EMAIL_NESTING_MAX}"
                " levels deep."
            )

        if self.total[0] > EMAIL_PARTS_MAX:
            raise ValueError(
                f"The email has more than {EMAIL_PARTS_MAX} parts."
            )

        super().attach(payload)

    def get(self, name: str, failobj: Optional[object] = None) -> object:
        """Return a header, without comments in the ones that shape a part.

        - Python reads the content type, disposition and transfer encoding
          (and their settings, such as the charset or boundary) as if they
          had no comments, so "charset=iso-8859-1 (Latin)" would otherwise
          fail to decode.
        - The content type is given without spaces around its "/", which
          Python would otherwise read as part of the type.
        - The transfer encoding is given as its one word in lower case, the
          way Python compares it when it decodes a part.
        - Every header is kept as written, so a forwarded email is written
          out unchanged.
        """
        value = super().get(name, failobj)
        key = name.lower()
        if value is failobj or key not in (
            "content-type",
            "content-disposition",
            "content-transfer-encoding",
        ):
            return value

        if key not in self.uncommented or self.uncommented[key][0] != value:
            text = email_uncomment(value) if "(" in str(value) else value
            if key == "content-type":
                ctype, sep, params = str(text).partition(";")
                if len(ctype.split()) > 1:
                    # Such as "text / plain"
                    text = "".join(ctype.split()) + sep + params

            elif key == "content-transfer-encoding":
                words = str(text).split(maxsplit=1)
                text = words[0].lower() if words else ""

            self.uncommented[key] = (value, text)

        return self.uncommented[key][1]

    def get_content_maintype(self) -> str:
        """Return the main content type, such as "text" or "message".

        A forwarded email encoded for sending, as message/global may be
        (https://www.rfc-editor.org/rfc/rfc6532#section-3.7), counts as
        plain data.  The parser then keeps it as it was sent (instead of
        reading the encoded text as an email), so it is decoded like any
        other file.
        """
        maintype = super().get_content_maintype()
        if maintype == "message" and self.get("Content-Transfer-Encoding") in (
            "base64",
            "quoted-printable",
        ):
            return "application"

        return maintype


def email_text(
    value: Optional[object],
    spaces: bool = False,
    maxlen: int = EMAIL_HEADER_MAXLEN,
) -> Optional[str]:
    """Return a header (or file name) decoded to text, or ``None``.

    - The text is always kept on one line.
    - Runs of spaces become one space, unless ``spaces`` is set (a file
      name keeps the spaces it was given).
    - A value longer than ``maxlen`` counts as missing.
    """
    if value is None:
        # The message does not have this header
        return None

    if len(str(value)) > maxlen:
        # Too long to decode safely, so it counts as missing
        logger.debug(
            "Email text of %d characters is longer than %d, so it is left "
            "out.",
            len(str(value)),
            maxlen,
        )
        return None

    try:
        # Split the header into its plain and encoded pieces.  Raw 8-bit
        # text (such as UTF-8) is held in a Header object, which gives back
        # its original bytes here.
        chunks = decode_header(value)

    except HeaderParseError as e:
        # Encoded words that can not be decoded are shown as written
        logger.debug(
            "Email text could not be decoded, so it is shown as written: %s",
            str(e),
        )
        chunks = [(str(value), None)]

    text = []
    for chunk, charset in chunks:
        if isinstance(chunk, bytes):
            try:
                # Encoded words name their own charset.  Plain text found
                # beside them comes back as Latin-1 bytes.
                chunk = chunk.decode(charset or "latin-1", errors="replace")

            except (LookupError, ValueError):
                # The charset is unknown, or can not replace bad bytes
                logger.debug(
                    "Email text names a charset Python can not use (%r), so "
                    "it is read as UTF-8.",
                    charset,
                )
                chunk = chunk.decode("utf-8", errors="replace")

        text.append(chunk)

    # Long headers are folded over several lines, and decoded text may hold
    # line breaks too, so the value is kept on one line
    text = "".join(text)
    if spaces:
        # Only the line breaks are taken out, so the space or tab that
        # starts each folded line still separates the words
        return text.replace("\r", "").replace("\n", "").replace("\t", " ")

    return " ".join(text.split())


def email_filename(part: Message) -> Optional[str]:
    """Return the file name a part gives, as the sender wrote it.

    - ``None`` means the part names no file.
    - An empty string means it names one that can not be read.
    - Raw 8-bit text (such as UTF-8) keeps its characters.
    - The name is not decoded or cleaned up yet (see email_safe_name()).
    """
    # Python shows raw 8-bit text in a header as replacement characters, so
    # the two headers that can name a file are copied with it decoded
    probe = EmailPart()
    for name, value in part.raw_items():
        if name.lower() in ("content-disposition", "content-type"):
            probe[name] = value.encode("utf-8", "surrogateescape").decode(
                "utf-8", errors="replace"
            )

    try:
        return probe.get_filename()

    except (TypeError, ValueError) as e:
        # Python fails on some broken file names (such as a part number too
        # long to count, or 'filename*0="a"; filename*' on Python 3.9), so
        # the file gets a plain name
        logger.debug(
            "An email file name could not be read, so a plain name is used: "
            "%s",
            str(e),
        )
        return ""


def email_safe_name(value: str) -> str:
    """Return a file name decoded and made safe to show.

    - An empty string means nothing usable is left (the file then gets a
      plain name).
    - A name longer than EMAIL_FILENAME_MAXLEN is not decoded at all.
    - Only the last part of a path is kept, as mail programs do
      (https://www.rfc-editor.org/rfc/rfc2183#section-2.3).
    - Control characters and text direction marks are taken out.
    """
    name = email_text(value, spaces=True, maxlen=EMAIL_FILENAME_MAXLEN) or ""
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = EMAIL_FILENAME_STRIP_RE.sub("", name).strip()
    return name if name not in (".", "..") else ""


def email_to_notification(
    raw: bytes,
    attach_max: int = EMAIL_ATTACH_MAX,
) -> tuple[str, str, list[tuple[Optional[str], str, bytes]]]:
    """Return the title, body and files of an RFC 5322 email message.

    - The Subject becomes the title.
    - The body names the sender and the date, followed by the message text
      (plain text first, otherwise HTML, otherwise any other kind of text).
    - Every other part a mail program shows as a file (an attachment, an
      image or a forwarded email) is returned as a (name, content type,
      content) entry, up to ``attach_max`` of them (0 returns none).

    An email nested more than EMAIL_NESTING_MAX levels deep, or with more
    than EMAIL_PARTS_MAX parts, raises ValueError.
    """
    # The legacy parser keeps headers as plain text.  The newer one parses
    # each header in full, which is slow on hostile input and fails on some
    # malformed headers under Python 3.9.
    msg = email.message_from_bytes(
        raw, _class=EmailPart, policy=email.policy.compat32
    )

    title = email_text(msg.get("Subject")) or "(no subject)"

    # Name the sender, and the date when the message has one
    sender = email_text(msg.get("From")) or "(unknown sender)"
    header = [f"From: {sender}"]
    date = email_text(msg.get("Date"))
    if date:
        header.append(f"Date: {date}")

    # A part is a file when it is attached or names a file, and a file is
    # never used as the body.  Every multipart section that
    # is not a file is opened (the email itself always is).  All else is
    # kept in the order it appears: text, files, and any email held inside
    # this one (such as a forwarded email).  A list is walked instead of
    # recursing, so deep nesting can not exhaust the stack.
    entries = []
    pending = [msg]
    while pending:
        part = pending.pop()
        name = email_filename(part)
        # Only an "inline" part (or one that says nothing) is shown in
        # place.  An attachment, or any kind mail programs do not know, is
        # a file (https://www.rfc-editor.org/rfc/rfc2183#section-2.8).
        disposition = part.get_content_disposition()
        attached = disposition not in (None, "", "inline")
        if (
            not attached
            and (name is None or part is msg)
            and part.is_multipart()
            and part.get_content_maintype() == "multipart"
        ):
            # Visit the parts in the order they appear
            logger.trace(
                "Email part %r (disposition %r) holds other parts.",
                part.get_content_type(),
                disposition,
            )
            pending.extend(reversed(part.get_payload()))
            continue

        is_file = attached or name is not None
        logger.trace(
            "Email part %r (disposition %r) is %s.",
            part.get_content_type(),
            disposition,
            "a file" if is_file else "shown in place",
        )
        entries.append((part, name, is_file))

    # Every text part that is not a file can be the body.  Plain text is
    # preferred, then HTML, then any other kind of text, each in the order
    # it appears.  An empty part is passed over, and binary content (such as
    # an image) is never used.
    rank = {"text/plain": 0, "text/html": 1}
    candidates = sorted(
        (
            p
            for p, _, is_file in entries
            if not is_file and p.get_content_maintype() == "text"
        ),
        key=lambda p: rank.get(p.get_content_type(), 2),
    )
    for part in candidates:
        # A text part always gives bytes (empty when it holds nothing)
        payload = part.get_payload(decode=True)
        try:
            text = payload.decode(
                part.get_content_charset() or "utf-8", errors="replace"
            )

        except (LookupError, ValueError):
            # The message names a charset Python does not know, or one
            # (such as idna) that can not replace undecodable bytes
            logger.debug(
                "The email's text names a charset Python can not use, so it "
                "is read as UTF-8."
            )
            text = payload.decode("utf-8", errors="replace")

        # Email lines end in CRLF on the wire.  Only the line breaks around
        # the text are dropped, so indented output (such as a table) keeps
        # its layout.
        text = text.replace("\r\n", "\n").strip("\r\n")
        if text.strip():
            logger.debug(
                "The email's body is taken from its %r part.",
                part.get_content_type(),
            )
            break

    else:
        # No part holds any text
        logger.debug("The email holds no text, so its body is empty.")
        text = ""

    # Every other part a mail program shows as a file is sent on: a file,
    # or anything that is not text (such as an image or a forwarded email).
    # Other text, such as the HTML copy of a plain text message (and the
    # body itself), is left out.
    files = []
    skipped = 0
    over_limit = 0
    for entry, name, is_file in entries:
        if not is_file and entry.get_content_maintype() == "text":
            continue

        if len(files) >= attach_max:
            # Counted, and reported once every file has been looked at
            over_limit += 1
            continue

        ctype = entry.get_content_type()
        try:
            if not entry.is_multipart():
                content = entry.get_payload(decode=True)

            elif entry.get_content_maintype() == "message":
                # A forwarded email is written out again as it was read
                content = b"".join(m.as_bytes() for m in entry.get_payload())

            else:
                # A multipart section marked as an attachment is kept whole
                content = entry.as_bytes()

        except MessageError as e:
            # Python will not write out a broken header (one that could
            # pass for a second header), so this file is left out
            logger.warning(
                "An email attachment (%r) was left out, since its headers "
                "are broken: %s",
                ctype,
                str(e),
            )
            skipped += 1
            continue

        if not content:
            # An empty file is left out, and counted with the others
            logger.info("An empty email attachment (%r) was left out.", ctype)
            skipped += 1
            continue

        if name:
            # Only the names of the files sent on are decoded.  Decoding a
            # hostile name is slow, and an email can name thousands of files.
            name = email_safe_name(name)

        logger.debug(
            "Email attachment %d: %r (%r, %d bytes)",
            len(files) + 1,
            name or None,
            ctype,
            len(content),
        )
        files.append((name or None, ctype, content))

    if over_limit and attach_max:
        logger.warning(
            "Left out %d of the email's attachments, since at most %d are "
            "sent.",
            over_limit,
            attach_max,
        )

    elif over_limit:
        # Sending attachments was turned off on purpose
        logger.info(
            "Left out the email's %d attachment(s), since none are sent.",
            over_limit,
        )

    skipped += over_limit
    body = "\n".join(header) + "\n\n" + (text or "(empty body)")
    if skipped:
        # Say so in the body, since nobody reads the mail server's log.
        # "more" is only said when some files were sent.
        body += "\n\n({} {}attachment{} not sent.)".format(
            skipped,
            "more " if files else "",
            " was" if skipped == 1 else "s were",
        )

    logger.debug(
        "Email read: %d part(s), %d attachment(s) to send, %d left out.",
        msg.total[0] + 1,
        len(files),
        skipped,
    )
    return title, body, files


def email_attachments(
    folder: str, files: list[tuple[Optional[str], str, bytes]]
) -> list[AttachFile]:
    """Save the files of an email into ``folder`` and return them.

    - ``files`` holds (name, content type, content) entries.
    - Each file is saved under a number, so its name (which the sender
      chose) can never point anywhere else on disk.
    - A file without a name is named after its type, such as
      "attachment-1.pdf".
    """
    attachments = []
    for no, (name, ctype, content) in enumerate(files, start=1):
        path = os.path.join(folder, str(no))
        with open(path, "wb") as fp:
            fp.write(content)

        logger.trace("Email attachment %d saved as %s", no, path)
        if not name:
            name = "attachment-{}{}".format(
                no, mimetypes.guess_extension(ctype) or ".dat"
            )

        try:
            attachments.append(AttachFile(path, name=name, mimetype=ctype))

        except AppriseImproperlyConfigured:
            # Apprise does not know this content type, so it is guessed
            # from the name instead
            logger.info(
                "Email attachment %s has a content type Apprise does not "
                "know (%r), so its type is guessed from its name.",
                name,
                ctype,
            )
            attachments.append(AttachFile(path, name=name))

    return attachments
