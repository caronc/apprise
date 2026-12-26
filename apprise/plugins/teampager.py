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

# TeamPager is an on-call pager: it pages whoever is on call and escalates
# until someone acknowledges.  Apprise opens (and optionally resolves)
# pages through its incoming webhook.
#
# Steps to get your credentials (organization owners only):
#  1. Sign in to https://app.teampager.io/ and open Organization.
#  2. Copy the Organization ID shown under Overview.
#  3. Under Integrations, find "Webhook secret" and click "Show once";
#     the secret starts with tpwh_.
#  4. To page a specific board instead of the default one, copy the
#     board ID from the address Integrations shows for that board (the
#     value after scheduleId=).
#
#  Your Apprise URL should be assembled as:
#     teampager://{org_id}/{secret}
#     teampager://{org_id}/{secret}/{board_id}
#
#  TeamPager has no file upload support on this API, so attachments are
#  not supported.
#
# Resources:
# - https://www.teampager.io/docs/incoming-webhook

from __future__ import annotations

from hashlib import sha256
from json import dumps
import re
from typing import Any, Optional
from uuid import uuid4

import requests

from ..common import NotifyFormat, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import parse_choice, validate_regex
from .base import NotifyBase

# The incoming webhook; the organization ID is part of the path
TEAMPAGER_URL = "https://hooks.teampager.io/webhooks/{org_id}"

# Board IDs are UUIDs
IS_BOARD_ID = re.compile(
    r"^\s*(?P<board>[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}"
    r"-[0-9a-f]{4}-[0-9a-f]{12})\s*$",
    re.I,
)

# Extend HTTP Error Messages
TEAMPAGER_HTTP_ERROR_MAP = {
    400: "Bad Request - Invalid organization ID or payload.",
    401: "Unauthorized - Invalid webhook secret.",
    413: "The payload is too large.",
    429: "Too many requests were made.",
}


class TeamPagerAction:
    """Tracks the actions supported by the TeamPager plugin."""

    # Resolve pages on success, open them otherwise
    MAP = "map"

    # Always open a new page
    TRIGGER = "trigger"

    # Always resolve the page that shares the same deduplication key
    RESOLVE = "resolve"


# Define our TeamPager actions
TEAMPAGER_ACTIONS = (
    TeamPagerAction.MAP,
    TeamPagerAction.TRIGGER,
    TeamPagerAction.RESOLVE,
)


