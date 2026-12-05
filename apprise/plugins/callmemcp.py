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


# CallMeMCP (/call-me) sends a text to your own phone through the /call-me
# app for iPhone and Android (https://callmemcp.com).  It needs a paid app
# subscription.  It is not related to CallMeBot.
#
# To get your number:
#  1. Install the /call-me app on your phone.
#  2. Open "My Number" and copy the 10 digit number shown there.
#
# Your Apprise URL is:
#     callmemcp://{number}
#
# The number is a /call-me number, not a telephone number.  It only reaches
# the phone it was issued to.  Anyone who has it can reach that phone, so it
# is treated as a secret and never written to the logs.

from __future__ import annotations

from json import dumps, loads
import re
from typing import Any, Optional, Union

import requests

from ..common import NotifyFormat, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from .base import NotifyBase

# Extend HTTP Error Messages
CALLMEMCP_HTTP_ERROR_MAP = {
    402: "The /call-me subscription for this number is not active.",
    404: "This is not a /call-me number.",
    422: "A field of the message was rejected.",
    429: "Too many requests were made.",
    503: "CallMeMCP is briefly unavailable.",
}

# A /call-me number: 10 digits, never starting with 0.  The app displays it
# as 3-3-4, so dashes, spaces, dots and brackets are ignored.  A leading +
# is rejected: it means a telephone number was entered by mistake.
IS_CALLME_NUMBER = re.compile(r"^[1-9][0-9]{9}$")
CALLME_SEPARATORS = re.compile(r"[\s().-]+")


class NotifyCallMeMCP(NotifyBase):
    """A wrapper for CallMeMCP Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "CallMeMCP"

    # The services URL
    service_url = "https://callmemcp.com/"

    # The default secure protocol
    secure_protocol = "callmemcp"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/callmemcp/"

    # Where each text is sent
    notify_url = "https://callmemcp.com/text"

    # Messages are shown as plain text
    notify_format = NotifyFormat.TEXT

    # The maximum allowable characters allowed in the body per message
    body_maxlen = 2000

    # There is no title field; any title is placed into the body
    title_maxlen = 0

    # No limit is published for texts, so a short pause between requests
    # is all that is needed here
    request_rate_per_sec = 0.2

    # Define object templates
    templates = ("{schema}://{number}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "number": {
                "name": _("Number"),
                "type": "string",
                "private": True,
                "required": True,
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "to": {
                "alias_of": "number",
            },
        },
    )

    def __init__(self, number: str, **kwargs: Any) -> None:
        """Initialize CallMeMCP Object."""
        super().__init__(**kwargs)

        # Drop the separators the app shows.  A YAML file hands an unquoted
        # number over as an int, so that is accepted too.
        digits = (
            CALLME_SEPARATORS.sub("", str(number))
            if isinstance(number, (str, int))
            else ""
        )
        if not IS_CALLME_NUMBER.match(digits):
            # The value is left out: a mistyped number is still most of a
            # secret one
            msg = "A CallMeMCP number must be exactly 10 digits."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        self.number = digits

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform CallMeMCP Notification."""

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        # Prepare our payload
        payload: dict[str, Any] = {"to": self.number, "body": body}
        if self.app_id:
            # Names the conversation on the phone
            payload["from"] = self.app_id[:80]

        self.logger.debug(
            "CallMeMCP POST URL: %s (cert_verify=%r)",
            self.notify_url,
            self.verify_certificate,
        )
        self.logger.debug(
            "CallMeMCP Payload: %s",
            dict(payload, to=self.pprint(self.number, privacy=True)),
        )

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

            if r.status_code != requests.codes.ok:
                status_str = NotifyCallMeMCP.http_response_code_lookup(
                    r.status_code, CALLMEMCP_HTTP_ERROR_MAP
                )

                self.logger.warning(
                    "Failed to send CallMeMCP notification: %s%serror=%s.",
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )
                self.logger.debug(
                    "Response Details:\r\n%r",
                    self._redact(r.content or b"")[:2000],
                )
                return False

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending CallMeMCP notification."
            )
            self.logger.debug("Socket Exception: %s", self._redact(str(e)))
            return False

        try:
            result = loads(r.content)

        except (AttributeError, TypeError, ValueError):
            # The answer was not JSON; treat it as unreadable below
            result = None

        if not isinstance(result, dict):
            self.logger.warning("CallMeMCP returned an unreadable response.")
            return False

        # The server keeps a text even when the phone has notifications
        # turned off, so only count it once the phone has shown it
        if not result.get("delivered"):
            self.logger.warning(
                "CallMeMCP saved the text but the phone was not notified."
            )

            # The server explains why in its notice
            notice = result.get("notice")
            if notice:
                self.logger.debug(
                    "CallMeMCP notice: %s", self._redact(str(notice))
                )

            return False

        self.logger.info("Sent CallMeMCP notification.")
        return True

    def _redact(self, content: Union[str, bytes]) -> Union[str, bytes]:
        """Returns the content with the number masked."""
        masked = self.pprint(self.number, privacy=True, safe="")
        if isinstance(content, bytes):
            return content.replace(
                self.number.encode("utf-8"), masked.encode("utf-8")
            )

        return content.replace(self.number, masked)

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.number)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Our URL parameters
        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        return "{schema}://{number}/?{params}".format(
            schema=self.secure_protocol,
            number=self.pprint(self.number, privacy, safe=""),
            params=NotifyCallMeMCP.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early
            return results

        # 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and results["qsd"]["to"]:
            results["number"] = NotifyCallMeMCP.unquote(results["qsd"]["to"])

        else:
            results["number"] = NotifyCallMeMCP.unquote(results["host"])

        return results
