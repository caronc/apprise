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


# hook2push turns an HTTP request into a push notification on your iPhone,
# iPad or Mac (https://hook2push.com).
#
# To get your endpoint:
#  1. Install the hook2push app and sign in.
#  2. Create an endpoint in the app or at https://app.hook2push.com.
#  3. Copy its URL; it looks like https://hook2push.com/h/{token}
#  4. If you switched the endpoint to Secured, also copy its secret (it
#     starts with whsec_).
#
# Your Apprise URL is one of:
#     hook2push://{token}
#     hook2push://{secret}@{token}
#
# You can also use the endpoint URL itself:
#     https://hook2push.com/h/{token}
#
# API reference: https://hook2push.com/integrate.md

from __future__ import annotations

from json import dumps, loads
import re
from typing import Any, Optional

import requests

from ..common import NotifyFormat, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..url import PrivacyMode
from ..utils.parse import parse_bool, validate_regex
from .base import NotifyBase


class NotifyHook2Push(NotifyBase):
    """A wrapper for hook2push Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "hook2push"

    # The services URL
    service_url = "https://hook2push.com/"

    # The default secure protocol
    secure_protocol = "hook2push"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/hook2push/"

    # The endpoint token is appended to this URL
    notify_url = "https://hook2push.com/h/"

    # Notifications are shown as plain text
    notify_format = NotifyFormat.TEXT

    # hook2push trims anything longer than these
    title_maxlen = 120
    body_maxlen = 1000

    # hook2push accepts 60 requests a minute per endpoint, then answers 429
    request_rate_per_sec = 1.0

    # Define object templates
    templates = (
        "{schema}://{token}",
        "{schema}://{secret}@{token}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "token": {
                "name": _("Token"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[a-f0-9]{32}$", "i"),
            },
            "secret": {
                "name": _("Secret"),
                "type": "string",
                "private": True,
                "regex": (r"^[^\s]{1,128}$", "i"),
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
            "secret": {
                "alias_of": "secret",
            },
            "click": {
                "name": _("Click"),
                "type": "string",
            },
            "urgent": {
                "name": _("Time Sensitive"),
                "type": "bool",
                "default": False,
            },
        },
    )

    def __init__(
        self,
        token: str,
        secret: Optional[str] = None,
        click: Optional[str] = None,
        urgent: Optional[bool] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize hook2push Object."""
        super().__init__(**kwargs)

        # The endpoint token is 32 hex characters
        self.token = validate_regex(
            token, *self.template_tokens["token"]["regex"]
        )
        if not self.token:
            # The value is left out so a mistyped token is not logged
            msg = "An invalid hook2push endpoint token was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)
        self.token = self.token.lower()

        # Only Secured endpoints have a secret
        self.secret = None
        if secret:
            self.secret = validate_regex(
                secret, *self.template_tokens["secret"]["regex"]
            )
            if not self.secret:
                # The value is left out so a mistyped secret is not logged
                msg = "An invalid hook2push endpoint secret was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # hook2push opens this https:// link when the notification is tapped
        self.click = click.strip() if click else None

        # Time sensitive notifications come through Focus modes.  A text
        # value such as "no" (from a YAML file) is read as a yes/no answer.
        self.urgent = (
            self.template_args["urgent"]["default"]
            if urgent is None
            else parse_bool(urgent, self.template_args["urgent"]["default"])
        )

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform hook2push Notification."""

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        if self.secret:
            headers["Authorization"] = "Bearer {}".format(self.secret)

        # Prepare our payload
        payload: dict[str, Any] = {"body": body}

        # Without a title, hook2push uses the endpoint's name
        if title:
            payload["title"] = title

        if self.click:
            payload["url"] = self.click

        if self.urgent:
            payload["time_sensitive"] = True

        url = self.notify_url + self.token

        self.logger.debug(
            "hook2push POST URL: %s (cert_verify=%r)",
            self.notify_url + self.pprint(self.token, privacy=True),
            self.verify_certificate,
        )
        self.logger.debug("hook2push Payload: %r", payload)

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            r = requests.post(
                url,
                data=dumps(payload),
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            try:
                content = loads(r.content)

            except (AttributeError, TypeError, ValueError):
                # ValueError = r.content is not valid JSON
                # TypeError = r.content is None
                # AttributeError = r is None
                content = {}

            if not isinstance(content, dict):
                # A JSON value that is not an object carries no details
                content = {}

            if r.status_code != requests.codes.ok:
                # Every hook2push error is JSON shaped like
                # {"error": "<code>", "message": "<sentence>"}
                status_str = NotifyHook2Push.http_response_code_lookup(
                    r.status_code
                )

                self.logger.warning(
                    "Failed to send hook2push notification: "
                    "%s%serror=%s, code=%s: %s",
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                    content.get("error", "unknown"),
                    content.get("message", "No details given."),
                )

                # Sent with 429 (rate limited) and 503 (unavailable)
                retry_after = r.headers.get("Retry-After")
                if retry_after:
                    self.logger.info(
                        "hook2push asked to retry after %s seconds.",
                        retry_after,
                    )

                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )
                return False

            # "held" (monthly limit used up) and "muted" are stored in the
            # hook2push inbox but not pushed; resending would not help
            status = content.get("status")
            if status in ("held", "muted"):
                self.logger.warning(
                    "hook2push stored the notification without pushing it "
                    "(status=%s).",
                    status,
                )

            else:
                self.logger.info("Sent hook2push notification.")

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending hook2push notification."
            )
            # The token is part of the address, which the exception repeats
            self.logger.debug(
                "Socket Exception: %s",
                str(e).replace(
                    self.token, self.pprint(self.token, privacy=True)
                ),
            )
            return False

        return True

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.token, self.secret)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params: dict[str, Any] = {
            "urgent": "yes" if self.urgent else "no",
        }

        if self.click:
            params["click"] = self.click

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        secret = ""
        if self.secret:
            secret = "{}@".format(
                self.pprint(
                    self.secret, privacy, mode=PrivacyMode.Secret, safe=""
                )
            )

        return "{schema}://{secret}{token}/?{params}".format(
            schema=self.secure_protocol,
            secret=secret,
            token=self.pprint(self.token, privacy, safe=""),
            params=NotifyHook2Push.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early
            return results

        # Support ?token= and ?secret= so they can be set in yaml
        if "token" in results["qsd"] and results["qsd"]["token"]:
            results["token"] = NotifyHook2Push.unquote(results["qsd"]["token"])

        else:
            results["token"] = NotifyHook2Push.unquote(results["host"])

        if "secret" in results["qsd"] and results["qsd"]["secret"]:
            results["secret"] = NotifyHook2Push.unquote(
                results["qsd"]["secret"]
            )

        elif results.get("user"):
            results["secret"] = NotifyHook2Push.unquote(results["user"])

        if "click" in results["qsd"] and results["qsd"]["click"]:
            results["click"] = NotifyHook2Push.unquote(results["qsd"]["click"])

        if "urgent" in results["qsd"] and results["qsd"]["urgent"]:
            results["urgent"] = parse_bool(results["qsd"]["urgent"])

        return results

    @staticmethod
    def parse_native_url(url: str) -> Optional[dict[str, Any]]:
        """
        Support https://hook2push.com/h/{token}
        """

        result = re.match(
            r"^https?://(www\.)?hook2push\.com/h/(?P<token>[a-f0-9]{32})/?"
            r"(?P<params>\?[^#]+)?(#.*)?$",
            url,
            re.I,
        )

        if result:
            return NotifyHook2Push.parse_url(
                "{schema}://{token}/{params}".format(
                    schema=NotifyHook2Push.secure_protocol,
                    token=result.group("token"),
                    params=result.group("params") or "",
                )
            )

        return None
