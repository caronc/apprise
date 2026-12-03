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

# MAX (max.ru) is a Russian messenger.  A MAX bot can post messages and
# files to its users, group chats and channels.
#
#  1. Sign up on the MAX partner platform (https://business.max.ru/self)
#     and have your organization verified.
#  2. Create a bot there; once it passes moderation, copy its token from
#     the bot's settings.
#  3. Start a dialog with the bot, or add it to a group chat or channel.
#
#  Syntax:
#    max://{token}/{chat_id}
#    max://{token}/@{user_id}
#    max://{token}/{chat_id1}/{chat_id2}/@{user_id}
#
#  Group chat and channel IDs are negative numbers.  A user is reached
#  either through the chat_id of their dialog with the bot, or with their
#  user_id written after an @.
#
#  Version 1 (the default) uses platform-api.max.ru, which has a
#  certificate trusted everywhere.  Version 2 (?v=2) uses
#  platform-api2.max.ru, the newer host MAX asks bots to move to.  Its
#  certificate is issued by the Russian Trusted Root CA, which has to be
#  trusted by the system running Apprise first.
#
# Resources:
# - https://dev.max.ru/docs-api

from __future__ import annotations

from json import dumps, loads
import re
from typing import Any, Optional

import requests

from ..attachment.base import AttachBase
from ..common import NotifyFormat, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import parse_bool, parse_list, validate_regex
from .base import NotifyBase

# A group chat, channel or dialog ID; groups and channels are negative
IS_CHAT_ID = re.compile(r"^-?[0-9]+$")

# A user ID, written after an @
IS_USER_ID = re.compile(r"^@(?P<id>[0-9]+)$")


class MaxVersion:
    """The MAX Bot API versions we can talk to."""

    V1 = "1"
    V2 = "2"


MAX_VERSIONS = (
    MaxVersion.V1,
    MaxVersion.V2,
)

# Each version of the API is served from its own host
MAX_API_HOSTS = {
    MaxVersion.V1: "platform-api.max.ru",
    MaxVersion.V2: "platform-api2.max.ru",
}

# How MAX names our formats; plain text is sent without one
MAX_FORMATS = {
    NotifyFormat.MARKDOWN: "markdown",
    NotifyFormat.HTML: "html",
}

# Files MAX can show inline; any other file is sent as a document
MAX_UPLOAD_TYPES = {
    "image/jpeg": "image",
    "image/png": "image",
    "image/gif": "image",
    "image/tiff": "image",
    "image/bmp": "image",
    "image/heic": "image",
    "video/mp4": "video",
    "video/quicktime": "video",
    "video/x-matroska": "video",
    "video/webm": "video",
    "audio/mpeg": "audio",
    "audio/mp4": "audio",
    "audio/x-m4a": "audio",
}

# Extend HTTP Error Messages
MAX_HTTP_ERROR_MAP = {
    401: "Unauthorized - Invalid bot token.",
    403: "Forbidden - The bot has no access to this chat.",
    404: "The chat or user was not found.",
    429: "Too many requests were made.",
}


