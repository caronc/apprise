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

# Publish notifications to an Adafruit IO feed:
#  1. Sign in to https://io.adafruit.com/ and create a feed.
#  2. Open the feed's Feed Info and copy its key.  A feed inside a group
#     is written as group_key.feed_key, such as lab.alerts.
#  3. Click the key icon to see your Username and Active Key.
#
#  Your Apprise URL should be assembled as:
#     adafruitio://{username}:{io_key}@{feed_key}
#     adafruitio://{username}:{io_key}@{feed_key1}/{feed_key2}
#     adafruitio://{username}:{io_key}@{feed_key}?mode=severity
#     adafruitio://{username}:{io_key}@{feed_key}?paid=yes
#
# Resources:
# - https://io.adafruit.com/api/docs/http.html

from __future__ import annotations

from json import dumps
from typing import Any, Optional, Union

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import parse_bool, parse_choice, parse_list, validate_regex
from .base import NotifyBase

# Extend HTTP Error Messages
# Based on: https://io.adafruit.com/api/docs/http.html
ADAFRUITIO_HTTP_ERROR_MAP = {
    401: "Unauthorized - Invalid username or IO key.",
    403: "The IO key can not write to this feed.",
    404: "The feed was not found.",
    422: "The value was refused; it may be too large for the feed.",
    429: "Too many data points were sent.",
}


class AdafruitIOMode:
    """Tracks what is written to an Adafruit IO feed."""

    # The title and body of the notification
    TEXT = "text"

    # Only the notification type (info, success, warning or failure)
    SEVERITY = "severity"


# Define our Adafruit IO Modes
ADAFRUITIO_MODES = (
    AdafruitIOMode.TEXT,
    AdafruitIOMode.SEVERITY,
)


