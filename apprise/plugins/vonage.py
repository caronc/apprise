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

# Sign-up with https://dashboard.nexmo.com/
#
# Get your (api) key and secret here:
#   - https://dashboard.nexmo.com/getting-started-guide
#
import contextlib
from json import loads
from typing import Any

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..url import PrivacyMode
from ..utils.parse import is_phone_no, parse_phone_no, validate_regex
from .base import NotifyBase

# Why Vonage refused a message.  These codes are found in the reply itself
# and are not HTTP status codes.
# Based on: https://developer.vonage.com/en/api-errors/sms
VONAGE_ERROR_MAP = {
    1: "Throttled; sending faster than the account allows",
    2: "A required parameter is missing",
    3: "A parameter is invalid",
    4: "Invalid API Key and/or API Secret",
    5: "An internal Vonage error occurred",
    6: "The message could not be processed",
    7: "The phone number is barred from receiving messages",
    8: "The account is suspended",
    9: "The account does not have enough credit",
    10: "Too many connections are open",
    11: "The account can not use the SMS API",
    12: "The message is too long",
    15: "The From Phone No is not authorized",
    17: "The message was blocked by the provider",
    29: "The account is in demo mode and can not reach this phone number",
    33: "The phone number is no longer active",
}


class NotifyVonage(NotifyBase):
    """A wrapper for Vonage Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Vonage"

    # The services URL
    service_url = "https://dashboard.nexmo.com/"

    # The default protocol (nexmo kept for backwards compatibility)
    secure_protocol = ("vonage", "nexmo")

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/vonage/"

    # Vonage uses the http protocol with JSON requests
    notify_url = "https://rest.nexmo.com/sms/json"

    # The maximum length of the body
    body_maxlen = 160

    # A title can not be used for SMS Messages.  Setting this to zero will
    # cause any title (if defined) to get placed into the message body.
    title_maxlen = 0

    # Define object templates
    templates = (
        "{schema}://{apikey}:{secret}@{from_phone}",
        "{schema}://{apikey}:{secret}@{from_phone}/{targets}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "required": True,
                "regex": (r"^[a-z0-9]+$", "i"),
                "private": True,
            },
            "secret": {
                "name": _("API Secret"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[a-z0-9]+$", "i"),
            },
            "from_phone": {
                "name": _("From Phone No"),
                "type": "string",
                "required": True,
                "regex": (r"^\+?[0-9\s)(+-]+$", "i"),
                "map_to": "source",
            },
            "target_phone": {
                "name": _("Target Phone No"),
                "type": "string",
                "prefix": "+",
                "regex": (r"^[0-9\s)(+-]+$", "i"),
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
                "alias_of": "from_phone",
            },
            "key": {
                "alias_of": "apikey",
            },
            "secret": {
                "alias_of": "secret",
            },
            # Default Time To Live
            # By default Vonage attempt delivery for 72 hours, however the
            # maximum effective value depends on the operator and is typically
            # 24 - 48 hours. We recommend this value should be kept at its
            # default or at least 30 minutes.
            "ttl": {
                "name": _("ttl"),
                "type": "int",
                "default": 900000,
                "min": 20000,
                "max": 604800000,
            },
            "to": {
                "alias_of": "targets",
            },
        },
    )

    def __init__(
        self, apikey, secret, source, targets=None, ttl=None, **kwargs
    ):
        """Initialize Vonage Object."""
        super().__init__(**kwargs)

        # API Key (associated with project)
        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            msg = f"An invalid Vonage API Key ({apikey}) was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # API Secret (associated with project)
        self.secret = validate_regex(
            secret, *self.template_tokens["secret"]["regex"]
        )
        if not self.secret:
            msg = f"An invalid Vonage API Secret ({secret}) was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Set our Time to Live Flag
        self.ttl = self.template_args["ttl"]["default"]
        with contextlib.suppress(ValueError, TypeError):
            # update our ttl if we're dealing with an integer
            self.ttl = int(ttl)

        if (
            self.ttl < self.template_args["ttl"]["min"]
            or self.ttl > self.template_args["ttl"]["max"]
        ):
            msg = f"The Vonage TTL specified ({self.ttl}) is out of range."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The Source Phone #
        self.source = source

        result = is_phone_no(source)
        if not result:
            msg = (
                f"The Account (From) Phone # specified ({source}) is invalid."
            )
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Store our parsed value
        self.source = result["full"]

        # Parse our targets
        self.targets = []

        # Keep refused phone numbers so url() can write them back
        self.invalid_targets = []

        for target in parse_phone_no(targets):
            # Validate targets and drop bad ones:
            result = is_phone_no(target)
            if not result:
                self.logger.warning(
                    f"Dropped invalid phone # ({target}) specified.",
                )
                self.invalid_targets.append(target)
                continue

            # store valid phone number
            self.targets.append(result["full"])

        return

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform Vonage Notification."""

        # We only message ourselves when no phone numbers were given.
        # If every number given was refused, there is nobody to notify
        if not self.targets and self.invalid_targets:
            self.logger.warning("There are no valid Vonage targets to notify.")
            return False

        # error tracking (used for function return)
        has_error = False

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/x-www-form-urlencoded",
        }

        # Prepare our payload
        payload = {
            "api_key": self.apikey,
            "api_secret": self.secret,
            "ttl": self.ttl,
            "from": self.source,
            "text": body,
            # The to gets populated in the loop below
            "to": None,
        }

        # Create a copy of the targets list
        targets = list(self.targets)

        if len(targets) == 0:
            # No sources specified, use our own phone no
            targets.append(self.source)

        while len(targets):
            # Get our target to notify
            target = targets.pop(0)

            # Skip a target that already accepted this message so
            # a retry does not deliver it twice.
            if self.is_delivered(target):
                continue

            # Prepare our user
            payload["to"] = target

            # Some Debug Logging
            self.logger.debug(
                "Vonage POST URL:"
                f" {self.notify_url} (cert_verify={self.verify_certificate})"
            )
            self.logger.debug(f"Vonage Payload: {payload}")

            # Always call throttle before any remote server i/o is made
            self.throttle()

            try:
                r = requests.post(
                    self.notify_url,
                    data=payload,
                    headers=headers,
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )

                if r.status_code != requests.codes.ok:
                    # We had a problem
                    status_str = NotifyVonage.http_response_code_lookup(
                        r.status_code
                    )

                    self.logger.warning(
                        "Failed to send Vonage notification to {}: "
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

                # Vonage answers a refused message with HTTP 200 as well, so
                # the status of each message needs inspecting too.
                try:
                    content = loads(r.content)

                except (AttributeError, RecursionError, TypeError, ValueError):
                    # Not JSON (or nested too deeply to read); the HTTP
                    # status is all we have to go on
                    content = {}

                # Anything other than a JSON object has no messages to check
                messages = (
                    content.get("messages")
                    if isinstance(content, dict)
                    else None
                )

                # A long body is sent in several parts, and each of them has
                # a status of its own.  Find the first one that was refused.
                # Only "0" means that it was accepted:
                # {
                #   "message-count": "2",
                #   "messages": [
                #     {"to": "15551234567", "message-id": "a", "status": "0"},
                #     {"status": "9", "error-text": "Quota Exceeded"}
                #   ]
                # }
                status = next(
                    (
                        message["status"]
                        for message in (
                            messages if isinstance(messages, list) else ()
                        )
                        if isinstance(message, dict)
                        and message.get("status") not in (None, 0, "0")
                    ),
                    None,
                )

                if status is not None:
                    try:
                        # Only a number is shown in our warning
                        code = int(status)

                    except (OverflowError, TypeError, ValueError):
                        # Not a number; the debug output holds the full reply
                        code = None

                    self.logger.warning(
                        "Vonage refused the notification to %s: %s, error=%s.",
                        target,
                        VONAGE_ERROR_MAP.get(code, "Unknown reason"),
                        code,
                    )

                    self.logger.debug(
                        "Response Details:\r\n%r", (r.content or b"")[:2000]
                    )

                    # Mark our failure
                    has_error = True
                    continue

                self.logger.info("Sent Vonage notification to %s.", target)

            except requests.RequestException as e:
                self.logger.warning(
                    f"A Connection error occurred sending Vonage:{target} "
                    "notification."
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
        return (self.secure_protocol[0], self.apikey, self.secret)

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {
            "ttl": str(self.ttl),
        }

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        # Refused phone numbers are written back after the valid ones
        # so that loading this URL again still has nobody to notify
        targets = self.targets + self.invalid_targets

        return "{schema}://{key}:{secret}@{source}/{targets}/?{params}".format(
            schema=self.secure_protocol[0],
            key=self.pprint(self.apikey, privacy, safe=""),
            secret=self.pprint(
                self.secret, privacy, mode=PrivacyMode.Secret, safe=""
            ),
            source=NotifyVonage.quote(self.source, safe=""),
            targets="/".join(
                [NotifyVonage.quote(x, safe="") for x in targets]
            ),
            params=NotifyVonage.urlencode(params),
        )

    def __len__(self):
        """Returns the number of targets associated with this notification."""
        targets = len(self.targets)
        return targets if targets > 0 else 1

    @staticmethod
    def parse_url(url):
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Get our entries; split_path() looks after unquoting content for us
        # by default
        results["targets"] = NotifyVonage.split_path(results["fullpath"])

        # The hostname is our source number
        results["source"] = NotifyVonage.unquote(results["host"])

        # Get our account_side and auth_token from the user/pass config
        results["apikey"] = NotifyVonage.unquote(results["user"])
        results["secret"] = NotifyVonage.unquote(results["password"])

        # API Key
        if "key" in results["qsd"] and len(results["qsd"]["key"]):
            # Extract the API Key from an argument
            results["apikey"] = NotifyVonage.unquote(results["qsd"]["key"])

        # API Secret
        if "secret" in results["qsd"] and len(results["qsd"]["secret"]):
            # Extract the API Secret from an argument
            results["secret"] = NotifyVonage.unquote(results["qsd"]["secret"])

        # Support the 'from'  and 'source' variable so that we can support
        # targets this way too.
        # The 'from' makes it easier to use yaml configuration
        if "from" in results["qsd"] and len(results["qsd"]["from"]):
            results["source"] = NotifyVonage.unquote(results["qsd"]["from"])
        if "source" in results["qsd"] and len(results["qsd"]["source"]):
            results["source"] = NotifyVonage.unquote(results["qsd"]["source"])

        # Support the 'ttl' variable
        if "ttl" in results["qsd"] and len(results["qsd"]["ttl"]):
            results["ttl"] = NotifyVonage.unquote(results["qsd"]["ttl"])

        # Support the 'to' variable so that we can support rooms this way too
        # The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyVonage.parse_phone_no(
                results["qsd"]["to"]
            )

        return results
