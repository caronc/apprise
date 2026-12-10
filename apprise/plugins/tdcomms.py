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

# Todoist Comms is the team chat from Todoist that replaces Twist.
#
#  1. Sign in to Todoist as the account that should post the messages.
#     A separate account for your bot keeps them apart from your own.
#  2. Open Settings > Integrations > Developer and copy the API token.
#  3. Open the channel or thread in Todoist Comms.  Its ID is part of the
#     web address:
#       https://comms.todoist.com/{team_id}/ch/{channel_id}/t/{thread_id}
#
# A channel target starts a new thread for each notification.  A thread
# target adds a comment to that thread.
#
# Your Apprise URL should be assembled as:
#     tdcomms://{token}/#{channel_id}
#     tdcomms://{token}/+{thread_id}
#     tdcomms://{token}/#{channel_id}/+{thread_id}
#
# Resources:
# - https://developer.todoist.com/
# - https://github.com/todoist/comms-sdk-typescript
# - https://www.todoist.com/help/comms/integrations/\
#      move-your-twist-bots-to-todoist-comms-2KXEvktYi

from __future__ import annotations

from json import dumps, loads
import os
import re
from time import time
from typing import Any, Optional

import requests

from ..attachment.base import AttachBase
from ..common import NotifyFormat, NotifyType
from ..conversion.format import text_to_markdown
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import parse_list, validate_regex
from .base import NotifyBase

# Extend HTTP Error Messages; used when Todoist Comms gives no message
# of its own
TDCOMMS_HTTP_ERROR_MAP = {
    401: "The API token was refused.",
    403: "The API token can not post here.",
    404: "The channel or thread was not found.",
    429: "Too many requests were sent.",
}

# The characters Todoist Comms uses to write its IDs (base58)
TDCOMMS_BASE58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"

# A channel (#) or thread (+) ID.  An ID without a prefix is a channel.
IS_TARGET = re.compile(
    r"^(?P<prefix>[#+])?(?P<id>[1-9A-HJ-NP-Za-km-z]{16,22})$"
)


def tdcomms_id() -> str:
    """Return a new Todoist Comms ID, a UUIDv7 written in base58."""
    # A UUIDv7 starts with the time in milliseconds, then random bits
    value = (int(time() * 1000) & ((1 << 48) - 1)) << 80
    value |= int.from_bytes(os.urandom(10), "big")

    # Mark it as version 7, with the standard UUID variant
    value = (value & ~(0xF << 76)) | (0x7 << 76)
    value = (value & ~(0x3 << 62)) | (0x2 << 62)

    # Each leading zero byte is written as a "1" so the ID still reads
    # back as 16 bytes
    raw = value.to_bytes(16, "big")
    zeros = len(raw) - len(raw.lstrip(b"\0"))

    # Write the number out in base58
    encoded = ""
    while value:
        value, remainder = divmod(value, 58)
        encoded = TDCOMMS_BASE58[remainder] + encoded

    return "1" * zeros + encoded