class NotifyAdafruitIO(NotifyBase):
    """A wrapper for Adafruit IO Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Adafruit IO"

    # The services URL
    service_url = "https://io.adafruit.com/"

    # The default secure protocol
    secure_protocol = "adafruitio"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/adafruitio/"

    # Adafruit IO URL used to add a value to a feed
    notify_url = "https://io.adafruit.com/api/v2/{user}/feeds/{feed}/data"

    # A feed that keeps its history accepts 1KB per value.  A feed with its
    # history turned off accepts 512KB.
    body_maxlen = 1024

    # Adafruit IO counts the value in bytes
    maxlen_in_bytes = True

    # The title and body are written together as one value, so they share
    # the limit above
    overflow_amalgamate_title = True

    # Leave room for the ": " placed between the title and body
    overflow_buffer = 2

    # Define object templates
    templates = ("{schema}://{user}:{password}@{targets}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "user": {
                "name": _("Username"),
                "type": "string",
                "required": True,
                "regex": (r"^[A-Za-z0-9_-]{1,128}$", ""),
            },
            "password": {
                "name": _("API Key"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[A-Za-z0-9_-]{1,128}$", ""),
            },
            "target_feed": {
                "name": _("Targets"),
                "type": "string",
                # A feed key, with its group key in front when it has one
                "regex": (r"^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)?$", ""),
                "map_to": "targets",
            },
            "targets": {
                "name": _("Targets"),
                "type": "list:string",
                "required": True,
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "mode": {
                "name": _("Mode"),
                "type": "choice:string",
                "values": ADAFRUITIO_MODES,
                "default": AdafruitIOMode.TEXT,
            },
            "paid": {
                "name": _("Paid Account"),
                "type": "bool",
                "default": False,
            },
            "to": {
                "alias_of": "targets",
            },
        },
    )

    def __init__(
        self,
        targets: Optional[Union[str, list[str]]] = None,
        mode: Optional[str] = None,
        paid: Optional[Union[bool, str]] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize Adafruit IO Object."""
        super().__init__(**kwargs)

        # The username is part of the address we post to
        self.user = validate_regex(
            self.user, *self.template_tokens["user"]["regex"]
        )
        if not self.user:
            msg = "An invalid Adafruit IO username was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The IO key is sent as a header
        self.password = validate_regex(
            self.password, *self.template_tokens["password"]["regex"]
        )
        if not self.password:
            msg = "An invalid Adafruit IO key was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Use our default mode unless one was given
        self.mode = (
            parse_choice(mode, ADAFRUITIO_MODES)
            if mode
            else self.template_args["mode"]["default"]
        )
        if not self.mode:
            msg = f"The Adafruit IO mode specified ({mode}) is invalid."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # A paid (IO+) account is allowed to write more often
        self.paid = (
            self.template_args["paid"]["default"]
            if paid is None
            else parse_bool(paid)
        )

        # The feeds to write to
        self.targets = []

        # Feeds that are not valid, kept so url() writes them back
        self.invalid_targets = []

        # A feed listed twice is only written to once
        for target in dict.fromkeys(parse_list(targets, sort=False)):
            if validate_regex(
                target, *self.template_tokens["target_feed"]["regex"]
            ):
                self.targets.append(target)
                continue

            self.logger.warning(
                "Dropped invalid Adafruit IO feed (%s) specified.", target
            )
            self.invalid_targets.append(target)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        index: int = 0,
        **kwargs: Any,
    ) -> bool:
        """Perform Adafruit IO Notification."""

        if not self.targets:
            # We have nothing to notify
            self.logger.warning("There are no Adafruit IO feeds to notify.")
            return False

        if self.mode == AdafruitIOMode.SEVERITY and index:
            # Every piece of a split message has the same severity, so only
            # the first piece is written
            return True

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
            "X-AIO-Key": self.password,
        }

        # A feed holds one value, so the title is placed before the body
        value = (
            NotifyType(notify_type).value
            if self.mode == AdafruitIOMode.SEVERITY
            else ": ".join(x for x in (title, body) if x)
        )

        # Prepare our payload
        payload = dumps({"value": value})

        # error tracking (used for function return)
        has_error = False

        for target in self.targets:
            # Skip a feed that already accepted this message so a retry
            # does not write it twice.
            if self.is_delivered(target):
                continue

            # Prepare our URL
            url = self.notify_url.format(user=self.user, feed=target)

            # Some Debug Logging
            self.logger.debug(
                "Adafruit IO POST URL: %s (cert_verify=%r)",
                url,
                self.verify_certificate,
            )
            self.logger.debug("Adafruit IO Payload: %s", payload)

            # Always call throttle before any remote server i/o is made
            self.throttle()

            try:
                r = requests.post(
                    url,
                    data=payload,
                    headers=headers,
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )

                if r.status_code not in (
                    requests.codes.ok,
                    requests.codes.created,
                ):
                    # We had a problem
                    status_str = NotifyAdafruitIO.http_response_code_lookup(
                        r.status_code, ADAFRUITIO_HTTP_ERROR_MAP
                    )

                    self.logger.warning(
                        "Failed to send Adafruit IO notification to %s: "
                        "%s%serror=%s.",
                        target,
                        status_str,
                        ", " if status_str else "",
                        r.status_code,
                    )
                    self.logger.debug(
                        "Response Details:\r\n%r", (r.content or b"")[:2000]
                    )

                    # Mark our failure
                    has_error = True
                    continue

                self.logger.info(
                    "Sent Adafruit IO notification to %s.", target
                )

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending Adafruit IO "
                    "notification to %s.",
                    target,
                )
                self.logger.debug("Socket Exception: %s", str(e))

                # Mark our failure
                has_error = True
                continue

            # Delivered; a retry can safely skip this feed.
            self.mark_delivered(target)

        return not has_error

    @property
    def request_rate_per_sec(self) -> float:
        """Seconds to wait between requests for the type of account."""
        # A paid (IO+) account may write 60 values a minute, and a free one
        # may write 30.
        return 1.0 if self.paid else 2.0

    @property
    def url_identifier(self) -> tuple[str, str, str]:
        """Returns all of the identifiers that make this URL unique from
        another similar one.

        Targets or end points should never be identified here.
        """
        # The account alone identifies the connection
        return (self.secure_protocol, self.user, self.password)

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""
        # Always return at least 1 so the framework counts this instance
        return max(1, len(self.targets))

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {
            "mode": self.mode,
            "paid": "yes" if self.paid else "no",
        }

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        return "{schema}://{user}:{password}@{targets}/?{params}".format(
            schema=self.secure_protocol,
            user=NotifyAdafruitIO.quote(self.user, safe=""),
            password=self.pprint(self.password, privacy, safe=""),
            # Refused feeds are written back after the valid ones
            targets="/".join(
                NotifyAdafruitIO.quote(x, safe="")
                for x in self.targets + self.invalid_targets
            ),
            params=NotifyAdafruitIO.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't parse the URL
            return results

        # Our service is always reached on its own port, so refuse one
        # rather than silently dropping it
        if results.get("port") is not None:
            return None

        # The first feed is the host and any others follow in the path
        results["targets"] = [
            NotifyAdafruitIO.unquote(results["host"]),
            *NotifyAdafruitIO.split_path(results["fullpath"]),
        ]

        # Clear host so url_fields() does not report the first feed twice
        results["host"] = None

        # Support the 'to' variable so that we can list feeds this way too
        if "to" in results["qsd"] and results["qsd"]["to"]:
            # Already decoded, so it only needs splitting
            results["targets"] += parse_list(results["qsd"]["to"], sort=False)

        # Get our mode if one was given
        if "mode" in results["qsd"] and results["qsd"]["mode"]:
            results["mode"] = NotifyAdafruitIO.unquote(results["qsd"]["mode"])

        # Get our paid account flag if one was given
        if "paid" in results["qsd"] and results["qsd"]["paid"]:
            results["paid"] = parse_bool(
                results["qsd"]["paid"],
                NotifyAdafruitIO.template_args["paid"]["default"],
            )

        return results
