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

from json import loads
import re
from typing import Any, Optional, Union

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import validate_regex
from .base import NotifyBase

# Register at https://sct.ftqq.com/ or https://doc.max.ft07.com/
#   - do as the page describe and you will get the token

# Syntax:
#  schan://{access_token}/

# ServerChan Max SendKey: scx-<uid>-<secret> (strictly case-sensitive)
# UID must be a positive integer without leading zeros (1 to 20 digits)
SERVERCHAN_MAX_RE = re.compile(r"^scx-([1-9][0-9]{0,19})-(.+)$")

# ServerChan3 SendKey: sctp<uid>t<secret>
# The uid becomes part of the hostname, so it can be no longer than one
# DNS label (63 characters)
SERVERCHAN_SC3_RE = re.compile(r"^sctp([0-9]{1,63})t(.+)$")


class NotifyServerChan(NotifyBase):
    """A wrapper for ServerChan Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "ServerChan"

    # The services URL
    service_url = "https://sct.ftqq.com/"

    # All notification requests are secure
    secure_protocol = "schan"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/serverchan/"

    # ServerChan API endpoints
    notify_url = "https://sctapi.ftqq.com/{token}.send"
    notify_sc3_url = "https://{uid}.push.ft07.com/send/{token}.send"
    notify_max_url = "https://{uid}.max.ft07.com/{token}.send"

    # Define object templates
    templates = ("{schema}://{token}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "token": {
                "name": _("Token"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[a-z0-9-]+$", "i"),
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "token": {
                "alias_of": "token",
            },
        },
    )

    def __init__(self, token: str, **kwargs: Any) -> None:
        """Initialize ServerChan Object."""
        super().__init__(**kwargs)

        # Surrounding whitespace is never part of a SendKey
        raw_token = token.strip() if isinstance(token, str) else ""

        # Token (associated with project)
        self.token = validate_regex(
            raw_token, *self.template_tokens["token"]["regex"]
        )
        if not self.token:
            msg = "An invalid ServerChan API Token was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Resolve and validate endpoint strictly by SendKey prefix
        self._notify_url = self._resolve_notify_url(self.token)

    def _resolve_notify_url(self, token: str) -> str:
        """Return the API address for ``token``, picked by its prefix."""
        # ServerChan Max keys are sent to their own uid subdomain
        if token.startswith("scx-"):
            match = SERVERCHAN_MAX_RE.match(token)
            if not match:
                # A broken Max key must never fall back to ServerChan Turbo
                msg = "An invalid ServerChan Max API Token was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            return self.notify_max_url.format(
                uid=match.group(1),
                token=token,
            )

        # ServerChan3 keys are also sent to their own uid subdomain
        if token.startswith("sctp"):
            match = SERVERCHAN_SC3_RE.match(token)
            if not match:
                # A broken ServerChan3 key must never fall back either
                msg = "An invalid ServerChan3 API Token was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            return self.notify_sc3_url.format(
                uid=match.group(1),
                token=token,
            )

        # Everything else is a ServerChan Turbo key
        return self.notify_url.format(token=token)

    def _redact(self, content: Union[str, bytes]) -> Union[str, bytes]:
        """Return ``content`` with the SendKey masked."""
        # The SendKey is part of the API address, so a response or an
        # error message can quote it back to us
        masked = self.pprint(self.token, privacy=True, safe="")
        if isinstance(content, bytes):
            return content.replace(
                self.token.encode("utf-8"), masked.encode("utf-8")
            )

        return content.replace(self.token, masked)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform ServerChan Notification."""
        payload = {
            "title": title,
            "desp": body,
        }

        # Our Notification URL
        notify_url = self._notify_url

        # Some Debug Logging
        self.logger.debug(
            "ServerChan URL: %s (cert_verify=%r)",
            self._redact(notify_url),
            self.verify_certificate,
        )
        self.logger.debug("ServerChan Payload: %s", payload)

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            r = requests.post(
                notify_url,
                data=payload,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            if r.status_code != requests.codes.ok:
                # We had a problem
                status_str = NotifyServerChan.http_response_code_lookup(
                    r.status_code
                )

                self.logger.warning(
                    "Failed to send ServerChan notification: "
                    "{}{}error={}.".format(
                        status_str, ", " if status_str else "", r.status_code
                    )
                )

                self.logger.debug(
                    "Response Details:\r\n%r",
                    self._redact(r.content or b"")[:2000],
                )
                return False

            # ServerChan3 always answers HTTP 200 and reports a failure
            # through a non-zero code in the reply instead
            try:
                content = loads(r.content)

            except (AttributeError, RecursionError, TypeError, ValueError):
                # ValueError = r.content is unparsable
                # TypeError  = r.content is None
                # AttributeError = r is None
                # RecursionError = r.content is nested too deeply to parse
                content = {}

            # Anything other than a JSON object has no code to check
            if not isinstance(content, dict):
                content = {}

            # Every ServerChan edition replies with a code of 0 on success,
            # so a reply without one is not a confirmed delivery
            api_code = content.get("code")
            if api_code != 0:
                # The service refused the message (e.g. an unknown SendKey)
                self.logger.warning(
                    "Failed to send ServerChan notification: code=%s: %s.",
                    self._redact(str(api_code)),
                    self._redact(
                        str(
                            content.get("error")
                            or content.get("message")
                            or "Unknown error"
                        )
                    ),
                )
                self.logger.debug(
                    "Response Details:\r\n%r",
                    self._redact(r.content or b"")[:2000],
                )
                return False

            self.logger.info("Sent ServerChan notification.")

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occured sending ServerChan notification."
            )
            self.logger.debug("Socket Exception: %s", self._redact(str(e)))
            return False

        return True

    @property
    def url_identifier(self):
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.token)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Keep the URL options (verify=, format=, overflow=, ...)
        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        return "{schema}://{token}/?{params}".format(
            schema=self.secure_protocol,
            token=self.pprint(self.token, privacy, safe=""),
            params=NotifyServerChan.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        substantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't parse the URL
            return results

        # Read the token from ?token= or the host, keeping its case
        # because ServerChan Max keys are case-sensitive
        if "token" in results["qsd"] and len(results["qsd"]["token"]):
            results["token"] = NotifyServerChan.unquote(
                results["qsd"]["token"]
            )

        else:
            results["token"] = NotifyServerChan.unquote(results["host"])

        # Clear host so url_fields() does not report token twice
        results["host"] = None

        return results
