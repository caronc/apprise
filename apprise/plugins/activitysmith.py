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

# ActivitySmith sends Push Notifications to your iPhone and iPad
# (https://activitysmith.com).
#
# To get your API key:
#  1. Sign in at https://activitysmith.com/app and pair your iPhone or iPad.
#  2. Create a key at https://activitysmith.com/app/keys; it is shown only
#     once.
#
# Your Apprise URL is:
#     activitysmith://{apikey}
#     activitysmith://{apikey}/{channel}
#     activitysmith://{apikey}/{channel1}/{channel2}
#
# Without a channel, every device the API key can reach is notified.
#
# API reference: https://activitysmith.com/docs/api-reference/introduction

from __future__ import annotations

from json import dumps
from typing import Any, Optional, Union

import requests

from ..common import NotifyFormat, NotifyImageSize, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.json import requests_json_payload
from ..utils.parse import parse_bool, parse_choice, parse_list, validate_regex
from .base import NotifyBase


class ActivitySmithLevel:
    """How urgently iOS presents a notification."""

    # Arrives quietly in the notification list
    PASSIVE = "passive"

    # Normal delivery
    ACTIVE = "active"

    # Can break through a Focus, when the user allows it
    TIME_SENSITIVE = "time-sensitive"


# Define our ActivitySmith levels
ACTIVITYSMITH_LEVELS = (
    ActivitySmithLevel.PASSIVE,
    ActivitySmithLevel.ACTIVE,
    ActivitySmithLevel.TIME_SENSITIVE,
)

# Extend HTTP Error Messages
ACTIVITYSMITH_HTTP_ERROR_MAP = {
    401: "The API key is invalid or was deleted",
    402: "The trial ended or the plan limit was reached",
    403: "The API key can not send to this channel",
    413: "The notification is too large",
    422: "No paired device was found",
}


