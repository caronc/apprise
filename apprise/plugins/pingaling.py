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


# pingaling is an iPhone and iPad app that watches your network and pings you
# when things go down (https://www.threeluckystars.com/pingaling).
#
# The app sets up a small "watcher" that you run yourself, on Cloudflare or
# Fly.io, or on Docker inside your tailnet. Notifications are posted to your
# own watcher, so there is no central pingaling API and the hostname is
# different for everyone.
#
# To get your link:
#  1. In the app, make an incoming alert link (this needs pingaling Pro).
#  2. Copy it; it looks like https://{host}/in/{token}
#
# Your Apprise URL is one of:
#     pingaling://{host}/{token}
#     pingaling://{host}:{port}/{token}
#
# You can also swap https:// for pingaling:// in the link you copied:
#     pingaling://{host}/in/{token}
#
# Or use the link itself, if the hostname ends in workers.dev, fly.dev or
# ts.net:
#     https://{host}/in/{token}
#
# The watcher is open source; it reads what is sent here:
#   https://github.com/ThreeLuckyStars/pingaling (watcher/src/inbox.js)

from __future__ import annotations

from json import dumps
import re
from typing import Any, Optional

import requests

from ..common import NotifyFormat, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import validate_regex
from .base import NotifyBase


class NotifyPingaling(NotifyBase):
    """A wrapper for pingaling Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "pingaling"

    # The services URL
    service_url = "https://www.threeluckystars.com/pingaling"

    # A watcher only answers over HTTPS
    secure_protocol = "pingaling"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/pingaling/"

    # Notifications are shown as plain text
    notify_format = NotifyFormat.TEXT

    # The watcher trims anything longer than these
    title_maxlen = 80
    body_maxlen = 400

    # Define object templates
    templates = (
        "{schema}://{host}/{token}",
        "{schema}://{host}:{port}/{token}",
    )

    # Define our template tokens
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
            "token": {
                "name": _("Token"),
                "type": "string",
                "private": True,
                "required": True,
                # Upper and lower case matter
                "regex": (r"^[A-Za-z0-9]{24}$", None),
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
        """Initialize pingaling Object."""
        super().__init__(**kwargs)

        self.token = validate_regex(
            token, *self.template_tokens["token"]["regex"]
        )
        if not self.token:
            # The value is left out so a mistyped token is not logged
            msg = "An invalid pingaling link token was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform pingaling Notification."""

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
        }

        # Prepare our payload
        payload: dict[str, Any] = {"message": body}

        if title:
            payload["title"] = title

        # pingaling delivers good news quietly, and it reads both "success"
        # and "info" as good news. Info is also what Apprise uses when the
        # caller never chose a type, so it is left out; otherwise a "server
        # down" sent without one would arrive without a sound.
        if notify_type != NotifyType.INFO:
            payload["type"] = notify_type.value

        # The token is the only thing that protects the link
        url = "https://{host}{port}/in/{token}"
        host = {
            "host": self.host,
            "port": "" if not self.port else ":{}".format(self.port),
        }

        self.logger.debug(
            "pingaling POST URL: %s (cert_verify=%r)",
            url.format(token=self.pprint(self.token, privacy=True), **host),
            self.verify_certificate,
        )
        self.logger.debug("pingaling Payload: %r", payload)

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            r = requests.post(
                url.format(token=self.token, **host),
                data=dumps(payload),
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            if r.status_code not in (
                requests.codes.ok,
                requests.codes.no_content,
            ):
                # We had a problem
                status_str = NotifyPingaling.http_response_code_lookup(
                    r.status_code
                )

                self.logger.warning(
                    "Failed to send pingaling notification: %s%serror=%s.",
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )

                # Sent with 429; a link takes 10 notifications an hour
                retry_after = r.headers.get("Retry-After")
                if retry_after:
                    self.logger.info(
                        "pingaling asked to retry after %s seconds.",
                        retry_after,
                    )

                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )
                return False

            self.logger.info("Sent pingaling notification.")

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending pingaling notification."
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
        another similar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.host, self.port, self.token)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        return "{schema}://{host}{port}/{token}/?{params}".format(
            schema=self.secure_protocol,
            host=self.host,
            port="" if not self.port else ":{}".format(self.port),
            token=self.pprint(self.token, privacy, safe=""),
            params=NotifyPingaling.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url)
        if not results:
            # We're done early
            return results

        # Support ?token= so it can be set in yaml
        if "token" in results["qsd"] and results["qsd"]["token"]:
            results["token"] = NotifyPingaling.unquote(results["qsd"]["token"])
            return results

        # Either /{token} or, straight from the app's link, /in/{token}
        entries = NotifyPingaling.split_path(results["fullpath"])
        if len(entries) == 2 and entries[0] == "in":
            entries.pop(0)

        results["token"] = entries[0] if len(entries) == 1 else None
        return results

    @staticmethod
    def parse_native_url(url: str) -> Optional[dict[str, Any]]:
        """
        Support https://{host}/in/{token}, where the hostname is one the app
        sets a watcher up on: workers.dev, fly.dev or ts.net

        On any other hostname it can't be told apart from another service's
        address, so it needs pingaling://
        """

        result = re.match(
            r"^https://(?P<host>[a-z0-9.-]+\.(workers\.dev|fly\.dev|ts\.net))/in/"
            r"(?P<token>[a-z0-9]{24})/?(?P<params>\?[^#]+)?(#.*)?$",
            url,
            re.I,
        )

        if result:
            return NotifyPingaling.parse_url(
                "{schema}://{host}/{token}/{params}".format(
                    schema=NotifyPingaling.secure_protocol,
                    host=result.group("host"),
                    token=result.group("token"),
                    params=result.group("params") or "",
                )
            )

        return None
