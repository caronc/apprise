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

# VK (vk.com) is a Russian social network.  A VK community can send
# messages and files to people who wrote to it, and to group chats the
# community was added to.
#
#  1. Open your community and go to Manage -> Messages, then turn
#     Community messages on.
#  2. To post into group chats, go to Manage -> Messages -> Bot settings
#     and allow the community to be added to chats.
#  3. Go to Manage -> API usage -> Access tokens and create a token with
#     the "messages", "photos" and "docs" permissions.
#
#  Syntax:
#    vk://{token}/{peer_id}
#    vk://{token}/{peer_id1}/{peer_id2}
#
#  A peer_id is the person's user ID, or 2000000000 plus the chat number
#  for a group chat (chat 1 is 2000000001).  A community is its ID with a
#  minus sign in front (-123456).  A person must have written to the
#  community before it can message them.
#
# Resources:
# - https://dev.vk.ru/ru/method/messages.send
# - https://dev.vk.ru/ru/api/upload/photo-in-message

from __future__ import annotations

from json import loads
import re
import secrets
from typing import Any, Optional

import requests

from ..attachment.base import AttachBase
from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import parse_bool, parse_list, validate_regex
from .base import NotifyBase

# The address of every VK API method
VK_API_URL = "https://api.vk.ru/method/{method}"

# The VK API version our requests are written for
VK_API_VERSION = "5.199"

# A user ID, 2000000000 plus the chat number for a group chat, or a
# community ID with a minus sign in front
IS_PEER_ID = re.compile(r"^-?[0-9]+$")

# The query string of a web address quoted in an error message
IS_QUERY_STRING = re.compile(r"\?[^\s'\"]*")

# Pictures VK can show in a message; any other file is sent as a document.
# A GIF stays a document since VK keeps its animation that way, while a
# GIF uploaded as a picture is shown as a still image.
VK_PHOTO_TYPES = (
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/heic",
    "image/heif",
)

# The most files one VK message can carry
VK_MAX_ATTACHMENTS = 10