class NotifyTeamPager(NotifyBase):
    """A wrapper for TeamPager Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "TeamPager"

    # The services URL
    service_url = "https://www.teampager.io/"

    # The default secure protocol
    secure_protocol = "teampager"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/teampager/"

    # The page details are shown as plain text
    notify_format = NotifyFormat.TEXT

    # TeamPager shows the first 200 characters of a page title
    title_maxlen = 200

    # TeamPager shows up to 600 characters of detail on a page
    body_maxlen = 600

    # Define object URL templates
    templates = (
        "{schema}://{org_id}/{secret}",
        "{schema}://{org_id}/{secret}/{board}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "org_id": {
                "name": _("Organization"),
                "type": "string",
                "required": True,
                # A ULID, or the numeric IDs of older organizations
                "regex": (r"^([0-9]{10,32}|[0-9A-HJKMNP-TV-Z]{26})$", "i"),
            },
            "secret": {
                "name": _("Secret"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^tpwh_[A-Z0-9]{1,128}$", "i"),
            },
            "board": {
                "name": _("Target Schedule"),
                "type": "string",
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "secret": {
                "alias_of": "secret",
            },
            "board": {
                "alias_of": "board",
            },
            "action": {
                "name": _("Action"),
                "type": "choice:string",
                "values": TEAMPAGER_ACTIONS,
                "default": TEAMPAGER_ACTIONS[0],
            },
            "dedup": {
                "name": _("Deduplication Key"),
                "type": "string",
            },
        },
    )

    def __init__(
        self,
        org_id: str,
        secret: str,
        board: Optional[str] = None,
        action: Optional[str] = None,
        dedup: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize TeamPager Object."""
        super().__init__(**kwargs)

        # The organization our pages go to
        self.org_id = validate_regex(
            org_id, *self.template_tokens["org_id"]["regex"]
        )
        if not self.org_id:
            msg = (
                "An invalid TeamPager organization ID ({}) was specified."
            ).format(org_id)
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # TeamPager organization IDs are upper case
        self.org_id = self.org_id.upper()

        # The webhook secret proves we may page this organization
        self.secret = validate_regex(
            secret, *self.template_tokens["secret"]["regex"]
        )
        if not self.secret:
            msg = "An invalid TeamPager webhook secret was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # An optional board; without one, TeamPager uses the default board
        self.board = None
        if board and isinstance(board, str) and board.strip():
            result = IS_BOARD_ID.match(board)
            if not result:
                msg = (
                    "An invalid TeamPager board ID ({}) was specified."
                ).format(board)
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            # Store our board in lowercase so duplicates line up
            self.board = result.group("board").lower()

        # Resolve our action; partial names such as "r" are accepted
        if action and isinstance(action, str) and action.strip():
            self.action = parse_choice(action, TEAMPAGER_ACTIONS)
            if not self.action:
                msg = "The TeamPager action specified ({}) is invalid.".format(
                    action
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        else:
            # Default to mapping our notification type
            self.action = self.template_args["action"]["default"]

        # A fixed key lets several notifications share one page.  A YAML
        # config can hand us a number here, so it is read as text.
        dedup = str(dedup).strip() if dedup is not None else ""
        self.dedup = dedup if dedup else None

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        body_passthrough: bool = False,
        **kwargs: Any,
    ) -> bool:
        """Perform TeamPager Notification."""

        # Work out whether we open or resolve the page
        resolve = self.action == TeamPagerAction.RESOLVE or (
            self.action == TeamPagerAction.MAP
            and notify_type == NotifyType.SUCCESS
        )

        # TeamPager can only resolve a page it can find by its key, so we
        # always send one.  Our own key wins.
        dedup = self.dedup
        if not dedup and self.action == TeamPagerAction.TRIGGER:
            # Each notification opens its own page.  The key is kept
            # across retries so a retry never opens a second one.
            dedup = self.recall("dedup")
            if dedup is None:
                dedup = str(uuid4())
                self.remember("dedup", dedup)

        elif not dedup:
            # Map and resolve need a key that stays the same between
            # notifications, so a later success can find the page a
            # failure opened.  The title (or the first line of the body
            # when there is none) stands in for it.
            dedup = sha256(
                (title if title else body.split("\n", 1)[0].strip()).encode(
                    "utf-8"
                )
            ).hexdigest()

        # The summary is the page title.  Without one, the start of the
        # body stands in for it.
        summary = title if title else body[: self.title_maxlen]

        # Prepare our payload
        payload = {
            "summary": summary,
            "dedupKey": dedup,
            "status": "resolved" if resolve else "firing",
        }

        # The description is the detail shown under the title; skip it when
        # it would only repeat the title.
        if body != summary:
            payload["description"] = body

        # Prepare our headers; the secret travels in its own header
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
            "X-Webhook-Key": self.secret,
        }

        # Prepare our URL
        url = TEAMPAGER_URL.format(org_id=self.org_id)

        # The board, if any, is passed the same way TeamPager shows it
        params = {"scheduleId": self.board} if self.board else None

        self.logger.debug(
            "TeamPager POST URL: %s (cert_verify=%s)",
            url,
            self.verify_certificate,
        )
        self.logger.debug("TeamPager Payload: %s", payload)

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            r = requests.post(
                url,
                params=params,
                data=dumps(payload),
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )
            if r.status_code not in (
                requests.codes.ok,
                requests.codes.created,
                requests.codes.accepted,
                requests.codes.no_content,
            ):
                # We had a problem
                status_str = NotifyTeamPager.http_response_code_lookup(
                    r.status_code, TEAMPAGER_HTTP_ERROR_MAP
                )

                self.logger.warning(
                    "Failed to send TeamPager notification: %s%serror=%s.",
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )

                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )

                # Return; we're done
                return False

            self.logger.info("Sent TeamPager notification.")

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending TeamPager notification."
            )
            self.logger.debug("Socket Exception: %s", str(e))

            # Return; we're done
            return False

        return True

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        # The organization and its secret identify the connection
        return (self.secure_protocol, self.org_id, self.secret)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {}

        if self.action != self.template_args["action"]["default"]:
            params["action"] = self.action

        if self.dedup:
            params["dedup"] = self.dedup

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        return "{schema}://{org_id}/{secret}/{board}?{params}".format(
            schema=self.secure_protocol,
            org_id=self.org_id,
            secret=self.pprint(self.secret, privacy, safe=""),
            board=f"{self.board}/" if self.board else "",
            params=NotifyTeamPager.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Our organization ID is kept in the host
        results["org_id"] = NotifyTeamPager.unquote(results["host"])

        # The secret and the optional board follow in the path
        entries = NotifyTeamPager.split_path(results["fullpath"])
        results["secret"] = entries.pop(0) if entries else None
        results["board"] = entries.pop(0) if entries else None

        # Support ?secret= for an easier yaml configuration
        if "secret" in results["qsd"] and results["qsd"]["secret"]:
            results["secret"] = NotifyTeamPager.unquote(
                results["qsd"]["secret"]
            )

        # Support ?board= as well
        if "board" in results["qsd"] and results["qsd"]["board"]:
            results["board"] = NotifyTeamPager.unquote(results["qsd"]["board"])

        if "action" in results["qsd"] and results["qsd"]["action"]:
            results["action"] = NotifyTeamPager.unquote(
                results["qsd"]["action"]
            )

        if "dedup" in results["qsd"] and results["qsd"]["dedup"]:
            results["dedup"] = NotifyTeamPager.unquote(results["qsd"]["dedup"])

        return results
