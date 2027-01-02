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

# MailKite is an email platform with one send API for transactional mail,
# replies, broadcasts and inbound parsing.
#
# Setup steps:
#  1. Sign in at https://mailkite.dev and create an API key (mk_live_...).
#  2. Verify the domain you will send from (SPF + DKIM in DNS).
#  3. Build your Apprise URL using the syntax below.
#
# Apprise URL format:
#   mailkite://{apikey}:{from_addr}
#   mailkite://{apikey}:{from_addr}/{targets}
#
# which looks like:
#   mailkite://mk_live_abc123:user@example.com
#   mailkite://mk_live_abc123:user@example.com/to@example.com
#   mailkite://mk_live_abc123:user@example.com/one@example.com/two@example.com
#
# Optional query-string parameters:
#   ?from=user@example.com      sender address (lets you use ?apikey= too)
#   ?apikey=mk_live_abc123      API key
#   ?name=Display Name          sender display name
#   ?to=extra@example.com       additional recipients
#   ?cc=cc@example.com          Carbon Copy recipients
#   ?bcc=bcc@example.com        Blind Carbon Copy recipients
#   ?reply=reply@example.com    Reply-To address
#   ?format=text                send the body as plain text (default html)
#
# API Reference:
#   https://mailkite.dev/docs

from json import dumps
import logging

import requests

from .. import exception
from ..common import NotifyFormat, NotifyType
from ..conversion import convert_between
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import (
    format_email,
    format_emails,
    formataddr,
    is_email,
    parse_emails,
    parse_sender,
    rename_sender,
    validate_regex,
)
from ..utils.sanitize import sanitize_payload
from .base import NotifyBase

MAILKITE_HTTP_ERROR_MAP = {
    200: "Successful request.",
    202: "Accepted.",
    400: "Bad request - check that the parameters were correct.",
    401: "The API key used was missing or invalid.",
    402: "Payment required - plan limit or billing issue.",
    403: "Forbidden - the From domain is not verified or recipient blocked.",
    409: "Conflict.",
    429: "The rate limit or plan quota was exceeded.",
    502: "The upstream mail provider failed to send the message.",
}


