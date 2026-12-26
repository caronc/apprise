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
from collections.abc import Iterator
import contextlib
import mimetypes
import os
import threading
import time
from typing import IO, Any, Optional

from .. import exception
from ..common import ContentLocation
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..url import URLBase
from ..utils.parse import parse_bool


class AttachThreadState(threading.local):
    """What one thread is doing with an attachment.

    Services sending in parallel share the attachment, but each thread sees
    only its own values here.
    """

    def __init__(self) -> None:
        """Start empty; this runs once for every thread."""
        # Files opened by a with statement, newest last
        self.pointers: list[IO[Any]] = []

        # The last path this thread was told is available
        self.checked: Optional[str] = None

        # The last path this thread opened
        self.opened: Optional[str] = None


class AttachBase(URLBase):
    """This is the base class for all supported attachment types."""

    # For attachment type detection; this amount of data is read into memory
    # 128KB (131072B)
    max_detect_buffer_size = 131072

    # Unknown mimetype
    unknown_mimetype = "application/octet-stream"

    # Our filename when we can't otherwise determine one
    unknown_filename = "apprise-attachment"

    # Our filename extension when we can't otherwise determine one
    unknown_filename_extension = ".obj"

    # The strict argument is a flag specifying whether the list of known MIME
    # types is limited to only the official types registered with IANA. When
    # strict is True, only the IANA types are supported; when strict is False
    # (the default), some additional non-standard but commonly used MIME types
    # are also recognized.
    strict = False

    # The maximum file-size we will accept for an attachment size. If this is
    # set to zero (0), then no check is performed
    # 1 MB = 1048576 bytes
    # 5 MB = 5242880 bytes
    # 1 GB = 1048576000 bytes
    max_file_size = 1048576000

    # With caching off, the seconds a copy may wait to be opened after it was
    # retrieved. This lets one upload check a file and then send that file.
    max_unread_age = 10

    # By default all attachments types are inaccessible.
    # Developers of items identified in the attachment plugin directory
    # are requried to set a location
    location = ContentLocation.INACCESSIBLE

    # Here is where we define all of the arguments we accept on the url
    # such as: schema://whatever/?overflow=upstream&format=text
    # These act the same way as tokens except they are optional and/or
    # have default values set if mandatory. This rule must be followed
    template_args = {
        "cache": {
            "name": _("Cache Age"),
            "type": "int",
            # We default to (600) which means we cache for 10 minutes
            "default": 600,
        },
        "mime": {
            "name": _("Forced Mime Type"),
            "type": "string",
        },
        "name": {
            "name": _("Forced File Name"),
            "type": "string",
        },
        "verify": {
            "name": _("Verify SSL"),
            # SSL Certificate Authority Verification
            "type": "bool",
            # Provide a default
            "default": True,
        },
    }

    def __init__(self, name=None, mimetype=None, cache=None, **kwargs):
        """Initialize some general logging and common server arguments that
        will keep things consistent when working with the configurations that
        inherit this class.

        Optionally provide a filename to over-ride name associated with the
        actual file retrieved (from where-ever).

        The mime-type is automatically detected, but you can over-ride this by
        explicitly stating what it should be.

        By default we cache our responses so that subsiquent calls does not
        cause the content to be retrieved again.  For local file references
        this makes no difference at all.  But for remote content, this does
        mean more then one call can be made to retrieve the (same) data.  This
        method can be somewhat inefficient if disabled.  Only disable caching
        if you understand the consequences.

        You can alternatively set the cache value to an int identifying the
        number of seconds the previously retrieved can exist for before it
        should be considered expired.

        Content is only retrieved again when it is about to be used, such as
        by open(), path or an if statement.  The name, mimetype and size
        always describe the copy already held.
        """

        super().__init__(**kwargs)

        if not mimetypes.inited:
            # Ensure mimetypes has been initialized
            mimetypes.init()

        # Attach Filename (does not have to be the same as path)
        self._name = name

        # The mime type of the attached content.  This is detected if not
        # otherwise specified.
        self._mimetype = mimetype

        # The detected_mimetype, this is only used as a fallback if the
        # mimetype wasn't forced by the user
        self.detected_mimetype = None

        # The detected filename by calling child class. A detected filename
        # is always used if no force naming was specified.
        self.detected_name = None

        # Absolute path to attachment
        self.download_path = None

        # Track open file pointers
        self.__pointers = set()

        # Track what each thread is doing with this attachment
        self.__thread = AttachThreadState()

        # The last path opened by any thread
        self.__opened = None

        # Held while content is replaced or opened, so a file is never
        # removed just before it is opened.  Each attachment has its own, so
        # a slow download never holds up another attachment.
        self._lock = threading.RLock()

        # Set our cache flag; it can be True, False, None, or a (positive)
        # integer... nothing else
        if cache is not None:
            try:
                self.cache = cache if isinstance(cache, bool) else int(cache)

            except (TypeError, ValueError):
                err = f"An invalid cache value ({cache}) was specified."
                self.logger.warning(err)
                raise AppriseImproperlyConfigured(err) from None

            # Some simple error checking
            if self.cache < 0:
                err = f"A negative cache value ({cache}) was specified."
                self.logger.warning(err)
                raise AppriseImproperlyConfigured(err)

        else:
            self.cache = None

        # Validate mimetype if specified
        if self._mimetype and (
            next(
                (
                    t
                    for t in mimetypes.types_map.values()
                    if self._mimetype == t
                ),
                None,
            )
            is None
        ):
            # The type may come from someone else (such as an email's
            # sender), so it is quoted to keep it on one readable line
            err = f"An invalid mime-type ({mimetype!r}) was specified."
            self.logger.warning(err)
            raise AppriseImproperlyConfigured(err)

        return

    @property
    def path(self):
        """Returns the absolute path to the filename.

        If this is not known or is know but has been considered expired (due to
        cache setting), then content is re-retrieved prior to returning.
        """

        if not self.exists():
            # we could not obtain our path
            return None

        with self._lock:
            # Another thread may have replaced the copy while we waited
            return self.download_path if self.exists() else None

    @property
    def name(self):
        """Returns the filename."""
        if self._name:
            # return our fixed content
            return self._name

        with self.details() as available:
            if not available:
                # we could not obtain our name
                return None

            if not self.detected_name:
                # If we get here, our download was successful but we don't
                # have a filename based on our content.
                ext = mimetypes.guess_extension(self.mimetype)
                self.detected_name = (
                    f"{self.unknown_filename}"
                    f"{ext if ext else self.unknown_filename_extension}"
                )

            return self.detected_name

    @property
    def mimetype(self):
        """Returns mime type (if one is present).

        Content is cached once determied to prevent overhead of future calls.
        """
        with self.details() as available:
            if not available:
                # we could not obtain our attachment
                return None

            if self._mimetype:
                # return our pre-calculated cached content
                return self._mimetype

            if not self.detected_mimetype:
                # guess_type() returns: (type, encoding) and sets type to None
                # if it can't otherwise determine it.
                with contextlib.suppress(TypeError):
                    # Directly reference _name and detected_name to prevent
                    # recursion loop (as self.name calls this function)
                    self.detected_mimetype, _ = mimetypes.guess_type(
                        self._name if self._name else self.detected_name,
                        strict=self.strict,
                    )

            # Return our mime type
            return (
                self.detected_mimetype
                if self.detected_mimetype
                else self.unknown_mimetype
            )

    def retrieved(self) -> bool:
        """True if a copy is held, even one too old to be opened again."""
        # Read the path once, since another thread may replace it
        path = self.download_path

        # Access can be turned off after the content was retrieved
        return (
            self.location != ContentLocation.INACCESSIBLE
            and bool(path)
            and os.path.isfile(path)
        )

    @contextlib.contextmanager
    def details(self) -> Iterator[bool]:
        """Keep our copy in place while its name, type or size is read.

        Content is only retrieved when no copy is held at all.
        """
        # Retrieve before taking the lock, so time spent waiting on another
        # thread's download counts towards our own time limit
        available = self.retrieved() or self.exists()
        with self._lock:
            # Another thread may have replaced the copy while we waited
            yield available and (self.retrieved() or self.exists())

    def exists(self, retrieve_if_missing=True):
        """Simply returns true if the object has downloaded and stored the
        attachment AND the attachment has not expired."""
        if self.location == ContentLocation.INACCESSIBLE:
            # our content is inaccessible
            return False

        available = self.usable() or (retrieve_if_missing and self.download())
        if available:
            # This thread may now open the copy it was told about
            self.__thread.checked = self.download_path

        return available

    def usable(self) -> bool:
        """True if the copy we hold does not need to be retrieved again."""
        cache = (
            self.template_args["cache"]["default"]
            if self.cache is None
            else self.cache
        )

        # Read the path once, since another thread may replace it
        path = self.download_path

        try:
            if path and os.path.isfile(path):
                # Content that is open is being sent right now. Retrieving it
                # again would close it, so keep it whatever the cache setting.
                if any(not fp.closed for fp in self.__pointers.copy()):
                    return True

                # We have enough reason to look further into our cached content
                # and verify it has not expired.
                if cache is True:
                    # return our fixed content as is; we will always cache it
                    return True

                if not cache and (
                    # Nobody has opened this copy yet
                    path != self.__opened
                    # Another thread has, but this one checked it beforehand
                    # and is still to open it
                    or (
                        self.__thread.checked == path
                        and self.__thread.opened != path
                    )
                ):
                    # Use it for the upload it was retrieved for
                    cache = self.max_unread_age

                # Verify our cache time to determine whether we will get our
                # content again.
                age_in_sec = time.time() - os.stat(path).st_mtime
                if cache and age_in_sec <= cache:
                    return True

        except OSError:
            # The file is not present
            pass

        return False

    def base64(self, encoding="ascii"):
        """Returns the attachment object as a base64 string otherwise None is
        returned if an error occurs.

        If encoding is set to None, then it is not encoded when returned
        """
        if not self:
            # We could not access the attachment
            self.logger.error(
                f"Could not access attachment {self.url(privacy=True)}."
            )
            raise exception.AppriseFileNotFound("Attachment Missing")

        try:
            with self.open() as f:
                # Prepare our Attachment in Base64
                return (
                    base64.b64encode(f.read()).decode(encoding)
                    if encoding
                    else base64.b64encode(f.read())
                )

        except FileNotFoundError:
            # We no longer have a path to open
            raise exception.AppriseFileNotFound("Attachment Missing") from None

        except (TypeError, OSError) as e:
            self.logger.warning(
                "An I/O error occurred while reading {}.".format(
                    self.name if self else "attachment"
                )
            )
            self.logger.debug(f"I/O Exception: {e!s}")
            raise exception.AppriseDiskIOError(
                "Attachment Access Error"
            ) from e

    def invalidate(self):
        """Release any temporary data that may be open by child classes.
        Externally fetched content should be automatically cleaned up when this
        function is called.

        This function should also reset the following entries to None:
          - detected_name : Should identify a human readable filename
          - download_path: Must contain a absolute path to content
          - detected_mimetype: Should identify mimetype of content
        """

        # Close every tracked pointer without letting cleanup errors escape
        # from invalidate() or __del__().  Another thread may take the last
        # pointer between the check and pop(), which raises KeyError.
        while self.__pointers:
            with contextlib.suppress(KeyError, OSError):
                self.__pointers.pop().close()

        self.detected_name = None
        self.download_path = None
        self.detected_mimetype = None
        return

    def download(self):
        """This function must be over-ridden by inheriting classes.

        Inherited classes MUST populate:
          - detected_name: Should identify a human readable filename
          - download_path: Must contain a absolute path to content
          - detected_mimetype: Should identify mimetype of content

        If a download fails, you should ensure these values are set to None.
        """
        raise NotImplementedError(
            "download() is implimented by the child class."
        )

    def open(self, mode: str = "rb") -> IO[Any]:
        """Return our file pointer and track it (we'll auto close later)"""
        # Read the path once, since each read may retrieve the content again
        path = self.path
        if not path:
            # The content could not be retrieved, so there is nothing to
            # open.  This is an OSError, which callers already handle.
            raise exception.AppriseFileNotFound("Attachment Missing")

        with self._lock:
            if not os.path.isfile(path):
                # Another thread replaced the file before we could open it
                path = self.path
                if not path:
                    raise exception.AppriseFileNotFound("Attachment Missing")

            pointer = open(path, mode=mode)  # noqa: SIM115

            # Stop tracking handles their callers already closed, so an
            # attachment used for many notifications does not keep them all
            for tracked in self.__pointers.copy():
                if tracked.closed:
                    self.__pointers.discard(tracked)

            self.__pointers.add(pointer)

            # With caching off, the next use retrieves a new copy
            self.__opened = self.__thread.opened = path

        return pointer

    def chunk(self, size=5242880):
        """A Generator that yield chunks of a file with the specified size.

        By default the chunk size is set to 5MB (5242880 bytes)
        """

        with self.open() as file:
            while True:
                chunk = file.read(size)
                if not chunk:
                    break

                yield chunk

    def __enter__(self):
        """Support with keyword."""
        pointer = self.open()
        self.__thread.pointers.append(pointer)
        return pointer

    def __exit__(self, value_type, value, traceback):
        """Close the file opened by our with statement."""
        if self.__thread.pointers:
            self.__thread.pointers.pop().close()

    @staticmethod
    def parse_url(url, verify_host=True, mimetype_db=None, sanitize=True):
        """Parses the URL and returns it broken apart into a dictionary.

        This is very specific and customized for Apprise.

        Args:
            url (str): The URL you want to fully parse.
            verify_host (:obj:`bool`, optional): a flag kept with the parsed
                 URL which some child classes will later use to verify SSL
                 keys (if SSL transactions take place).  Unless under very
                 specific circumstances, it is strongly recomended that
                 you leave this default value set to True.

        Returns:
            A dictionary is returned containing the URL fully parsed if
            successful, otherwise None is returned.
        """

        results = URLBase.parse_url(
            url, verify_host=verify_host, sanitize=sanitize
        )

        if not results:
            # We're done; we failed to parse our url
            return results

        # Allow overriding the default config mime type
        if "mime" in results["qsd"]:
            results["mimetype"] = (
                results["qsd"].get("mime", "").strip().lower()
            )

        # Allow overriding the default file name
        if "name" in results["qsd"]:
            # Strip any directory components to prevent path traversal
            # (e.g. ?name=/etc/passwd yields "passwd").  If the result is
            # empty after stripping, treat it as though ?name= was not
            # specified so the caller falls through to the next name source.
            _fname = os.path.basename(results["qsd"].get("name", "")).strip()
            if _fname:
                results["name"] = _fname

        # Our cache value
        if "cache" in results["qsd"]:
            # First try to get it's integer value
            try:
                results["cache"] = int(results["qsd"]["cache"])

            except (ValueError, TypeError):
                # No problem, it just isn't an integer; now treat it as a bool
                # instead:
                results["cache"] = parse_bool(results["qsd"]["cache"])

        return results

    def __len__(self):
        """Returns the filesize of the attachment."""
        with self.details() as available:
            try:
                return os.path.getsize(self.download_path) if available else 0

            except OSError:
                # OSError can occur if the file is inaccessible
                return 0

    def __bool__(self):
        """Allows the Apprise object to be wrapped in an based 'if statement'.

        True is returned if our content was downloaded correctly.
        """
        return bool(self.path)

    def __del__(self):
        """Perform any house cleaning."""
        self.invalidate()