class NotifyTodoistComms(NotifyBase):
    """A wrapper for Todoist Comms Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Todoist Comms"

    # The services URL
    service_url = "https://comms.todoist.com/"

    # The default secure protocol
    secure_protocol = "tdcomms"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/tdcomms/"

    # The Todoist Comms REST API
    notify_url = "https://comms.todoist.com/api/v1.0"

    # Files are uploaded to the workspace, then added to the message
    attachment_support = True

    # Threads and comments are written in Markdown
    notify_format = NotifyFormat.MARKDOWN

    # Todoist Comms does not publish a rate limit, so pace ourselves the
    # way most cloud APIs expect
    request_rate_per_sec = 0.2

    # Define object templates
    templates = ("{schema}://{token}/{targets}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "token": {
                "name": _("API Token"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[a-z0-9_.-]{8,128}$", "i"),
            },
            "target_channel": {
                "name": _("Channel ID"),
                "type": "string",
                "prefix": "#",
                "map_to": "targets",
            },
            "target_thread": {
                "name": _("Thread ID"),
                "type": "string",
                "prefix": "+",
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
            "token": {
                "alias_of": "token",
            },
            "to": {
                "alias_of": "targets",
            },
        },
    )

    def __init__(
        self,
        token: str,
        targets: Optional[Any] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize Todoist Comms Object."""
        super().__init__(**kwargs)

        # Our Todoist API token
        self.token = validate_regex(
            token, *self.template_tokens["token"]["regex"]
        )
        if not self.token:
            msg = "An invalid Todoist Comms API token was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Channels are kept as #{id} and threads as +{id}
        self.targets = []

        # Targets that are not valid, kept so url() writes them back
        self.invalid_targets = []

        for target in parse_list(targets):
            result = IS_TARGET.match(target)
            if not result:
                self.logger.warning(
                    "Dropped invalid Todoist Comms target (%s) specified.",
                    target,
                )
                self.invalid_targets.append(target)
                continue

            # An ID without a prefix is a channel
            self.targets.append(
                "{}{}".format(
                    result.group("prefix") or "#", result.group("id")
                )
            )

        # The workspace each channel or thread belongs to; it never changes
        self._workspaces: dict[str, int] = {}

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        attach: Optional[list[AttachBase]] = None,
        **kwargs: Any,
    ) -> bool:
        """Perform Todoist Comms Notification."""

        if not self.targets:
            # There is nowhere to send our notification
            self.logger.warning(
                "There are no Todoist Comms targets to notify."
            )
            return False

        # A comment has no title field, so the title leads the comment as
        # a heading.  The title is plain text and is escaped first.
        comment = (
            "# {}\r\n{}".format(text_to_markdown(title), body)
            if title
            else body
        )

        # Files already uploaded for this message, by workspace.  None
        # marks a workspace whose upload failed, so it is not tried again.
        uploads: dict[int, Optional[list[dict[str, Any]]]] = {}

        # Initialize our has_error flag
        has_error = False

        for target in self.targets:
            # Skip a target that already accepted this message so a retry
            # does not post it twice.
            if self.is_delivered(target):
                continue

            # The prefix tells a channel (#) from a thread (+)
            is_channel = target[0] == "#"
            target_id = target[1:]

            # Files to add to this message
            files: list[dict[str, Any]] = []
            if attach and self.attachment_support:
                # Files are uploaded to the workspace the target is in
                workspace_id = self._workspace(target)
                if workspace_id is None:
                    # Mark our failure
                    has_error = True
                    continue

                if workspace_id not in uploads:
                    # Other targets in this workspace share these files
                    uploads[workspace_id] = self._upload(attach, workspace_id)

                uploaded = uploads[workspace_id]
                if uploaded is None:
                    # Mark our failure
                    has_error = True
                    continue

                files = uploaded

            # Reuse the ID an earlier attempt sent, so Todoist Comms does
            # not post the same message twice
            post_id = self.recall(target)
            if post_id is None:
                post_id = tdcomms_id()
                self.remember(target, post_id)

            # Prepare our payload
            payload: dict[str, Any] = (
                {
                    "id": post_id,
                    "channel_id": target_id,
                    "title": title or self.app_desc,
                    "content": body,
                }
                if is_channel
                else {
                    "id": post_id,
                    "thread_id": target_id,
                    "content": comment,
                }
            )

            if files:
                # Add our uploaded files to the message
                payload["attachments"] = files

            ok, _response = self._send(
                "threads/add" if is_channel else "comments/add",
                payload=payload,
            )
            if not ok:
                # Mark our failure
                has_error = True
                continue

            # Delivered; a retry can safely skip this target.
            self.mark_delivered(target)
            self.logger.info(
                "Sent Todoist Comms notification to %s %s.",
                "channel" if is_channel else "thread",
                target_id,
            )

        return not has_error

    def _workspace(self, target: str) -> Optional[int]:
        """Return the workspace ID of a channel or thread target."""
        if target in self._workspaces:
            # We looked this target up before
            return self._workspaces[target]

        # Channels and threads are each looked up by their own ID
        ok, content = self._send(
            "{}/getone".format("channels" if target[0] == "#" else "threads"),
            params={"id": target[1:]},
            method="get",
        )

        # Workspace IDs are numbers
        workspace_id = content.get("workspace_id")
        if not ok or not isinstance(workspace_id, int):
            if ok:
                self.logger.warning(
                    "Todoist Comms did not return the workspace of %s.",
                    target,
                )
            return None

        # Remember it for the next notification
        self._workspaces[target] = workspace_id
        return workspace_id

    def _upload(
        self, attach: list[AttachBase], workspace_id: int
    ) -> Optional[list[dict[str, Any]]]:
        """Upload each file to a workspace; return the files to post."""

        # The uploaded files, in the order they were given
        uploaded: list[dict[str, Any]] = []

        for no, attachment in enumerate(attach, start=1):
            # Verify the attachment is accessible before uploading
            if not attachment:
                self.logger.warning(
                    "Could not access Todoist Comms attachment %s.",
                    attachment.url(privacy=True),
                )
                return None

            # Give each file a name, even when it has none of its own
            name = attachment.name or "file{:03}.dat".format(no)

            try:
                # Open our attachment
                handle = attachment.open()

                try:
                    # Upload the file with its name, size and type
                    ok, content = self._send(
                        "attachments/upload",
                        payload={
                            "file_name": name,
                            "file_size": len(attachment),
                            "underlying_type": attachment.mimetype,
                            "workspace_id": workspace_id,
                            "attachment_id": tdcomms_id(),
                        },
                        files={"file": (name, handle, attachment.mimetype)},
                    )

                finally:
                    # Close our file handle whether or not it was sent
                    handle.close()

            except OSError as e:
                self.logger.warning(
                    "An I/O error occurred while reading %s.", name
                )
                self.logger.debug("I/O Exception: %s", str(e))
                return None

            if not ok or not content.get("attachment_id"):
                if ok:
                    self.logger.warning(
                        "Todoist Comms did not accept the attachment %s.",
                        name,
                    )
                return None

            # The upload reply is what a message lists as its file
            uploaded.append(content)

        return uploaded

    def _send(
        self,
        path: str,
        payload: Optional[dict[str, Any]] = None,
        params: Optional[dict[str, str]] = None,
        files: Optional[dict[str, Any]] = None,
        method: str = "post",
    ) -> tuple[bool, dict[str, Any]]:
        """Call the Todoist Comms API; return its success and its reply."""

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
            "Authorization": "Bearer {}".format(self.token),
        }

        # A file upload is sent as a form; any other payload as JSON
        as_json = files is None and payload is not None
        if as_json:
            # Tell Todoist Comms the payload is JSON
            headers["Content-Type"] = "application/json"

        # Prepare our URL
        url = "{}/{}".format(self.notify_url, path)

        self.logger.debug(
            "Todoist Comms %s URL: %s (cert_verify=%r)",
            method.upper(),
            url,
            self.verify_certificate,
        )
        self.logger.debug("Todoist Comms Payload: %s", payload or params)

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            r = getattr(requests, method)(
                url,
                params=params,
                data=dumps(payload) if as_json else payload,
                files=files,
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            try:
                content = loads(r.content)

            except (AttributeError, TypeError, ValueError):
                # ValueError = r.content is Unparsable
                # TypeError = r.content is None
                # AttributeError = r is None
                content = None

            if not isinstance(content, dict):
                content = {}

            if r.status_code != requests.codes.ok:
                # An error response looks like:
                # {"error_code": 104, "error_string": "..."}
                message = content.get("error_string")

                # Prefer the explanation Todoist Comms gave, if any
                status_str = (
                    message
                    if isinstance(message, str) and message
                    else NotifyTodoistComms.http_response_code_lookup(
                        r.status_code, TDCOMMS_HTTP_ERROR_MAP
                    )
                )

                self.logger.warning(
                    "Failed to send Todoist Comms %s: %s%serror=%s.",
                    path,
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )
                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )
                return (False, content)

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending Todoist Comms %s.",
                path,
            )
            self.logger.debug("Socket Exception: %s", str(e))
            return (False, {})

        # We were successful
        return (True, content)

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

        # Our URL parameters
        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        return "{schema}://{token}/{targets}/?{params}".format(
            schema=self.secure_protocol,
            token=self.pprint(self.token, privacy, safe=""),
            targets="/".join(
                NotifyTodoistComms.quote(x, safe="")
                for x in self.targets + self.invalid_targets
            ),
            params=NotifyTodoistComms.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Our channels and threads are in the path
        results["targets"] = NotifyTodoistComms.split_path(results["fullpath"])

        if results["qsd"].get("token"):
            # The token was given with ?token=, so what sits in the host
            # spot is a target
            results["token"] = NotifyTodoistComms.unquote(
                results["qsd"]["token"]
            )
            if results["host"]:
                results["targets"].insert(
                    0, NotifyTodoistComms.unquote(results["host"])
                )

        else:
            # Our token is the host
            results["token"] = NotifyTodoistComms.unquote(results["host"])

        # Support ?to= for more channels and threads
        if results["qsd"].get("to"):
            results["targets"] += NotifyTodoistComms.parse_list(
                results["qsd"]["to"]
            )

        return results
