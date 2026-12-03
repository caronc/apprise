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

# IPP (Internet Printing Protocol) is spoken by nearly every network printer
# and by CUPS print servers, so no driver or extra software is needed.
#
#  1. Find your printer's address (its IP address or host name).  Most
#     printers show it on their display or on a network status page.
#  2. Printers that support IPP Everywhere or AirPrint accept jobs at the
#     /ipp/print path, which is used by default:
#        ipp://192.168.1.50
#  3. A CUPS print server keeps each printer under /printers/{name}:
#        ipp://cups.local/printers/office
#  4. Use ipps:// for an encrypted connection.  Printers often use a
#     self-signed certificate, so add ?verify=no for those.
#
# The message is printed as a simple PDF page because almost every IPP
# printer accepts PDF, while few accept plain text.  The PDF uses the fonts
# every printer already has, which cover Western European languages.  Add
# the printer to CUPS and use cups:// to print other languages.
# Attachments are sent as they are, each one as its own print job.
#
# Resources:
# - https://www.rfc-editor.org/rfc/rfc8010 (message encoding)
# - https://www.rfc-editor.org/rfc/rfc8011 (operations and status codes)
# - https://www.pwg.org/ipp/everywhere.html

from __future__ import annotations

import struct
from textwrap import wrap
from typing import Any, Optional

import requests

from ..attachment.base import AttachBase
from ..common import NotifyType
from ..locale import gettext_lazy as _
from ..utils.parse import URL_PATH_SAFE_CHARS
from .base import NotifyBase

# The IPP attribute tags used to build a print request
IPP_TAG_OPERATION = 0x01
IPP_TAG_END = 0x03
IPP_TAG_NAME = 0x42
IPP_TAG_URI = 0x45
IPP_TAG_CHARSET = 0x47
IPP_TAG_LANGUAGE = 0x48
IPP_TAG_MIMETYPE = 0x49

# The IPP operation that prints one document
IPP_OP_PRINT_JOB = 0x0002

# Each request carries an id that the printer must send back in its reply
IPP_REQUEST_ID = 1

# Any IPP status code at or above this one means the job was refused
IPP_STATUS_ERROR = 0x0100

# Explain the IPP status codes a printer is most likely to send back
IPP_STATUS_ERROR_MAP = {
    0x0400: "Bad request.",
    0x0401: "Forbidden.",
    0x0402: "Authentication is required.",
    0x0403: "Not authorized.",
    0x0406: "Printer not found; check the path.",
    0x040A: "The printer does not accept this file type.",
    0x0500: "Internal printer error.",
    0x0501: "Operation not supported.",
    0x0502: "Service unavailable.",
    0x0503: "IPP version not supported.",
    0x0504: "Printer device error.",
    0x0505: "Temporary printer error.",
    0x0506: "The printer is not accepting jobs.",
    0x0507: "The printer is busy.",
}

# An A4 page measured in points (1/72 inch) with a 3/4 inch margin
PDF_PAGE_WIDTH = 595
PDF_PAGE_HEIGHT = 842
PDF_MARGIN = 54

# Courier at 10pt is 6pt per character, so 80 columns and 60 rows of 12pt
# lines fit inside the margins
PDF_FONT_SIZE = 10
PDF_LEADING = 12
PDF_COLUMNS = 80
PDF_ROWS = 60

# Characters that must be escaped inside a PDF text string
PDF_ESCAPE = str.maketrans({"\\": "\\\\", "(": "\\(", ")": "\\)"})