class NotifyMax(NotifyBase):
    """A wrapper for MAX Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "MAX"

    # The services URL
    service_url = "https://max.ru/"

    # The default secure protocol
    secure_protocol = "max"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/max/"

    # Support attachments
    attachment_support = True

    # MAX can show plain text, Markdown and HTML
    notify_format = (
        NotifyFormat.TEXT,
        NotifyFormat.MARKDOWN,
        NotifyFormat.HTML,
    )

    # A message may hold up to 4000 characters
    body_maxlen = 4000

    # MAX messages have no title.  Setting this to zero will cause
    # any title (if defined) to get placed into the message body.
    title_maxlen = 0

    # MAX allows 2 messages a second in each chat
    request_rate_per_sec = 0.5

    # How many times a message with a file is tried while MAX is still
    # processing the upload
    attachment_ready_retries = 3

    # Define object templates
    templates = ("{schema}://{token}/{targets}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "token": {
                "name": _("Bot Token"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[a-z0-9_-]+$", "i"),
            },
            "target_chat": {
                "name": _("Target Chat ID"),
                "type": "string",
                "regex": (r"^-?[0-9]+$", ""),
                "map_to": "targets",
            },
            "target_user": {
                "name": _("Target User ID"),
                "type": "string",
                "prefix": "@",
                "regex": (r"^[0-9]+$", ""),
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
            "version": {
                "name": _("Version"),
                "type": "choice:string",
                "values": MAX_VERSIONS,
                "default": MaxVersion.V1,
            },
            "v": {
                "alias_of": "version",
            },
            "silent": {
                "name": _("Silent Notification"),
                "type": "bool",
                "default": False,
            },
            "preview": {
                "name": _("Web Page Preview"),
                "type": "bool",
                "default": True,
            },
        },
    )

    def __init__(
        self,
        token: str,
        targets: Optional[Any] = None,
        version: Optional[str] = None,
        silent: Optional[bool] = None,
        preview: Optional[bool] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize MAX Object."""
        super().__init__(**kwargs)

        # Store our bot token
        self.token = validate_regex(
            token, *self.template_tokens["token"]["regex"]
        )
        if not self.token:
            msg = f"An invalid MAX bot token ({token}) was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The API version decides which host we talk to
        self.version = (
            self.template_args["version"]["default"]
            if not isinstance(version, str)
            else version.strip()
        )
        if self.version not in MAX_VERSIONS:
            msg = f"An invalid MAX version ({version}) was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Deliver without a notification sound
        self.silent = (
            self.template_args["silent"]["default"]
            if silent is None
            else parse_bool(silent)
        )

        # Show a preview of the first link in the message
        self.preview = (
            self.template_args["preview"]["default"]
            if preview is None
            else parse_bool(preview)
        )

        # Parse our targets
        self.targets = []

        # Targets that are not valid, kept so url() writes them back
        self.invalid_targets = []

        for target in parse_list(targets):
            # Validate targets and drop bad ones
            if IS_CHAT_ID.match(target) or IS_USER_ID.match(target):
                self.targets.append(target)
                continue

            self.logger.warning(
                "Dropped invalid MAX chat or user ID (%s) specified.", target
            )
            self.invalid_targets.append(target)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        attach: Optional[list[AttachBase]] = None,
        body_format: Optional[NotifyFormat] = None,
        **kwargs: Any,
    ) -> bool:
        """Perform MAX Notification."""

        if not self.targets:
            # We have nothing to notify
            self.logger.warning("There are no MAX targets to notify.")
            return False

        # Verify every attachment is accessible before anything is sent so
        # that no chat receives only part of the message
        for attachment in attach or []:
            if not attachment:
                self.logger.warning(
                    "Could not access MAX attachment %s.",
                    attachment.url(privacy=True),
                )
                return False

        # error tracking (used for function return)
        has_error = False

        # Chats that get no more files during this attempt, because their
        # text or one of their earlier files was not delivered
        blocked = set()

        # Prepare our payload
        payload: dict[str, Any] = {"text": body}

        # Tell MAX how to read our text; plain text needs no format
        if body_format in MAX_FORMATS:
            payload["format"] = MAX_FORMATS[body_format]

        if self.silent:
            # Deliver without a notification sound
            payload["notify"] = False

        for target in self.targets:
            # A message made of attachments alone has no text to send.
            # Skip a target that already accepted this message so a retry
            # does not deliver it twice.
            if not body or self.is_delivered(target):
                continue

            if not self._send_message(target, payload):
                # Mark our failure; no files follow a failed message
                has_error = True
                blocked.add(target)
                continue

            # Delivered; a retry can safely skip this text.
            self.mark_delivered(target)

        # Files are uploaded one at a time; MAX lets one upload be sent to
        # every chat
        for no, attachment in enumerate(attach or []):
            # Each file is tracked on its own for every chat, so a retry
            # only sends the ones that did not make it
            pending = [
                target
                for target in self.targets
                if target not in blocked
                and not self.is_delivered((target, no))
            ]

            if not pending:
                # Every chat already has this file, or is blocked
                continue

            uploaded = self._upload(attachment)
            if not uploaded:
                # The upload failed and was already logged.  This file and
                # the ones after it wait for a retry.
                return False

            # Prepare our payload
            kind, token = uploaded
            payload = {
                "attachments": [{"type": kind, "payload": {"token": token}}]
            }

            if self.silent:
                # Deliver without a notification sound
                payload["notify"] = False

            for target in pending:
                if not self._send_message(target, payload):
                    # Mark our failure; later files wait for a retry
                    has_error = True
                    blocked.add(target)
                    continue

                # Delivered; a retry can safely skip this file.
                self.mark_delivered((target, no))

        return not has_error

    def _send_message(self, target: str, payload: dict[str, Any]) -> bool:
        """Send one message to a chat or user."""

        # A user is written after an @; anything else is a chat
        match = IS_USER_ID.match(target)
        params = (
            {"user_id": match.group("id")} if match else {"chat_id": target}
        )

        if not self.preview:
            # Do not show a preview of the first link
            params["disable_link_preview"] = "true"

        for attempt in range(self.attachment_ready_retries):
            if attempt:
                # MAX is still processing our file; wait a little longer
                # each time (1 second, then 2)
                self.throttle(wait=2 ** (attempt - 1))

            status, content = self._fetch(
                "/messages",
                payload,
                params=params,
                name=f"message to {target}",
            )

            if status:
                self.logger.info("Sent MAX message to %s.", target)
                return True

            if content.get("code") != "attachment.not.ready":
                # Only an unprocessed file is worth trying again
                return False

        self.logger.warning(
            "MAX was still processing the file for %s; giving up.", target
        )
        return False

    def _upload(self, attachment: AttachBase) -> Optional[tuple[str, str]]:
        """Upload a file to MAX.

        - Returns the attachment type and its token.
        - Returns None if the upload failed.
        """

        # Pick how MAX should present this file
        kind = MAX_UPLOAD_TYPES.get(attachment.mimetype, "file")

        # Ask MAX where the file should be uploaded to
        status, endpoint = self._fetch(
            "/uploads",
            params={"type": kind},
            name=f"{kind} upload request",
            throttle=False,
        )

        url = endpoint.get("url") if status else None
        if not url:
            self.logger.warning(
                "MAX did not provide an address to upload %s to.",
                attachment.url(privacy=True),
            )
            return None

        self.logger.debug(
            "MAX upload POST URL: %s (cert_verify=%r)",
            url,
            self.verify_certificate,
        )

        # Prepare our headers; the bot token is not shared with the
        # upload server
        headers = {
            "User-Agent": self.app_id,
        }

        try:
            with attachment.open() as f:
                r = requests.post(
                    url,
                    headers=headers,
                    files={
                        "data": (
                            attachment.name or "attachment.dat",
                            f,
                            attachment.mimetype,
                        ),
                    },
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred uploading MAX attachment %s.",
                attachment.url(privacy=True),
            )
            self.logger.debug("Socket Exception: %s", str(e))
            return None

        except OSError as e:
            self.logger.warning(
                "Could not read MAX attachment %s.",
                attachment.url(privacy=True),
            )
            self.logger.debug("I/O Exception: %s", str(e))
            return None

        if r.status_code != requests.codes.ok:
            # We had a problem
            status_str = NotifyMax.http_response_code_lookup(r.status_code)

            self.logger.warning(
                "Failed to upload MAX attachment %s: %s%serror=%s.",
                attachment.url(privacy=True),
                status_str,
                ", " if status_str else "",
                r.status_code,
            )

            self.logger.debug(
                "Response Details:\r\n%r", (r.content or b"")[:2000]
            )
            return None

        try:
            content = loads(r.content)

        except (AttributeError, TypeError, ValueError):
            # Audio and video uploads do not answer with JSON
            content = {}

        if not isinstance(content, dict):
            content = {}

        # Files return their token here, while audio and video use the
        # one given with the upload address
        token = content.get("token") or endpoint.get("token")

        # Images return their token inside of a "photos" entry
        photos = content.get("photos")
        if isinstance(photos, dict):
            token = next(
                (
                    p["token"]
                    for p in photos.values()
                    if isinstance(p, dict) and p.get("token")
                ),
                token,
            )

        if not token:
            self.logger.warning(
                "MAX did not return a token for attachment %s.",
                attachment.url(privacy=True),
            )
            return None

        self.logger.debug(
            "Uploaded MAX %s attachment %s.",
            kind,
            attachment.url(privacy=True),
        )
        return (kind, token)

    def _fetch(
        self,
        path: str,
        payload: Optional[dict[str, Any]] = None,
        params: Optional[dict[str, str]] = None,
        name: str = "notification",
        throttle: bool = True,
    ) -> tuple[bool, dict[str, Any]]:
        """Shared helper for every call made to the MAX Bot API.

        - Returns the success flag and the response's JSON content.
        """

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
            "Authorization": self.token,
        }

        if payload is not None:
            headers["Content-Type"] = "application/json"

        # Prepare our URL
        url = f"https://{MAX_API_HOSTS[self.version]}{path}"

        self.logger.debug(
            "MAX POST URL: %s (cert_verify=%r)", url, self.verify_certificate
        )

        if payload is not None:
            self.logger.debug("MAX Payload: %s", payload)

        if throttle:
            # Messages are rate limited; upload requests are not
            self.throttle()

        try:
            r = requests.post(
                url,
                params=params,
                data=dumps(payload) if payload is not None else None,
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            try:
                content = loads(r.content)

            except (AttributeError, TypeError, ValueError):
                # The response was not JSON; rely on the status code
                content = {}

            if not isinstance(content, dict):
                content = {}

            if (
                r.status_code != requests.codes.ok
                or content.get("success") is False
            ):
                if content.get("code") == "attachment.not.ready":
                    # Not an error yet; the caller tries again shortly
                    self.logger.debug(
                        "MAX is still processing the file for the %s.", name
                    )
                    return (False, content)

                # Prefer MAX's own explanation when it gave one
                status_str = content.get(
                    "message"
                ) or NotifyMax.http_response_code_lookup(
                    r.status_code, MAX_HTTP_ERROR_MAP
                )

                self.logger.warning(
                    "Failed to send MAX %s: %s%serror=%s.",
                    name,
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )

                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )
                return (False, content)

            # We were successful
            return (True, content)

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending MAX %s.", name
            )
            self.logger.debug("Socket Exception: %s", str(e))

        return (False, {})

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""
        # Always return at least 1 so the framework counts this instance
        return len(self.targets) if self.targets else 1

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.token)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {
            "silent": "yes" if self.silent else "no",
            "preview": "yes" if self.preview else "no",
        }

        # Only a version other than the default is written, so a URL
        # without one follows the default if it changes
        if self.version != self.template_args["version"]["default"]:
            params["v"] = self.version

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        return "{schema}://{token}/{targets}?{params}".format(
            schema=self.secure_protocol,
            token=self.pprint(self.token, privacy, safe=""),
            # Refused targets are written back after the valid ones
            targets="/".join(
                NotifyMax.quote(x, safe="@-")
                for x in self.targets + self.invalid_targets
            ),
            params=NotifyMax.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Our bot token is stored in the hostname
        results["token"] = NotifyMax.unquote(results["host"])

        # Get our entries; split_path() looks after unquoting content for us
        # by default
        results["targets"] = NotifyMax.split_path(results["fullpath"])

        # Support the 'to' variable so that we can support targets this way
        # too.  The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyMax.parse_list(results["qsd"]["to"])

        # Support both the long and short form of the API version
        if "version" in results["qsd"] and len(results["qsd"]["version"]):
            results["version"] = NotifyMax.unquote(results["qsd"]["version"])

        elif "v" in results["qsd"] and len(results["qsd"]["v"]):
            results["version"] = NotifyMax.unquote(results["qsd"]["v"])

        # Deliver without a notification sound
        if "silent" in results["qsd"] and len(results["qsd"]["silent"]):
            results["silent"] = parse_bool(results["qsd"]["silent"])

        # Show a preview of the first link in the message
        if "preview" in results["qsd"] and len(results["qsd"]["preview"]):
            results["preview"] = parse_bool(results["qsd"]["preview"])

        return results
