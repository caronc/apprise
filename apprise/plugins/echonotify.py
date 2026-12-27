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

# EchoNotify (Echo酱) delivers notifications to its Android, HarmonyOS,
# iOS and web apps:
#  1. Sign in to https://echo.dorimu.cn/dashboard/user/ and open
#     Channel Management.
#  2. Pick a regular channel and copy its Push ID.
#  3. If the channel requires request signing, also use the 64-character
#     signing key that was shown when signing was turned on.
#
#  Your Apprise URL should be assembled as:
#     echonotify://{push_id}/
#     echonotify://{push_id}/?secret={signing_key}
#
# Resources:
# - https://echo.dorimu.cn/guide/api/
# - https://echo.dorimu.cn/guide/signing/
# - https://echo.dorimu.cn/guide/quotas/

from __future__ import annotations

import hmac
from json import dumps, loads
import time
from typing import Any, Optional

import requests

from ..common import NotifyType, OverflowMode
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..url import PrivacyMode
from ..utils.parse import validate_regex
from .base import NotifyBase

# Extend HTTP Error Messages
# Based on: https://echo.dorimu.cn/guide/api/
ECHONOTIFY_HTTP_ERROR_MAP = {
    400: "Invalid parameters or failed validation.",
    401: "Authentication failed or the signing key is invalid.",
    403: "Insufficient permission.",
    404: "The Push ID was not found.",
    409: "Resource conflict.",
    429: "Too many requests were made.",
}


class NotifyEchoNotify(NotifyBase):
    """A wrapper for EchoNotify Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "EchoNotify"

    # The services URL
    service_url = "https://echo.dorimu.cn/"

    # The default secure protocol
    secure_protocol = "echonotify"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/echonotify/"

    # EchoNotify push URL
    notify_url = "https://echo.dorimu.cn/push/{push_id}"

    # A channel accepts 10 notifications a minute, so wait 6 seconds
    # between requests to stay within that quota.
    request_rate_per_sec = 6.0

    # The title is a required field limited to 120 characters
    title_maxlen = 120

    # The service keeps at most 4000 characters of the message body
    body_maxlen = 4000

    # The service checks the title length, so shorten long messages
    # by default rather than letting them be refused
    overflow_mode = OverflowMode.TRUNCATE

    # Define object templates
    templates = ("{schema}://{push_id}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "push_id": {
                "name": _("Push ID"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[A-Za-z0-9_-]{1,128}$", ""),
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "secret": {
                "name": _("Signing Key"),
                "type": "string",
                "private": True,
                "regex": (r"^[A-Fa-f0-9]{64}$", ""),
            },
        },
    )

    def __init__(
        self,
        push_id: str,
        secret: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize EchoNotify Object."""
        super().__init__(**kwargs)

        # The Push ID identifies the channel and is case-sensitive
        self.push_id = validate_regex(
            push_id, *self.template_tokens["push_id"]["regex"]
        )
        if not self.push_id:
            msg = "An invalid EchoNotify Push ID was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Channels without request signing need no key
        self.secret = None
        if secret is not None:
            # A signing key is always 64 hexadecimal characters
            self.secret = validate_regex(
                secret, *self.template_args["secret"]["regex"]
            )
            if not self.secret:
                msg = "An invalid EchoNotify signing key was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform EchoNotify Notification."""
        # A message made only of spaces arrives empty, so the title
        # stands in for the body when that happens
        title = title.strip() if title else ""
        content = body if body and body.strip() else title
        if not content:
            self.logger.warning(
                "There is no EchoNotify message content to send."
            )
            return False

        # Prepare our payload.  The service requires a title, so our
        # application name is used when none was given.
        payload = {
            "title": title or self.app_id,
            "content": content,
        }

        # The body is encoded once so the bytes sent are the same bytes
        # that are signed
        data = dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
        }

        # Prepare our URL
        notify_url = self.notify_url.format(push_id=self.push_id)

        # The Push ID is part of the URL, so hide it in anything logged
        masked_id = self.pprint(
            self.push_id, privacy=True, mode=PrivacyMode.Secret, safe=""
        )

        # Some Debug Logging
        self.logger.debug(
            "EchoNotify POST URL: %s (cert_verify=%r)",
            notify_url.replace(self.push_id, masked_id),
            self.verify_certificate,
        )
        self.logger.debug("EchoNotify Payload: %s", payload)

        # Always call throttle before any remote server i/o is made
        self.throttle()

        # Sign after throttling so the timestamp is fresh when it is sent
        if self.secret:
            # The service checks the timestamp, a period and the raw body
            timestamp = str(int(time.time()))
            digest = hmac.digest(
                bytes.fromhex(self.secret),
                timestamp.encode("ascii") + b"." + data,
                "sha256",
            )
            headers["X-Timestamp"] = timestamp
            headers["X-Signature-256"] = "sha256=" + digest.hex()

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
                # We had a problem
                status_str = NotifyEchoNotify.http_response_code_lookup(
                    r.status_code, ECHONOTIFY_HTTP_ERROR_MAP
                )

                self.logger.warning(
                    "Failed to send EchoNotify notification: %s%serror=%s.",
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )
                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )
                return False

            try:
                content = loads(r.content)

            except (AttributeError, TypeError, ValueError):
                # ValueError = r.content is unparsable
                # TypeError  = r.content is None
                # AttributeError = r is None
                content = {}

            # Anything other than a JSON object has nothing to check
            if not isinstance(content, dict):
                content = {}

            # A queued message always comes back with a message id
            result = content.get("result")
            if (
                content.get("code") != 200
                or not isinstance(result, dict)
                or not result.get("message_id")
            ):
                self.logger.warning(
                    "EchoNotify did not confirm the notification was queued."
                )
                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )
                return False

            self.logger.info("Sent EchoNotify notification.")

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending EchoNotify notification."
            )
            self.logger.debug(
                "Socket Exception: %s", str(e).replace(self.push_id, masked_id)
            )
            return False

        return True

    @property
    def url_identifier(self) -> tuple[str, str]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        # The Push ID alone identifies the channel
        return (self.secure_protocol, self.push_id)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Keep the URL options (verify=, overflow=, ...)
        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        # Only signed channels carry a signing key
        if self.secret:
            params["secret"] = self.pprint(
                self.secret, privacy, mode=PrivacyMode.Secret, safe=""
            )

        return "{schema}://{push_id}/?{params}".format(
            schema=self.secure_protocol,
            push_id=self.pprint(
                self.push_id, privacy, mode=PrivacyMode.Secret, safe=""
            ),
            params=NotifyEchoNotify.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't parse the URL
            return results

        # A Push ID URL has no user, port or path, so refuse one that
        # does rather than silently dropping part of it
        if (
            results.get("user")
            or results.get("port")
            or results.get("fullpath") not in ("", "/", None)
        ):
            return None

        # The Push ID is the host, keeping its case
        results["push_id"] = NotifyEchoNotify.unquote(results["host"])

        # Clear host so url_fields() does not report the Push ID twice
        results["host"] = None

        # Get our signing key if one was given
        if "secret" in results["qsd"]:
            results["secret"] = NotifyEchoNotify.unquote(
                results["qsd"]["secret"], normalize=True
            )

        return results
