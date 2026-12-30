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
# From the Settings -> API Keys you can click "Create API Key" if you don't
# have one already. The key must have at least the "Mail Send" permission
# to work.
#
# The schema to use the plugin looks like this:
#    {schema}://{apikey}:{from_email}
#
# Your {from_email} must be comprissed of your Sendgrid Authenticated
# Domain. The same domain must have 'Link Branding' turned on as well or it
# will not work. This can be seen from Settings -> Sender Authentication.

# If you're (SendGrid) verified domain is example.com, then your schema may
# look something like this:

# Simple API Reference:
#  - https://sendgrid.com/docs/API_Reference/Web_API_v3/index.html
#  - https://sendgrid.com/docs/ui/sending-email/\
#       how-to-send-an-email-with-dynamic-transactional-templates/

from json import dumps
import logging

import requests

from .. import exception
from ..common import NotifyFormat, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import is_email, parse_emails, parse_sender, validate_regex
from ..utils.sanitize import sanitize_payload
from .base import NotifyBase

# Extend HTTP Error Messages
SENDGRID_HTTP_ERROR_MAP = {
    401: "Unauthorized - You do not have authorization to make the request.",
    413: (
        "Payload To Large - The JSON payload you have included in your "
        "request is too large."
    ),
    429: (
        "Too Many Requests - The number of requests you have made exceeds "
        "SendGrid's rate limitations."
    ),
}