class NotifyActivitySmith(NotifyBase):
    """A wrapper for ActivitySmith Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "ActivitySmith"

    # The services URL
    service_url = "https://activitysmith.com/"

    # The default secure protocol
    secure_protocol = "activitysmith"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/activitysmith/"

    # ActivitySmith API
    notify_url = "https://activitysmith.com/api/push-notification"

    # Notifications are shown as plain text
    notify_format = NotifyFormat.TEXT

    # Allows the user to specify the NotifyImageSize object
    image_size = NotifyImageSize.XY_256

    # Apple limits a whole notification to 4096 bytes.  This leaves room for
    # the title and the other options.  ActivitySmith shortens anything longer
    # on the device and keeps the full text in the notification history.
    title_maxlen = 250
    body_maxlen = 3072
    maxlen_in_bytes = True

    # ActivitySmith accepts 60 notifications a minute per account
    request_rate_per_sec = 1.0

    # Define object templates
    templates = (
        "{schema}://{apikey}",
        "{schema}://{apikey}/{targets}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^ask_[a-z0-9_-]{20,128}$", "i"),
            },
            "target_channel": {
                "name": _("Target Channel"),
                "type": "string",
                "map_to": "targets",
            },
            "targets": {
                "name": _("Targets"),
                "type": "list:string",
                "group": ["target_channel"],
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "key": {
                "alias_of": "apikey",
            },
            "to": {
                "alias_of": "targets",
            },
            "level": {
                "name": _("Level"),
                "type": "choice:string",
                "values": ACTIVITYSMITH_LEVELS,
                "default": ActivitySmithLevel.ACTIVE,
            },
            "sound": {
                "name": _("Sound"),
                "type": "string",
            },
            "click": {
                "name": _("Click"),
                "type": "string",
            },
            "icon": {
                "name": _("Icon URL"),
                "type": "string",
            },
            "image": {
                "name": _("Include Image"),
                "type": "bool",
                "default": False,
                "map_to": "include_image",
            },
            # Not tags=, which Apprise uses to choose the services to notify
            "xtags": {
                "name": _("Tags"),
                "type": "list:string",
            },
        },
    )

    def __init__(
        self,
        apikey: str,
        targets: Optional[Union[str, list[str]]] = None,
        level: Optional[str] = None,
        sound: Optional[str] = None,
        click: Optional[str] = None,
        icon: Optional[str] = None,
        include_image: Optional[bool] = None,
        xtags: Optional[Union[str, list[str]]] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize ActivitySmith Object."""
        super().__init__(**kwargs)

        # A notification only shows plain text.  Tools that add ?format=html
        # to every URL would otherwise have their tags shown as they are.
        self.notify_format = NotifyFormat.TEXT

        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            # The value is left out so a mistyped key is not logged
            msg = "An invalid ActivitySmith API Key was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The channels to notify; ActivitySmith has them in lowercase
        self.targets = list(
            dict.fromkeys(t.lower() for t in parse_list(targets, sort=False))
        )

        # How urgently iOS presents the notification
        self.level = (
            parse_choice(level, ACTIVITYSMITH_LEVELS)
            if level
            else self.template_args["level"]["default"]
        )
        if not self.level:
            msg = f"The ActivitySmith level specified ({level}) is invalid."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The device plays the sound picked in the app when this is not set
        self.sound = sound.strip().lower() if sound else None

        # The link opened when the notification is tapped
        self.click = click.strip() if click else None

        # The https:// address of an image to show as the icon
        self.icon = icon.strip() if icon else None

        # Show an icon for the notification type when no icon was given
        self.include_image = (
            self.template_args["image"]["default"]
            if include_image is None
            else include_image
        )

        # Tags organize the notification history.  These are not the tags
        # Apprise itself uses (self.tags) to choose the services to notify.
        self.xtags = list(dict.fromkeys(parse_list(xtags, sort=False)))

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform ActivitySmith Notification."""

        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.apikey}",
        }

        # Prepare our payload; a title is required
        payload: dict[str, Any] = {
            "title": title if title else self.app_id,
            "message": body,
            "interruption_level": self.level,
        }

        if self.targets:
            # One request notifies all of them, and a device that is in
            # several of these channels is only notified once
            payload["target"] = {"channels": self.targets}

        if self.sound:
            payload["sound"] = self.sound

        if self.click:
            payload["redirection"] = self.click

        icon = self.icon or (
            self.image_url(notify_type) if self.include_image else None
        )
        if icon:
            payload["icon"] = icon

        if self.xtags:
            payload["tags"] = self.xtags

        self.logger.debug(
            "ActivitySmith POST URL: %s (cert_verify=%r)",
            self.notify_url,
            self.verify_certificate,
        )
        self.logger.debug("ActivitySmith Payload: %r", payload)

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

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending ActivitySmith "
                "notification."
            )
            self.logger.debug("Socket Exception: %s", str(e))
            return False

        # A reply we can not use is treated as one without any details
        content = requests_json_payload(r)

        if r.status_code != requests.codes.ok:
            # We had a problem
            status_str = NotifyActivitySmith.http_response_code_lookup(
                r.status_code, ACTIVITYSMITH_HTTP_ERROR_MAP
            )

            self.logger.warning(
                "Failed to send ActivitySmith notification: %s%serror=%s.",
                status_str,
                ", " if status_str else "",
                r.status_code,
            )

            # ActivitySmith explains what to change
            message = content.get("message")
            if message:
                self.logger.warning("ActivitySmith: %s", message)

            self.logger.debug(
                "Response Details:\r\n%r", (r.content or b"")[:2000]
            )
            return False

        if content.get("success") is False:
            # The request was fine, but Apple refused every device
            self.logger.warning(
                "ActivitySmith could not deliver the notification to any "
                "device."
            )
            self.logger.debug("Response Details:\r\n%r", content)
            return False

        self.logger.info("Sent ActivitySmith notification.")
        return True

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another similar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.apikey)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params: dict[str, Any] = {
            "level": self.level,
            "image": "yes" if self.include_image else "no",
        }

        if self.sound:
            params["sound"] = self.sound

        if self.click:
            params["click"] = self.click

        if self.icon:
            params["icon"] = self.icon

        if self.xtags:
            params["xtags"] = ",".join(self.xtags)

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        return "{schema}://{apikey}/{targets}?{params}".format(
            schema=self.secure_protocol,
            apikey=self.pprint(self.apikey, privacy, safe=""),
            targets="".join(
                "{}/".format(NotifyActivitySmith.quote(t, safe=""))
                for t in self.targets
            ),
            params=NotifyActivitySmith.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early
            return results

        # The host is our API key, and each path entry is a channel
        entries = [
            NotifyActivitySmith.unquote(results["host"]),
            *NotifyActivitySmith.split_path(results["fullpath"]),
        ]

        # Support ?key= so the key can be set in yaml.  The host is then a
        # channel like the rest.
        if "key" in results["qsd"] and results["qsd"]["key"]:
            results["apikey"] = NotifyActivitySmith.unquote(
                results["qsd"]["key"]
            )

        else:
            results["apikey"] = entries.pop(0)

        # An empty host leaves a blank entry behind
        results["targets"] = [x for x in entries if x]

        # Support ?to= as a list of channels
        if "to" in results["qsd"] and results["qsd"]["to"]:
            results["targets"] += parse_list(
                NotifyActivitySmith.unquote(results["qsd"]["to"]), sort=False
            )

        for option in ("level", "sound", "click", "icon", "xtags"):
            if option in results["qsd"] and results["qsd"][option]:
                results[option] = NotifyActivitySmith.unquote(
                    results["qsd"][option]
                )

        # Include images with our message
        results["include_image"] = parse_bool(
            results["qsd"].get("image", False)
        )

        return results
