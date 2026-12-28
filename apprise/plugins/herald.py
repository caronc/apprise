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

# Herald displays local notification cards on Android TV, Google TV, Fire TV,
# LG webOS, and Samsung Tizen TVs over whatever is playing.
#
# Two local HTTP(S) modes are supported:
#
# 1. Native paired HTTPS API (default on heralds://, port 7979, POST /v1/cards)
#    Pair a client with the TV to obtain a Bearer token, then use:
#      heralds://{token}@{host}
#      heralds://{token}@{host}:{port}
#      heralds://{token}@{host}/?verify=no
#
#    Herald's built-in HTTPS listener uses a self-signed certificate on port
#    7979. Pass ?verify=no when connecting directly on a trusted LAN without a
#    reverse proxy or custom CA bundle.
#
# 2. Optional TvOverlay-compatible HTTP listener (default on tokenless
#    herald://, port 5001, POST /notify):
#      herald://{host}
#      herald://{host}:{port}
#
#    Enable Integrations -> TvOverlay on the TV and add this sender's IP or
#    CIDR to its allowlist.
#
# API reference:
# - https://github.com/iwinties/herald/blob/main/docs/API.md
# - https://github.com/iwinties/herald/blob/main/docs/COMPAT.md

from __future__ import annotations

from json import dumps
import logging
import re
from typing import Any, Optional, Union
import unicodedata

import requests

from .. import exception
from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..url import PrivacyMode
from ..utils.parse import parse_bool, validate_regex
from ..utils.sanitize import sanitize_payload
from .base import NotifyBase

# Extend HTTP Error Messages
# Based on: https://github.com/iwinties/herald/blob/main/docs/API.md
HERALD_HTTP_ERROR_MAP = {
    400: "Bad Request - A card field, Look, or style value is invalid.",
    401: "Unauthorized - Missing, unknown, or revoked Bearer token.",
    402: "Payment Required - Herald Pro is required for a requested feature.",
    403: "Forbidden - Client role or sender IP is not permitted.",
    409: "Conflict - Overlay permission is unavailable on the TV.",
    413: "Payload Too Large - Card payload exceeds the 1.5 MiB limit.",
    429: "Too Many Requests - Too many cards are currently active.",
    503: "Service Unavailable - Herald receiver service is stopped.",
}


class HeraldMode:
    """Define Herald delivery modes."""

    # Native paired API (POST /v1/cards, default port 7979)
    NATIVE = "native"

    # Optional IP-allowlisted TvOverlay listener (POST /notify, default 5001)
    TVOVERLAY = "tvoverlay"


HERALD_MODES = (
    HeraldMode.NATIVE,
    HeraldMode.TVOVERLAY,
)


class HeraldPriority:
    """Herald card priorities."""

    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


HERALD_PRIORITIES = (
    HeraldPriority.LOW,
    HeraldPriority.NORMAL,
    HeraldPriority.HIGH,
    HeraldPriority.CRITICAL,
)

# Default mapping from Apprise NotifyType when priority is not pinned
HERALD_NOTIFY_TYPE_PRIORITY_MAP = {
    NotifyType.INFO: HeraldPriority.NORMAL,
    NotifyType.SUCCESS: HeraldPriority.NORMAL,
    NotifyType.WARNING: HeraldPriority.HIGH,
    NotifyType.FAILURE: HeraldPriority.CRITICAL,
}


class HeraldPlacement:
    """Herald card screen placements."""

    TOP_LEFT = "top_left"
    TOP = "top"
    TOP_RIGHT = "top_right"
    LEFT = "left"
    CENTER = "center"
    RIGHT = "right"
    BOTTOM_LEFT = "bottom_left"
    BOTTOM = "bottom"
    BOTTOM_RIGHT = "bottom_right"
    FULLSCREEN = "fullscreen"


HERALD_PLACEMENTS = (
    HeraldPlacement.TOP_LEFT,
    HeraldPlacement.TOP,
    HeraldPlacement.TOP_RIGHT,
    HeraldPlacement.LEFT,
    HeraldPlacement.CENTER,
    HeraldPlacement.RIGHT,
    HeraldPlacement.BOTTOM_LEFT,
    HeraldPlacement.BOTTOM,
    HeraldPlacement.BOTTOM_RIGHT,
    HeraldPlacement.FULLSCREEN,
)