class NotifySendGrid(NotifyBase):
    """A wrapper for Notify SendGrid Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "SendGrid"

    # The services URL
    service_url = "https://sendgrid.com"

    # The default secure protocol
    secure_protocol = "sendgrid"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/sendgrid/"

    # Default to markdown
    notify_format = NotifyFormat.HTML

    # The default Email API URL to use
    notify_url = "https://api.sendgrid.com/v3/mail/send"

    # Support attachments
    attachment_support = True

    # Allow 300 requests per minute.
    # 60/300 = 0.2
    request_rate_per_sec = 0.2

    # The default subject to use if one isn't specified.
    default_empty_subject = "<no subject>"

    # Define object templates
    templates = (
        "{schema}://{apikey}:{from_email}",
        "{schema}://{apikey}:{from_email}/{targets}",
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
            "from_email": {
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
            "template": {
                # Template ID
                # The template ID is 64 characters with one dash (d-uuid)
                "name": _("Template"),
                "type": "string",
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

    # Support Template Dynamic Variables (Substitutions)
    template_kwargs = {
        "template_data": {
            "name": _("Template Data"),
            "prefix": "+",
        },
    }

    def __init__(
        self,
        apikey,
        from_email,
        targets=None,
        cc=None,
        bcc=None,
        template=None,
        template_data=None,
        **kwargs,
    ):
        """Initialize Notify SendGrid Object."""
        super().__init__(**kwargs)

        # API Key (associated with project)
        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            msg = "An invalid SendGrid API Key was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The sender is one address, which may have a name
        sender = parse_sender(from_email)
        if not (sender and sender[1]):
            msg = f"Invalid ~From~ email specified: {from_email!r}"
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Store email address
        self.from_email = sender[1]

        # Acquire Targets (To Emails)
        self.targets = []

        # Recipients that are not valid email addresses, kept for url()
        self.invalid_targets = []

        # Acquire Carbon Copies
        self.cc = set()

        # Acquire Blind Carbon Copies
        self.bcc = set()

        # Now our dynamic template (if defined)
        self.template = template

        # Now our dynamic template data (if defined)
        self.template_data = (
            template_data if isinstance(template_data, dict) else {}
        )

        # Text holding only separators (such as ;) names nobody, and counts
        # the same as giving no recipients at all
        recipients = parse_emails(targets, unique=True)

        # Validate recipients (to:) and drop bad ones:
        if recipients:
            for recipient in recipients:
                result = is_email(recipient)
                if result:
                    self.targets.append(result["full_email"])
                    continue

                self.logger.warning(
                    "Dropped invalid email (%r) specified.", recipient
                )
                self.invalid_targets.append(recipient)

        else:
            # add ourselves
            self.targets.append(self.from_email)

        # Validate recipients (cc:) and drop bad ones:
        for recipient in parse_emails(cc):
            result = is_email(recipient)
            if result:
                self.cc.add(result["full_email"])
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
                "Dropped invalid Blind Carbon Copy email "
                f"({recipient!r}) specified.",
            )

        return

    @property
    def url_identifier(self):
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.apikey, self.from_email)

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified arguments."""

        # Our URL parameters
        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        if len(self.cc) > 0:
            # Handle our Carbon Copy Addresses
            params["cc"] = ",".join(self.cc)

        if len(self.bcc) > 0:
            # Handle our Blind Carbon Copy Addresses
            params["bcc"] = ",".join(self.bcc)

        if self.template:
            # Handle our Template ID if if was specified
            params["template"] = self.template

        # Append our template_data into our parameter list
        params.update(self.url_kwargs("+", self.template_data, privacy))

        # a simple boolean check as to whether we display our target emails
        # or not
        has_targets = self.invalid_targets or not (
            len(self.targets) == 1 and self.targets[0] == self.from_email
        )

        return "{schema}://{apikey}:{from_email}/{targets}?{params}".format(
            schema=self.secure_protocol,
            apikey=self.pprint(self.apikey, privacy, safe=""),
            # Only the @ is needed as is; the rest is escaped
            from_email=NotifySendGrid.quote(self.from_email, safe="@+'"),
            targets=(
                ""
                if not has_targets
                else "/".join(
                    [NotifySendGrid.quote(x, safe="") for x in self.targets]
                    # Recipients that were dropped are written back too, so
                    # the URL still reads as having recipients rather than
                    # falling back to the sender's own address
                    + [
                        NotifySendGrid.quote(x, safe="")
                        for x in self.invalid_targets
                    ]
                )
            ),
            params=NotifySendGrid.urlencode(params),
        )

    def __len__(self):
        """Returns the number of targets associated with this notification."""
        return max(1, len(self.targets))

    def send(
        self,
        body,
        title="",
        notify_type=NotifyType.INFO,
        attach=None,
        **kwargs,
    ):
        """Perform SendGrid Notification."""

        if not self.targets:
            # There is no one to email; we're done
            self.logger.warning(
                "There are no SendGrid email recipients to notify"
            )
            return False

        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.apikey}",
        }

        # error tracking (used for function return)
        has_error = False

        # A Simple Email Payload Template
        payload_ = {
            "personalizations": [
                {
                    # Placeholder
                    "to": [{"email": None}],
                }
            ],
            "from": {
                "email": self.from_email,
            },
            # A subject is a requirement, so if none is specified we must
            # set a default with at least 1 character or SendGrid will deny
            # our request
            "subject": title if title else self.default_empty_subject,
            "content": [
                {
                    "type": (
                        "text/plain"
                        if self.notify_format == NotifyFormat.TEXT
                        else "text/html"
                    ),
                    "value": body,
                }
            ],
        }

        if attach and self.attachment_support:
            attachments = []

            # Send our attachments
            for no, attachment in enumerate(attach, start=1):
                # Perform some simple error checking
                if not attachment:
                    # We could not access the attachment
                    self.logger.error(
                        "Could not access SendGrid attachment"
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
                            "type": attachment.mimetype,
                            "disposition": "attachment",
                        }
                    )

                except exception.AppriseException:
                    # We could not access the attachment
                    self.logger.error(
                        "Could not access SendGrid attachment"
                        f" {attachment.url(privacy=True)}."
                    )
                    return False

                self.logger.debug(
                    "Appending SendGrid attachment"
                    f" {attachment.url(privacy=True)}"
                )

            # Append our attachments to the payload
            payload_.update(
                {
                    "attachments": attachments,
                }
            )

        if self.template:
            payload_["template_id"] = self.template

            if self.template_data:
                payload_["personalizations"][0]["dynamic_template_data"] = (
                    dict(self.template_data.items())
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

            # Clear the lists of the last delivery, as this one may not
            # have any
            payload["personalizations"][0].pop("cc", None)
            payload["personalizations"][0].pop("bcc", None)

            # the cc, bcc, to field must be unique or SendMail will fail, the
            # below code prepares this by ensuring the target isn't in the cc
            # list or bcc list. It also makes sure the cc list does not contain
            # any of the bcc entries
            cc = self.cc - self.bcc - {target}
            bcc = self.bcc - {target}

            # Set our target
            payload["personalizations"][0]["to"][0]["email"] = target

            if len(cc):
                payload["personalizations"][0]["cc"] = [
                    {"email": email} for email in cc
                ]

            if len(bcc):
                payload["personalizations"][0]["bcc"] = [
                    {"email": email} for email in bcc
                ]

            # Some Debug Logging
            if self.logger.isEnabledFor(logging.DEBUG):
                # Due to attachments; output can be quite heavy and io
                # intensive.
                # To accommodate this, we only show our debug payload
                # information if required.
                self.logger.debug(
                    "SendGrid POST URL:"
                    f" {self.notify_url} "
                    f"(cert_verify={self.verify_certificate!r})"
                )
                self.logger.debug(
                    "SendGrid Payload: %s", sanitize_payload(payload)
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
                    status_str = NotifySendGrid.http_response_code_lookup(
                        r.status_code, SENDGRID_HTTP_ERROR_MAP
                    )

                    self.logger.warning(
                        "Failed to send SendGrid notification to {}: "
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
                        f"Sent SendGrid notification to {target}."
                    )

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending SendGrid "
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

        results = NotifyBase.parse_url(url)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Our URL looks like this:
        #    {schema}://{apikey}:{from_email}/{targets}
        #
        # which actually equates to:
        #    {schema}://{user}:{password}@{host}/{email1}/{email2}/etc..
        #                 ^       ^         ^
        #                 |       |         |
        #              apikey     -from addr-

        if not results.get("user"):
            # An API Key as not properly specified
            return None

        if not results.get("password"):
            # A From Email was not correctly specified
            return None

        # Prepare our API Key
        results["apikey"] = NotifySendGrid.unquote(results["user"])

        # Prepare our From Email Address
        results["from_email"] = "{}@{}".format(
            NotifySendGrid.unquote(results["password"]),
            NotifySendGrid.unquote(results["host"]),
        )

        # Acquire our targets
        results["targets"] = NotifySendGrid.split_path(results["fullpath"])

        # The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += parse_emails(
                results["qsd"]["to"], unique=True
            )

        # Handle Carbon Copy Addresses
        if "cc" in results["qsd"] and len(results["qsd"]["cc"]):
            results["cc"] = parse_emails(results["qsd"]["cc"])

        # Handle Blind Carbon Copy Addresses
        if "bcc" in results["qsd"] and len(results["qsd"]["bcc"]):
            results["bcc"] = parse_emails(results["qsd"]["bcc"])

        # Handle our Template ID
        if "template" in results["qsd"] and len(results["qsd"]["template"]):
            results["template"] = results["qsd"]["template"]

        # Add any template substitutions
        results["template_data"] = results["qsd+"]

        return results
