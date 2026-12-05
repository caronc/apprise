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


# Opush sends push notifications to iPhone, Apple Watch, Mac, Android and
# chat destinations such as Slack, Discord and Telegram.
#
# To get your Push Key:
#  1. Install the Opush app or sign in at https://app.opu.sh
#  2. Your push URL looks like https://opu.sh/{push_key}; the last part of
#     it is your Push Key.
#  3. A team channel has its own URL, https://opu.sh/c/{channel_key}, which
#     reaches every member of the channel.
#
# Your Apprise URL should be assembled as:
#     opush://{push_key}
#     opush://{push_key}/{push_key2}/#{channel_key}
#
# Resources:
# - https://opu.sh/docs

from __future__ import annotations

from json import dumps
import re
from typing import Any, Optional, Union

import requests

from ..common import NotifyFormat, NotifyImageSize, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import parse_bool, parse_choice, parse_list
from .base import NotifyBase

# Push Keys and Channel Keys are 22 alphanumeric characters
OPUSH_KEY_RE = r"[0-9A-Za-z]{22}"

# A device's Push Key
IS_DEVICE = re.compile(rf"^(?P<key>{OPUSH_KEY_RE})$")

# A team channel's key is prefixed with a hashtag
IS_CHANNEL = re.compile(rf"^(#|%23)(?P<key>{OPUSH_KEY_RE})$", re.I)

# Extend HTTP Error Messages
# Based on: https://opu.sh/docs
OPUSH_HTTP_ERROR_MAP = {
    400: "Bad Request - The Push Key is unknown or a parameter is invalid.",
    403: "Forbidden - The account is suspended.",
    404: "Not Found - The Channel does not exist.",
    413: "Payload Too Large.",
    429: "Too many requests were made.",
    503: "Service Unavailable - The device can not be reached.",
}


class OpushLevel:
    """Interruption levels supported by Opush."""

    ACTIVE = "active"
    TIME_SENSITIVE = "timeSensitive"
    PASSIVE = "passive"
    CRITICAL = "critical"


OPUSH_LEVELS = (
    OpushLevel.ACTIVE,
    OpushLevel.TIME_SENSITIVE,
    OpushLevel.PASSIVE,
    OpushLevel.CRITICAL,
)