class NotifyIPP(NotifyBase):
    """A wrapper for IPP Printer Notifications."""

    # The default descriptive name associated with the Notification
    service_name = _("IPP Printer")

    # The services URL
    service_url = "https://www.pwg.org/ipp/"

    # The default protocol
    protocol = "ipp"

    # The default secure protocol
    secure_protocol = "ipps"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/ipp/"

    # Attachments are printed as their own jobs
    attachment_support = True

    # The printer (or print server) is on our own network and queues the
    # jobs itself, so there is no need to wait between them
    request_rate_per_sec = 0

    # IPP uses port 631 with or without encryption
    default_port = 631

    # IPP Everywhere and AirPrint printers accept jobs at this path
    default_path = "/ipp/print"

    # Define object templates
    templates = (
        "{schema}://{host}",
        "{schema}://{host}:{port}",
        "{schema}://{user}@{host}",
        "{schema}://{user}@{host}:{port}",
        "{schema}://{user}:{password}@{host}",
        "{schema}://{user}:{password}@{host}:{port}",
        "{schema}://{host}/{fullpath}",
        "{schema}://{host}:{port}/{fullpath}",
        "{schema}://{user}@{host}/{fullpath}",
        "{schema}://{user}@{host}:{port}/{fullpath}",
        "{schema}://{user}:{password}@{host}/{fullpath}",
        "{schema}://{user}:{password}@{host}:{port}/{fullpath}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "host": {
                "name": _("Hostname"),
                "type": "string",
                "required": True,
            },
            "port": {
                "name": _("Port"),
                "type": "int",
                "min": 1,
                "max": 65535,
            },
            "user": {
                "name": _("Username"),
                "type": "string",
            },
            "password": {
                "name": _("Password"),
                "type": "string",
                "private": True,
            },
            "fullpath": {
                "name": _("Path"),
                "type": "string",
            },
        },
    )

    def __init__(self, **kwargs: Any) -> None:
        """Initialize IPP Printer Object."""
        super().__init__(**kwargs)

        # A URL without a path prints to the IPP Everywhere default.  The
        # path always starts with a slash, even when it was given without
        # one, so it can never run into the host name.
        path = self.fullpath.strip("/")
        self.path = f"/{path}" if path else self.default_path

        # The printer paths on the server that each receive the print jobs
        self.printers = [self.path]

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        # Each printer is its own host, port and path
        return (
            self.secure_protocol if self.secure else self.protocol,
            self.user,
            self.password,
            self.host,
            self.port if self.port else self.default_port,
            self.path,
        )

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        # Determine Authentication
        auth = self.url_auth(privacy)

        return "{schema}://{auth}{hostname}{port}{path}?{params}".format(
            schema=self.secure_protocol if self.secure else self.protocol,
            auth=auth,
            # never encode hostname since we're expecting it to be a valid one
            hostname=self.host,
            port=(
                ""
                if self.port is None or self.port == self.default_port
                else f":{self.port}"
            ),
            # The path is held decoded, so a % in it is encoded again to
            # keep its meaning when the URL is loaded back
            path=NotifyIPP.quote(self.path, safe=URL_PATH_SAFE_CHARS),
            params=NotifyIPP.urlencode(params),
        )

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        attach: Optional[list[AttachBase]] = None,
        **kwargs: Any,
    ) -> bool:
        """Perform IPP Printer Notification."""

        if not self.printers:
            self.logger.warning("There are no printers to notify.")
            return False

        # The message prints first, then each attachment as its own job.
        # Each job is (attachment, document, file type, job name).
        jobs: list[tuple[Optional[AttachBase], bytes, str, str]] = []
        if title or body:
            # The message is laid out once for every printer
            document, mimetype = self._document(title, body)
            jobs.append((None, document, mimetype, title or self.app_id))

        for attachment in attach or []:
            if all(
                self.is_delivered((printer, len(jobs)))
                for printer in range(len(self.printers))
            ):
                # Every printer already has this file, so a retry neither
                # checks nor reads it again
                jobs.append((attachment, b"", "", ""))
                continue

            # Make sure every file can be read before anything is printed
            if not attachment:
                self.logger.warning(
                    "Could not access IPP attachment %s.",
                    attachment.url(privacy=True),
                )
                return False

            # The file type and name are worked out while the file is known
            # to be there.  The file itself is only read when its turn
            # comes, so only one is held in memory.
            jobs.append(
                (
                    attachment,
                    b"",
                    attachment.mimetype or attachment.unknown_mimetype,
                    attachment.name or "attachment",
                )
            )

        has_error = False
        for printer, path in enumerate(self.printers):
            for index, (attachment, document, mimetype, job_name) in enumerate(
                jobs
            ):
                # Each job is remembered on its own, so a retry never
                # reprints one that already came out.  A printer listed
                # twice is tracked as two, so it gets both copies.
                key = (printer, index)
                if self.is_delivered(key):
                    continue

                if attachment is not None:
                    # The file may have gone while earlier jobs printed
                    if not attachment:
                        self.logger.warning(
                            "Could not access IPP attachment %s.",
                            attachment.url(privacy=True),
                        )
                        has_error = True
                        break

                    try:
                        # The handle is closed as soon as the file is read
                        with attachment.open() as f:
                            document = f.read()

                    except (TypeError, OSError) as e:
                        # A file removed just before it is opened leaves
                        # no path to open, which raises a TypeError
                        self.logger.warning(
                            "An I/O error occurred while reading %s.",
                            job_name,
                        )
                        self.logger.debug("I/O Exception: %s", str(e))
                        has_error = True
                        break

                if not self._print(path, document, mimetype, job_name):
                    # Later jobs wait for a retry so pages stay in order
                    has_error = True
                    break

                # Printed; a retry can safely skip this job
                self.mark_delivered(key)

        return not has_error

    def _print(
        self, path: str, document: bytes, mimetype: str, job_name: str
    ) -> bool:
        """Send ``document`` to the printer at ``path`` as one print job."""

        # The request names the printer by its ipp:// address
        path = NotifyIPP.quote(path, safe="/")
        printer_uri = "{schema}://{host}:{port}{path}".format(
            schema="ipps" if self.secure else "ipp",
            host=self.host,
            port=self.port if self.port else self.default_port,
            path=path,
        )

        # Job names may be at most 255 bytes long.  Text that is not valid
        # unicode becomes ? rather than stopping the job.
        job_name = job_name.encode("utf-8", "replace")[:255].decode(
            "utf-8", "ignore"
        )

        # Describe who is printing what, and where
        attributes = (
            (IPP_TAG_CHARSET, "attributes-charset", "utf-8"),
            (IPP_TAG_LANGUAGE, "attributes-natural-language", "en"),
            (IPP_TAG_URI, "printer-uri", printer_uri),
            (IPP_TAG_NAME, "requesting-user-name", self.user or self.app_id),
            (IPP_TAG_NAME, "job-name", job_name),
            (IPP_TAG_MIMETYPE, "document-format", mimetype),
        )

        # Start with IPP version 1.1, the operation and a request id
        payload = struct.pack(
            ">BBHIB",
            1,
            1,
            IPP_OP_PRINT_JOB,
            IPP_REQUEST_ID,
            IPP_TAG_OPERATION,
        )
        for tag, name, value in attributes:
            # Each attribute is its tag, then its name and value, each
            # preceded by its length
            name = name.encode("utf-8")
            value = value.encode("utf-8")
            payload += struct.pack(">BH", tag, len(name)) + name
            payload += struct.pack(">H", len(value)) + value

        # Close the attributes, then the document follows
        payload += bytes([IPP_TAG_END]) + document

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/ipp",
        }

        self.logger.debug(
            "IPP Job: %s (%s, %d bytes)", job_name, mimetype, len(document)
        )

        # Always call throttle before any remote server i/o is made
        self.throttle()

        response = self._post(path, payload, headers)
        if response is None:
            # The connection failed and has already been logged
            return False

        status_code, content = response
        if status_code != requests.codes.ok:
            # We had a problem
            status_str = NotifyIPP.http_response_code_lookup(status_code)

            self.logger.warning(
                "Failed to send IPP print job: %s%serror=%s.",
                status_str,
                ", " if status_str else "",
                status_code,
            )
            self.logger.debug(
                "Response Details:\r\n%r", (content or b"")[:2000]
            )

            # Return; we're done
            return False

        try:
            # A reply starts with the IPP version, a status code and our
            # request id, and its attributes end with an end tag
            major, status, request_id = struct.unpack(">BxHI", content[:8])
            is_ipp = (
                major in (1, 2)
                and request_id == IPP_REQUEST_ID
                and IPP_TAG_END in content[8:]
            )

        except (TypeError, struct.error):
            # The reply was too short or not binary
            is_ipp = False

        if not is_ipp:
            # Something answered, but it was not a printer
            self.logger.warning(
                "Failed to send IPP print job: the reply was not IPP."
            )
            self.logger.debug(
                "Response Details:\r\n%r", (content or b"")[:2000]
            )

            # Return; we're done
            return False

        if status >= IPP_STATUS_ERROR:
            # The printer refused the job
            status_str = IPP_STATUS_ERROR_MAP.get(status, "")

            self.logger.warning(
                "Failed to send IPP print job: %s%serror=0x%04x.",
                status_str,
                " " if status_str else "",
                status,
            )
            self.logger.debug(
                "Response Details:\r\n%r", (content or b"")[:2000]
            )

            # Return; we're done
            return False

        self.logger.info("Sent IPP print job to %s.", printer_uri)
        return True

    def _post(
        self, path: str, payload: bytes, headers: dict[str, str]
    ) -> Optional[tuple[int, bytes]]:
        """Post ``payload`` to ``path`` and return the HTTP status and body.

        ``None`` is returned when the printer could not be reached.
        """
        # IPP travels over http, or https for ipps://
        url = "{schema}://{host}:{port}{path}".format(
            schema="https" if self.secure else "http",
            host=self.host,
            port=self.port if self.port else self.default_port,
            path=path,
        )

        self.logger.debug(
            "IPP POST URL: %s (cert_verify=%r)", url, self.verify_certificate
        )

        try:
            r = requests.post(
                url,
                data=payload,
                headers=headers,
                auth=self.request_auth,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending IPP print job to %s.",
                self.host,
            )
            self.logger.debug("Socket Exception: %s", str(e))

            # Return; we're done
            return None

        return (r.status_code, r.content)

    def _document(self, title: str, body: str) -> tuple[bytes, str]:
        """Return the message as a printable document and its file type."""
        # Almost every IPP printer accepts PDF, while few accept plain text
        return (self._pdf(title, body), "application/pdf")

    @staticmethod
    def _pdf(title: str, body: str) -> bytes:
        """Return ``title`` and ``body`` laid out as a plain PDF document."""

        # Wrap the text into rows of (font, text).  F2 is the bold title.
        rows = []
        if title:
            rows += [("F2", x) for x in wrap(title, PDF_COLUMNS)]

            # Leave a blank line between the title and the body
            rows.append(("F1", ""))

        for line in body.expandtabs(4).splitlines():
            # A blank line is kept so paragraphs stay apart
            rows += [("F1", x) for x in wrap(line, PDF_COLUMNS) or [""]]

        # Objects 1 to 4 are the catalog, the page list and the two fonts.
        # The page list is filled in once every page has been added.
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier"
            b" /Encoding /WinAnsiEncoding >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold"
            b" /Encoding /WinAnsiEncoding >>",
        ]

        # Every page needs a content object and a page object
        kids = []
        for start in range(0, len(rows), PDF_ROWS):
            # Begin one line above the first row since each ' operator
            # moves down a line before it draws
            stream = "BT {} TL {} {} Td\n".format(
                PDF_LEADING,
                PDF_MARGIN,
                PDF_PAGE_HEIGHT - PDF_MARGIN - PDF_FONT_SIZE + PDF_LEADING,
            )
            for font, text in rows[start : start + PDF_ROWS]:
                stream += "/{} {} Tf ({}) '\n".format(
                    font, PDF_FONT_SIZE, text.translate(PDF_ESCAPE)
                )
            stream += "ET"

            # The built-in fonts only cover Western European characters,
            # so anything else prints as a question mark
            data = stream.encode("cp1252", "replace")
            objects.append(
                b"<< /Length %d >>\nstream\n%s\nendstream" % (len(data), data)
            )
            objects.append(
                b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d]"
                b" /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >>"
                b" /Contents %d 0 R >>"
                % (PDF_PAGE_WIDTH, PDF_PAGE_HEIGHT, len(objects))
            )
            kids.append(b"%d 0 R" % len(objects))

        objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
            b" ".join(kids),
            len(kids),
        )

        # Write each object, noting where it starts for the lookup table
        # A bytearray grows in place, so a long message does not copy the
        # whole document again for every object added
        pdf = bytearray(b"%PDF-1.4\n")
        offsets = []
        for index, obj in enumerate(objects, start=1):
            offsets.append(len(pdf))
            pdf += b"%d 0 obj\n%s\nendobj\n" % (index, obj)

        # The lookup table tells a reader where every object starts
        xref = len(pdf)
        pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
        pdf += b"".join(b"%010d 00000 n \n" % x for x in offsets)
        pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n" % (
            len(objects) + 1,
            xref,
        )
        pdf += b"%%EOF\n"
        return bytes(pdf)

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        # The host, port, credentials and path are all read by the base
        return NotifyBase.parse_url(url)
