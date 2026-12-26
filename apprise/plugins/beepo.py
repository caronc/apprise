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

# Beepo turns alerts from scripts, servers and apps into cards in a chat, with
# a push to your iPhone, Android phone or desktop (https://beepo.dev).
#
# To get your key:
#  1. Sign in at https://app.beepo.dev or in the Beepo app.
#  2. Press + > Add a source > A script or server, and name the chat.
#  3. Copy the URL it shows; it looks like
#         https://in.beepo.dev/h/{label}/{key}
#     The {label} only makes the URL readable; the {key} is what counts.
#
# Your Apprise URL is:
#     beepo://{key}
#
# You can also use the URL Beepo shows as it is:
#     https://in.beepo.dev/h/{label}/{key}
#
# API reference: https://docs.beepo.dev/guides/scripts

from __future__ import annotations

from json import loads
import re
from typing import Any, Optional

import requests

from ..attachment.base import AttachBase
from ..common import NotifyFormat, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import validate_regex
from .base import NotifyBase


class BeepoPriority:
    """Beepo priorities."""

    # Arrives without a sound
    LOW = "low"

    NORMAL = "normal"

    # Breaks through quiet hours
    HIGH = "high"


BEEPO_PRIORITIES = (
    BeepoPriority.LOW,
    BeepoPriority.NORMAL,
    BeepoPriority.HIGH,
)

# The status decides the color of a card.  Apprise sends 'info' when nobody
# asked for a type, so those cards are left without a color.
BEEPO_STATUS_MAP = {
    NotifyType.SUCCESS: "success",
    NotifyType.WARNING: "warning",
    NotifyType.FAILURE: "error",
}


