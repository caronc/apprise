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

# API Details:
# https://docs.microsoft.com/en-us/previous-versions/office/\
#        office-365-api/?redirectedfrom=MSDN

# Information on sending an email:
# https://docs.microsoft.com/en-us/graph/api/user-sendmail\
#       ?view=graph-rest-1.0&tabs=http
#
# Org mode uses Application Permissions (not Delegated Permissions):
#       - Scopes required: Mail.Send
#       - For Large Attachments: Mail.ReadWrite
#       - For Email Lookups: User.Read.All
#
# Personal mode uses Delegated Permissions for consumer accounts
#   (@live.com, @hotmail.com, @outlook.com, etc.):
#       - Scopes required: Mail.Send offline_access
#       - Requires a pre-obtained refresh_token (via device code flow)
#       - See the plugin documentation for setup instructions
#
from datetime import datetime, timedelta
import json
import logging
import re
from typing import Optional
from uuid import uuid4

import requests

from .. import exception
from ..common import NotifyFormat, NotifyType, PersistentStoreMode
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..url import PrivacyMode
from ..utils.json import requests_json_payload
from ..utils.parse import (
    format_email,
    format_emails,
    is_email,
    parse_bool,
    parse_emails,
    parse_sender,
    validate_regex,
)
from ..utils.sanitize import sanitize_payload
from .base import NotifyBase


class Office365Mode:
    """Operating mode for the Office 365 plugin."""

    # Organizational (app-only / daemon): client_credentials grant.
    # Requires a Microsoft Entra ID tenant admin.
    ORG = "org"

    # Personal consumer accounts: delegated refresh_token grant to
    # the /consumers endpoint.  Works with @live.com, @hotmail.com,
    # @outlook.com, and other Microsoft consumer domains.
    PERSONAL = "personal"


OFFICE365_MODES = (
    Office365Mode.ORG,
    Office365Mode.PERSONAL,
)

# Microsoft personal (consumer) account domains.  Sources whose domain
# matches an entry here are automatically routed through the personal
# refresh_token OAuth flow rather than the organizational
# client_credentials flow.  Use mode= to override auto-detection.
OFFICE365_PERSONAL_DOMAINS = frozenset(
    (
        # outlook.com and regional variants
        "outlook.com",
        "outlook.at",
        "outlook.be",
        "outlook.ca",
        "outlook.cl",
        "outlook.co.nz",
        "outlook.co.uk",
        "outlook.com.ar",
        "outlook.com.au",
        "outlook.com.br",
        "outlook.com.mx",
        "outlook.cz",
        "outlook.de",
        "outlook.dk",
        "outlook.es",
        "outlook.fi",
        "outlook.fr",
        "outlook.hu",
        "outlook.ie",
        "outlook.in",
        "outlook.it",
        "outlook.jp",
        "outlook.kr",
        "outlook.lv",
        "outlook.my",
        "outlook.nl",
        "outlook.ph",
        "outlook.pt",
        "outlook.rs",
        "outlook.sa",
        "outlook.sg",
        "outlook.sk",
        # hotmail.com and regional variants
        "hotmail.com",
        "hotmail.at",
        "hotmail.be",
        "hotmail.ca",
        "hotmail.cl",
        "hotmail.co.uk",
        "hotmail.com.ar",
        "hotmail.com.au",
        "hotmail.com.br",
        "hotmail.com.mx",
        "hotmail.cz",
        "hotmail.de",
        "hotmail.dk",
        "hotmail.es",
        "hotmail.fi",
        "hotmail.fr",
        "hotmail.gr",
        "hotmail.hu",
        "hotmail.ie",
        "hotmail.it",
        "hotmail.nl",
        "hotmail.no",
        "hotmail.pt",
        "hotmail.rs",
        "hotmail.se",
        # live.com and regional variants
        "live.at",
        "live.be",
        "live.ca",
        "live.cl",
        "live.co.nz",
        "live.co.uk",
        "live.com",
        "live.com.ar",
        "live.com.au",
        "live.com.mx",
        "live.de",
        "live.dk",
        "live.es",
        "live.fi",
        "live.fr",
        "live.gr",
        "live.hu",
        "live.ie",
        "live.in",
        "live.it",
        "live.jp",
        "live.mx",
        "live.my",
        "live.nl",
        "live.no",
        "live.ph",
        "live.pt",
        "live.rs",
        "live.se",
        "live.sg",
        # other Microsoft consumer domains
        "msn.com",
    )
)