# Corner names accepted by Herald's TvOverlay compatibility listener
HERALD_TVOVERLAY_CORNERS = {
    HeraldPlacement.TOP_LEFT: "top_start",
    HeraldPlacement.TOP_RIGHT: "top_end",
    HeraldPlacement.BOTTOM_LEFT: "bottom_start",
    HeraldPlacement.BOTTOM_RIGHT: "bottom_end",
}

# Built-in Herald header icons (in addition to mdi:, emoji:, and image: keys)
HERALD_BUILTIN_ICONS = frozenset(
    {
        "none",
        "info",
        "bell",
        "door",
        "camera",
        "alarm",
        "warning",
        "home",
        "media",
        "megaphone",
        "person",
        "package",
        "tv",
        "timer",
        "check",
    }
)

RE_ICON_MDI = re.compile(r"^mdi:[a-z0-9-]+$")
RE_ICON_IMAGE = re.compile(r"^image:[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}$")


def _valid_icon(value: str) -> bool:
    """Return True if value matches one of Herald's accepted icon forms."""
    if value in HERALD_BUILTIN_ICONS:
        return True
    if RE_ICON_MDI.match(value) or RE_ICON_IMAGE.match(value):
        return True
    if value.startswith("emoji:"):
        text = value[6:]
        return 1 <= len(text) <= 8 and not any(
            ch.isspace()
            or unicodedata.category(ch) in ("Cc", "Zs", "Zl", "Zp")
            for ch in text
        )
    return False