class NotifyBeepo(NotifyBase):
    """A wrapper for Beepo Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Beepo"

    # The services URL
    service_url = "https://beepo.dev/"

    # The default secure protocol
    secure_protocol = "beepo"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/beepo/"

    # The label (apprise) can be anything; the key is appended to this URL
    notify_url = "https://in.beepo.dev/h/apprise/"

    # Cards are shown as plain text
    notify_format = NotifyFormat.TEXT

    # Support attachments
    attachment_support = True

    # Beepo trims anything longer than these
    title_maxlen = 120
    body_maxlen = 4096

    # Beepo accepts 10 requests every 10 seconds per key on its free plan
    request_rate_per_sec = 1.0

    # Define object templates
    templates = ("{schema}://{key}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "key": {
                "name": _("Webhook Key"),
                "type": "string",
                "private": True,
                "required": True,
                # Beepo's other credentials (beepo_tk_, beepo_pk_, ...) are
                # not accepted at this address
                "regex": (r"^(?!beepo_)[a-z0-9_-]{16,64}$", "i"),
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "key": {
                "alias_of": "key",
            },
            "priority": {
                "name": _("Priority"),
                "type": "choice:string",
                "values": BEEPO_PRIORITIES,
                "default": BeepoPriority.NORMAL,
            },
            "click": {
                "name": _("Click"),
                "type": "string",
            },
            "group": {
                "name": _("Group"),
                "type": "string",
            },
            "topic": {
                "name": _("Topic"),
                "type": "string",
            },
        },
    )

    def __init__(
        self,
        key: str,
        priority: Optional[str] = None,
        click: Optional[str] = None,
        group: Optional[str] = None,
        topic: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize Beepo Object."""
        super().__init__(**kwargs)

        # A card only shows plain text.  Tools that add ?format=html to every
        # URL would otherwise have their tags shown as they are.
        self.notify_format = NotifyFormat.TEXT

        self.key = validate_regex(key, *self.template_tokens["key"]["regex"])
        if not self.key:
            # The value is left out so a mistyped key is not logged
            msg = "An invalid Beepo key was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        self.priority = (
            priority.strip().lower()
            if isinstance(priority, str) and priority.strip()
            else self.template_args["priority"]["default"]
        )
        if self.priority not in BEEPO_PRIORITIES:
            msg = f"The Beepo priority specified ({priority}) is invalid."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The https:// link a card opens
        self.click = click.strip() if click else None

        # Cards with the same group fold into one
        self.group = group.strip() if group else None

        # Also shows the card in chats that follow this topic
        self.topic = topic.strip() if topic else None

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        attach: Optional[list[AttachBase]] = None,
        **kwargs: Any,
    ) -> bool:
        """Perform Beepo Notification."""

        # Prepare the options of our card
        options = {
            "Title": title,
            "Priority": self.priority,
            "Status": BEEPO_STATUS_MAP.get(notify_type),
            "Click": self.click,
            "Group": self.group,
            "Topic": self.topic,
        }

        if not attach:
            return self._send(body, options)

        # Beepo takes one file per request, with the message in a header.  A
        # header can not hold line breaks, so such a message goes out first
        # as a card of its own.
        message = body.strip()
        sent = self.is_delivered("message")
        if not sent and ("\n" in message or "\r" in message):
            if not self._send(body, options):
                return False

            # Delivered; a retry can safely skip the message.
            self.mark_delivered("message")
            sent = True

        # The card that has the message is the one that makes a sound
        quiet = {**options, "Title": "", "Priority": BeepoPriority.LOW}

        has_error = False
        for no, attachment in enumerate(attach):
            if self.is_delivered(("attachment", no)):
                # Already sent by an earlier attempt
                continue

            # Perform some simple error checking
            if not attachment:
                # We could not access the attachment
                self.logger.error(
                    "Could not access attachment %s.",
                    attachment.url(privacy=True),
                )
                has_error = True
                continue

            self.logger.debug(
                "Preparing Beepo attachment %s", attachment.url(privacy=True)
            )

            headers = quiet if sent else {**options, "Message": message}
            if not self._send(None, headers, attachment):
                has_error = True
                continue

            if not sent:
                self.mark_delivered("message")
                sent = True

            # Delivered; a retry can safely skip this attachment.
            self.mark_delivered(("attachment", no))

        return not has_error

    def _send(
        self,
        body: Optional[str],
        options: dict[str, Optional[str]],
        attach: Optional[AttachBase] = None,
    ) -> bool:
        """Post a single card, either a message or a file."""

        if attach:
            options = {**options, "Filename": attach.name}

        # Header values are sent as UTF-8.  They can not hold line breaks and
        # Beepo reads an empty one as if it was not there.
        headers: dict[str, Any] = {
            name: " ".join(value.split()).encode("utf-8")
            for name, value in options.items()
            if value and value.strip()
        }
        headers.update(
            {
                "User-Agent": self.app_id,
                "Accept": "application/json",
                "Content-Type": (
                    "application/octet-stream"
                    if attach
                    else "text/plain; charset=utf-8"
                ),
            }
        )

        self.logger.debug(
            "Beepo POST URL: %s%s (cert_verify=%r)",
            self.notify_url,
            self.pprint(self.key, privacy=True),
            self.verify_certificate,
        )
        self.logger.debug("Beepo Options: %r", options)

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            if attach:
                with attach as fp:
                    r = self._post(fp, headers)

            else:
                self.logger.debug("Beepo Payload: %r", body)
                r = self._post(body.encode("utf-8"), headers)

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending Beepo notification."
            )
            # The key is part of the address, which the exception repeats
            self.logger.debug(
                "Socket Exception: %s",
                str(e).replace(self.key, self.pprint(self.key, privacy=True)),
            )
            return False

        except OSError as e:
            self.logger.warning(
                "An I/O error occurred while reading %s.", attach.name
            )
            self.logger.debug("I/O Exception: %s", str(e))
            return False

        if r.status_code not in (requests.codes.ok, requests.codes.accepted):
            # Every Beepo error is JSON shaped like {"error": "<sentence>"}
            try:
                error = loads(r.content)["error"]

            except (AttributeError, KeyError, TypeError, ValueError):
                error = "No details given."

            status_str = NotifyBeepo.http_response_code_lookup(r.status_code)

            self.logger.warning(
                "Failed to send Beepo notification: %s%serror=%s: %s",
                status_str,
                ", " if status_str else "",
                r.status_code,
                error,
            )

            # Sent when requests arrive too quickly or the monthly allowance
            # is used up
            retry_after = r.headers.get("Retry-After")
            if retry_after:
                self.logger.info(
                    "Beepo asked to retry after %s seconds.", retry_after
                )

            self.logger.debug(
                "Response Details:\r\n%r", (r.content or b"")[:2000]
            )
            return False

        self.logger.info("Sent Beepo notification.")
        return True

    def _post(self, data: Any, headers: dict[str, Any]) -> requests.Response:
        """Perform the request itself."""
        return requests.post(
            self.notify_url + self.key,
            data=data,
            headers=headers,
            verify=self.verify_certificate,
            timeout=self.request_timeout,
            allow_redirects=self.redirects,
        )

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another similar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.key)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params: dict[str, Any] = {"priority": self.priority}

        if self.click:
            params["click"] = self.click

        if self.group:
            params["group"] = self.group

        if self.topic:
            params["topic"] = self.topic

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        return "{schema}://{key}/?{params}".format(
            schema=self.secure_protocol,
            key=self.pprint(self.key, privacy, safe=""),
            params=NotifyBeepo.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early
            return results

        # Support ?key= so the key can be set in yaml
        if "key" in results["qsd"] and results["qsd"]["key"]:
            results["key"] = NotifyBeepo.unquote(results["qsd"]["key"])

        else:
            results["key"] = NotifyBeepo.unquote(results["host"])

        for option in ("priority", "click", "group", "topic"):
            if option in results["qsd"] and results["qsd"][option]:
                results[option] = NotifyBeepo.unquote(results["qsd"][option])

        return results

    @staticmethod
    def parse_native_url(url: str) -> Optional[dict[str, Any]]:
        """
        Support https://in.beepo.dev/h/{label}/{key}
        """

        result = re.match(
            r"^https://in\.beepo\.dev/h/([^/?#]+/)?"
            r"(?P<key>[a-z0-9_-]{16,64})/?"
            r"(?P<params>\?[^#]+)?(#.*)?$",
            url,
            re.I,
        )

        if result:
            return NotifyBeepo.parse_url(
                "{schema}://{key}/{params}".format(
                    schema=NotifyBeepo.secure_protocol,
                    key=result.group("key"),
                    params=result.group("params") or "",
                )
            )

        return None
