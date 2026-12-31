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

import base64
import io
import os
import re
from typing import Any, Optional, Union
import uuid

from .. import exception
from ..common import ContentLocation
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import url_decode
from .base import AttachBase


class AttachMemory(AttachBase):
    """A wrapper for Memory based attachment sources."""

    # The default descriptive name associated with the service
    service_name = _("Memory")

    # The default protocol
    protocol = "memory"

    # Content is local to the same location as the apprise instance
    # being called (server-side)
    location = ContentLocation.LOCAL

    def __init__(
        self,
        content: Optional[Union[str, bytes, bytearray, memoryview]] = None,
        name: Optional[str] = None,
        mimetype: Optional[str] = None,
        encoding: str = "utf-8",
        **kwargs: Any,
    ) -> None:
        """Initialize Memory Based Attachment Object."""
        # Create our BytesIO object
        self._data = io.BytesIO()

        if content is None:
            # Empty; do nothing
            pass

        elif isinstance(content, str):
            content = content.encode(encoding)
            if mimetype is None:
                mimetype = "text/plain"

            if not name:
                # Generate a unique filename
                name = str(uuid.uuid4()) + ".txt"

        elif isinstance(content, (bytearray, memoryview)):
            try:
                # Look at the data without copying it
                view = memoryview(content)

            except ValueError as e:
                # The caller already released their memoryview
                raise AppriseImproperlyConfigured(
                    "Provided content for memory attachment is invalid"
                ) from e

            # Our view is released when this block ends
            with view:
                # Refuse content that is too large before copying it
                if 0 < self.max_file_size < view.nbytes:
                    raise AppriseImproperlyConfigured(
                        "Provided content for memory attachment is too large"
                    )

                # Take our own copy so the attachment stays the same if the
                # caller changes their data afterwards
                content = view.tobytes()

        elif not isinstance(content, bytes):
            raise AppriseImproperlyConfigured(
                "Provided content for memory attachment is invalid"
            )

        # Store our content.  Python normally shares the bytes a BytesIO is
        # created with, where writing them to it would make another copy.
        if content:
            self._data = io.BytesIO(content)

        if mimetype is None:
            # Default mimetype
            mimetype = "application/octet-stream"

        if not name:
            # Generate a unique filename
            name = str(uuid.uuid4()) + ".dat"

        # Initialize our base object
        super().__init__(name=name, mimetype=mimetype, **kwargs)

        return

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {
            "mime": self._mimetype,
        }

        return "memory://{name}?{params}".format(
            name=self.quote(self._name),
            params=self.urlencode(params, safe="/"),
        )

    def open(self, *args: Any, **kwargs: Any) -> io.BytesIO:
        """Return an independent handle to our memory object."""
        # Return a new handle that callers can safely close.
        return io.BytesIO(self._data.getvalue())

    def __enter__(self) -> io.BytesIO:
        """Support with clause."""
        if len(self):
            # Return our own copy so services sending in parallel never
            # share one read position.  It is closed when the block ends.
            return super().__enter__()

        # What is written has to stay, so there is nothing to close afterwards
        self.remember_entered(None)

        # Return our object
        self._data.seek(0, 0)
        return self._data

    def download(self, **kwargs):
        """Handle memory download() call."""

        if self.location == ContentLocation.INACCESSIBLE:
            # our content is inaccessible
            return False

        if self.max_file_size > 0 and len(self) > self.max_file_size:
            # The content to attach is to large
            self.logger.error(
                "Content exceeds allowable maximum memory size"
                f" ({int(self.max_file_size / 1024)}KB):"
                f" {self.url(privacy=True)}"
            )

            # Return False (signifying a failure)
            return False

        return True

    def base64(self, encoding: Optional[str] = "ascii") -> Union[str, bytes]:
        """We need to over-ride this since the base64 sub-library seems to
        close our file descriptor making it no longer referencable."""

        if not self:
            # We could not access the attachment
            self.logger.error(
                f"Could not access attachment {self.url(privacy=True)}."
            )
            raise exception.AppriseFileNotFound("Attachment Missing")

        # getvalue() reads the whole buffer without moving its read
        # position, since other services may be reading it at the same time
        return (
            base64.b64encode(self._data.getvalue()).decode(encoding)
            if encoding
            else base64.b64encode(self._data.getvalue())
        )

    def invalidate(self):
        """Removes data."""
        if not self._data.closed:
            self._data.truncate(0)
        return

    def exists(self):
        """Over-ride exists() call."""
        size = len(self)
        return bool(
            self.location != ContentLocation.INACCESSIBLE
            and size > 0
            and (
                self.max_file_size <= 0
                or (self.max_file_size > 0 and size <= self.max_file_size)
            )
        )

    @staticmethod
    def parse_url(url):
        """Parses the URL so that we can handle all different file paths and
        return it as our path object."""

        results = AttachBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early; it's not a good URL
            return results

        if "name" not in results:
            # Allow fall-back to be from URL
            match = re.match(r"memory://(?P<path>[^?]+)(\?.*)?", url, re.I)
            if match:
                # Store our filename only (ignore any defined paths)
                results["name"] = os.path.basename(
                    url_decode(match.group("path"))
                )
        return results

    @property
    def path(self):
        """Return the filename."""
        if not self.exists():
            # we could not obtain our path
            return None

        return self._name

    def __len__(self) -> int:
        """Returns the size of the memory attachment."""
        # getbuffer() can copy the content when a handle is open, which
        # getvalue() normally avoids
        return len(self._data.getvalue())

    def __bool__(self):
        """Allows the Apprise object to be wrapped in an based 'if statement'.

        True is returned if our content was downloaded correctly.
        """

        return self.exists()
