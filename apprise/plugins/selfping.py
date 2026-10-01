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


# SelfPing sends a text message to your own phone (https://www.selfping.com).
# An API key can only text the phone number that created it, so there is
# no recipient to configure.
#
# To get your API key:
#  1. Sign in at https://www.selfping.com/dashboard with your phone number.
#  2. Copy the API key shown there.
#
# Your Apprise URL is:
#     selfping://{apikey}
#
# The free plan includes 10 texts a month.  Each notification uses one.
#
# API reference: https://www.selfping.com/docs

from __future__ import annotations

from collections.abc import Mapping
from json import dumps, loads
from typing import Any, Optional

import requests

from ..common import NotifyFormat, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import validate_regex
from .base import NotifyBase


class NotifySelfPing(NotifyBase):
    """A wrapper for SelfPing Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "SelfPing"

    # The services URL
    service_url = "https://www.selfping.com/"

    # The default secure protocol
    secure_protocol = "selfping"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/selfping/"

    # SelfPing uses the http protocol with JSON requests
    notify_url = "https://www.selfping.com/api/sms"

    # Messages are delivered as plain text
    notify_format = NotifyFormat.TEXT

    # Anything longer than this is trimmed by SelfPing
    body_maxlen = 1600

    # There is no title field; any title is placed into the body
    title_maxlen = 0

    # Define object templates
    templates = ("{schema}://{apikey}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[a-z0-9]{22,24}$", "i"),
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "apikey": {
                "alias_of": "apikey",
            },
            "key": {
                "alias_of": "apikey",
            },
        },
    )

    def __init__(self, apikey: str, **kwargs: Any) -> None:
        """Initialize SelfPing Object."""
        super().__init__(**kwargs)

        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            # The value is left out so a mistyped key is not logged
            msg = "An invalid SelfPing API Key was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform SelfPing Notification."""

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
            "Authorization": "Bearer {}".format(self.apikey),
        }

        # Prepare our payload
        payload = {"message": body}

        self.logger.debug(
            "SelfPing POST URL: %s (cert_verify=%r)",
            self.notify_url,
            self.verify_certificate,
        )
        self.logger.debug("SelfPing Payload: %r", payload)

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            r = requests.post(
                self.notify_url,
                data=dumps(payload),
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            content = self._json(r.content)

            if r.status_code != requests.codes.ok:
                # Every SelfPing error is JSON shaped like
                # {"error": {"code", "message", "hint", "docs"}}
                error = content.get("error")
                if not isinstance(error, dict):
                    error = {}

                status_str = NotifySelfPing.http_response_code_lookup(
                    r.status_code
                )

                self.logger.warning(
                    "Failed to send SelfPing notification: "
                    "{}{}error={}, code={}: {}".format(
                        status_str,
                        ", " if status_str else "",
                        r.status_code,
                        error.get("code", "unknown"),
                        error.get("message", "No details given."),
                    )
                )

                # The hint says what to do next
                if error.get("hint"):
                    self.logger.info("SelfPing hint: %s", error["hint"])

                # Sent when the monthly allowance is used up or requests
                # arrive too quickly
                retry_after = (
                    r.headers.get("Retry-After")
                    if isinstance(r.headers, Mapping)
                    else None
                )
                if retry_after:
                    self.logger.info(
                        "SelfPing asked to retry after %s seconds.",
                        retry_after,
                    )

                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )
                return False

            self.logger.info("Sent SelfPing notification.")

            # Absent for keys without a monthly limit
            remaining = content.get("remaining")
            if remaining is not None:
                self.logger.debug(
                    "SelfPing texts remaining this month: %s", remaining
                )

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending SelfPing notification."
            )
            self.logger.debug("Socket Exception: %s", str(e))
            return False

        return True

    @staticmethod
    def _json(content: Any) -> dict[str, Any]:
        """Returns the response as a dictionary, or an empty one when it
        is not a JSON object."""
        try:
            parsed = loads(content)

        except (AttributeError, TypeError, ValueError):
            return {}

        return parsed if isinstance(parsed, dict) else {}

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.apikey)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Our URL parameters
        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        return "{schema}://{apikey}/?{params}".format(
            schema=self.secure_protocol,
            apikey=self.pprint(self.apikey, privacy, safe=""),
            params=NotifySelfPing.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early
            return results

        # Support ?key= and ?apikey= so the key can be set in yaml
        if "key" in results["qsd"] and results["qsd"]["key"]:
            results["apikey"] = NotifySelfPing.unquote(results["qsd"]["key"])

        elif "apikey" in results["qsd"] and results["qsd"]["apikey"]:
            results["apikey"] = NotifySelfPing.unquote(
                results["qsd"]["apikey"]
            )

        else:
            results["apikey"] = NotifySelfPing.unquote(results["host"])

        return results