class NotifyOffice365(NotifyBase):
    """A wrapper for Office 365 Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Office 365"

    # The services URL
    service_url = "https://office.com/"

    # The default protocol
    secure_protocol = ("azure", "o365")

    # Allow 300 requests per minute.
    # 60/300 = 0.2
    request_rate_per_sec = 0.20

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/office365/"

    # URL to Microsoft Graph Server
    graph_url = "https://graph.microsoft.com"

    # Org mode authentication URL (client_credentials grant)
    auth_url = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"

    # Personal mode authentication URL (refresh_token grant).
    # /consumers services MSA (personal Microsoft accounts) only.
    personal_auth_url = (
        "https://login.microsoftonline.com/consumers/oauth2/v2.0/token"
    )

    # Delegated scopes for personal mode.
    # offline_access is required to receive a rotating refresh_token.
    personal_scope = "https://graph.microsoft.com/Mail.Send offline_access"

    # Support attachments
    attachment_support = True

    # Our default is to no not use persistent storage beyond in-memory
    # reference
    storage_mode = PersistentStoreMode.AUTO

    # the maximum size an attachment can be for it to be allowed to be
    # uploaded inline with the current email going out (one http post)
    # Anything larger than this and a second PUT request is required to
    # the outlook server to post the content through reference.
    # Currently (as of 2025.10.06) this was documented to be 3MB
    outlook_attachment_inline_max = 3145728

    # Use all the direct application permissions you have configured for
    # your app. The endpoint should issue a token for the ones associated
    # with the resource you want to use.
    # see https://docs.microsoft.com/en-us/azure/active-directory/develop/\
    #       v2-permissions-and-consent#the-default-scope
    scope = ".default"

    # Default Notify Format
    notify_format = NotifyFormat.HTML

    # Define object templates
    templates = (
        # Org mode (app-only / daemon auth): tenant required
        "{schema}://{source}/{tenant}/{client_id}/{secret}",
        "{schema}://{source}/{tenant}/{client_id}/{secret}/{targets}",
        # Personal mode (delegated refresh_token auth): no tenant
        "{schema}://{source}/{client_id}/{secret}",
        "{schema}://{source}/{client_id}/{secret}/{targets}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "tenant": {
                "name": _("Tenant Domain"),
                "type": "string",
                "required": True,
                "private": True,
                "regex": (r"^[a-z0-9-]+$", "i"),
            },
            "source": {
                "name": _("Account Email or Object ID"),
                "type": "string",
                "required": True,
            },
            "client_id": {
                "name": _("Client ID"),
                "type": "string",
                "required": True,
                "private": True,
                "regex": (r"^[a-z0-9-]+$", "i"),
            },
            "secret": {
                "name": _("Client Secret"),
                "type": "string",
                "private": True,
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
            "oauth_id": {
                "alias_of": "client_id",
            },
            "oauth_secret": {
                "alias_of": "secret",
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
            "reply_to": {
                "name": _("Reply To"),
                "type": "list:string",
            },
            "mode": {
                "name": _("Mode"),
                "type": "choice:string",
                "values": OFFICE365_MODES,
                "default": Office365Mode.ORG,
            },
            "savesent": {
                "name": _("Save to Sent Items"),
                "type": "bool",
                "default": True,
            },
        },
    )

    def __init__(
        self,
        tenant=None,
        client_id=None,
        secret=None,
        source=None,
        targets=None,
        cc=None,
        bcc=None,
        reply_to=None,
        mode=None,
        savesent=None,
        **kwargs,
    ):
        """Initialize Office 365 Object."""
        super().__init__(**kwargs)

        # Resolve mode — explicit parameter wins, then auto-detect from domain
        if mode and isinstance(mode, str):
            _mode = mode.lower()
            if _mode not in OFFICE365_MODES:
                msg = f"The Office 365 mode specified ({mode}) is invalid."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)
            self.mode = _mode
        else:
            self.mode = self.detect_mode(source)

        # Store our email/ObjectID Source; a name is kept apart from its
        # address since only the address identifies the account
        sender = parse_sender(source)
        if not sender:
            msg = f"An invalid Office 365 sender ({source!r}) was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Without an address, what was read is an ObjectID and not a name
        sender_name, sender_addr = sender
        self.source = sender_addr or sender_name
        self.source_name = (sender_name or None) if sender_addr else None

        # Client Key (associated with generated OAuth2 Login)
        self.client_id = validate_regex(
            client_id, *self.template_tokens["client_id"]["regex"]
        )
        if not self.client_id:
            msg = "An invalid Office 365 Client OAuth2 ID was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Client Secret (org) or seed Refresh Token (personal)
        self.secret = validate_regex(secret)
        if not self.secret:
            msg = "An invalid Office 365 Client OAuth2 Secret was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        if self.mode == Office365Mode.ORG:
            # Tenant identifier — required for org mode
            self.tenant = validate_regex(
                tenant, *self.template_tokens["tenant"]["regex"]
            )
            if not self.tenant:
                msg = "An invalid Office 365 Tenant was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        else:
            # Personal mode requires no tenant
            self.tenant = None

        # Define whether or not we should operate in batch mode
        self.save_sent = (
            self.template_args["savesent"]["default"]
            if savesent is None
            else bool(savesent)
        )

        # For tracking our email -> name lookups
        self.names = {}

        # Acquire Carbon Copies
        self.cc = set()

        # Acquire Blind Carbon Copies
        self.bcc = set()

        # Parse our targets
        self.targets = []

        # Recipients that are not valid email addresses, kept for url()
        self.invalid_targets = []

        # Text holding only separators (such as ;) names nobody, and counts
        # the same as giving no recipients at all
        recipients = parse_emails(targets)

        if recipients:
            for recipient in recipients:
                # Validate recipients (to:) and drop bad ones:
                result = is_email(recipient)
                if result:
                    # Add our email to our target list
                    self.targets.append(
                        (
                            result["name"] if result["name"] else False,
                            result["full_email"],
                        )
                    )
                    continue

                self.logger.warning(
                    "Dropped invalid To email (%r) specified.", recipient
                )
                self.invalid_targets.append(recipient)

        else:
            result = is_email(self.source)
            if not result:
                self.logger.warning("No Target Office 365 Email Detected")

            else:
                # If our target email list is empty we want to add ourselves
                # to it
                self.targets.append((False, self.source))

        # Validate recipients (cc:) and drop bad ones:
        for recipient in parse_emails(cc):
            email = is_email(recipient)
            if email:
                self.cc.add(email["full_email"])

                # Index our name (if one exists)
                self.names[email["full_email"]] = (
                    email["name"] if email["name"] else False
                )
                continue

            self.logger.warning(
                "Dropped invalid Carbon Copy email (%r) specified.",
                recipient,
            )

        # Validate recipients (bcc:) and drop bad ones:
        for recipient in parse_emails(bcc):
            email = is_email(recipient)
            if email:
                self.bcc.add(email["full_email"])

                # Index our name (if one exists)
                self.names[email["full_email"]] = (
                    email["name"] if email["name"] else False
                )
                continue

            self.logger.warning(
                "Dropped invalid Blind Carbon Copy email "
                f"({recipient!r}) specified.",
            )

        # Acquire Reply-To addresses
        self.reply_to = set()
        for recipient in parse_emails(reply_to):
            email = is_email(recipient)
            if email:
                self.reply_to.add(email["full_email"])

                # Index our name (if one exists)
                self.names[email["full_email"]] = (
                    email["name"] if email["name"] else False
                )
                continue

            self.logger.warning(
                "Dropped invalid Reply-To email (%r) specified.",
                recipient,
            )

        # Our access token is acquired upon a successful authentication
        self.token = None

        # Presume that our token has expired 'now'
        self.token_expiry = datetime.now()

        # Set up sender identity.
        # Personal mode: source must be an email — resolved directly.
        # Org mode: source may be an Object ID — resolved via API on first
        # send when necessary.
        result = is_email(self.source)

        if self.mode == Office365Mode.PERSONAL:
            if not result:
                msg = (
                    "A valid source email address is required for personal "
                    f"mode; got ({self.source!r})."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            self.from_email = result["full_email"]
            self.from_name = self.source_name
            self.source_is_object_id = False

        else:
            # Org mode: use cached from_email; fall back to API lookup
            self.from_email = self.store.get("from")
            if result:
                self.from_email = result["full_email"]
                self.from_name = self.source_name or self.store.get("name")
            else:
                self.from_name = self.store.get("name")

            self.source_is_object_id = bool(
                not result
                and validate_regex(
                    self.source,
                    r"^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$",
                    "i",
                )
            )

        return

    def send(
        self,
        body,
        title="",
        notify_type=NotifyType.INFO,
        attach=None,
        **kwargs,
    ):
        """Perform Office 365 Notification."""

        # error tracking (used for function return)
        has_error = False

        if not self.targets:
            # There is no one to email; we're done
            self.logger.warning("There are no Email recipients to notify")
            return False

        # For org mode, perform from_email lookup when source is an Object ID.
        # Personal mode always has from_email set in __init__.
        if self.mode == Office365Mode.ORG and self.from_email is None:
            if not self.authenticate():
                # We could not authenticate ourselves; we're done
                return False

            # Acquire our from_email
            url = (
                f"https://graph.microsoft.com/v1.0/users/{self.quoted_source}"
            )
            postokay, response = self._fetch(url=url, method="GET")
            if not postokay:
                if getattr(self, "source_is_object_id", False):
                    self.logger.warning(
                        "The specifieg Object ID could not be resolved in "
                        "this tenant. Verify the Object ID exists in the "
                        "selected directory, or use a email address instead."
                    )
                    return False
                self.logger.warning(
                    "Could not acquire From email address; ensure "
                    '"User.Read.All" Application scope is set!'
                )

            else:  # Acquire our from_email (if possible)
                from_email = response.get("mail") or response.get(
                    "userPrincipalName"
                )
                result = is_email(from_email)
                if not result:
                    self.logger.warning(
                        "Could not get From email from the Azure endpoint."
                    )

                    # Prevent re-occuring upstream fetches for info that
                    # isn't there
                    self.from_email = False

                else:
                    # Store our email for future reference
                    self.from_email = result["full_email"]
                    self.store.set("from", result["full_email"])

                    self.from_name = response.get("displayName")
                    if self.from_name:
                        self.store.set("name", self.from_name)

        # Setup our Content Type
        content_type = (
            "HTML" if self.notify_format == NotifyFormat.HTML else "Text"
        )

        # Prepare our payload
        payload = {
            "message": {
                "subject": title,
                "body": {
                    "contentType": content_type,
                    "content": body,
                },
            },
            # Below takes a string (not bool) of either 'true' or 'false'
            "saveToSentItems": "true" if self.save_sent else "false",
        }

        if self.from_email:
            # Apply from email if it is known
            payload["message"].update(
                {
                    "from": {
                        "emailAddress": {
                            "address": self.from_email,
                            "name": self.from_name or self.app_id,
                        }
                    },
                }
            )

        if self.reply_to:
            reply_to_list = []
            for addr in self.reply_to:
                payload_ = {"address": addr}
                if self.names.get(addr):
                    payload_["name"] = self.names[addr]
                reply_to_list.append({"emailAddress": payload_})
            payload["message"]["replyTo"] = reply_to_list

        # Create a copy of the email list
        emails = list(self.targets)

        # Define our URL to post to
        if self.mode == Office365Mode.PERSONAL:
            url = f"{self.graph_url}/v1.0/me/sendMail"
        else:
            url = f"{self.graph_url}/v1.0/users/{self.quoted_source}/sendMail"

        # Prepare our Draft URL
        if self.mode == Office365Mode.PERSONAL:
            draft_url = f"{self.graph_url}/v1.0/me/messages"
        else:
            draft_url = (
                f"{self.graph_url}/v1.0/users/{self.quoted_source}/messages"
            )

        small_attachments = []
        large_attachments = []

        # draft emails
        drafts = []

        if attach and self.attachment_support:
            for no, attachment in enumerate(attach, start=1):
                # Perform some simple error checking
                if not attachment:
                    # We could not access the attachment
                    self.logger.error(
                        "Could not access Office 365 attachment"
                        f" {attachment.url(privacy=True)}."
                    )
                    return False

                if len(attachment) > self.outlook_attachment_inline_max:
                    # Messages larger then xMB need to be uploaded after; a
                    # draft email must be prepared; below is our session
                    large_attachments.append(
                        {
                            "obj": attachment,
                            "name": (
                                attachment.name
                                if attachment.name
                                else f"file{no:03}.dat"
                            ),
                        }
                    )
                    continue

                try:
                    # Prepare our Attachment in Base64
                    small_attachments.append(
                        {
                            "@odata.type": "#microsoft.graph.fileAttachment",
                            # Name of attachment (as it appears in email)
                            "name": (
                                attachment.name
                                if attachment.name
                                else f"file{no:03}.dat"
                            ),
                            # MIME type of the attachment
                            "contentType": attachment.mimetype,
                            # Base64 Content
                            "contentBytes": attachment.base64(),
                        }
                    )

                except exception.AppriseException:
                    # We could not access the attachment
                    self.logger.error(
                        "Could not access Office 365 attachment"
                        f" {attachment.url(privacy=True)}."
                    )
                    return False

                self.logger.debug(
                    "Appending Office 365 attachment"
                    f" {attachment.url(privacy=True)}"
                )

        if small_attachments:
            # Store Attachments
            payload["message"]["attachments"] = small_attachments

        while len(emails):
            # authenticate ourselves if we aren't already; but this function
            # also tracks if our token we have is still valid and will
            # re-authenticate ourselves if nessisary.
            if not self.authenticate():
                # We could not authenticate ourselves; we're done
                return False

            # Get our email to notify
            to_name, to_addr = emails.pop(0)

            # Skip a recipient that already accepted this message so a
            # retry does not deliver it twice.
            if self.is_delivered(to_addr):
                continue

            # Strip target out of cc list if in To or Bcc
            cc = self.cc - self.bcc - {to_addr}

            # Strip target out of bcc list if in To
            bcc = self.bcc - {to_addr}

            # Clear the lists of the last delivery, as this one may not
            # have any
            payload["message"].pop("ccRecipients", None)
            payload["message"].pop("bccRecipients", None)

            # Prepare our email
            payload["message"]["toRecipients"] = [
                {"emailAddress": {"address": to_addr}}
            ]
            if to_name:
                # Apply our To Name
                payload["message"]["toRecipients"][0]["emailAddress"][
                    "name"
                ] = to_name

            self.logger.debug(
                "{}Email To: {}".format(
                    "Draft" if large_attachments else "", to_addr
                )
            )

            if cc:
                # Prepare our CC list
                payload["message"]["ccRecipients"] = []
                for addr in cc:
                    payload_ = {"address": addr}
                    if self.names.get(addr):
                        payload_["name"] = self.names[addr]

                    # Store our address in our payload
                    payload["message"]["ccRecipients"].append(
                        {"emailAddress": payload_}
                    )

                self.logger.debug(
                    "{}Email Cc: {}".format(
                        "Draft" if large_attachments else "",
                        ", ".join(
                            [format_email(e, self.names.get(e)) for e in cc]
                        ),
                    )
                )

            if bcc:
                # Prepare our BCC list
                payload["message"]["bccRecipients"] = []
                for addr in bcc:
                    payload_ = {"address": addr}
                    if self.names.get(addr):
                        payload_["name"] = self.names[addr]

                    # Store our address in our payload
                    payload["message"]["bccRecipients"].append(
                        {"emailAddress": payload_}
                    )

                self.logger.debug(
                    "{}Email Bcc: {}".format(
                        "Draft" if large_attachments else "",
                        ", ".join(
                            [format_email(e, self.names.get(e)) for e in bcc]
                        ),
                    )
                )

            # Perform upstream post
            postokay, response = self._fetch(
                url=url if not large_attachments else draft_url,
                payload=payload,
            )

            # Test if we were okay
            if not postokay:
                has_error = True
                continue

            if large_attachments:
                # We have large attachments now to upload and associate with
                # our message. We need to prepare a draft message; acquire
                # the message-id associated with it and then attach the file
                # via this means.

                # Acquire our Draft ID to work with
                message_id = response.get("id")
                if not message_id:
                    self.logger.warning(
                        "Email Draft ID could not be retrieved"
                    )
                    has_error = True
                    continue

                self.logger.debug(f"Email Draft ID: {message_id}")
                # In future, the below could probably be called via async
                has_attach_error = False
                for attachment in large_attachments:
                    if not self.upload_attachment(
                        attachment["obj"], message_id, attachment["name"]
                    ):
                        self.logger.warning(
                            "Could not prepare attachment session for %s",
                            attachment["name"],
                        )

                        has_error = True
                        has_attach_error = True
                        # Take early exit
                        break

                if has_attach_error:
                    continue

                # Send off our draft
                if self.mode == Office365Mode.PERSONAL:
                    attach_url = (
                        "https://graph.microsoft.com/v1.0"
                        f"/me/messages/{message_id}/send"
                    )
                else:
                    attach_url = (
                        "https://graph.microsoft.com/v1.0/users"
                        f"/{self.quoted_source}/messages/{message_id}/send"
                    )

                # Trigger our send
                postokay, response = self._fetch(url=attach_url)
                if not postokay:
                    self.logger.warning(
                        "Could not send drafted email id: %s", message_id
                    )
                    has_error = True
                    continue

            # Delivered; a retry can safely skip this recipient.
            self.mark_delivered(to_addr)

        # Memory management
        del small_attachments
        del large_attachments
        del drafts

        return not has_error

    def upload_attachment(self, attachment, message_id, name=None):
        """Uploads an attachment to a session."""

        # Perform some simple error checking
        if not attachment:
            # We could not access the attachment
            self.logger.error(
                "Could not access Office 365 attachment"
                f" {attachment.url(privacy=True)}."
            )
            return False

        # Our Session URL
        if self.mode == Office365Mode.PERSONAL:
            url = (
                f"{self.graph_url}/v1.0/me/message/{message_id}"
                "/attachments/createUploadSession"
            )
        else:
            url = (
                f"{self.graph_url}/v1.0/users/{self.quoted_source}"
                f"/message/{message_id}"
                "/attachments/createUploadSession"
            )

        file_size = len(attachment)

        payload = {
            "AttachmentItem": {
                "attachmentType": "file",
                "name": (
                    name
                    if name
                    else (
                        attachment.name
                        if attachment.name
                        else f"{uuid4()!s}.dat"
                    )
                ),
                # MIME type of the attachment
                "contentType": attachment.mimetype,
                "size": file_size,
            }
        }

        if not self.authenticate():
            # We could not authenticate ourselves; we're done
            return False

        # Get our Upload URL
        postokay, response = self._fetch(url, payload)
        if not postokay:
            return False

        upload_url = response.get("uploadUrl")
        if not upload_url:
            return False

        start_byte = 0
        postokay = False
        response = None

        for chunk in attachment.chunk():
            end_byte = start_byte + len(chunk) - 1

            # Define headers for this chunk
            headers = {
                "User-Agent": self.app_id,
                "Content-Length": str(len(chunk)),
                "Content-Range": (
                    f"bytes {start_byte}-{end_byte}/{file_size}"
                ),
            }

            # Upload the chunk
            postokay, response = self._fetch(
                upload_url,
                chunk,
                headers=headers,
                content_type=None,
                method="PUT",
            )
            if not postokay:
                return False

        # Return our Upload URL
        return postokay

    def authenticate(self):
        """Logs into and acquires us an authentication token to work with."""

        if self.token and self.token_expiry > datetime.now():
            # If we're already authenticated and our token is still valid
            self.logger.debug("Already authenticated with an unexpired token")
            return True

        # If we reach here, we've either expired, or we need to authenticate
        # for the first time.
        if self.mode == Office365Mode.PERSONAL:
            return self._personal_authenticate()
        return self._org_authenticate()

    def _org_authenticate(self):
        """Acquires an access token via client_credentials (org mode)."""

        # Prepare our payload
        payload = {
            "grant_type": "client_credentials",
            "client_id": self.client_id,
            "client_secret": self.secret,
            "scope": f"{self.graph_url}/{self.scope}",
        }

        # Prepare our URL
        url = self.auth_url.format(tenant=self.tenant)

        # A response looks like the following:
        #    {
        #       "token_type": "Bearer",
        #       "expires_in": 3599,
        #       "access_token": "eyJ0eXAiOiJKV1QiLCJhbGciOiJSzI1NiIsInNBXBP..."
        #    }
        #
        # Where expires_in defines the number of seconds the key is valid for
        # before it must be renewed.

        # Alternatively, this could happen too...
        #    {
        #      "error": "invalid_scope",
        #      "error_description": "AADSTS70011: Blah... Blah Blah... Blah",
        #      "error_codes": [
        #        70011
        #      ],
        #      "timestamp": "2020-01-09 02:02:12Z",
        #      "trace_id": "255d1aef-8c98-452f-ac51-23d051240864",
        #      "correlation_id": "fb3d2015-bc17-4bb9-bb85-30c5cf1aaaa7"
        #    }

        postokay, response = self._fetch(
            url=url,
            payload=payload,
            content_type="application/x-www-form-urlencoded",
        )
        if not postokay:
            return False

        # Reset our token
        self.token = None

        try:
            # Extract our time from our response and subtract 10 seconds from
            # it to give us some wiggle/grace period to re-authenticate if we
            # need to
            self.token_expiry = datetime.now() + timedelta(
                seconds=int(response.get("expires_in")) - 10
            )

        except (ValueError, AttributeError, TypeError):
            # ValueError: expires_in wasn't an integer
            # TypeError: expires_in was None
            # AttributeError: we could not extract anything from response
            return False

        # Go ahead and store our token if it's available
        self.token = response.get("access_token")

        # We're authenticated
        return bool(self.token)

    def _personal_authenticate(self):
        """Acquires an access token via refresh_token (personal mode)."""

        # Prefer the stored (most recently rotated) token over the seed
        # value from the URL — ensures we always use the latest credential
        refresh_token = self.store.get("refresh_token") or self.secret

        payload = {
            "grant_type": "refresh_token",
            "client_id": self.client_id,
            "refresh_token": refresh_token,
            "scope": self.personal_scope,
        }

        postokay, response = self._fetch(
            url=self.personal_auth_url,
            payload=payload,
            content_type="application/x-www-form-urlencoded",
        )
        if not postokay:
            return False

        self.token = None

        try:
            self.token_expiry = datetime.now() + timedelta(
                seconds=int(response.get("expires_in")) - 10
            )

        except (ValueError, AttributeError, TypeError):
            return False

        # Rotate the refresh token — store the newest one for next send.
        # url() will emit this stored token so configs stay current.
        new_refresh = response.get("refresh_token")
        if new_refresh:
            self.store.set("refresh_token", new_refresh)

        self.token = response.get("access_token")
        return bool(self.token)

    def _fetch(
        self,
        url,
        payload=None,
        headers=None,
        content_type="application/json",
        method="POST",
    ):
        """Wrapper to request object."""

        # Prepare our headers:
        if not headers:
            headers = {
                "User-Agent": self.app_id,
                "Content-Type": content_type,
            }

        if self.token:
            # Are we authenticated?
            headers["Authorization"] = "Bearer " + self.token

        # Default content response object
        content = {}

        # Some Debug Logging
        if self.logger.isEnabledFor(logging.DEBUG):
            # Due to attachments; output can be quite heavy and io intensive.
            # To accommodate this, we only show our debug payload information
            # if required.
            self.logger.debug(
                "Office 365 %s URL:"
                f" {url} (cert_verify={self.verify_certificate})",
                method,
            )
            self.logger.debug(
                "Office 365 Payload: %s", sanitize_payload(payload)
            )

        # Always call throttle before any remote server i/o is made
        self.throttle()

        # fetch function
        req = (
            requests.post
            if method == "POST"
            else (requests.put if method == "PUT" else requests.get)
        )

        try:
            r = req(
                url,
                data=(
                    json.dumps(payload)
                    if content_type and content_type.endswith("/json")
                    else payload
                ),
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            if r.status_code not in (
                requests.codes.ok,
                requests.codes.created,
                requests.codes.accepted,
            ):
                # We had a problem
                status_str = NotifyOffice365.http_response_code_lookup(
                    r.status_code
                )

                self.logger.warning(
                    "Failed to send Office 365 %s to {}: {}error={}.".format(
                        url, ", " if status_str else "", r.status_code
                    ),
                    method,
                )

                # A Response could look like this if a Scope element was not
                # found:
                # {
                #  "error": {
                #     "code": "MissingClaimType",
                #     "message":"The token is missing the claim type \'oid\'.",
                #     "innerError": {
                #       "oAuthEventOperationId":" 7abe20-339f-4659-9381-38f52",
                #       "oAuthEventcV": "xsOSpAHSHVm3Tp4SNH5oIA.1.1",
                #       "errorUrl": "https://url",
                #       "requestId": "2328ea-ec9e-43a8-80f4-164c",
                #       "date":"2024-12-01T02:03:13"
                #  }}
                # }

                # Error 403; the below is returned if User.Read.All was not
                # granted and a user lookup was attempted.
                # {
                #   "error": {
                #     "code": "Authorization_RequestDenied",
                #     "message":
                #        "Insufficient privileges to complete the operation.",
                #     "innerError": {
                #       "date": "2024-12-06T00:15:57",
                #       "request-id":
                #         "48fdb3e7-2f1a-4f45-a5a0-99b8b851278b",
                #         "client-request-id": "48f-2f1a-4f45-a5a0-99b8"
                #     }
                #   }
                # }

                # Another response type (error 415):
                # {
                #  "error": {
                #    "code": "RequestBodyRead",
                #    "message": "A missing or empty content type header was \
                #        found when trying to read a message. The content \
                #        type header is required.",
                #  }
                # }

                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )

                # Mark our failure
                return (False, content)

            # Extract JSON Payload
            content = requests_json_payload(r)
            if not content:
                self.logger.debug(
                    "No usable JSON in Office365 response; body: %r",
                    (r.content or b"")[:2000],
                )

        except requests.RequestException as e:
            self.logger.warning(
                f"Exception received when sending Office 365 %s to {url}: ",
                method,
            )
            self.logger.debug(f"Socket Exception: {e!s}")

            # Mark our failure
            return (False, content)

        return (True, content)

    @staticmethod
    def detect_mode(source: Optional[str]) -> str:
        """Returns the mode to use for a sender when none was specified."""
        sender = parse_sender(source)
        domain = sender[1].rpartition("@")[2].lower() if sender else ""
        return (
            Office365Mode.PERSONAL
            if domain in OFFICE365_PERSONAL_DOMAINS
            else Office365Mode.ORG
        )

    @property
    def quoted_source(self) -> str:
        """Returns the sender so that it can be placed in any URL.

        An address can hold characters that mean something else in a URL,
        such as the # that Microsoft puts in the name of a guest account.
        """
        return NotifyOffice365.quote(self.source, safe="@+'")

    @property
    def url_identifier(self):
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        if self.mode == Office365Mode.PERSONAL:
            return (
                self.secure_protocol[0],
                self.source,
                self.client_id,
                self.secret,
            )
        return (
            self.secure_protocol[0],
            self.source,
            self.tenant,
            self.client_id,
            self.secret,
        )

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {
            "savesent": "yes" if self.save_sent else "no",
        }

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        # Include mode only for personal — org is the default and omitting
        # it keeps existing org URLs clean. The exception is an org sender
        # that would be read back as a personal one
        if Office365Mode.PERSONAL in (
            self.mode,
            self.detect_mode(self.source),
        ):
            params["mode"] = self.mode

        if self.source_name:
            # The address alone is in the URL, so pass the name back here
            params["from"] = format_email(self.source, self.source_name)

        if self.cc:
            # Handle our Carbon Copy Addresses
            params["cc"] = format_emails(
                sorted(self.cc), self.names, short=True
            )

        if self.bcc:
            # Handle our Blind Carbon Copy Addresses
            params["bcc"] = format_emails(
                sorted(self.bcc), self.names, short=True
            )

        if self.reply_to:
            params["reply_to"] = format_emails(
                sorted(self.reply_to), self.names, short=True
            )

        if self.invalid_targets:
            # Recipients that were dropped are written back too, so the URL
            # still reads as having recipients rather than falling back to
            # the sender's own address. They go in ?to= because only email
            # addresses are read from the end of the path; anything else
            # there is taken to be part of the secret.
            params["to"] = ",".join(self.invalid_targets)

        targets_str = "/".join(
            [
                NotifyOffice365.quote(
                    format_email(e[1], e[0], short=True),
                    safe="@",
                )
                for e in self.targets
            ]
        )

        if self.mode == Office365Mode.PERSONAL:
            # Emit the most current refresh token — prefer the stored
            # (rotated) value over the original seed so configs stay valid
            current_secret = self.store.get("refresh_token") or self.secret
            return (
                "{schema}://{source}/{client_id}/{secret}"
                "/{targets}/?{params}".format(
                    schema=self.secure_protocol[0],
                    source=self.quoted_source,
                    client_id=self.pprint(self.client_id, privacy, safe=""),
                    secret=self.pprint(
                        current_secret,
                        privacy,
                        mode=PrivacyMode.Secret,
                        safe="",
                    ),
                    targets=targets_str,
                    params=NotifyOffice365.urlencode(params),
                )
            )

        return (
            "{schema}://{source}/{tenant}/{client_id}/{secret}"
            "/{targets}/?{params}".format(
                schema=self.secure_protocol[0],
                tenant=self.pprint(self.tenant, privacy, safe=""),
                # Our sender; what is ahead of the @ may need to be escaped
                source=self.quoted_source,
                client_id=self.pprint(self.client_id, privacy, safe=""),
                secret=self.pprint(
                    self.secret, privacy, mode=PrivacyMode.Secret, safe=""
                ),
                targets=targets_str,
                params=NotifyOffice365.urlencode(params),
            )
        )

    def __len__(self):
        """Returns the number of targets associated with this notification."""
        # Always at least one, so a loaded plugin never reads as empty
        targets = len(self.targets)
        return targets if targets > 0 else 1

    @staticmethod
    def parse_url(url):
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""

        results = NotifyBase.parse_url(
            url, verify_host=False, plus_to_space=True
        )
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Now make a list of all our path entries
        # We need to read each entry back one at a time in reverse order
        # where each email found we mark as a target. Once we run out
        # of targets, the presume the remainder of the entries are part
        # of the secret key (since it can contain slashes in it)
        entries = NotifyOffice365.split_path(results["fullpath"])

        # Initialize our tenant
        results["tenant"] = None

        # Legacy source alias in query-string form
        # From Email
        if "from" in results["qsd"] and len(results["qsd"]["from"]):
            # Extract the sending account's information
            results["source"] = results["qsd"]["from"]

        # If tenant is occupied, then the user defined makes up our source
        elif results["user"]:
            results["source"] = "{}@{}".format(
                NotifyOffice365.unquote(results["user"]),
                NotifyOffice365.unquote(results["host"]),
            )

        else:
            # Object ID instead of email
            results["source"] = NotifyOffice365.unquote(results["host"])

        # Detect mode — explicit ?mode= wins, then auto-detect from domain
        results["mode"] = None
        if "mode" in results["qsd"] and results["qsd"]["mode"]:
            _mode = results["qsd"]["mode"].lower()
            if _mode in OFFICE365_MODES:
                results["mode"] = _mode

        if results["mode"] is None:
            results["mode"] = NotifyOffice365.detect_mode(results["source"])

        if results["mode"] == Office365Mode.ORG:
            # Org mode: first path segment is the tenant
            # Tenant
            if "tenant" in results["qsd"] and len(results["qsd"]["tenant"]):
                # Extract the Tenant from the argument
                results["tenant"] = results["qsd"]["tenant"]

            elif entries:
                results["tenant"] = entries.pop(0)

        # OAuth2 ID (common to both modes; next path segment after tenant)
        if "oauth_id" in results["qsd"] and len(results["qsd"]["oauth_id"]):
            # Extract the API Key from an argument
            results["client_id"] = results["qsd"]["oauth_id"]

        elif entries:
            # Get our client_id; it is the first entry on the path
            results["client_id"] = entries.pop(0)

        #
        # Prepare our target listing
        #
        results["targets"] = []

        # The path holds no part of the secret key if it was given on its own
        has_secret = bool(results["qsd"].get("oauth_secret"))

        # The number of path entries that could not be used
        ignored = 0
        while entries:
            # Pop the last entry
            entry = entries.pop(-1)

            # A list has to hold emails and nothing else. Anything more is
            # part of the secret key, which must never lose a character
            found = parse_emails(entry) if has_secret else []
            if (
                is_email(entry)
                or all(map(is_email, re.split(r"[,;\s]+", entry)))
                or (found and all(map(is_email, found)))
            ):
                # Store our email (or a list of them) and move on
                results["targets"].append(entry)
                continue

            if has_secret:
                # This is not an email, so skip it
                ignored += 1
                continue

            # If we reach here, the entry we just popped is part of the
            # secret key, so put it back
            entries.append(entry)

            # We're done
            break

        if ignored:
            # The entries are never shown, as they could be an older secret
            # key. They are reported once, so a long URL can't fill the log
            NotifyOffice365.logger.warning(
                "Ignored %d Office 365 URL path entries that are not emails",
                ignored,
            )

        # OAuth2 Secret / Refresh Token
        if has_secret:
            # Extract the API Secret from an argument
            results["secret"] = results["qsd"]["oauth_secret"]

        else:
            # Assemble our secret key which is a combination of the host
            # followed by all entries in the full path that follow up until
            # the first email
            results["secret"] = "/".join(entries)

        # Support the 'to' variable so that we can support targets this way
        # too. The 'to' makes it easier to use yaml configuration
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

        # Handle Reply-To Addresses
        if "reply_to" in results["qsd"] and len(results["qsd"]["reply_to"]):
            results["reply_to"] = results["qsd"]["reply_to"]

        # Get Save Sent Items Flag
        results["savesent"] = parse_bool(
            results["qsd"].get(
                "savesent",
                NotifyOffice365.template_args["savesent"]["default"],
            )
        )
        return results