class NotifyMailKite(NotifyBase):
    """A wrapper for Notify MailKite Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "MailKite"

    # The services URL
    service_url = "https://mailkite.dev"

    # The default secure protocol
    secure_protocol = "mailkite"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/mailkite/"

    # The MailKite Email API endpoint
    notify_url = "https://api.mailkite.dev/v1/send"

    # MailKite accepts either HTML or plain text as the message body
    notify_format = (NotifyFormat.HTML, NotifyFormat.TEXT)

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

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[A-Za-z0-9._-]+$", "i"),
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
        """Initialize Notify MailKite Object."""
        super().__init__(**kwargs)

        # API Key (associated with account)
        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            msg = "An invalid MailKite API Key was specified."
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

        # For tracking our email -> name lookups
        self.names = {}

        # The sender is one address, which may have a name
        sender = parse_sender(from_addr)
        if not (sender and sender[1]):
            # Invalid from
            msg = "Invalid MailKite From email specified: {!r}".format(
                from_addr
            )
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # initialize our from address
        self.from_addr = sender

        # Update our Name if specified
        self.names[self.from_addr[1]] = self.from_addr[0] or False

        # Acquire our targets
        recipients = parse_emails(targets, unique=True)
        if recipients:
            # Validate recipients (to:) and drop bad ones:
            for recipient in recipients:
                result = is_email(recipient)
                if result:
                    self.targets.append(result["full_email"])
                    continue

                self.logger.warning(
                    "Dropped invalid email (%r) specified.",
                    recipient,
                )
                self.invalid_targets.append(recipient)

        else:
            # Use the sender as the default recipient
            self.targets.append(self.from_addr[1])

        # Validate recipients (cc:) and drop bad ones:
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
                "Dropped invalid Carbon Copy email (%r) specified.",
                recipient,
            )

        # Validate recipients (bcc:) and drop bad ones:
        for recipient in parse_emails(bcc):
            result = is_email(recipient)
            if result:
                self.bcc.add(result["full_email"])
                continue

            self.logger.warning(
                "Dropped invalid Blind Carbon Copy email (%r) specified.",
                recipient,
            )

        # MailKite accepts a single Reply-To address (which may have a name)
        self.reply_to = None
        if reply_to:
            reply = parse_sender(reply_to)
            if not (reply and reply[1]):
                msg = (
                    "An invalid MailKite Reply To"
                    f" ({reply_to!r}) was specified."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            self.reply_to = reply

        return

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
        params = {}

        if self.cc:
            # Handle our Carbon Copy Addresses
            params["cc"] = format_emails(self.cc, self.names)

        if self.bcc:
            # Handle our Blind Carbon Copy Addresses
            params["bcc"] = ",".join(sorted(self.bcc))

        if self.reply_to:
            # Handle our Reply-To Address
            params["reply"] = format_email(
                self.reply_to[1], self.reply_to[0] or None
            )

        # a simple boolean check as to whether we display our target emails
        # or not
        has_targets = self.invalid_targets or not (
            len(self.targets) == 1 and self.targets[0] == self.from_addr[1]
        )

        if self.from_addr[0] and self.from_addr[0] != self.app_id:
            # A custom name was provided
            params["name"] = self.from_addr[0]

        # What is ahead of our sender's @ is read back as a password
        sender, _, domain = self.from_addr[1].rpartition("@")

        # Return our constructed URL
        return self.construct_url(
            user=self.pprint(self.apikey, privacy, quote=False),
            # Our sender is not a secret
            password=sender,
            password_privacy=None,
            host=domain,
            targets=(
                # Recipients that were dropped are written back too, so
                # the URL still reads as having recipients rather than
                # falling back to the sender's own address
                [*self.targets, *self.invalid_targets] if has_targets else None
            ),
            params=params,
            privacy=privacy,
        )

    def __len__(self):
        """Returns the number of targets associated with this notification."""
        # Always at least one, so a loaded plugin never reads as empty
        targets = len(self.targets)
        return targets if targets > 0 else 1

    def send(
        self,
        body,
        title="",
        notify_type=NotifyType.INFO,
        attach=None,
        body_format=None,
        **kwargs,
    ):
        """Perform MailKite Notification."""

        if not self.targets:
            # Nothing to send to
            self.logger.warning(
                "There are no MailKite email recipients to notify"
            )
            return False

        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"Bearer {self.apikey}",
        }

        # error tracking (used for function return)
        has_error = False

        # Prepare our from_name; use our application name if none was given
        from_name = self.from_addr[0] if self.from_addr[0] else self.app_id

        # Resolve the requested delivery representation for this send
        use_html = self.resolve_format(body_format) == NotifyFormat.HTML

        payload_ = {
            "from": formataddr(
                (from_name, self.from_addr[1]), charset="utf-8"
            ),
            # A subject is a requirement, so if none is specified we set a
            # default with at least 1 character
            "subject": title if title else self.default_empty_subject,
        }

        # MailKite accepts either html or text, and we send the alternative
        # too so every mail client has a fallback
        if use_html:
            payload_["html"] = body
            payload_["text"] = convert_between(
                NotifyFormat.HTML, NotifyFormat.TEXT, body
            )

        else:
            payload_["text"] = body
            payload_["html"] = convert_between(
                NotifyFormat.TEXT, NotifyFormat.HTML, body
            )

        if self.reply_to:
            # Set the Reply-To address
            payload_["replyTo"] = formataddr(
                (self.reply_to[0], self.reply_to[1]), charset="utf-8"
            )

        if attach and self.attachment_support:
            attachments = []

            # Send our attachments
            for no, attachment in enumerate(attach, start=1):
                # Perform some simple error checking
                if not attachment:
                    # We could not access the attachment
                    self.logger.error(
                        "Could not access MailKite attachment"
                        f" {attachment.url(privacy=True)}."
                    )
                    return False

                try:
                    entry = {
                        "content": attachment.base64(),
                        "filename": (
                            attachment.name
                            if attachment.name
                            else f"file{no:03}.dat"
                        ),
                    }
                    if attachment.mimetype:
                        entry["contentType"] = attachment.mimetype
                    attachments.append(entry)

                except exception.AppriseException:
                    # We could not access the attachment
                    self.logger.error(
                        "Could not access MailKite attachment"
                        f" {attachment.url(privacy=True)}."
                    )
                    return False

                self.logger.debug(
                    "Appending MailKite attachment"
                    f" {attachment.url(privacy=True)}"
                )

            # Append our attachments to the payload
            payload_.update(
                {
                    "attachments": attachments,
                }
            )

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

            # Format our cc addresses to support the Name field
            cc = [
                formataddr(
                    (self.names.get(addr, False), addr), charset="utf-8"
                )
                for addr in cc
            ]

            # Set our target
            payload["to"] = target

            if cc:
                payload["cc"] = cc

            if bcc:
                payload["bcc"] = sorted(bcc)

            # Some Debug Logging
            if self.logger.isEnabledFor(logging.DEBUG):
                # Due to attachments; output can be quite heavy and io
                # intensive.
                # To accommodate this, we only show our debug payload
                # information if required.
                self.logger.debug(
                    "MailKite POST URL:"
                    f" {self.notify_url} "
                    f"(cert_verify={self.verify_certificate!r})"
                )
                self.logger.debug(
                    "MailKite Payload: %s", sanitize_payload(payload)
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
                    status_str = NotifyMailKite.http_response_code_lookup(
                        r.status_code, MAILKITE_HTTP_ERROR_MAP
                    )

                    self.logger.warning(
                        "Failed to send MailKite notification to {}: "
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

                    # Mark our failure
                    has_error = True
                    continue

                else:
                    self.logger.info(
                        f"Sent MailKite notification to {target}."
                    )

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending MailKite "
                    f"notification to {target}."
                )
                self.logger.debug(f"Socket Exception: {e!s}")

                # Mark our failure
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
            # We're done early as we couldn't load the results
            return results

        # Our URL looks like this:
        #    {schema}://{apikey}:{from_addr}/{targets}
        #
        # which actually equates to:
        #    {schema}://{user}:{password}@{host}/{email1}/{email2}/etc..
        #                 ^       ^         ^
        #                 |       |         |
        #              apikey     -from addr-

        # Prepare our API Key
        if "apikey" in results["qsd"] and len(results["qsd"]["apikey"]):
            results["apikey"] = results["qsd"]["apikey"]

        else:
            results["apikey"] = results["user"]

        # Our Targets
        results["targets"] = []

        # Attempt to detect 'from' email address
        if "from" in results["qsd"] and len(results["qsd"]["from"]):
            results["from_addr"] = results["qsd"]["from"]

            if results.get("host"):
                results["targets"].append(results["host"])

        else:
            # Prepare our From Email Address
            results["from_addr"] = "{}@{}".format(
                results["password"] or results["user"] or "",
                results["host"],
            )

        if "name" in results["qsd"] and len(results["qsd"]["name"]):
            results["from_addr"] = rename_sender(
                results["from_addr"],
                results["qsd"]["name"],
            )

        # Acquire our targets
        results["targets"].extend(
            NotifyMailKite.split_path(results["fullpath"])
        )

        # The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += parse_emails(
                results["qsd"]["to"], unique=True
            )

        # Handle Carbon Copy Addresses
        if "cc" in results["qsd"] and len(results["qsd"]["cc"]):
            results["cc"] = results["qsd"]["cc"]

        # Handle Blind Carbon Copy Addresses
        if "bcc" in results["qsd"] and len(results["qsd"]["bcc"]):
            results["bcc"] = results["qsd"]["bcc"]

        # Handle Reply To Address
        if "reply" in results["qsd"] and len(results["qsd"]["reply"]):
            results["reply_to"] = results["qsd"]["reply"]

        return results