class NotifyOpush(NotifyBase):
    """A wrapper for Opush Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Opush"

    # The services URL
    service_url = "https://opu.sh/"

    # The default secure protocol
    secure_protocol = "opush"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/opush/"

    # Opush API URL; the Push Key (or c/{channel_key}) is appended to it
    notify_url = "https://opu.sh/"

    # Allows the user to specify the NotifyImageSize object
    image_size = NotifyImageSize.XY_128

    # Plain text goes in the body field and Markdown in its own field,
    # which the app renders.  Plain text is the default.
    notify_format = (NotifyFormat.TEXT, NotifyFormat.MARKDOWN)

    # Opush limits pushes per device but publishes no number, so keep a
    # short pause between requests
    request_rate_per_sec = 0.2

    # Opush refuses a push larger than 4096 bytes once it builds the
    # notification, so leave room for the title and other fields
    body_maxlen = 3500

    # The maximum allowable characters allowed in the title per message
    title_maxlen = 250

    # Define object templates
    templates = ("{schema}://{targets}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "target_device": {
                "name": _("Target Device"),
                "type": "string",
                "private": True,
                "regex": (rf"^{OPUSH_KEY_RE}$", ""),
                "map_to": "targets",
            },
            "target_channel": {
                "name": _("Target Channel"),
                "type": "string",
                "prefix": "#",
                "private": True,
                "regex": (rf"^{OPUSH_KEY_RE}$", ""),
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
            "to": {
                "alias_of": "targets",
            },
            "image": {
                "name": _("Include Image"),
                "type": "bool",
                "default": True,
                "map_to": "include_image",
            },
            "level": {
                "name": _("Level"),
                "type": "choice:string",
                "values": OPUSH_LEVELS,
            },
            "group": {
                "name": _("Group"),
                "type": "string",
            },
            "sound": {
                "name": _("Sound"),
                "type": "string",
            },
            "click": {
                "name": _("Click"),
                "type": "string",
            },
        },
    )

    def __init__(
        self,
        targets: Optional[Union[list[str], str]] = None,
        include_image: bool = True,
        level: Optional[str] = None,
        group: Optional[str] = None,
        sound: Optional[str] = None,
        click: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize Opush Object."""
        super().__init__(**kwargs)

        # Track our valid devices and channels separately
        self.devices: list[str] = []
        self.channels: list[str] = []

        # Track any invalid entries so our URL round-trips faithfully
        self.invalid_targets: list[str] = []

        for target in parse_list(targets):
            result = IS_DEVICE.match(target)
            if result:
                self.devices.append(result.group("key"))
                continue

            result = IS_CHANNEL.match(target)
            if result:
                self.channels.append(result.group("key"))
                continue

            # A mistyped key is still close to a real one, so mask it
            self.logger.warning(
                "Dropped invalid Opush target (%s) specified.",
                self.pprint(target, privacy=True, safe=""),
            )
            self.invalid_targets.append(target)

        if not (self.devices or self.channels or self.invalid_targets):
            msg = "No Opush Push Key or Channel was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Send our Apprise icon along as the sender avatar
        self.include_image = include_image

        # How strongly the notification may interrupt the person
        self.level = None
        if level:
            self.level = parse_choice(level, OPUSH_LEVELS)
            if not self.level:
                msg = f"An invalid Opush level ({level}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # Notifications sharing a group are grouped together on the device
        self.group = group.strip() if group and group.strip() else None

        # The sound to play when the notification arrives
        self.sound = sound.strip() if sound and sound.strip() else None

        # The URL to open when the notification is tapped
        self.click = click.strip() if click and click.strip() else None

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        body_format: Optional[NotifyFormat] = None,
        **kwargs: Any,
    ) -> bool:
        """Perform Opush Notification."""

        if not (self.devices or self.channels):
            self.logger.warning("There were no Opush targets to notify.")
            return False

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        # Prepare our payload
        payload: dict[str, Any] = {}

        # A title is only included when one was provided
        if title:
            payload["title"] = title

        # Opush renders Markdown in the app and sends plain text to the
        # lock screen
        if body_format == NotifyFormat.MARKDOWN:
            payload["markdown"] = body
        else:
            payload["body"] = body

        # Acquire our image url if configured to do so
        image_url = (
            None if not self.include_image else self.image_url(notify_type)
        )
        if image_url:
            payload["icon"] = image_url

        if self.level:
            payload["level"] = self.level

        if self.group:
            payload["group"] = self.group

        if self.sound:
            payload["sound"] = self.sound

        if self.click:
            payload["url"] = self.click

        # Every device and channel gets its own request
        targets = [(key, key) for key in self.devices] + [
            (f"#{key}", f"c/{key}") for key in self.channels
        ]

        has_error = False
        for target, path in targets:
            # Skip anything a previous attempt already delivered
            if self.is_delivered(target):
                continue

            url = self.notify_url + path

            self.logger.debug(
                "Opush POST URL: %s (cert_verify=%r)",
                self.notify_url,
                self.verify_certificate,
            )
            self.logger.debug("Opush Payload: %s", payload)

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
                self.logger.trace("Opush Response: %s", r.content)

                if r.status_code != requests.codes.ok:
                    # We had a problem
                    status_str = NotifyOpush.http_response_code_lookup(
                        r.status_code, OPUSH_HTTP_ERROR_MAP
                    )

                    self.logger.warning(
                        "Failed to send Opush notification to %s: "
                        "%s%serror=%s.",
                        self.pprint(target, privacy=True, safe=""),
                        status_str,
                        ", " if status_str else "",
                        r.status_code,
                    )

                    self.logger.debug(
                        "Response Details:\r\n%r", (r.content or b"")[:2000]
                    )

                    # A 429 or 503 says how long to wait before trying again
                    retry_after = r.headers.get("Retry-After")
                    if retry_after:
                        self.logger.debug(
                            "Opush asked to retry after %s second(s).",
                            retry_after,
                        )

                    # Mark our failure
                    has_error = True
                    continue

                # The HTTP status always matches the code in the response,
                # so a 200 means the push was accepted
                self.logger.info(
                    "Sent Opush notification to %s.",
                    self.pprint(target, privacy=True, safe=""),
                )
                self.mark_delivered(target)

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending Opush notification."
                )

                # The error quotes the address it could not reach, and
                # that address holds the key
                self.logger.debug(
                    "Socket Exception: %s",
                    str(e).replace(
                        path, self.pprint(path, privacy=True, safe="")
                    ),
                )

                # Mark our failure
                has_error = True

        return not has_error

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol,)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params: dict[str, Any] = {
            "image": "yes" if self.include_image else "no",
        }

        if self.level:
            params["level"] = self.level

        if self.group:
            params["group"] = self.group

        if self.sound:
            params["sound"] = self.sound

        if self.click:
            params["click"] = self.click

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        # Assemble targets: devices, channels (%23-encoded), then any invalid
        # entries so the URL round-trips faithfully
        targets = "/".join(
            [self.pprint(x, privacy, safe="") for x in self.devices]
            + ["%23" + self.pprint(x, privacy, safe="") for x in self.channels]
            + [self.pprint(x, privacy, safe="") for x in self.invalid_targets]
        )

        return "{schema}://{targets}/?{params}".format(
            schema=self.secure_protocol,
            targets=targets,
            params=NotifyOpush.urlencode(params),
        )

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""
        return max(1, len(self.devices) + len(self.channels))

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early
            return results

        # Our first target is the host, the rest are on our path
        results["targets"] = [
            NotifyOpush.unquote(x)
            for x in [
                results["host"],
                *NotifyOpush.split_path(results["fullpath"]),
            ]
            if x
        ]

        # The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and results["qsd"]["to"]:
            results["targets"] += NotifyOpush.parse_list(
                NotifyOpush.unquote(results["qsd"]["to"])
            )

        # Include images with our message
        results["include_image"] = parse_bool(
            results["qsd"].get("image", True)
        )

        for key in ("level", "group", "sound", "click"):
            if key in results["qsd"] and results["qsd"][key]:
                results[key] = NotifyOpush.unquote(results["qsd"][key])

        return results

    @staticmethod
    def parse_native_url(url: str) -> Optional[dict[str, Any]]:
        """
        Support:
           https://opu.sh/{push_key}
           https://opu.sh/c/{channel_key}
        """

        result = re.match(
            r"^https?://opu\.sh/"
            rf"(?P<channel>c/)?(?P<key>{OPUSH_KEY_RE})/?"
            r"(?P<params>\?[^#]+)?(#.*)?$",
            url,
        )

        if result:
            return NotifyOpush.parse_url(
                "{schema}://{prefix}{key}/{params}".format(
                    schema=NotifyOpush.secure_protocol,
                    prefix="%23" if result.group("channel") else "",
                    key=result.group("key"),
                    params=result.group("params") or "",
                )
            )

        return None