class NotifyVK(NotifyBase):
    """A wrapper for VK Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "VK (Vkontakte)"

    # The services URL
    service_url = "https://vk.com/"

    # The default secure protocol
    secure_protocol = "vk"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/vk/"

    # Support attachments
    attachment_support = True

    # A message may hold up to 9000 characters
    body_maxlen = 9000

    # VK messages have no title.  Setting this to zero will cause
    # any title (if defined) to get placed into the message body.
    title_maxlen = 0

    # A community token may make up to 20 requests a second
    request_rate_per_sec = 0.05

    # Define object templates
    templates = ("{schema}://{token}/{targets}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "token": {
                "name": _("Access Token"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[a-z0-9._-]{8,512}$", "i"),
            },
            "target_id": {
                "name": _("Target ID"),
                "type": "string",
                "regex": (r"^-?[0-9]+$", ""),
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
        preview: Optional[bool] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize VK Object."""
        super().__init__(**kwargs)

        # Store our access token
        self.token = validate_regex(
            token, *self.template_tokens["token"]["regex"]
        )
        if not self.token:
            msg = "An invalid VK access token was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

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
            if IS_PEER_ID.match(target):
                self.targets.append(target)
                continue

            self.logger.warning(
                "Dropped invalid VK peer ID (%s) specified.", target
            )
            self.invalid_targets.append(target)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        attach: Optional[list[AttachBase]] = None,
        **kwargs: Any,
    ) -> bool:
        """Perform VK Notification."""

        if not self.targets:
            # We have nothing to notify
            self.logger.warning("There are no VK targets to notify.")
            return False

        # Verify every attachment is accessible before anything is sent so
        # that a missing file stops us before any chat is contacted
        files = list(attach or [])
        for attachment in files:
            if not attachment:
                self.logger.warning(
                    "Could not access VK attachment %s.",
                    attachment.url(privacy=True),
                )
                return False

        # error tracking (used for function return)
        has_error = False

        for target in self.targets:
            # The text goes out with the first files.  When there are more
            # files than one message can carry, the rest follow in further
            # messages.
            for no, start in enumerate(
                range(0, max(len(files), 1), VK_MAX_ATTACHMENTS)
            ):
                # Skip a message this target already accepted so a retry
                # does not deliver it twice
                key = (target, no)
                if self.is_delivered(key):
                    continue

                # Files are uploaded for each chat, since VK ties an
                # uploaded document to the chat it was uploaded for
                batch = files[start : start + VK_MAX_ATTACHMENTS]
                media = []
                for attachment in batch:
                    item = self._upload(target, attachment)
                    if not item:
                        # The upload failed and was already logged
                        break

                    media.append(item)

                if len(media) != len(batch):
                    # Mark our failure; later messages wait for a retry
                    has_error = True
                    break

                # VK drops a message whose random_id it already saw from
                # this community, so a retry reuses the one picked before
                random_id = self.recall(key)
                if random_id is None:
                    random_id = secrets.randbelow(2**31 - 1) + 1
                    self.remember(key, random_id)

                # Prepare our payload
                payload: dict[str, Any] = {
                    "peer_id": target,
                    "random_id": random_id,
                }

                if body and not no:
                    # Only the first message carries the text
                    payload["message"] = body

                if media:
                    # Attach the files we uploaded
                    payload["attachment"] = ",".join(media)

                if not self.preview:
                    # Do not show a preview of the first link
                    payload["dont_parse_links"] = 1

                if not self._fetch(
                    "messages.send", payload, name=f"message to {target}"
                )[0]:
                    # Mark our failure; later messages wait for a retry
                    has_error = True
                    break

                self.logger.info("Sent VK message to %s.", target)

                # Delivered; a retry can safely skip this message.
                self.mark_delivered(key)

        return not has_error

    def _upload(self, target: str, attachment: AttachBase) -> Optional[str]:
        """Upload a file for one chat.

        - Returns the text that attaches the file to a message.
        - Returns None if the upload failed.
        """

        # Pictures are shown in the chat; any other file is a document
        kind = "photo" if attachment.mimetype in VK_PHOTO_TYPES else "doc"

        # Ask VK where the file should be uploaded to
        params: dict[str, Any] = {"peer_id": target}
        if kind == "doc":
            params["type"] = "doc"

        ok, content = self._fetch(
            (
                "photos.getMessagesUploadServer"
                if kind == "photo"
                else "docs.getMessagesUploadServer"
            ),
            params,
            name=f"{kind} upload request",
        )
        if not ok:
            # The failure was already logged
            return None

        response = content.get("response")
        url = (
            response.get("upload_url") if isinstance(response, dict) else None
        )
        if not (url and isinstance(url, str)):
            self.logger.warning(
                "VK did not provide an address to upload %s to.",
                attachment.url(privacy=True),
            )
            return None

        # The upload address carries a signature in its query string, so
        # it is left out of anything we log
        self.logger.debug(
            "VK upload POST URL: %s (cert_verify=%r)",
            url.partition("?")[0],
            self.verify_certificate,
        )

        # Prepare our headers; the access token is not shared with the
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
                        # Pictures go in a "photo" field, documents in "file"
                        ("photo" if kind == "photo" else "file"): (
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
                "A Connection error occurred uploading VK attachment %s.",
                attachment.url(privacy=True),
            )
            # The error may quote the upload address, or one it was
            # redirected to, so every query string in it is hidden
            self.logger.debug(
                "Socket Exception: %s", IS_QUERY_STRING.sub("?...", str(e))
            )
            return None

        except OSError as e:
            self.logger.warning(
                "Could not read VK attachment %s.",
                attachment.url(privacy=True),
            )
            self.logger.debug("I/O Exception: %s", str(e))
            return None

        # A response that is not JSON is treated as a failure below
        content = self._json(r)

        # Pictures come back as photo, server and hash; documents as file
        params = (
            {k: content.get(k) for k in ("photo", "server", "hash")}
            if kind == "photo"
            else {
                "file": content.get("file"),
                "title": attachment.name or "attachment.dat",
            }
        )

        if r.status_code != requests.codes.ok or params.get(
            "photo" if kind == "photo" else "file"
        ) in (None, "", "[]"):
            # We had a problem
            status_str = content.get(
                "error_descr"
            ) or NotifyVK.http_response_code_lookup(r.status_code)

            self.logger.warning(
                "Failed to upload VK attachment %s: %s%serror=%s.",
                attachment.url(privacy=True),
                status_str,
                ", " if status_str else "",
                r.status_code,
            )

            self.logger.debug(
                "Response Details:\r\n%r", (r.content or b"")[:2000]
            )
            return None

        # Save the upload so it can be attached to a message
        ok, content = self._fetch(
            "photos.saveMessagesPhoto" if kind == "photo" else "docs.save",
            params,
            name=f"{kind} save request",
        )
        if not ok:
            # The failure was already logged
            return None

        # Pictures are saved as a list; documents inside a "doc" entry
        saved = content.get("response")
        if isinstance(saved, list):
            saved = saved[0] if saved else None

        elif isinstance(saved, dict):
            saved = saved.get("doc")

        if not (
            isinstance(saved, dict) and "id" in saved and "owner_id" in saved
        ):
            self.logger.warning(
                "VK did not save attachment %s.",
                attachment.url(privacy=True),
            )
            return None

        self.logger.debug(
            "Uploaded VK %s attachment %s.",
            kind,
            attachment.url(privacy=True),
        )

        # Files are attached as {kind}{owner_id}_{id}, followed by their
        # access key when they have one
        return "{}{}_{}{}".format(
            kind,
            saved["owner_id"],
            saved["id"],
            f"_{saved['access_key']}" if saved.get("access_key") else "",
        )

    def _fetch(
        self,
        method: str,
        payload: dict[str, Any],
        name: str = "notification",
    ) -> tuple[bool, dict[str, Any]]:
        """Shared helper for every call made to the VK API.

        - Returns the success flag and the response's JSON content.
        """

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
            "Authorization": f"Bearer {self.token}",
        }

        # Prepare our URL
        url = VK_API_URL.format(method=method)

        self.logger.debug(
            "VK POST URL: %s (cert_verify=%r)", url, self.verify_certificate
        )
        self.logger.debug("VK Payload: %s", payload)

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            r = requests.post(
                url,
                data=dict(payload, v=VK_API_VERSION),
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            # A response that is not JSON leaves us the status code
            content = self._json(r)

            # VK reports most errors with a 200 response holding an error
            error = content.get("error")
            if (
                r.status_code != requests.codes.ok
                or error
                or "response" not in content
            ):
                # Prefer VK's own explanation when it gave one
                error = error if isinstance(error, dict) else {}
                status_str = error.get(
                    "error_msg"
                ) or NotifyVK.http_response_code_lookup(r.status_code)

                self.logger.warning(
                    "Failed to send VK %s: %s%serror=%s.",
                    name,
                    status_str,
                    ", " if status_str else "",
                    error.get("error_code", r.status_code),
                )

                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )
                return (False, content)

            # We were successful
            return (True, content)

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending VK %s.", name
            )
            self.logger.debug("Socket Exception: %s", str(e))

        return (False, {})

    @staticmethod
    def _json(r: requests.Response) -> dict[str, Any]:
        """Return a response's JSON object, or ``{}`` if it holds none."""
        try:
            content = loads(r.content)

        except (AttributeError, TypeError, ValueError):
            # The response was not JSON
            return {}

        # Only a JSON object holds the fields VK answers with
        return content if isinstance(content, dict) else {}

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
            "preview": "yes" if self.preview else "no",
        }

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        return "{schema}://{token}/{targets}?{params}".format(
            schema=self.secure_protocol,
            token=self.pprint(self.token, privacy, safe=""),
            # Refused targets are written back after the valid ones
            targets="/".join(
                NotifyVK.quote(x, safe="-")
                for x in self.targets + self.invalid_targets
            ),
            params=NotifyVK.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Our access token is stored in the hostname
        results["token"] = NotifyVK.unquote(results["host"])

        # Get our entries; split_path() looks after unquoting content for us
        # by default
        results["targets"] = NotifyVK.split_path(results["fullpath"])

        # Support the 'to' variable so that we can support targets this way
        # too.  The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyVK.parse_list(results["qsd"]["to"])

        # Show a preview of the first link in the message
        if "preview" in results["qsd"] and len(results["qsd"]["preview"]):
            results["preview"] = parse_bool(results["qsd"]["preview"])

        return results
