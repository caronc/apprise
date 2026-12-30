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

# You will need an API Key for this plugin to work.
# From Settings -> API Keys in your Sequenzy dashboard, create an API key
# with transactional send permission.
#
# The schema to use the plugin looks like this:
#    {schema}://{apikey}:{from_addr}
#    {schema}://{apikey}:{from_addr}/{targets}
#
# Your {from_addr} must belong to a verified sending domain in Sequenzy.
#
# API Reference:
#  - https://docs.sequenzy.com/api-reference/transactional/send

from __future__ import annotations

from html import escape
from json import dumps
import logging
from typing import Any, Optional, Union

import requests

from .. import exception
from ..attachment.base import AttachBase
from ..common import NotifyFormat, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.json import requests_json_payload
from ..utils.parse import formataddr, is_email, parse_emails, validate_regex
from ..utils.sanitize import sanitize_payload
from .base import NotifyBase

# Extend HTTP Error Messages
# Based on: https://docs.sequenzy.com/api-reference/transactional/send
SEQUENZY_HTTP_ERROR_MAP = {
    200: "Successful request.",
    400: "Check that the parameters were correct.",
    401: "The API key used was missing or invalid.",
    403: "The API key lacks permission for this action.",
    404: "The resource was not found.",
    409: "The idempotency key was already used.",
    413: "The request (or its attachments) was too large.",
    422: "The request payload failed validation.",
    429: "The rate limit was exceeded.",
    503: "Sequenzy could not queue the email, try again later.",
}


