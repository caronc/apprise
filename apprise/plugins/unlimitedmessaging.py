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
import json

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import (
    is_email,
    is_phone_no,
    parse_list,
    validate_regex,
)
from .base import NotifyBase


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

    # The maximum length of the body
    body_maxlen = 4096

    # The title becomes the subject of an email; for a phone number it is
    # placed at the top of the message body.
    title_maxlen = 250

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

    def __init__(self, token=None, account=None, targets=None, **kwargs):
        """Initialize Unlimited Messaging Object."""
        super().__init__(**kwargs)

        self.token = validate_regex(token)
        if not self.token:
            msg = f"An invalid token ({token}) was specified."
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
                f"Dropped invalid phone # or email ({target}) specified.",
            )

        if not self.targets and not self.invalid_targets:
            msg = "No Unlimited Messaging targets were specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        return

    def send(self, body, title="", notify_type=NotifyType.INFO, **kwargs):
        """Perform Unlimited Messaging Notification."""

        if not self.targets:
            # We have nothing to notify
            self.logger.warning(
                "There are no Unlimited Messaging targets to notify"
            )
            return False

        # error tracking (used for function return)
        has_error = False

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "X-UM-Client": "apprise",
        }

        for kind, target in self.targets:
            # Skip a target that already accepted this message so
            # a retry does not deliver it twice.
            if self.is_delivered(target):
                continue

            payload = {"recipient": target}
            if kind == "email":
                payload["text"] = body
                if title:
                    payload["subject"] = title
            else:
                payload["recipient"] = "+" + target
                payload["text"] = f"{title}\r\n{body}" if title else body

            if self.account:
                payload["accountId"] = self.account

            # Some Debug Logging
            self.logger.debug(
                "Unlimited Messaging POST URL:"
                f" {self.notify_url} (cert_verify={self.verify_certificate})"
            )
            self.logger.debug(f"Unlimited Messaging Payload: {payload}")

            # Always call throttle before any remote server i/o is made
            self.throttle()
            try:
                r = requests.post(
                    self.notify_url,
                    data=json.dumps(payload),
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
                    status_str = NotifyBase.http_response_code_lookup(
                        r.status_code
                    )

                    self.logger.warning(
                        "Failed to send Unlimited Messaging notification to "
                        "{}: {}{}error={}.".format(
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

                self.logger.info(
                    f"Sent Unlimited Messaging notification to {target}."
                )

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending Unlimited "
                    "Messaging notification to %s",
                    target,
                )
                self.logger.debug(f"Socket Exception: {e!s}")

                # Mark our failure
                has_error = True
                continue

            # Delivered; a retry can safely skip this target.
            self.mark_delivered(target)

        return not has_error

    @property
    def url_identifier(self):
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol[0], self.token, self.account)

    def url(self, privacy=False, *args, **kwargs):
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

    def __len__(self):
        """Returns the number of targets associated with this notification."""

        return len(self.targets) if self.targets else 1

    @staticmethod
    def parse_url(url):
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