class NotifyHerald(NotifyBase):
    """A wrapper for Herald TV Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Herald"

    # The services URL
    service_url = "https://github.com/iwinties/herald"

    # Plain HTTP protocol (defaults to TvOverlay compat when no token is given)
    protocol = "herald"

    # Secure HTTPS protocol (native paired Herald API)
    secure_protocol = "heralds"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/herald/"

    # Disable throttle rate since Herald runs on the local network
    request_rate_per_sec = 0

    # Default ports for each listener
    default_native_port = 7979
    default_tvoverlay_port = 5001

    # Herald's card text limits (title: 120, message: 1000, from: 40)
    title_maxlen = 120
    body_maxlen = 1000
    sender_maxlen = 40

    # Support inline base64 image attachments (Herald enforces 1 MiB decoded)
    attachment_support = True
    attach_max_size_bytes = 1048576

    # Define object templates
    templates = (
        "{schema}://{host}",
        "{schema}://{host}:{port}",
        "{schema}://{token}@{host}",
        "{schema}://{token}@{host}:{port}",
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
                "regex": (r"^[A-Za-z0-9_-]+$", ""),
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
            "mode": {
                "name": _("Mode"),
                "type": "choice:string",
                "values": HERALD_MODES,
                "default": HeraldMode.NATIVE,
            },
            "id": {
                "name": _("Notification ID"),
                "type": "string",
                "map_to": "card_id",
                "regex": (r"^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}$", ""),
            },
            "category": {
                "name": _("Category"),
                "type": "string",
                "regex": (r"^[a-z0-9_]{1,32}$", "i"),
            },
            "priority": {
                "name": _("Priority"),
                "type": "choice:string",
                "values": HERALD_PRIORITIES,
            },
            "duration": {
                "name": _("Duration"),
                "type": "int",
                "min": 0,
                "max": 3600,
            },
            "placement": {
                "name": _("Content Placement"),
                "type": "choice:string",
                "values": HERALD_PLACEMENTS,
            },
            "look": {
                "name": _("Look"),
                "type": "string",
                "regex": (r"^[a-z0-9][a-z0-9_-]{0,39}$", "i"),
            },
            "icon": {
                "name": _("Custom Icon"),
                "type": "string",
            },
            "color": {
                "name": _("Color"),
                "type": "string",
                "regex": (r"^#?(?:[A-Fa-f0-9]{6}|[A-Fa-f0-9]{8})$", ""),
            },
            "from": {
                "name": _("Sender"),
                "type": "string",
                "map_to": "sender",
            },
            "sound": {
                "name": _("Sound"),
                "type": "string",
                "regex": (
                    r"^(?:none|chime|clip:[A-Za-z0-9_-][A-Za-z0-9_.-]{0,159})$",
                    "",
                ),
            },
            "wake": {
                "name": _("Wake Screen"),
                "type": "bool",
                "default": False,
            },
            "announce": {
                "name": _("Text To Speech"),
                "type": "bool",
                "default": False,
            },
            "image": {
                "name": _("Image URL"),
                "type": "string",
                "map_to": "image_url",
                "regex": (r"^https?://\S+$", "i"),
            },
        },
    )

    def __init__(
        self,
        token: Optional[str] = None,
        mode: Optional[str] = None,
        card_id: Optional[str] = None,
        category: Optional[str] = None,
        priority: Optional[str] = None,
        duration: Optional[Union[int, str]] = None,
        placement: Optional[str] = None,
        look: Optional[str] = None,
        icon: Optional[str] = None,
        color: Optional[str] = None,
        sender: Optional[str] = None,
        sound: Optional[str] = None,
        wake: Optional[bool] = None,
        announce: Optional[bool] = None,
        image_url: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize Herald Object."""
        super().__init__(**kwargs)

        # Determine delivery mode: explicit mode wins; otherwise tokenless
        # plain HTTP (herald://host) defaults to the TvOverlay listener, while
        # heralds:// or any URL carrying a token uses the native API.
        if mode is not None:
            resolved_mode = (
                mode.strip().lower() if isinstance(mode, str) else ""
            )
            if resolved_mode not in HERALD_MODES:
                msg = f"An invalid Herald mode ({mode}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)
            self.mode = resolved_mode
        elif not self.secure and token is None:
            self.mode = HeraldMode.TVOVERLAY
        else:
            self.mode = HeraldMode.NATIVE

        # Validate Bearer token in native mode; TvOverlay mode uses IP
        # allowlisting and sends no token.
        self.token: Optional[str] = None
        if self.mode == HeraldMode.NATIVE:
            self.token = validate_regex(
                token, *self.template_tokens["token"]["regex"]
            )
            if not self.token:
                msg = "An invalid Herald Token was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)
        elif token:
            self.logger.warning(
                "Herald token is unused in tvoverlay mode and will be ignored."
            )

        # Optional card identifier for replacing/updating an active card
        self.card_id: Optional[str] = None
        if card_id is not None:
            self.card_id = validate_regex(
                card_id, *self.template_args["id"]["regex"]
            )
            if not self.card_id:
                msg = f"An invalid Herald Card ID ({card_id}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # Optional category ID (built-in or custom)
        self.category: Optional[str] = None
        if category is not None:
            valid_category = validate_regex(
                category, *self.template_args["category"]["regex"]
            )
            if not valid_category:
                msg = f"An invalid Herald Category ({category}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)
            self.category = valid_category.lower()

        # Optional priority override; None maps dynamically from notify_type
        self.priority: Optional[str] = None
        if priority is not None:
            resolved_priority = (
                priority.strip().lower() if isinstance(priority, str) else ""
            )
            if resolved_priority not in HERALD_PRIORITIES:
                msg = f"An invalid Herald Priority ({priority}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)
            self.priority = resolved_priority

        # Optional display duration: 0 (sticky) or 3..3600 seconds
        self.duration: Optional[int] = None
        if duration is not None:
            if isinstance(duration, bool):
                msg = f"An invalid Herald Duration ({duration}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)
            try:
                seconds = int(duration)
            except (TypeError, ValueError):
                msg = f"An invalid Herald Duration ({duration}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg) from None
            if seconds < 0 or seconds in (1, 2) or seconds > 3600:
                msg = (
                    f"An invalid Herald Duration ({duration}) was specified; "
                    "expected 0 (sticky) or 3 to 3600 seconds."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)
            self.duration = seconds

        # Optional screen placement
        self.placement: Optional[str] = None
        if placement is not None:
            resolved_placement = (
                placement.strip().lower() if isinstance(placement, str) else ""
            )
            if resolved_placement not in HERALD_PLACEMENTS:
                msg = (
                    f"An invalid Herald Placement ({placement}) was specified."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)
            self.placement = resolved_placement

        # Optional Look ID
        self.look: Optional[str] = None
        if look is not None:
            valid_look = validate_regex(
                look, *self.template_args["look"]["regex"]
            )
            if not valid_look:
                msg = f"An invalid Herald Look ({look}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)
            self.look = valid_look.lower()

        # Optional header icon (built-in name, mdi:, emoji:, or image: key)
        self.icon: Optional[str] = None
        if icon is not None:
            cleaned_icon = icon.strip() if isinstance(icon, str) else ""
            if not _valid_icon(cleaned_icon):
                msg = f"An invalid Herald Icon ({icon}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)
            self.icon = cleaned_icon

        # Optional accent/icon tint color (#RRGGBB or #AARRGGBB)
        self.color: Optional[str] = None
        if color is not None:
            valid_color = validate_regex(
                color, *self.template_args["color"]["regex"]
            )
            if not valid_color:
                msg = f"An invalid Herald Color ({color}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)
            self.color = (
                valid_color.upper()
                if valid_color.startswith("#")
                else f"#{valid_color.upper()}"
            )

        # Optional sender label (max 40 characters)
        self.sender: Optional[str] = None
        if sender is not None:
            if not isinstance(sender, str):
                msg = f"An invalid Herald Sender ({sender}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)
            cleaned_sender = sender.strip()
            if len(cleaned_sender) > self.sender_maxlen:
                msg = (
                    f"The Herald sender ({cleaned_sender}) is longer than "
                    f"{self.sender_maxlen} characters."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)
            if cleaned_sender:
                self.sender = cleaned_sender

        # Optional card sound (none, chime, or clip:<key>)
        self.sound: Optional[str] = None
        if sound is not None:
            self.sound = validate_regex(
                sound, *self.template_args["sound"]["regex"]
            )
            if not self.sound:
                msg = f"An invalid Herald Sound ({sound}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # Optional screen wake and TTS announcement flags (native mode)
        self.wake = (
            parse_bool(wake)
            if wake is not None
            else self.template_args["wake"]["default"]
        )
        self.announce = (
            parse_bool(announce)
            if announce is not None
            else self.template_args["announce"]["default"]
        )

        # Optional remote image URL (http:// or https://)
        self.image_url: Optional[str] = None
        if image_url is not None:
            self.image_url = validate_regex(
                image_url, *self.template_args["image"]["regex"]
            )
            if not self.image_url:
                msg = (
                    f"An invalid Herald Image URL ({image_url}) was specified."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

    def _default_port(self) -> int:
        """Return the default TCP port for the active Herald mode."""
        return (
            self.default_native_port
            if self.mode == HeraldMode.NATIVE
            else self.default_tvoverlay_port
        )

    def _prepare_attachments(self, attach: Any) -> tuple[list[str], bool]:
        """Validate and base64-encode image attachments for Herald."""
        images: list[str] = []
        for attachment in attach:
            if not attachment:
                self.logger.error(
                    "Could not access Herald attachment %s.",
                    attachment.url(privacy=True),
                )
                return [], False

            mimetype = attachment.mimetype or ""
            if not mimetype.startswith("image/"):
                self.logger.debug(
                    "Ignoring unsupported Herald attachment %s (%s).",
                    attachment.url(privacy=True),
                    mimetype,
                )
                continue

            if len(attachment) > self.attach_max_size_bytes:
                self.logger.warning(
                    "Herald attachment %s exceeds the %d byte limit.",
                    attachment.url(privacy=True),
                    self.attach_max_size_bytes,
                )
                return [], False

            try:
                images.append(attachment.base64())
            except exception.AppriseException:
                self.logger.error(
                    "Could not read Herald attachment %s.",
                    attachment.url(privacy=True),
                )
                return [], False

        return images, True

    def _build_native_payload(
        self,
        body: str,
        title: str,
        notify_type: NotifyType,
        card_id: Optional[str] = None,
        image_data: Optional[str] = None,
        image_url: Optional[str] = None,
    ) -> dict[str, Any]:
        """Build a native Herald POST /v1/cards JSON payload."""
        payload: dict[str, Any] = {
            "priority": (
                self.priority
                if self.priority
                else HERALD_NOTIFY_TYPE_PRIORITY_MAP.get(
                    notify_type, HeraldPriority.NORMAL
                )
            ),
        }

        if card_id:
            payload["id"] = card_id
        if self.category:
            payload["category"] = self.category
        if title:
            payload["title"] = title
        if body:
            payload["message"] = body
        if self.sender:
            payload["from"] = self.sender
        if self.look:
            payload["look"] = self.look
        if self.icon:
            payload["icon"] = self.icon
        if self.wake:
            payload["wake"] = True
        if self.announce and (
            (title and title.strip()) or (body and body.strip())
        ):
            payload["announce"] = True

        if image_data:
            payload["image"] = {"data": image_data}
        elif image_url:
            payload["image"] = {"url": image_url}

        style: dict[str, Any] = {}
        if self.duration is not None:
            style["duration"] = self.duration
        if self.placement:
            style["placement"] = self.placement
        if self.color:
            style["accent"] = self.color
        if self.sound:
            style["sound"] = self.sound
        if style:
            payload["style"] = style

        return payload

    def _build_tvoverlay_payload(
        self,
        body: str,
        title: str,
        card_id: Optional[str] = None,
        image_data: Optional[str] = None,
        image_url: Optional[str] = None,
    ) -> dict[str, Any]:
        """Build a Herald TvOverlay compatibility POST /notify JSON payload."""
        payload: dict[str, Any] = {}

        if card_id:
            payload["id"] = card_id
        if title:
            payload["title"] = title
        if body:
            payload["message"] = body
        if self.sender:
            payload["source"] = self.sender
        if self.duration is not None:
            payload["duration"] = self.duration
        if self.placement:
            if self.placement in HERALD_TVOVERLAY_CORNERS:
                payload["corner"] = HERALD_TVOVERLAY_CORNERS[self.placement]
            elif self.placement == HeraldPlacement.CENTER:
                payload["position"] = 4
        if self.icon and self.icon.startswith("mdi:"):
            payload["smallIcon"] = self.icon
        if self.color:
            payload["smallIconColor"] = self.color
        if image_data:
            payload["image"] = image_data
        elif image_url:
            payload["image"] = image_url

        return payload

    def _post(
        self,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str],
    ) -> bool:
        """Send a single JSON POST request to Herald."""
        if self.logger.isEnabledFor(logging.DEBUG):
            self.logger.debug(
                "Herald POST URL: %s (cert_verify=%r)",
                url,
                self.verify_certificate,
            )
            self.logger.debug("Herald Payload: %s", sanitize_payload(payload))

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
            if r.status_code != requests.codes.ok:
                status_str = NotifyHerald.http_response_code_lookup(
                    r.status_code, HERALD_HTTP_ERROR_MAP
                )
                self.logger.warning(
                    "Failed to send Herald notification: %s%serror=%s.",
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )
                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )
                return False

            self.logger.info("Sent Herald notification.")

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending Herald notification "
                "to %s.",
                self.host,
            )
            self.logger.debug("Socket Exception: %s", str(e))
            return False

        return True

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        attach: Any = None,
        **kwargs: Any,
    ) -> bool:
        """Perform Herald Notification."""
        images: list[str] = []
        if attach and self.attachment_support:
            images, ok = self._prepare_attachments(attach)
            if not ok:
                return False

        has_text = bool((title and title.strip()) or (body and body.strip()))
        if not has_text and not images and not self.image_url:
            self.logger.warning("There is no Herald card content to send.")
            return False

        schema = "https" if self.secure else "http"
        port = self.port if self.port is not None else self._default_port()
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
        }

        if self.mode == HeraldMode.NATIVE:
            url = f"{schema}://{self.host}:{port}/v1/cards"
            headers["Authorization"] = f"Bearer {self.token}"
        else:
            url = f"{schema}://{self.host}:{port}/notify"

        if images:
            has_error = False
            for idx, image_data in enumerate(images):
                key = ("attachment", idx)
                if self.is_delivered(key):
                    continue

                card_body = body if idx == 0 else ""
                card_id = self.card_id if idx == 0 else None
                if self.mode == HeraldMode.NATIVE:
                    payload = self._build_native_payload(
                        card_body,
                        title,
                        notify_type,
                        card_id=card_id,
                        image_data=image_data,
                    )
                else:
                    payload = self._build_tvoverlay_payload(
                        card_body,
                        title,
                        card_id=card_id,
                        image_data=image_data,
                    )

                if not self._post(url, payload, headers):
                    has_error = True
                    continue

                self.mark_delivered(key)

            return not has_error

        if self.mode == HeraldMode.NATIVE:
            payload = self._build_native_payload(
                body,
                title,
                notify_type,
                card_id=self.card_id,
                image_url=self.image_url,
            )
        else:
            payload = self._build_tvoverlay_payload(
                body,
                title,
                card_id=self.card_id,
                image_url=self.image_url,
            )

        return self._post(url, payload, headers)

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another similar one.

        Targets or end points should never be identified here.
        """
        return (
            self.secure_protocol if self.secure else self.protocol,
            self.mode,
            self.host,
            self.port if self.port is not None else self._default_port(),
            self.token,
        )

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""
        params: dict[str, Any] = {
            "mode": self.mode,
        }

        if self.card_id:
            params["id"] = self.card_id
        if self.category:
            params["category"] = self.category
        if self.priority:
            params["priority"] = self.priority
        if self.duration is not None:
            params["duration"] = str(self.duration)
        if self.placement:
            params["placement"] = self.placement
        if self.look:
            params["look"] = self.look
        if self.icon:
            params["icon"] = self.icon
        if self.color:
            params["color"] = self.color
        if self.sender:
            params["from"] = self.sender
        if self.sound:
            params["sound"] = self.sound
        if self.wake:
            params["wake"] = "yes"
        if self.announce:
            params["announce"] = "yes"
        if self.image_url:
            params["image"] = self.image_url

        # Extend with shared URLBase / NotifyBase parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        auth = (
            "{}@".format(
                self.pprint(
                    self.token, privacy, mode=PrivacyMode.Secret, safe=""
                )
            )
            if self.token
            else ""
        )

        default_port = self._default_port()
        return "{schema}://{auth}{hostname}{port}/?{params}".format(
            schema=self.secure_protocol if self.secure else self.protocol,
            auth=auth,
            hostname=self.host,
            port=(
                ""
                if self.port is None or self.port == default_port
                else f":{self.port}"
            ),
            params=NotifyHerald.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url)
        if not results:
            return results

        # Extract Bearer token from ?token= or userinfo ({token}@{host}),
        # clearing user so url_fields() reports the token only once.
        if "token" in results["qsd"]:
            results["token"] = NotifyHerald.unquote(results["qsd"]["token"])
        elif results.get("user"):
            results["token"] = NotifyHerald.unquote(results["user"])
        results["user"] = None

        if "mode" in results["qsd"] and len(results["qsd"]["mode"]):
            results["mode"] = NotifyHerald.unquote(results["qsd"]["mode"])

        if "id" in results["qsd"] and len(results["qsd"]["id"]):
            results["card_id"] = NotifyHerald.unquote(results["qsd"]["id"])

        if "category" in results["qsd"] and len(results["qsd"]["category"]):
            results["category"] = NotifyHerald.unquote(
                results["qsd"]["category"]
            )

        if "priority" in results["qsd"] and len(results["qsd"]["priority"]):
            results["priority"] = NotifyHerald.unquote(
                results["qsd"]["priority"]
            )

        if "duration" in results["qsd"] and len(results["qsd"]["duration"]):
            results["duration"] = NotifyHerald.unquote(
                results["qsd"]["duration"]
            )

        if "placement" in results["qsd"] and len(results["qsd"]["placement"]):
            results["placement"] = NotifyHerald.unquote(
                results["qsd"]["placement"]
            )

        if "look" in results["qsd"] and len(results["qsd"]["look"]):
            results["look"] = NotifyHerald.unquote(results["qsd"]["look"])

        if "icon" in results["qsd"] and len(results["qsd"]["icon"]):
            results["icon"] = NotifyHerald.unquote(results["qsd"]["icon"])

        if "color" in results["qsd"] and len(results["qsd"]["color"]):
            results["color"] = NotifyHerald.unquote(results["qsd"]["color"])

        if "from" in results["qsd"] and len(results["qsd"]["from"]):
            results["sender"] = NotifyHerald.unquote(results["qsd"]["from"])

        if "sound" in results["qsd"] and len(results["qsd"]["sound"]):
            results["sound"] = NotifyHerald.unquote(results["qsd"]["sound"])

        if "wake" in results["qsd"]:
            results["wake"] = parse_bool(results["qsd"]["wake"])

        if "announce" in results["qsd"]:
            results["announce"] = parse_bool(results["qsd"]["announce"])

        if "image" in results["qsd"] and len(results["qsd"]["image"]):
            results["image_url"] = NotifyHerald.unquote(
                results["qsd"]["image"]
            )

        return results
