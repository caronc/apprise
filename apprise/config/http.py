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

import math
import re
import time

import requests

from ..common import ConfigFormat
from ..locale import gettext_lazy as _
from ..utils.http import (
    AppriseWatchdogUnavailable,
    TimedDownload,
    read_bounded_response,
)
from ..utils.parse import URL_ENCODED_PATH_SAFE_CHARS
from .base import ConfigBase

# Support YAML formats
# text/yaml
# text/x-yaml
# application/yaml
# application/x-yaml
MIME_IS_YAML = re.compile(r"(text|application)/(x-)?yaml", re.I)

# Support TEXT formats
# text/plain
# text/html
MIME_IS_TEXT = re.compile(r"text/(plain|html)", re.I)


class ConfigHTTP(ConfigBase):
    """A wrapper for HTTP based configuration sources."""

    # The default descriptive name associated with the service
    service_name = _("Web Based")

    # The default protocol
    protocol = "http"

    # The default secure protocol
    secure_protocol = "https"

    # If an HTTP error occurs, define the number of characters you still want
    # to read back.  This is useful for debugging purposes, but nothing else.
    # The idea behind enforcing this kind of restriction is to prevent abuse
    # from queries to services that may be untrusted.
    max_error_buffer_size = 2048

    def __init__(self, headers=None, **kwargs):
        """Initialize HTTP Object.

        headers can be a dictionary of key/value pairs that you want to
        additionally include as part of the server headers to post with
        """
        super().__init__(**kwargs)

        self.schema = "https" if self.secure else "http"

        self.fullpath = kwargs.get("fullpath")
        if not isinstance(self.fullpath, str):
            self.fullpath = "/"

        self.headers = {}
        if headers:
            # Store our extra headers
            self.headers.update(headers)

        return

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified arguments."""

        # Prepare our cache value
        if isinstance(self.cache, bool) or not self.cache:
            cache = "yes" if self.cache else "no"

        else:
            cache = int(self.cache)

        # Define any arguments set
        params = {
            "encoding": self.encoding,
            "cache": cache,
        }

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        if self.config_format:
            # A format was enforced; make sure it's passed back with the url
            params["format"] = self.config_format

        # Append our headers into our args
        params.update({f"+{k}": v for k, v in self.headers.items()})

        # Determine Authentication
        auth = self.url_auth(privacy)

        default_port = 443 if self.secure else 80
        return "{schema}://{auth}{hostname}{port}{fullpath}/?{params}".format(
            schema=self.secure_protocol if self.secure else self.protocol,
            auth=auth,
            hostname=self.quote(self.host, safe=""),
            port=(
                ""
                if self.port is None or self.port == default_port
                else f":{self.port}"
            ),
            fullpath=self.quote(
                self.fullpath, safe=URL_ENCODED_PATH_SAFE_CHARS
            ),
            params=self.urlencode(params),
        )

    def read(self, **kwargs):
        """Perform retrieval of the configuration based on the specified
        request."""

        # prepare XML Object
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

        self.logger.debug(
            f"HTTP POST URL: {url} (cert_verify={self.verify_certificate!r})"
        )

        # Prepare our response object
        response = None

        # Where our request object will temporarily live.
        r = None

        # A read may run no longer than one service may take (the same
        # budget an attachment download gets), counted from here; 0 means
        # no limit
        timeout = self.asset._service_timeout
        started = time.monotonic()

        # Always call throttle before any remote server i/o is made
        self.throttle()

        # Follow the asset's download rules when it has them; the session
        # checks every address and redirect, and never uses a proxy.  The
        # read is cut off once its time is up, at any point and through
        # every redirect.
        download = TimedDownload(
            self.asset.url_filter,
            timeout,
            self.request_timeout,
            started=started,
        )

        try:
            # Make our request
            with (
                download.track(),
                download.session.post(
                    url,
                    headers=headers,
                    auth=auth,
                    verify=self.verify_certificate,
                    # Never wait longer than the time left, whether
                    # connecting or for the server to answer
                    timeout=download.request_timeout,
                    allow_redirects=self.redirects,
                    stream=True,
                ) as r,
            ):
                # Handle Errors
                r.raise_for_status()

                # raise_for_status() only covers 4xx/5xx; when redirect
                # following is disabled any 3xx must be treated as a failure
                # so we do not silently return a redirect stub as config.
                # Using a status-code range rather than r.is_redirect
                # catches 3xx responses that lack a Location header.
                if not self.redirects and 300 <= r.status_code < 400:
                    self.logger.error(
                        "HTTP redirect encountered but redirect "
                        "following is disabled:"
                        f" {self.url(privacy=True)}"
                    )
                    return None

                # Get our file-size (if known)
                try:
                    file_size = int(r.headers.get("Content-Length", "0"))
                except (TypeError, ValueError):
                    # Handle edge case where Content-Length is a bad value
                    file_size = 0

                # A limit of zero means there is no limit
                limit = (
                    self.max_buffer_size
                    if self.max_buffer_size > 0
                    else math.inf
                )

                # Refuse a body that says up front it is too large; otherwise
                # stream it, since Content-Length may be missing or may
                # describe compressed rather than expanded content.
                content = (
                    read_bounded_response(r, limit)
                    if file_size <= limit
                    else None
                )

                if download.expired:
                    # Cut off part way through, so what we have is
                    # incomplete
                    raise requests.Timeout()

                if content is None:
                    self.logger.error(
                        "HTTP config response exceeds maximum buffer length "
                        "(%sKB)",
                        int(self.max_buffer_size / 1024),
                    )
                    return None

                try:
                    response = content.decode(
                        r.encoding or "utf-8", errors="replace"
                    )

                except LookupError:
                    # The server named a character set we don't know
                    response = content.decode("utf-8", errors="replace")

                # Detect config format based on mime if the format isn't
                # already enforced
                content_type = r.headers.get(
                    "Content-Type", "application/octet-stream"
                )
                if self.config_format is None and content_type:
                    if MIME_IS_YAML.match(content_type) is not None:
                        # YAML data detected based on header content
                        self.default_config_format = ConfigFormat.YAML

                    elif MIME_IS_TEXT.match(content_type) is not None:
                        # TEXT data detected based on header content
                        self.default_config_format = ConfigFormat.TEXT

        except requests.RequestException as e:
            if download.expired:
                # The time limit cut the connection off
                self.logger.error(
                    "HTTP configuration read took longer than %gs: %s",
                    timeout,
                    self.url(privacy=True),
                )

            elif download.refused(e):
                # The address, one it redirected to, or every address it
                # resolved to is not allowed
                self.logger.error(
                    "HTTP configuration refused by the download address"
                    " rules: %s",
                    self.url(privacy=True),
                )

            else:
                self.logger.error(
                    "A Connection error occurred retrieving HTTP "
                    f"configuration from {self.host}."
                )

            self.logger.debug(f"Socket Exception: {e!s}")

            # Return None (signifying a failure)
            return None

        except AppriseWatchdogUnavailable as e:
            # No thread could be started to keep the time limit, so the
            # read is not attempted without one
            self.logger.error(
                "Could not start the time limit for HTTP configuration: %s",
                self.url(privacy=True),
            )
            self.logger.debug("Thread Exception: %s", str(e))

            # Return None (signifying a failure)
            return None

        finally:
            # Close the session we opened
            download.close()

        # Return our response object
        return response

    @staticmethod
    def parse_url(url):
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = ConfigBase.parse_url(url)

        if not results:
            # We're done early as we couldn't load the results
            return results

        # Add our headers that the user can potentially over-ride if they wish
        # to to our returned result set
        results["headers"] = results["qsd-"]
        results["headers"].update(results["qsd+"])

        return results
