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


# To use this service you need an Unlimited Messaging account (the free plan
# is enough) with at least one linked account: a WhatsApp number, a mailbox
# or an Android phone. Create an API token in the dashboard:
#     https://app.unlimitedmessaging.app/api
#
# A phone number target goes out on WhatsApp or SMS (whichever account is
# linked, or the one given with ?account=), an email address goes out by
# email from the user's own mailbox.
#     https://docs.unlimitedmessaging.app

from __future__ import annotations

from json import dumps, loads
from typing import Any, Optional, Union

import requests

from ..attachment.base import AttachBase
from ..common import NotifyFormat, NotifyType, PersistentStoreMode
from ..conversion import convert_between
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import (
    is_email,
    is_phone_no,
    parse_list,
    validate_regex,
)
from .base import NotifyBase

# The API answers 403 with this code (in context.code) when the plan does
# not include a feature, such as sending files
UM_PLAN_REQUIRED = "PLAN_REQUIRED"

# The persistent store key that remembers the plan refused our files
UM_MEDIA_BLOCKED_KEY = "media_blocked"


class NotifyUnlimitedMessaging(NotifyBase):
    """A wrapper for Unlimited Messaging Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Unlimited Messaging"

    # The services URL
    service_url = "https://unlimitedmessaging.app"

    # All notification requests are secure
    secure_protocol = ("umsg", "unlimitedmessaging")

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/unlimitedmessaging/"

    # Unlimited Messaging uses the http protocol with JSON requests
    notify_url = "https://api.unlimitedmessaging.app/message"

    # Files are uploaded here first; each returns a link that a message
    # then lists in its attachments
    media_url = "https://api.unlimitedmessaging.app/media"

    # Files go out by WhatsApp (one per message) and by email
    attachment_support = True

    # Plain text by default; HTML is sent to email targets as is
    notify_format = (NotifyFormat.TEXT, NotifyFormat.HTML)

    # Remember between runs whether the plan allows files, when a storage
    # path is set, so a plan without them is not asked again every time
    storage_mode = PersistentStoreMode.AUTO

    # How long to trust a "no files on this plan" answer before trying
    # again, so a plan upgrade is picked up within a day
    media_blocked_expiry_sec = 60 * 60 * 24

    # WhatsApp sends from a linked device, and WhatsApp watches for bursts
    # from one; throttle a wee-bit
    request_rate_per_sec = 0.5

    # The maximum length of the body.  The API documents 1600 characters
    # for WhatsApp text, the tightest of its channels.
    body_maxlen = 1600

    # The title becomes the subject of an email; for a phone number it is
    # placed at the top of the message body.
    title_maxlen = 250

    # A phone number gets the title and body in one text, so the title
    # counts against body_maxlen
    overflow_amalgamate_title = True

    # Define object templates
    templates = (
        "{schema}://{token}/{targets}",
        "{schema}://{account}@{token}/{targets}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "token": {
                "name": _("Access Token"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[^\s/]{1,512}$", "i"),
            },
            "account": {
                "name": _("Source"),
                "type": "string",
            },
            "target_phone": {
                "name": _("Target Phone No"),
                "type": "string",
                "prefix": "+",
                "regex": (r"^[0-9\s)(+-]+$", "i"),
                "map_to": "targets",
            },
            "target_email": {
                "name": _("Target Email"),
                "type": "string",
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
            "account": {
                "alias_of": "account",
            },
        },
    )

    def __init__(
        self,
        token: Optional[str] = None,
        account: Optional[str] = None,
        targets: Optional[Union[str, list[str]]] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize Unlimited Messaging Object."""
        super().__init__(**kwargs)

        # The token is never echoed back, since even a mistyped one may
        # still be a real secret
        self.token = validate_regex(
            token, *self.template_tokens["token"]["regex"]
        )
        if not self.token:
            msg = "An invalid Unlimited Messaging token was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The linked account that sends (optional): without it the service
        # picks one for the channel
        self.account = account.strip() if isinstance(account, str) else None

        # Valid targets, as (kind, value) where kind is "phone" or "email"
        self.targets = []

        # Keep refused targets so url() can write them back
        self.invalid_targets = []

        for target in parse_list(targets, sort=False):
            result = is_email(target)
            if result:
                self.targets.append(("email", result["full_email"]))
                continue

            result = is_phone_no(target)
            if result:
                self.targets.append(("phone", result["full"]))
                continue

            self.invalid_targets.append(target)
            self.logger.warning(
                "Dropped invalid phone # or email (%s) specified.",
                target,
            )

        if not self.targets and not self.invalid_targets:
            msg = "No Unlimited Messaging targets were specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        return

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        attach: Optional[list[AttachBase]] = None,
        body_format: Optional[NotifyFormat] = None,
        **kwargs: Any,
    ) -> bool:
        """Perform Unlimited Messaging Notification."""

        if not self.targets:
            # We have nothing to notify
            self.logger.warning(
                "There are no Unlimited Messaging targets to notify"
            )
            return False

        # error tracking (used for function return)
        has_error = False

        # Work out the format this body is in for this send
        body_format = self.resolve_format(body_format)

        # Phone numbers always take plain text, so derive it from HTML
        text_body = (
            convert_between(NotifyFormat.HTML, NotifyFormat.TEXT, body)
            if body_format == NotifyFormat.HTML
            else body
        )

        # The number of files to send; WhatsApp takes one per message
        attach_count = len(attach) if attach and self.attachment_support else 0

        # Plan every message first, as (key, target, payload, files), so
        # files are only uploaded when a message still needs them.  The
        # files entry picks which of the uploaded files the message lists.
        messages = []

        # Pick the linked account that sends, when one was given
        sender = {"accountId": self.account} if self.account else {}

        for kind, target in self.targets:
            if kind == "email":
                # An email needs a subject, and carries every file
                payload = {
                    "recipient": target,
                    "subject": title if title else self.app_id,
                    **sender,
                }

                # The API refuses an empty text, as when only files are
                # sent.  HTML goes as is next to its plain text version.
                if text_body:
                    payload["text"] = text_body

                    if body_format == NotifyFormat.HTML:
                        payload["html"] = body

                messages.append((target, target, payload, slice(None)))
                continue

            # A phone number is sent in E.164 form, with the title placed
            # at the top of the text and the first file alongside it
            recipient = "+" + target
            payload = {"recipient": recipient, **sender}

            # The API refuses an empty text, as when only files are sent
            text = f"{title}\r\n{text_body}" if title else text_body
            if text:
                payload["text"] = text

            messages.append((target, target, payload, slice(0, 1)))

            # Every other file follows in a message of its own
            for index in range(1, attach_count):
                messages.append(
                    (
                        (target, index),
                        target,
                        {"recipient": recipient, **sender},
                        slice(index, index + 1),
                    )
                )

        # Skip a message that already went out so a retry does not
        # deliver it twice.
        messages = [m for m in messages if not self.is_delivered(m[0])]

        # The details of each uploaded file, ready to list in a message
        uploads = []
        if attach_count and messages:
            if self.store.get(UM_MEDIA_BLOCKED_KEY):
                # An earlier answer said the plan does not include files
                self.logger.warning(
                    "Unlimited Messaging files skipped; the plan does not"
                    " include them."
                )

            else:
                # Upload only the files a message still waiting to go out
                # lists, once for every message to share
                needed = sorted(
                    {i for m in messages for i in range(attach_count)[m[3]]}
                )
                uploads = self._upload(attach, needed)
                if uploads is None:
                    # A file could not be sent
                    return False

        # Targets whose earlier message failed.  Their later files wait for
        # a retry, so none arrives without its text or out of order.
        failed = set()

        for key, target, payload, which in messages:
            if target in failed:
                continue

            # The files this message lists, if any are left to send
            files = uploads[which]
            if files:
                # Send our message along with its files
                sent, blocked, _ = self._post(
                    self.notify_url,
                    payload=dict(payload, attachments=files),
                    name=f"notification to {target}",
                )

                if blocked:
                    # The plan refused the files; remember that, and send
                    # the text on its own instead of failing
                    self._media_blocked()
                    uploads = files = []

            if not files:
                if "text" not in payload:
                    # Only files were meant for this message and none are
                    # left.  A later file is simply dropped, but a target's
                    # first message carrying nothing means it got nothing.
                    if not isinstance(key, tuple):
                        self.logger.warning(
                            "Unlimited Messaging has nothing left to send"
                            " to %s.",
                            target,
                        )
                        has_error = True

                    continue

                # Send our message as text alone
                sent, _, _ = self._post(
                    self.notify_url,
                    payload=payload,
                    name=f"notification to {target}",
                )

            if not sent:
                # Mark our failure, and hold back this target's later files
                has_error = True
                failed.add(target)
                continue

            self.logger.info(
                "Sent Unlimited Messaging notification to %s.", target
            )

            # Delivered; a retry can safely skip this message.
            self.mark_delivered(key)

        return not has_error

    def _upload(
        self, attach: list[AttachBase], needed: list[int]
    ) -> Optional[list[Optional[dict[str, str]]]]:
        """Upload the files at ``needed`` positions, or None on a failure."""

        # Files that are not needed stay None so every position lines up
        uploads: list[Optional[dict[str, str]]] = [None] * len(attach)
        for index in needed:
            # The file at this position
            attachment = attach[index]

            # Verify the file can be read before trying to open it
            if not attachment:
                self.logger.warning(
                    "Could not access Unlimited Messaging attachment %s.",
                    attachment.url(privacy=True),
                )
                return None

            # Upload the file on its own
            sent, blocked, content = self._post(
                self.media_url,
                attachment=attachment,
                name=f"attachment {attachment.name}",
            )

            if blocked:
                # The plan does not include files.  Drop any uploaded
                # already too, so every message goes out as text only.
                self._media_blocked()
                return []

            if not sent:
                # The upload failed
                return None

            if not content.get("url"):
                # The upload gave us no link to list in the message
                self.logger.warning(
                    "Unlimited Messaging returned no link for attachment %s.",
                    attachment.name,
                )
                return None

            # Keep what a message needs to list this file
            uploads[index] = {
                "url": content["url"],
                "filename": content.get("filename")
                or attachment.name
                or "file.dat",
                "mimeType": content.get("mimeType") or attachment.mimetype,
            }

        return uploads

    def _media_blocked(self) -> None:
        """Remember that the plan refused our files."""

        # Tell the user why their files did not go out
        self.logger.warning(
            "The Unlimited Messaging plan does not include files; sending"
            " text only."
        )

        # Skip uploads for a while so each send does not ask again
        self.store.set(
            UM_MEDIA_BLOCKED_KEY,
            True,
            expires=self.media_blocked_expiry_sec,
        )

    def _post(
        self,
        url: str,
        payload: Optional[dict[str, Any]] = None,
        attachment: Optional[AttachBase] = None,
        name: str = "notification",
    ) -> tuple[bool, bool, dict[str, Any]]:
        """POST a message or a file; returns (sent, plan_refused, reply)."""

        # Prepare our headers.  X-UM-Language is the API's documented way
        # to name the calling code's language.  X-UM-Client names Apprise
        # for the service; it is not in the public docs, and both are
        # ignored when not recognised, so neither changes the response.
        headers = {
            "User-Agent": self.app_id,
            "Authorization": f"Bearer {self.token}",
            "X-UM-Client": "apprise",
            "X-UM-Language": "python",
        }

        # A message is sent as JSON; a file as multipart form data, where
        # requests sets the Content-Type (and its boundary) itself
        if attachment is None:
            headers["Content-Type"] = "application/json"

        # Some Debug Logging
        self.logger.debug(
            "Unlimited Messaging POST URL: %s (cert_verify=%s)",
            url,
            self.verify_certificate,
        )
        self.logger.debug("Unlimited Messaging Payload: %s", payload)

        # Always call throttle before any remote server i/o is made
        self.throttle()

        files = None
        try:
            if attachment is not None:
                # Open the file; an OSError is caught below
                files = {
                    "file": (
                        attachment.name or "file.dat",
                        attachment.open(),
                        attachment.mimetype,
                    ),
                }

            r = requests.post(
                url,
                data=None if payload is None else dumps(payload),
                headers=headers,
                files=files,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            try:
                content = loads(r.content)

            except (AttributeError, TypeError, ValueError):
                # The reply was not JSON
                content = None

            if not isinstance(content, dict):
                # A reply such as null or a list carries nothing we use
                content = {}

            if r.status_code not in (
                requests.codes.ok,
                requests.codes.created,
                requests.codes.accepted,
            ):
                # A 403 whose context.code is PLAN_REQUIRED means the plan
                # lacks a feature, which the caller handles on its own.
                # The code is matched exactly, never searched for in the
                # wording, so an unrelated 403 is never mistaken for it.
                context = content.get("context")
                blocked = (
                    r.status_code == requests.codes.forbidden
                    and isinstance(context, dict)
                    and context.get("code") == UM_PLAN_REQUIRED
                )

                if not blocked:
                    # We had a problem
                    status_str = NotifyBase.http_response_code_lookup(
                        r.status_code
                    )

                    self.logger.warning(
                        "Failed to send Unlimited Messaging %s: %s%serror=%s.",
                        name,
                        status_str,
                        ", " if status_str else "",
                        r.status_code,
                    )

                self.logger.debug("Response Details:\r\n%r", r.content[:2000])
                return (False, blocked, content)

            # We were successful
            return (True, False, content)

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending Unlimited Messaging %s.",
                name,
            )
            self.logger.debug("Socket Exception: %s", str(e))

        except OSError as e:
            self.logger.warning(
                "An I/O error occurred while reading %s.",
                attachment.name if attachment else "attachment",
            )
            self.logger.debug("I/O Exception: %s", str(e))

        finally:
            # Close the file whether we succeeded or failed
            if files:
                files["file"][1].close()

        return (False, False, {})

    @property
    def url_identifier(self) -> tuple[str, str, Optional[str]]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        # The sending account is part of the connection, like a source
        return (self.secure_protocol[0], self.token, self.account)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Prepare our parameters
        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        # Refused targets are written back after the valid ones so that
        # loading this URL again still has nobody to notify
        targets = [
            NotifyUnlimitedMessaging.quote(value, safe="+@")
            for _, value in self.targets
        ] + [
            NotifyUnlimitedMessaging.quote(value, safe="+@")
            for value in self.invalid_targets
        ]

        return "{schema}://{account}{token}/{targets}?{params}".format(
            schema=self.secure_protocol[0],
            account=(
                "{}@".format(
                    NotifyUnlimitedMessaging.quote(self.account, safe="")
                )
                if self.account
                else ""
            ),
            token=self.pprint(self.token, privacy, safe=""),
            targets="/".join(targets),
            params=NotifyUnlimitedMessaging.urlencode(params),
        )

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""

        # Always return at least 1 so the framework counts this instance
        return len(self.targets) if self.targets else 1

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""

        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # The token is the host
        results["token"] = NotifyUnlimitedMessaging.unquote(results["host"])

        # The optional account is the user
        if results.get("user"):
            results["account"] = NotifyUnlimitedMessaging.unquote(
                results["user"]
            )

        # Targets are the path
        results["targets"] = NotifyUnlimitedMessaging.split_path(
            results["fullpath"]
        )

        # Support the 'to' variable so that we can support targets this way too
        # The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyUnlimitedMessaging.parse_list(
                results["qsd"]["to"]
            )

        if "token" in results["qsd"] and len(results["qsd"]["token"]):
            results["token"] = NotifyUnlimitedMessaging.unquote(
                results["qsd"]["token"]
            )

        if "account" in results["qsd"] and len(results["qsd"]["account"]):
            results["account"] = NotifyUnlimitedMessaging.unquote(
                results["qsd"]["account"]
            )

        return results
