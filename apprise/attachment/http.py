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

from __future__ import annotations

import contextlib
from email.message import Message
import os
import re
from tempfile import NamedTemporaryFile
import time
from typing import Any, Optional

import requests

from ..common import ContentLocation
from ..locale import gettext_lazy as _
from ..utils.http import AppriseWatchdogUnavailable, TimedDownload
from ..utils.parse import url_decode
from .base import AttachBase

# A plain type such as image/png, using only the characters RFC 6838 allows
IS_MIMETYPE = re.compile(
    r"[a-z0-9][a-z0-9!#$&^_.+-]{0,126}/[a-z0-9][a-z0-9!#$&^_.+-]{0,126}"
)


class AttachHTTP(AttachBase):
    """A wrapper for HTTP based attachment sources."""

    # The default descriptive name associated with the service
    service_name = _("Web Based")

    # The default protocol
    protocol = "http"

    # The default secure protocol
    secure_protocol = "https"

    # The number of bytes in memory to read from the remote source at a time
    chunk_size = 8192

    # Web based requests are remote/external to our current location
    location = ContentLocation.HOSTED

    # A notification checks, names and opens a file, and may go to many
    # services at once; this lets all of that share a single download.
    min_cache_age = 5

    def __init__(
        self,
        headers: Optional[dict[str, str]] = None,
        http_session: Optional[requests.Session] = None,
        download_dir: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize an HTTP attachment.

        ``headers`` adds request headers. ``download_dir`` selects the
        temporary-file directory and defaults to the system location.
        """
        # Where our content is written to upon a call to download.  Set first,
        # since __del__() needs it even when an argument below is refused.
        self._temp_file = None

        super().__init__(**kwargs)

        self.schema = "https" if self.secure else "http"

        self.fullpath = kwargs.get("fullpath")
        if not isinstance(self.fullpath, str):
            self.fullpath = "/"

        self.headers = {}
        if headers:
            # Store our extra headers
            self.headers.update(headers)

        # Applications may provide a policy-aware Requests session. The
        # download time limit can cut off an HTTPPolicySession part way
        # through.  Any other session is only checked between chunks, so
        # a server slow to send its headers can still hold it up.
        self.http_session = http_session

        # Applications may store downloads outside the system temp directory.
        self.download_dir = download_dir

        # Preserve storage failures for callers that need a detailed error.
        self.download_error = None

        # Our Query String Dictionary; we use this to track arguments
        # specified that aren't otherwise part of this class
        self.qsd = {
            k: v
            for k, v in kwargs.get("qsd", {}).items()
            if k not in self.template_args
        }

        return

    def download(self, **kwargs: Any) -> bool:
        """Perform retrieval of the configuration based on the specified
        request."""

        self.download_error = None

        if self.location == ContentLocation.INACCESSIBLE:
            # our content is inaccessible
            return False

        # prepare header
        headers = {
            "User-Agent": self.app_id,
        }

        # Apply any/all header over-rides defined
        headers.update(self.headers)

        # Basic Auth support handling for request
        auth = self.request_auth

        url = f"{self.schema}://{self.host}"
        if isinstance(self.port, int):
            url += f":{self.port}"

        url += self.fullpath

        # Where our request object will temporarily live.
        r = None

        # A download may run no longer than one service may take, counted
        # from here; 0 means no limit
        timeout = self.asset._service_timeout
        started = time.monotonic()

        # Always call throttle before any remote server i/o is made
        self.throttle()

        with self._lock:
            if self.exists(retrieve_if_missing=False):
                # Due to locking; it's possible a concurrent thread already
                # handled the retrieval in which case we can safely move on
                self.logger.trace(
                    "HTTP Attachment %s already retrieved",
                    self._temp_file.name,
                )
                return True

            # Ensure any existing content set has been invalidated
            self.invalidate()

            self.logger.debug(
                "HTTP Attachment Fetch URL:"
                f" {url} (cert_verify={self.verify_certificate!r})"
            )

            # Use the caller's transport when it needs destination policy,
            # then the asset's download rules, and cut the download off once
            # its time is up, at any point and through every redirect
            download = TimedDownload(
                self.asset.url_filter,
                timeout,
                self.request_timeout,
                session=self.http_session,
                started=started,
            )

            try:
                if download.expired:
                    # Our time was spent waiting for another thread
                    raise requests.Timeout()

                with (
                    download.track(),
                    download.session.get(
                        url,
                        headers=headers,
                        auth=auth,
                        params=self.qsd,
                        verify=self.verify_certificate,
                        # Never wait longer than the time left, whether
                        # connecting or for the server to answer
                        timeout=download.request_timeout,
                        allow_redirects=self.redirects,
                        stream=True,
                    ) as r,
                ):
                    if download.expired:
                        # Time ran out just as the reply arrived
                        raise requests.Timeout()

                    # Handle Errors
                    r.raise_for_status()

                    # Reject every 3xx response when redirects are disabled,
                    # including responses without a Location header.
                    if not self.redirects and 300 <= r.status_code < 400:
                        self.logger.error(
                            "HTTP redirect encountered but redirect "
                            "following is disabled:"
                            f" {self.url(privacy=True)}"
                        )
                        return False

                    # Get our file-size (if known)
                    try:
                        file_size = int(r.headers.get("Content-Length", "0"))
                    except (TypeError, ValueError):
                        # Handle edge case where Content-Length is a bad value
                        file_size = 0

                    # Perform a little Q/A on file limitations and restrictions
                    if (
                        self.max_file_size > 0
                        and file_size > self.max_file_size
                    ):
                        # The content is too large.
                        self.logger.error(
                            "HTTP response exceeds allowable maximum file"
                            f" length ({int(self.max_file_size / 1024)}KB):"
                            f" {self.url(privacy=True)}"
                        )

                        # Return False (signifying a failure)
                        return False

                    # Keep only the type itself, so text/csv is read from
                    # "text/csv; charset=utf-8".  Services expect it without
                    # any parameters.
                    content_type = (
                        (r.headers.get("Content-Type") or "")
                        .partition(";")[0]
                        .strip()
                        .lower()
                    )

                    # An empty or malformed type is treated as none given,
                    # and is worked out from the filename.
                    self.detected_mimetype = (
                        content_type
                        if IS_MIMETYPE.fullmatch(content_type)
                        else None
                    )

                    # Parse the header the standard way so a quoted name
                    # may hold an apostrophe and trailing parameters
                    # (; size=10) are not read as part of the name.
                    header = Message()
                    header["Content-Disposition"] = r.headers.get(
                        "Content-Disposition", ""
                    )
                    # An empty name keeps the one taken from the URL path
                    name = header.get_filename()
                    if name:
                        self.detected_name = name

                    # Keep the file on Windows; __del__ cleans it up.
                    self._temp_file = NamedTemporaryFile(  # noqa: SIM115
                        delete=False,
                        dir=self.download_dir,
                    )

                    # Get our chunk size
                    chunk_size = self.chunk_size

                    # Track all bytes written to disk
                    bytes_written = 0

                    # If we get here, we can now safely write our content to
                    # disk
                    for chunk in r.iter_content(chunk_size=chunk_size):
                        if download.expired:
                            # Time is up.  This also stops a session the
                            # time limit could not cut off.
                            break

                        # filter out keep-alive chunks
                        if chunk:
                            # Enforce the limit while streaming because the
                            # server may omit or misreport Content-Length.
                            if (
                                self.max_file_size > 0
                                and bytes_written + len(chunk)
                                > self.max_file_size
                            ):
                                # The downloaded content is too large.
                                self.logger.error(
                                    "HTTP response exceeds allowable"
                                    " maximum file length"
                                    f" ({int(self.max_file_size / 1024)}"
                                    f"KB): {self.url(privacy=True)}"
                                )

                                # Invalidate any variables previously set
                                self.invalidate()

                                # Return False (signifying a failure)
                                return False

                            self._temp_file.write(chunk)
                            bytes_written = self._temp_file.tell()

                    if download.expired:
                        # Cut off part way through, so what we have is
                        # incomplete
                        self.logger.error(
                            "HTTP attachment download took longer than"
                            f" {timeout:g}s: {self.url(privacy=True)}"
                        )

                        # Invalidate any variables previously set
                        self.invalidate()

                        # Return False (signifying a failure)
                        return False

                    # Ensure our content is flushed to disk for post-processing
                    self._temp_file.flush()

                    # Set our minimum requirements for a successful download()
                    # call
                    self.download_path = self._temp_file.name
                    if not self.detected_name:
                        # The path is percent-encoded; decode it first so an
                        # encoded slash can't leave a folder in the name
                        self.detected_name = os.path.basename(
                            url_decode(self.fullpath)
                        )

            except requests.RequestException as e:
                if download.expired:
                    # The time limit cut the connection off
                    self.logger.error(
                        "HTTP attachment download took longer than"
                        f" {timeout:g}s: {self.url(privacy=True)}"
                    )

                elif download.refused(e):
                    # The address, one it redirected to, or every address
                    # it resolved to is not allowed
                    self.logger.error(
                        "HTTP attachment refused by the download address"
                        " rules: %s",
                        self.url(privacy=True),
                    )

                else:
                    self.logger.error(
                        "A Connection error occurred retrieving HTTP "
                        "attachment from %s.",
                        self.host,
                    )

                self.logger.debug(f"Socket Exception: {e!s}")

                # Invalidate any variables previously set
                self.invalidate()

                # Return False (signifying a failure)
                return False

            except AppriseWatchdogUnavailable as e:
                # No thread could be started to keep the time limit, so the
                # download is not attempted without one
                self.logger.error(
                    "Could not start the time limit for HTTP attachment: %s",
                    self.url(privacy=True),
                )
                self.logger.debug("Thread Exception: %s", str(e))

                # Invalidate any variables previously set
                self.invalidate()

                # Return False (signifying a failure)
                return False

            except OSError as e:
                # IOError remains for compatibility; modern Python raises
                # OSError here.

                self.download_error = e

                # Could not open and/or write the temporary file
                self.logger.error(
                    "Could not write attachment to disk:"
                    f" {self.url(privacy=True)}"
                )

                # Invalidate any variables previously set
                self.invalidate()

                # Return False (signifying a failure)
                return False

            finally:
                # Close our own session, but leave the caller's open
                download.close()

        # Return our success
        return True

    def invalidate(self):
        """Close our temporary file."""
        # A download that is still running is left to finish first
        with self._lock:
            # Close everything reading the file first, since Windows can not
            # remove a file that is still open
            super().invalidate()

            if self._temp_file:
                self.logger.trace(
                    "Attachment cleanup of %s", self._temp_file.name
                )
                # Do not let temporary-file cleanup errors escape from
                # __del__().
                with contextlib.suppress(OSError):
                    self._temp_file.close()

                with contextlib.suppress(OSError):
                    # Ensure our file is removed (if it exists)
                    os.unlink(self._temp_file.name)

                # Reset our temporary file to prevent from entering
                # this block again
                self._temp_file = None

    def __del__(self):
        """Tidy memory if open."""
        self.invalidate()

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified arguments."""

        # Our URL parameters
        params = {}

        # Prepare our cache value
        if self.cache is not None:
            if isinstance(self.cache, bool) or not self.cache:
                cache = "yes" if self.cache else "no"
            else:
                cache = int(self.cache)

            # Set our cache value
            params["cache"] = cache

        if self._mimetype:
            # A format was enforced
            params["mime"] = self._mimetype

        if self._name:
            # A name was enforced
            params["name"] = self._name

        # Append our headers into our parameters
        params.update(self.url_kwargs("+", self.headers, privacy))

        # Apply any remaining entries to our URL; these may hold a download
        # token
        params.update(self.url_kwargs("", self.qsd, privacy))

        # Return our constructed URL
        return self.construct_url(
            # The path is still encoded, and is written as it is
            fullpath=self.fullpath,
            params=params,
            privacy=privacy,
        )

    @staticmethod
    def parse_url(url):
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = AttachBase.parse_url(url, sanitize=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Add our headers that the user can potentially over-ride if they wish
        # to to our returned result set
        results["headers"] = results["qsd-"]
        results["headers"].update(results["qsd+"])

        return results
