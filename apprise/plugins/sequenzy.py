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

from html import escape
from json import dumps, loads
import logging

import requests

from .. import exception
from ..common import NotifyFormat, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import formataddr, is_email, parse_emails, validate_regex
from ..utils.sanitize import sanitize_payload
from .base import NotifyBase

SEQUENZY_HTTP_ERROR_MAP = {
    200: "Successful request.",
    400: "Check that the parameters were correct.",
    401: "The API key used was missing or invalid.",
    403: "The API key lacks permission for this action.",
    404: "The resource was not found.",
    422: "The request payload failed validation.",
    429: "The rate limit was exceeded.",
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

    # Allow 300 requests per minute.
    # 60/300 = 0.2
    request_rate_per_sec = 0.2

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
                "regex": (r"^[A-Z0-9._-]+$", "i"),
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
                "name": _("Targets"),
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
                "type": "string",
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
        apikey,
        from_addr,
        targets=None,
        cc=None,
        bcc=None,
        reply_to=None,
        **kwargs,
    ):
        """Initialize Notify Sequenzy Object."""
        super().__init__(**kwargs)

        # API Key (associated with workspace)
        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            msg = f"An invalid Sequenzy API Key ({apikey}) was specified."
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

        # Sequenzy accepts a single Reply-To address
        self.reply_to = None

        # For tracking our email -> name lookups
        self.names = {}

        result = is_email(from_addr)
        if not result:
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
                self.names[result["full_email"]] = (
                    result["name"] if result["name"] else False
                )
                continue

            self.logger.warning(
                f"Dropped invalid Carbon Copy email ({recipient}) specified.",
            )

        # Validate recipients (bcc:) and drop bad ones
        for recipient in parse_emails(bcc):
            result = is_email(recipient)
            if result:
                self.bcc.add(result["full_email"])
                continue

            self.logger.warning(
                "Dropped invalid Blind Carbon Copy email "
                f"({recipient}) specified.",
            )

        # Validate reply-to (single address supported by Sequenzy API)
        for recipient in parse_emails(reply_to):
            result = is_email(recipient)
            if result:
                if self.reply_to is None:
                    self.reply_to = result["full_email"]
                    self.names[result["full_email"]] = (
                        result["name"] if result["name"] else False
                    )
                else:
                    self.logger.warning(
                        "Sequenzy supports one Reply-To address; "
                        f"ignoring extra address ({recipient})."
                    )
                continue

            self.logger.warning(
                f"Dropped invalid Reply To email ({recipient}) specified."
            )

    @property
    def url_identifier(self):
        """Returns all of the identifiers that make this URL unique from
        another similar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.apikey, self.from_addr)

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified arguments."""

        # Our URL parameters
        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        if self.cc:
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
            params["bcc"] = ",".join(self.bcc)

        if self.reply_to:
            params["reply"] = formataddr(
                (self.names.get(self.reply_to, False), self.reply_to),
                charset="utf-8",
            )

        # Whether to display target emails in the URL path
        has_targets = self.invalid_targets or not (
            len(self.targets) == 1 and self.targets[0] == self.from_addr[1]
        )

        if self.from_addr[0] and self.from_addr[0] != self.app_id:
            params["name"] = self.from_addr[0]

        return "{schema}://{apikey}:{from_addr}/{targets}?{params}".format(
            schema=self.secure_protocol,
            apikey=self.pprint(self.apikey, privacy, safe=""),
            from_addr=self.from_addr[1],
            targets=(
                ""
                if not has_targets
                else "/".join(
                    [NotifySequenzy.quote(x, safe="@") for x in self.targets]
                    + [
                        NotifySequenzy.quote(x, safe="")
                        for x in self.invalid_targets
                    ]
                )
            ),
            params=NotifySequenzy.urlencode(params),
        )

    def __len__(self):
        """Returns the number of targets associated with this notification."""
        targets = len(self.targets)
        return targets if targets > 0 else 1

    def send(
        self,
        body,
        title="",
        notify_type=NotifyType.INFO,
        attach=None,
        **kwargs,
    ):
        """Perform Sequenzy Notification."""

        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.apikey}",
        }

        has_error = False

        html_body = (
            f"<pre>{escape(body)}</pre>"
            if self.notify_format == NotifyFormat.TEXT
            else body
        )

        payload_ = {
            "from": formataddr(self.from_addr, charset="utf-8"),
            "subject": title if title else self.default_empty_subject,
            "body": html_body,
        }

        if attach and self.attachment_support:
            attachments = []

            for no, attachment in enumerate(attach, start=1):
                if not attachment:
                    self.logger.error(
                        "Could not access Sequenzy attachment"
                        f" {attachment.url(privacy=True)}."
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
                    self.logger.error(
                        "Could not access Sequenzy attachment"
                        f" {attachment.url(privacy=True)}."
                    )
                    return False

                self.logger.debug(
                    "Appending Sequenzy attachment"
                    f" {attachment.url(privacy=True)}"
                )

            payload_["attachments"] = attachments

        targets = list(self.targets)
        while len(targets) > 0:
            target = targets.pop(0)

            # Skip a target that already accepted this message so
            # a retry does not deliver it twice.
            if self.is_delivered(target):
                continue

            payload = payload_.copy()

            cc = self.cc - self.bcc - {target}
            bcc = self.bcc - {target}

            cc_list = [
                formataddr(
                    (self.names.get(addr, False), addr), charset="utf-8"
                )
                for addr in cc
            ]

            payload["to"] = target

            if cc_list:
                payload["cc"] = cc_list

            if bcc:
                payload["bcc"] = list(bcc)

            if self.reply_to and self.reply_to != target:
                payload["replyTo"] = formataddr(
                    (self.names.get(self.reply_to, False), self.reply_to),
                    charset="utf-8",
                )

            if self.logger.isEnabledFor(logging.DEBUG):
                self.logger.debug(
                    "Sequenzy POST URL:"
                    f" {self.notify_url} "
                    f"(cert_verify={self.verify_certificate!r})"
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
                    status_str = NotifySequenzy.http_response_code_lookup(
                        r.status_code, SEQUENZY_HTTP_ERROR_MAP
                    )

                    self.logger.warning(
                        "Failed to send Sequenzy notification to {}: "
                        "{}{}error={}.".format(
                            target,
                            status_str,
                            ", " if status_str else "",
                            r.status_code,
                        )
                    )

                    self.logger.debug(
                        "Response Details:\r\n%r", (r.content or b"")[:2000]
                    )

                    has_error = True
                    continue

                if isinstance(r.content, (bytes, bytearray)) and r.content:
                    try:
                        response = loads(r.content.decode("utf-8"))
                    except (UnicodeDecodeError, ValueError):
                        response = None

                    if (
                        isinstance(response, dict)
                        and response.get("success") is False
                    ):
                        self.logger.warning(
                            "Sequenzy rejected notification to %s: %s",
                            target,
                            response.get("error", "unknown error"),
                        )
                        has_error = True
                        continue

                self.logger.info(f"Sent Sequenzy notification to {target}.")

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending Sequenzy "
                    f"notification to {target}."
                )
                self.logger.debug(f"Socket Exception: {e!s}")

                has_error = True
                continue

            # Delivered; a retry can safely skip this target.
            self.mark_delivered(target)

        return not has_error

    @staticmethod
    def parse_url(url):
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""

        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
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