class NotifySequenzy(NotifyBase):
    """A wrapper for Sequenzy Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Sequenzy"

    # The services URL
    service_url = "https://sequenzy.com"

    # The default secure protocol
    secure_protocol = "sequenzy"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/sequenzy/"

    # Default to HTML
    notify_format = NotifyFormat.HTML

    # The default Email API URL to use
    notify_url = "https://api.sequenzy.com/api/v1/transactional/send"

    # Support attachments
    attachment_support = True

    # Sends are limited to 5,000 requests a minute per API key.
    # 60/5000 = 0.012
    request_rate_per_sec = 0.012

    # The default subject to use if one isn't specified.
    default_empty_subject = "<no subject>"

    # Define object templates
    templates = (
        "{schema}://{apikey}:{from_addr}",
        "{schema}://{apikey}:{from_addr}/{targets}",
    )

    # Define our template arguments
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[A-Z0-9._-]{1,255}$", "i"),
            },
            "from_addr": {
                "name": _("Source Email"),
                "type": "email",
                "required": True,
            },
            "target_email": {
                "name": _("Target Email"),
                "type": "email",
                "map_to": "targets",
            },
            "targets": {
                "name": _("Target Emails"),
                "type": "list:string",
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "from": {
                "name": _("From Address"),
                "type": "string",
                "map_to": "from_addr",
            },
            "name": {
                "name": _("From Name"),
                "type": "string",
                "map_to": "from_addr",
            },
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "map_to": "apikey",
            },
            "reply": {
                "name": _("Reply To"),
                "type": "list:string",
                "map_to": "reply_to",
            },
            "to": {
                "alias_of": "targets",
            },
            "cc": {
                "name": _("Carbon Copy"),
                "type": "list:string",
            },
            "bcc": {
                "name": _("Blind Carbon Copy"),
                "type": "list:string",
            },
        },
    )

    def __init__(
        self,
        apikey: Optional[str],
        from_addr: Optional[str],
        targets: Optional[Union[str, list[str]]] = None,
        cc: Optional[Union[str, list[str]]] = None,
        bcc: Optional[Union[str, list[str]]] = None,
        reply_to: Optional[Union[str, list[str]]] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize Notify Sequenzy Object."""
        super().__init__(**kwargs)

        # API Key (associated with workspace).  The key itself is never
        # logged, since a real key with a typo in it is still a secret.
        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            msg = "An invalid Sequenzy API Key was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Acquire Targets (To Emails)
        self.targets = []

        # Recipients that are not valid email addresses, kept for url()
        self.invalid_targets = []

        # Acquire Carbon Copies
        self.cc = set()

        # Acquire Blind Carbon Copies
        self.bcc = set()

        # Acquire Reply To
        self.reply_to = set()

        # For tracking our email -> name lookups
        self.names = {}

        result = is_email(from_addr)
        if not result:
            # Invalid from
            msg = f"Invalid ~From~ email specified: {from_addr}"
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Initialize our from address
        self.from_addr = (
            result["name"] if result["name"] is not None else False,
            result["full_email"],
        )

        # Update our Name if specified
        self.names[self.from_addr[1]] = (
            result["name"] if result["name"] else False
        )

        # Acquire our targets
        targets = parse_emails(targets)
        if targets:
            # Validate recipients (to:) and drop bad ones
            for recipient in targets:
                result = is_email(recipient)
                if result:
                    self.targets.append(result["full_email"])
                    continue

                self.logger.warning(
                    "Dropped invalid email (%s) specified.", recipient
                )
                self.invalid_targets.append(recipient)

        else:
            # If our target email list is empty, notify ourselves
            self.targets.append(self.from_addr[1])

        # Validate recipients (cc:) and drop bad ones
        for recipient in parse_emails(cc):
            result = is_email(recipient)
            if result:
                self.cc.add(result["full_email"])

                # Index our name (if one exists)
                self.names[result["full_email"]] = (
                    result["name"] if result["name"] else False
                )
                continue

            self.logger.warning(
                "Dropped invalid Carbon Copy email (%s) specified.",
                recipient,
            )

        # Validate recipients (bcc:) and drop bad ones
        for recipient in parse_emails(bcc):
            result = is_email(recipient)
            if result:
                self.bcc.add(result["full_email"])
                continue

            self.logger.warning(
                "Dropped invalid Blind Carbon Copy email (%s) specified.",
                recipient,
            )

        # Validate recipients (reply-to:) and drop bad ones
        for recipient in parse_emails(reply_to):
            result = is_email(recipient)
            if result:
                self.reply_to.add(result["full_email"])

                # Index our name (if one exists)
                self.names[result["full_email"]] = (
                    result["name"] if result["name"] else False
                )
                continue

            self.logger.warning(
                "Dropped invalid Reply To email (%s) specified.", recipient
            )

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another similar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.apikey, self.from_addr)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Our URL parameters
        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        if self.cc:
            # Handle our Carbon Copy Addresses
            params["cc"] = ",".join(
                [
                    formataddr(
                        (self.names.get(e, False), e),
                        charset="utf-8",
                    )
                    for e in self.cc
                ]
            )

        if self.bcc:
            # Handle our Blind Carbon Copy Addresses
            params["bcc"] = ",".join(self.bcc)

        if self.reply_to:
            # Handle our Reply-To Addresses
            params["reply"] = ",".join(
                [
                    formataddr(
                        (self.names.get(e, False), e),
                        charset="utf-8",
                    )
                    for e in self.reply_to
                ]
            )

        # Whether to display target emails in the URL path
        has_targets = self.invalid_targets or not (
            len(self.targets) == 1 and self.targets[0] == self.from_addr[1]
        )

        if self.from_addr[0] and self.from_addr[0] != self.app_id:
            # A custom name was provided
            params["name"] = self.from_addr[0]

        return "{schema}://{apikey}:{from_addr}/{targets}?{params}".format(
            schema=self.secure_protocol,
            apikey=self.pprint(self.apikey, privacy, safe=""),
            # never encode email since it plays a huge role in our hostname
            from_addr=self.from_addr[1],
            targets=(
                ""
                if not has_targets
                else "/".join(
                    [NotifySequenzy.quote(x, safe="@") for x in self.targets]
                    # Recipients that were dropped are written back too, so
                    # the URL still reads as having recipients rather than
                    # falling back to the sender's own address
                    + [
                        NotifySequenzy.quote(x, safe="")
                        for x in self.invalid_targets
                    ]
                )
            ),
            params=NotifySequenzy.urlencode(params),
        )

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""
        # Always at least one, so a loaded plugin never reads as empty
        targets = len(self.targets)
        return targets if targets > 0 else 1

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        attach: Optional[list[AttachBase]] = None,
        **kwargs: Any,
    ) -> bool:
        """Perform Sequenzy Notification."""

        if not self.targets:
            # Every recipient given was refused, so there is nobody to
            # send to (the sender is only used when none were given)
            self.logger.warning(
                "There are no valid Sequenzy recipients to notify."
            )
            return False

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.apikey}",
        }

        # error tracking (used for function return)
        has_error = False

        # Sequenzy only accepts an HTML body, so plain text is escaped and
        # kept preformatted to hold its spacing and line breaks
        html_body = (
            f"<pre>{escape(body)}</pre>"
            if self.notify_format == NotifyFormat.TEXT
            else body
        )

        # Prepare our from_name; use our application name if none was given
        from_name = self.from_addr[0] if self.from_addr[0] else self.app_id

        payload_ = {
            "from": formataddr(
                (from_name, self.from_addr[1]), charset="utf-8"
            ),
            # A subject is a requirement, so if none is specified we must
            # set a default with at least 1 character or Sequenzy will deny
            # our request
            "subject": title if title else self.default_empty_subject,
            "body": html_body,
        }

        if attach and self.attachment_support:
            attachments = []

            # Send our attachments
            for no, attachment in enumerate(attach, start=1):
                # Perform some simple error checking
                if not attachment:
                    # We could not access the attachment
                    self.logger.error(
                        "Could not access Sequenzy attachment %s.",
                        attachment.url(privacy=True),
                    )
                    return False

                try:
                    attachments.append(
                        {
                            "content": attachment.base64(),
                            "filename": (
                                attachment.name
                                if attachment.name
                                else f"file{no:03}.dat"
                            ),
                            "contentType": attachment.mimetype,
                        }
                    )

                except exception.AppriseException:
                    # We could not access the attachment
                    self.logger.error(
                        "Could not access Sequenzy attachment %s.",
                        attachment.url(privacy=True),
                    )
                    return False

                self.logger.debug(
                    "Appending Sequenzy attachment %s",
                    attachment.url(privacy=True),
                )

            # Append our attachments to the payload
            payload_["attachments"] = attachments

        targets = list(self.targets)
        while len(targets) > 0:
            target = targets.pop(0)

            # Skip a target that already accepted this message so
            # a retry does not deliver it twice.
            if self.is_delivered(target):
                continue

            # Create a copy of our template
            payload = payload_.copy()

            # unique cc/bcc list management
            cc = self.cc - self.bcc - {target}
            bcc = self.bcc - {target}

            # handle our reply to
            reply_to = self.reply_to - {target}

            # Format our cc addresses to support the Name field
            cc_list = [
                formataddr(
                    (self.names.get(addr, False), addr), charset="utf-8"
                )
                for addr in cc
            ]

            # Format our reply-to addresses to support the Name field
            reply_list = [
                formataddr(
                    (self.names.get(addr, False), addr), charset="utf-8"
                )
                for addr in reply_to
            ]

            # Set our target
            payload["to"] = target

            if cc_list:
                payload["cc"] = cc_list

            if bcc:
                payload["bcc"] = list(bcc)

            if reply_list:
                payload["replyTo"] = reply_list

            # Some Debug Logging
            if self.logger.isEnabledFor(logging.DEBUG):
                # Due to attachments; output can be quite heavy and io
                # intensive, so the payload is only built when needed
                self.logger.debug(
                    "Sequenzy POST URL: %s (cert_verify=%r)",
                    self.notify_url,
                    self.verify_certificate,
                )
                self.logger.debug(
                    "Sequenzy Payload: %s", sanitize_payload(payload)
                )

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
                if r.status_code not in (
                    requests.codes.ok,
                    requests.codes.accepted,
                ):
                    # We had a problem
                    status_str = NotifySequenzy.http_response_code_lookup(
                        r.status_code, SEQUENZY_HTTP_ERROR_MAP
                    )

                    self.logger.warning(
                        "Failed to send Sequenzy notification to %s: "
                        "%s%serror=%d.",
                        target,
                        status_str,
                        ", " if status_str else "",
                        r.status_code,
                    )

                    self.logger.debug("Response Details:\r\n%r", r.content)

                    # Mark our failure
                    has_error = True
                    continue

                # Extract JSON Payload
                response = requests_json_payload(r)

                # Sequenzy reports the outcome in a "success" field
                #
                # An unreadable body still came with a success code
                if response.get("success") is False:
                    self.logger.warning(
                        "Sequenzy rejected notification to %s: %s",
                        target,
                        response.get("error", "unknown error"),
                    )

                    # Mark our failure
                    has_error = True
                    continue

                self.logger.info("Sent Sequenzy notification to %s.", target)

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending Sequenzy "
                    "notification to %s.",
                    target,
                )
                self.logger.debug("Socket Exception: %s", str(e))

                # Mark our failure
                has_error = True
                continue

            # Delivered; a retry can safely skip this target.
            self.mark_delivered(target)

        return not has_error

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""

        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Our URL looks like this:
        #    {schema}://{apikey}:{from_addr}/{targets}
        #
        # which equates to:
        #    {schema}://{user}:{password}@{host}/{email1}/{email2}/etc..
        #                 ^       ^         ^
        #                 |       |         |
        #              apikey     -from addr-

        if "apikey" in results["qsd"] and len(results["qsd"]["apikey"]):
            results["apikey"] = NotifySequenzy.unquote(
                results["qsd"]["apikey"]
            )
        else:
            results["apikey"] = NotifySequenzy.unquote(results["user"])

        results["targets"] = []

        if "from" in results["qsd"] and len(results["qsd"]["from"]):
            results["from_addr"] = NotifySequenzy.unquote(
                results["qsd"]["from"]
            )

            if results.get("host"):
                results["targets"].append(
                    NotifySequenzy.unquote(results["host"])
                )

        else:
            results["from_addr"] = "{}@{}".format(
                NotifySequenzy.unquote(
                    results["password"]
                    if results["password"]
                    else results["user"]
                ),
                NotifySequenzy.unquote(results["host"]),
            )

        if "name" in results["qsd"] and len(results["qsd"]["name"]):
            results["from_addr"] = formataddr(
                (
                    NotifySequenzy.unquote(results["qsd"]["name"]),
                    results["from_addr"],
                ),
                charset="utf-8",
            )

        results["targets"].extend(
            NotifySequenzy.split_path(results["fullpath"])
        )

        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifySequenzy.parse_list(
                results["qsd"]["to"]
            )

        if "cc" in results["qsd"] and len(results["qsd"]["cc"]):
            results["cc"] = results["qsd"]["cc"]

        if "bcc" in results["qsd"] and len(results["qsd"]["bcc"]):
            results["bcc"] = results["qsd"]["bcc"]

        if "reply" in results["qsd"] and len(results["qsd"]["reply"]):
            results["reply_to"] = results["qsd"]["reply"]

        return results
