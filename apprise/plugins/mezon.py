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

# Mezon channel webhooks deliver plain text messages to a channel:
#  1. Open channel settings in Mezon and create a Webhook.
#  2. Copy the generated webhook URL, which looks like:
#       https://webhook.mezon.ai/webhooks/{channel_id}/{token}
#
# Your Apprise URL is:
#     mezon://{channel_id}/{token}
#
# Or pass the webhook URL directly.

from __future__ import annotations

from json import dumps
import re
from typing import Any, Optional

import requests

from ..common import NotifyFormat, NotifyType, OverflowMode
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..url import PrivacyMode
from ..utils.parse import validate_regex
from .base import NotifyBase

# Extend HTTP Error Messages
MEZON_HTTP_ERROR_MAP = {
    400: "Invalid request or webhook token.",
    429: "Rate limit exceeded.",
    503: "Webhook service unavailable.",
}


class NotifyMezon(NotifyBase):
    """A wrapper for Mezon Webhook Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Mezon"

    # The services URL
    service_url = "https://mezon.ai/"

    # The default secure protocol
    secure_protocol = "mezon"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/mezon/"

    # Mezon Webhook endpoint
    notify_url = "https://webhook.mezon.ai/webhooks/{channel_id}/{token}"

    # Messages are delivered as plain text; the server formats links and
    # triple-backtick code blocks
    notify_format = NotifyFormat.TEXT

    # There is no title field; any title is placed on the first line
    title_maxlen = 0

    # Keep messages well under Mezon's 4000-byte encoded JSON limit
    body_maxlen = 2000

    # Mezon measures length in UTF-8 bytes
    maxlen_in_bytes = True

    # Truncate by default so Mezon does not replace the entire message with
    # its own length notice; ?overflow=split remains available
    overflow_mode = OverflowMode.TRUNCATE

    # Mezon allows 5 requests per second per webhook (0.2s pause)
    request_rate_per_sec = 0.2

    # Define object templates
    templates = ("{schema}://{channel_id}/{token}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "channel_id": {
                "name": _("Channel ID"),
                "type": "string",
                "required": True,
                "regex": (r"^[0-9]+$", ""),
            },
            "token": {
                "name": _("Webhook Token"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$", ""),
            },
        },
    )

    # Define our template arguments
    template_args = dict(NotifyBase.template_args, **{})

    def __init__(
        self,
        channel_id: str,
        token: str,
        **kwargs: Any,
    ) -> None:
        """Initialize Mezon Object."""
        super().__init__(**kwargs)

        self.channel_id = validate_regex(
            channel_id, *self.template_tokens["channel_id"]["regex"]
        )
        if not self.channel_id:
            msg = "An invalid Mezon Channel ID was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        self.token = validate_regex(
            token, *self.template_tokens["token"]["regex"]
        )
        if not self.token:
            msg = "An invalid Mezon Webhook Token was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform Mezon Notification."""

        content = f"{title}\r\n{body}" if title and body else (body or title)
        if not content or not content.strip():
            self.logger.warning("There is no Mezon message content to send.")
            return False

        content = content.rstrip()

        # Prepare our payload
        payload = {"content": content}
        data = dumps(payload, ensure_ascii=False).encode("utf-8")

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
        }

        notify_url = self.notify_url.format(
            channel_id=self.channel_id,
            token=self.token,
        )

        # Keep the webhook token out of all logged output
        masked_token = self.pprint(
            self.token, privacy=True, mode=PrivacyMode.Secret, safe=""
        )
        safe_url = notify_url.replace(self.token, masked_token)

        self.logger.debug(
            "Mezon POST URL: %s (cert_verify=%r)",
            safe_url,
            self.verify_certificate,
        )
        self.logger.debug("Mezon Payload: %r", payload)

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            r = requests.post(
                notify_url,
                data=data,
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            if r.status_code != requests.codes.ok:
                status_str = NotifyMezon.http_response_code_lookup(
                    r.status_code, MEZON_HTTP_ERROR_MAP
                )
                raw_content = (r.content or b"")[:2000]
                safe_content = raw_content.replace(
                    self.token.encode("utf-8"), masked_token.encode("utf-8")
                )
                detail = " ".join(
                    safe_content.decode("utf-8", errors="replace").split()
                )[:200]

                if detail:
                    self.logger.warning(
                        "Failed to send Mezon notification: %s%serror=%s: %s",
                        status_str,
                        ", " if status_str else "",
                        r.status_code,
                        detail,
                    )
                else:
                    self.logger.warning(
                        "Failed to send Mezon notification: %s%serror=%s.",
                        status_str,
                        ", " if status_str else "",
                        r.status_code,
                    )

                self.logger.debug("Response Details:\r\n%r", safe_content)
                return False

            self.logger.info("Sent Mezon notification.")

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending Mezon notification."
            )
            self.logger.debug(
                "Socket Exception: %s",
                str(e).replace(self.token, masked_token),
            )
            return False

        return True

    @property
    def url_identifier(self) -> tuple[str, str, str]:
        """Returns all of the identifiers that make this URL unique from
        another similar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.channel_id, self.token)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        return "{schema}://{channel_id}/{token}/?{params}".format(
            schema=self.secure_protocol,
            channel_id=NotifyMezon.quote(self.channel_id, safe=""),
            token=self.pprint(
                self.token, privacy, mode=PrivacyMode.Secret, safe=""
            ),
            params=NotifyMezon.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            return results

        if (
            results.get("user")
            or results.get("password")
            or results.get("port")
        ):
            return None

        entries = NotifyMezon.split_path(results["fullpath"])
        if len(entries) > 1:
            return None

        results["channel_id"] = NotifyMezon.unquote(results["host"])
        results["token"] = entries[0] if entries else None
        results["host"] = None

        return results

    @staticmethod
    def parse_native_url(url: str) -> Optional[dict[str, Any]]:
        """Support https://webhook.mezon.ai/webhooks/{channel_id}/{token}."""
        if not isinstance(url, str):
            return None

        result = re.match(
            r"^https://webhook\.mezon\.ai/webhooks/"
            r"(?P<channel_id>[0-9]+)/"
            r"(?P<token>[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)/?"
            r"(?P<params>\?.+)?\Z",
            url,
            re.I,
        )

        if result:
            return NotifyMezon.parse_url(
                "{schema}://{channel_id}/{token}/{params}".format(
                    schema=NotifyMezon.secure_protocol,
                    channel_id=result.group("channel_id"),
                    token=result.group("token"),
                    params=result.group("params") or "",
                )
            )

        return None
