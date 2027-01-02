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

import base64
from collections.abc import Iterator
import contextlib
from contextvars import ContextVar
import mimetypes
import os
import threading
import time
from typing import IO, Any, Optional
import weakref

from .. import exception
from ..common import ContentLocation
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..url import URLBase
from ..utils.parse import parse_bool

# The files opened by with statements, newest last since they can be nested.
# Every thread and async task has its own, so each only closes what it opened
# itself.  Each entry is the attachment and its file, or None when there is
# nothing to close.
ATTACH_ENTERED: ContextVar[
    tuple[tuple[weakref.ref, Optional[IO[Any]]], ...]
] = ContextVar("apprise_attach_entered", default=())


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

    # A copy is always kept for this many seconds, even with caching turned
    # off. It is only worth setting where retrieving the content is slow.
    min_cache_age = 0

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

        Web content is always kept for a few seconds (see min_cache_age), even
        with caching turned off.  After that, it is retrieved again when it is
        next used, such as by open(), path or an if statement.  The name,
        mimetype and size always describe the copy already held.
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

        # Track open file pointers.  A weak reference does not keep a file
        # open by itself, so one that is forgotten after an error is still
        # closed.  This is a tuple since exists() reads it without holding the
        # lock, and a tuple never changes while another thread reads it.
        self.__pointers = ()

        # Held while content is retrieved, read or removed, so a file never
        # disappears just before it is opened.  Each attachment has its own,
        # so a slow download never holds up another attachment.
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

        with self.held(fresh=True) as path:
            # None if we could not obtain our path
            return path

    @property
    def name(self):
        """Returns the filename."""
        if self._name:
            # return our fixed content
            return self._name

        with self.held() as path:
            if not path:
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
        if self._mimetype:
            # return our pre-calculated cached content
            return self._mimetype if self.available() else None

        with self.held() as path:
            if not path:
                # we could not obtain our attachment
                return None

            if not self.detected_mimetype:
                # guess_type() returns: (type, encoding) and sets type to None
                # if it can't otherwise determine it.
                #
                # Directly reference _name and detected_name to prevent
                # recursion loop (as self.name calls this function)
                name = self._name or self.detected_name or ""

                # The leading ./ keeps a name that looks like a URL (such
                # as data:a/b/c, or //[x.png) from being read as one
                self.detected_mimetype, _ = mimetypes.guess_type(
                    f"./{name}",
                    strict=self.strict,
                )

            # Return our mime type
            return (
                self.detected_mimetype
                if self.detected_mimetype
                else self.unknown_mimetype
            )

    def available(self) -> bool:
        """True if any copy is held; content is only retrieved without one."""
        # Read the path once, since another thread may clear it
        path = self.download_path
        if (
            # Access can be turned off after the content was retrieved
            self.location != ContentLocation.INACCESSIBLE
            and path
            and os.path.isfile(path)
        ):
            return True

        return self.exists()

    @contextlib.contextmanager
    def held(self, fresh: bool = False) -> Iterator[Optional[str]]:
        """Provide the path to our copy, which is kept until the block ends.

        - The path is None if the content could not be retrieved.
        - ``fresh`` retrieves the content again if it has expired.
        """
        # Retrieve before waiting for the lock, so that time spent waiting
        # for another thread counts toward the download's time limit
        found = self.exists() if fresh else self.available()
        with self._lock:
            yield self.download_path if found else None

    def exists(self, retrieve_if_missing=True):
        """Simply returns true if the object has downloaded and stored the
        attachment AND the attachment has not expired."""
        if self.location == ContentLocation.INACCESSIBLE:
            # our content is inaccessible
            return False

        cache = (
            self.template_args["cache"]["default"]
            if self.cache is None
            else self.cache
        )

        # Never wait for the lock here; download() has to start its time limit
        # before it waits for another thread.  A missing file raises an
        # OSError.
        with contextlib.suppress(OSError):
            # Read the path once, since another thread may replace it
            path = self.download_path
            if path and os.path.isfile(path):
                # Content that is open is being sent right now. Retrieving it
                # again would close it, so keep it whatever the cache setting.
                for ref in self.__pointers:
                    pointer = ref()
                    if pointer is not None and not pointer.closed:
                        return True

                # We have enough reason to look further into our cached content
                # and verify it has not expired.
                if cache is True:
                    # return our fixed content as is; we will always cache it
                    return True

                # Verify our cache time to determine whether we will get our
                # content again.
                max_age = max(cache, self.min_cache_age)
                age_in_sec = time.time() - os.stat(path).st_mtime

                # Without a cache the age is ignored, since a file dated in
                # the future would always look new
                if max_age and age_in_sec < max_age:
                    return True

        return False if not retrieve_if_missing else self.download()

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

        with self._lock:
            # Close every tracked pointer without letting cleanup errors
            # escape from invalidate() or __del__().
            for ref in self.__pointers:
                pointer = ref()
                if pointer is not None:
                    with contextlib.suppress(OSError):
                        pointer.close()

            self.__pointers = ()

            self.detected_name = None
            self.download_path = None
            self.detected_mimetype = None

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
        with self.held(fresh=True) as path:
            if not path:
                # The content could not be retrieved, so there is nothing to
                # open.  This is an OSError, which callers already handle.
                raise exception.AppriseFileNotFound("Attachment Missing")

            pointer = open(path, mode=mode)  # noqa: SIM115

            # Keep the files still in use and add the new one
            self.__pointers = (
                *(ref for ref in self.__pointers if ref() is not None),
                weakref.ref(pointer),
            )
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
        self.remember_entered(pointer)
        return pointer

    def remember_entered(self, pointer: Optional[IO[Any]]) -> None:
        """Track a file for __exit__() to close; None closes nothing."""
        ATTACH_ENTERED.set(
            (*ATTACH_ENTERED.get(), (weakref.ref(self), pointer))
        )

    def __exit__(self, value_type, value, traceback):
        """Close the file opened by our with statement."""
        entered = ATTACH_ENTERED.get()
        owner, pointer = entered[-1] if entered else (None, None)
        if owner is None or owner() is not self:
            # Another thread entered this with statement, so its file is not
            # ours to find; it is closed along with the attachment
            return

        ATTACH_ENTERED.set(entered[:-1])
        if pointer is not None:
            pointer.close()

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
        with self.held() as path:
            if not path:
                return 0

            try:
                return os.path.getsize(path)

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
