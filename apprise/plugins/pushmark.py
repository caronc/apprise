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


# Pushmark sends push notifications to iPhone and iPad.
#
# 1. Install the Pushmark app and create a channel. No account is needed.
# 2. Copy the channel's address. It looks like:
#      https://api.pushmark.app/{channel}
#    The last part is the channel's hash.
#
# Then use:
#   pushmark://{channel}
#
# The address itself works as well:
#   https://api.pushmark.app/{channel}
#
# API reference: https://docs.pushmark.app/notification-configuration

from json import dumps
import re
from typing import Any, Optional

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..url import PrivacyMode
from ..utils.parse import validate_regex
from .base import NotifyBase

# Extend HTTP Error Messages
PUSHMARK_HTTP_ERROR_MAP = {
    404: "Not Found - No channel has this hash.",
    429: "Too Many Requests - The limit per minute was reached.",
}

# Pushmark's name for each Apprise type. It sets the icon and the color of the
# message in the app.
PUSHMARK_TYPE_MAP = {
    NotifyType.INFO: "info",
    NotifyType.SUCCESS: "success",
    NotifyType.WARNING: "warning",
    NotifyType.FAILURE: "error",
}


class NotifyPushmark(NotifyBase):
    """A wrapper for Pushmark Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Pushmark"

    # The services URL
    service_url = "https://pushmark.app/"

    # Secure Protocol
    secure_protocol = "pushmark"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/pushmark/"

    # The URL referenced for remote Notifications
    notify_url = "https://api.pushmark.app/{channel}"

    # Pushmark accepts 60 requests per minute
    request_rate_per_sec = 1.0

    # The longest title Pushmark stores
    title_maxlen = 255

    # Apple limits a push to 4096 bytes, and Pushmark cannot deliver a longer
    # one. This leaves room for the title and the details of the channel.
    body_maxlen = 3000

    # Define object templates
    templates = ("{schema}://{channel}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "channel": {
                "name": _("Channel"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[A-Z0-9_-]{6,32}$", "i"),
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "channel": {
                "alias_of": "channel",
            },
        },
    )

    def __init__(self, channel: str, **kwargs: Any) -> None:
        """Initialize Pushmark Object."""
        super().__init__(**kwargs)

        self.channel = validate_regex(
            channel, *self.template_tokens["channel"]["regex"]
        )
        if not self.channel:
            # Never echo the hash, since it is all one needs to send
            msg = "An invalid Pushmark channel hash was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        return

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Send our Pushmark Notification."""

        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
        }

        payload = {
            "message": body,
            "type": PUSHMARK_TYPE_MAP[notify_type],
        }
        if title:
            payload["title"] = title

        # The hash is a secret, so it stays out of the log
        self.logger.debug(
            "Pushmark POST URL: %s (cert_verify=%r)",
            self.notify_url.format(channel="****"),
            self.verify_certificate,
        )
        self.logger.debug("Pushmark Payload: %s", payload)

        # Always call throttle before any remote server i/o is made
        self.throttle()
        try:
            r = requests.post(
                self.notify_url.format(channel=self.channel),
                data=dumps(payload),
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )
            if r.status_code not in (
                requests.codes.ok,
                requests.codes.accepted,
            ):
                # We had a problem
                status_str = NotifyPushmark.http_response_code_lookup(
                    r.status_code, PUSHMARK_HTTP_ERROR_MAP
                )

                self.logger.warning(
                    "Failed to send Pushmark notification: %s%serror=%s.",
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )

                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )
                return False

            self.logger.info("Sent Pushmark notification.")

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending Pushmark notification."
            )
            self.logger.debug("Socket Exception: %s", str(e))
            return False

        return True

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.channel)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        return "{schema}://{channel}/?{params}".format(
            schema=self.secure_protocol,
            channel=self.pprint(
                self.channel, privacy, mode=PrivacyMode.Secret, safe=""
            ),
            params=NotifyPushmark.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""

        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # The hash is the host, or ?channel= for yaml configuration
        results["channel"] = NotifyPushmark.unquote(
            results["qsd"]["channel"]
            if "channel" in results["qsd"] and len(results["qsd"]["channel"])
            else results["host"]
        )

        return results

    @staticmethod
    def parse_native_url(url: str) -> Optional[dict[str, Any]]:
        """
        Support the address that the app copies:
          https://api.pushmark.app/CHANNEL
        """

        result = re.match(
            r"^https?://api\.pushmark\.app/"
            r"(?P<channel>[A-Z0-9_-]+)/?"
            r"(?P<params>\?.+)?$",
            url,
            re.I,
        )

        if result:
            return NotifyPushmark.parse_url(
                "{schema}://{channel}/{params}".format(
                    schema=NotifyPushmark.secure_protocol,
                    channel=result.group("channel"),
                    params=result.group("params") or "",
                )
            )

        return None
