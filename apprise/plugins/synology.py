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

from json import dumps
from typing import Any

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.json import requests_json_payload
from ..utils.parse import (
    URL_ENCODED_PATH_SAFE_CHARS,
    URL_SEGMENT_SAFE_CHARS,
)
from .base import NotifyBase

# For API Details see:
# https://kb.synology.com/en-au/DSM/help/Chat/chat_integration


class NotifySynology(NotifyBase):
    """A wrapper for Synology Chat Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Synology Chat"

    # The services URL
    service_url = "https://www.synology.com/"

    # The default protocol
    protocol = "synology"

    # The default secure protocol
    secure_protocol = "synologys"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/synology_chat/"

    # Title is to be part of body
    title_maxlen = 0

    # Synology Chat refuses messages that are posted too quickly, even though
    # it is normally local, so leave a short pause between them
    request_rate_per_sec = 0.5

    # Define object templates
    templates = (
        "{schema}://{host}/{token}",
        "{schema}://{host}:{port}/{token}",
        "{schema}://{user}@{host}/{token}",
        "{schema}://{user}@{host}:{port}/{token}",
        "{schema}://{user}:{password}@{host}/{token}",
        "{schema}://{user}:{password}@{host}:{port}/{token}",
        "{schema}://{user}:{password}@{host}:{port}/{token}{path}",
    )

    # Define our tokens; these are the minimum tokens required required to
    # be passed into this function (as arguments). The syntax appends any
    # previously defined in the base package and builds onto them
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
            "path": {
                "name": _("Path"),
                "type": "string",
                "map_to": "fullpath",
                "default": "/",
            },
            "token": {
                "name": _("Token"),
                "type": "string",
                "required": True,
                "private": True,
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "file_url": {
                "name": _("Upload"),
                "type": "string",
            },
            "token": {
                "alias_of": "token",
            },
        },
    )

    # Define any kwargs we're using
    template_kwargs = {
        "headers": {
            "name": _("HTTP Header"),
            "prefix": "+",
        },
    }

    def __init__(self, token=None, headers=None, file_url=None, **kwargs):
        """Initialize Synology Chat Object.

        headers can be a dictionary of key/value pairs that you want to
        additionally include as part of the server headers to post with
        """
        super().__init__(**kwargs)

        self.token = token
        if not self.token:
            msg = "An invalid Synology Token was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # A URL with no path at all (synology://host?token=abc) has no
        # fullpath.  Use "/" for it, just like the trailing slash form,
        # so send() and url_id() always have a string to work with.
        fullpath = kwargs.get("fullpath")
        self.fullpath = fullpath if isinstance(fullpath, str) else "/"

        # A URL to an attachment you want to upload (must be less then 32MB
        # Acording to API details (at the time of writing plugin)
        self.file_url = file_url

        self.headers = {}
        if headers:
            # Store our extra headers
            self.headers.update(headers)

        return

    @property
    def url_identifier(self):
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (
            self.secure_protocol if self.secure else self.protocol,
            self.user,
            self.password,
            self.host,
            self.port,
            self.token,
            self.fullpath.rstrip("/"),
        )

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {}

        if self.file_url:
            params["file_url"] = self.file_url

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        # Append our headers into our parameters
        params.update(self.url_kwargs("+", self.headers, privacy))

        # Determine Authentication
        auth = self.url_auth(privacy)

        default_port = 443 if self.secure else 80

        return (
            "{schema}://{auth}{hostname}{port}/{token}"
            "{fullpath}?{params}".format(
                schema=self.secure_protocol if self.secure else self.protocol,
                auth=auth,
                # never encode hostname since we're expecting it to be a valid
                # one
                hostname=self.host,
                port=(
                    ""
                    if self.port is None or self.port == default_port
                    else f":{self.port}"
                ),
                token=self.pprint(self.token, privacy, safe=""),
                fullpath=(
                    NotifySynology.quote(
                        self.fullpath, safe=URL_ENCODED_PATH_SAFE_CHARS
                    )
                    if self.fullpath
                    else "/"
                ),
                params=NotifySynology.urlencode(params),
            )
        )

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform Synology Chat Notification."""

        # Prepare HTTP Headers
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "*/*",
        }

        # Apply any/all header over-rides defined
        headers.update(self.headers)

        # prepare Synology Object
        payload = {
            "text": body,
        }

        if self.file_url:
            payload["file_url"] = self.file_url

        # Prepare our parameters
        params = {
            "api": "SYNO.Chat.External",
            "method": "incoming",
            "version": 2,
            "token": self.token,
        }

        # Basic Auth support handling for request
        auth = self.request_auth

        # Set our schema
        schema = "https" if self.secure else "http"

        url = f"{schema}://{self.host}"
        if isinstance(self.port, int):
            url += f":{self.port}"

        # Prepare our Synology API URL
        url += self.fullpath + "/webapi/entry.cgi"

        self.logger.debug(
            "Synology Chat POST URL:"
            f" {url} (cert_verify={self.verify_certificate!r})"
        )
        self.logger.debug(f"Synology Chat Payload: {payload!s}")

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            r = requests.post(
                url,
                # Passing a dict lets requests URL-encode the form value so
                # characters like &, + and % reach Synology Chat intact
                data={"payload": dumps(payload)},
                params=params,
                headers=headers,
                auth=auth,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )
            if r.status_code < 200 or r.status_code >= 300:
                # We had a problem
                status_str = NotifySynology.http_response_code_lookup(
                    r.status_code
                )

                self.logger.warning(
                    "Failed to send Synology Chat notification: %s%serror=%s.",
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )

                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )

                # Return; we're done
                return False

            else:
                # Extract JSON Payload
                content = requests_json_payload(r)

                # A refused message also comes back as HTTP 200, e.g.
                # {"error": {"code": 404, "errors": "invalid token"},
                #  "success": false}
                # Only a clear refusal is a failure.  Any other reply still
                # counts as sent.
                if content.get("success") is False:
                    # The error is normally an object holding a code
                    error = content.get("error")
                    code = (
                        error.get("code") if isinstance(error, dict) else None
                    )

                    # Only a number is shown in our warning.  The debug
                    # output holds the full reply.
                    self.logger.warning(
                        "Synology Chat refused the notification: error=%s.",
                        code if isinstance(code, int) else None,
                    )

                    self.logger.debug(
                        "Response Details:\r\n%r", (r.content or b"")[:2000]
                    )

                    # Return; we're done
                    return False

                self.logger.info("Sent Synology Chat notification.")

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending Synology "
                f"Chat notification to {self.host}."
            )
            self.logger.debug(f"Socket Exception: {e!s}")

            # Return; we're done
            return False

        return True

    @staticmethod
    def parse_url(url):
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Add our headers that the user can potentially over-ride if they wish
        # to to our returned result set and tidy entries by unquoting them
        results["headers"] = {
            NotifySynology.unquote(x): NotifySynology.unquote(y)
            for x, y in results["qsd+"].items()
        }

        # Set our token if found as an argument
        if "token" in results["qsd"] and len(results["qsd"]["token"]):
            results["token"] = NotifySynology.unquote(results["qsd"]["token"])

        else:
            # Get unquoted entries
            entries = NotifySynology.split_path(results["fullpath"])
            if entries:
                # Pop the first element
                results["token"] = entries.pop(0)

                # Update our fullpath to not include our token.  The
                # fullpath still holds escapes (such as %20) that the
                # token no longer has, so measure the token the way it
                # is written there.
                results["fullpath"] = results["fullpath"][
                    len(
                        NotifySynology.quote(
                            results["token"], safe=URL_SEGMENT_SAFE_CHARS
                        )
                    )
                    + 1 :
                ]

        # Set upload/file_url if not otherwise set
        if "file_url" in results["qsd"] and len(results["qsd"]["file_url"]):
            results["file_url"] = NotifySynology.unquote(
                results["qsd"]["file_url"]
            )

        return results
