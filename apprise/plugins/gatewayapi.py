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

# To use this service you will need a GatewayAPI account from their website
# at https://gatewayapi.com
#
# After you've established your account:
#  1. Sign in to the dashboard at https://app.gatewayapi.com
#     (or https://app.gatewayapi.eu if your account is on the EU platform).
#  2. Open the API Keys page and generate a new API Token.
#
#  Your Apprise URL should be assembled as:
#     gatewayapi://{apikey}/{phone_no}
#     gatewayapi://{sender}@{apikey}/{phone_no}
#
#  Add ?region=eu to the end if your account is on the EU platform.
#
# Resources:
# - https://gatewayapi.com/docs/message/overview/
# - https://messaging.gatewayapi.com/redoc

from __future__ import annotations

from json import dumps
from typing import Any, Optional, Union

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import (
    is_phone_no,
    parse_bool,
    parse_choice,
    parse_list,
    parse_phone_no,
    validate_regex,
)
from .base import NotifyBase

# Extend HTTP Error Messages
# Based on: https://gatewayapi.com/docs/message/overview/#error-responses
GATEWAYAPI_HTTP_ERROR_MAP = {
    400: "Bad Request - The message could not be read.",
    401: "Unauthorized - The API Token is not valid for this region.",
    403: "Forbidden - The API Token is not valid for this region.",
    422: "The sender, phone number or message was not accepted.",
}


class GatewayAPIRegion:
    """The GatewayAPI platform an account belongs to."""

    # Accounts found at app.gatewayapi.com
    COM = "com"

    # Accounts found at app.gatewayapi.eu
    EU = "eu"


# An API Token only works on the platform it was created on
GATEWAYAPI_API_LOOKUP = {
    GatewayAPIRegion.COM: "https://messaging.gatewayapi.com/mobile/multi",
    GatewayAPIRegion.EU: "https://messaging.gatewayapi.eu/mobile/multi",
}

# A list of our regions we can use for verification
GATEWAYAPI_REGIONS = (
    GatewayAPIRegion.COM,
    GatewayAPIRegion.EU,
)


class GatewayAPIPriority:
    """How quickly GatewayAPI delivers a message."""

    # The default
    NORMAL = "normal"

    # Delivered ahead of others, and may cost more
    URGENT = "urgent"


# A list of our priorities we can use for verification
GATEWAYAPI_PRIORITIES = (
    GatewayAPIPriority.NORMAL,
    GatewayAPIPriority.URGENT,
)


class NotifyGatewayAPI(NotifyBase):
    """A wrapper for GatewayAPI Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "GatewayAPI"

    # The services URL
    service_url = "https://gatewayapi.com"

    # All notification requests are secure
    secure_protocol = "gatewayapi"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/gatewayapi/"

    # GatewayAPI does not publish a limit, so just avoid flooding it
    request_rate_per_sec = 0.2

    # The maximum number of messages placed in a single batch request
    default_batch_size = 1000

    # The maximum length of the body.  GatewayAPI splits a long message into
    # several SMS parts for us
    body_maxlen = 39015

    # A title can not be used for SMS Messages.  Setting this to zero will
    # cause any title (if defined) to get placed into the message body.
    title_maxlen = 0

    # Phones show a sender made of text up to this length
    default_sender_maxlen = 11

    # Define object templates
    templates = (
        "{schema}://{apikey}/{targets}",
        "{schema}://{sender}@{apikey}/{targets}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "apikey": {
                "name": _("API Token"),
                "type": "string",
                "private": True,
                "required": True,
                # The token is sent as an HTTP header, so it must be plain
                # ASCII
                "regex": (r"^[!-~]{1,128}$", None),
            },
            "sender": {
                "name": _("Sender ID"),
                "type": "string",
                # Spaces around the name are removed, so they do not count
                "regex": (r"^\s*\S.{1,16}\S\s*$", None),
            },
            "target_phone": {
                "name": _("Target Phone No"),
                "type": "string",
                "prefix": "+",
                "regex": (r"^[0-9\s)(+-]+$", "i"),
                "map_to": "targets",
            },
            "targets": {
                "name": _("Target Phone Numbers"),
                "type": "list:string",
                "required": True,
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "key": {
                "alias_of": "apikey",
            },
            "from": {
                "alias_of": "sender",
            },
            "to": {
                "alias_of": "targets",
            },
            "region": {
                "name": _("Region"),
                "type": "choice:string",
                "values": GATEWAYAPI_REGIONS,
                "default": GatewayAPIRegion.COM,
            },
            "priority": {
                "name": _("Priority"),
                "type": "choice:string",
                "values": GATEWAYAPI_PRIORITIES,
                "default": GatewayAPIPriority.NORMAL,
            },
            "batch": {
                "name": _("Batch Mode"),
                "type": "bool",
                "default": False,
            },
        },
    )

    def __init__(
        self,
        apikey: Optional[str] = None,
        targets: Optional[Union[str, list[str]]] = None,
        sender: Optional[str] = None,
        region: Optional[str] = None,
        priority: Optional[str] = None,
        batch: Optional[bool] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize GatewayAPI Object."""
        super().__init__(**kwargs)

        # API Token (associated with your account)
        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            # The token itself is left out so it never reaches a log
            msg = "An invalid GatewayAPI API Token was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The name or number shown to the person receiving the message
        self.sender = None
        if sender:
            self.sender = validate_regex(
                sender, *self.template_tokens["sender"]["regex"]
            )
            if not self.sender:
                # The value is left out in case the API Token was placed here
                # by mistake
                msg = (
                    "The GatewayAPI Sender ID specified must be 3 to 18 "
                    "characters."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # The platform our account belongs to
        self.region = (
            parse_choice(region, GATEWAYAPI_REGIONS)
            if region
            else self.template_args["region"]["default"]
        )
        if not self.region:
            msg = f"The GatewayAPI region specified ({region}) is invalid."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # How quickly our message is delivered
        self.priority = (
            parse_choice(priority, GATEWAYAPI_PRIORITIES)
            if priority
            else self.template_args["priority"]["default"]
        )
        if not self.priority:
            msg = f"The GatewayAPI priority specified ({priority}) is invalid."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Define whether or not we should operate in batch mode
        self.batch = (
            self.template_args["batch"]["default"]
            if batch is None
            else parse_bool(batch)
        )

        # Parse our targets
        self.targets = []

        # Phone numbers that are not valid, kept so url() writes them back
        self.invalid_targets = []

        for target in parse_phone_no(targets):
            # Leave room for the international prefix (00) in front
            result = is_phone_no(target, min_len=7, max_len=17)

            # 00 is the same as a leading +
            phone = result["full"].removeprefix("00") if result else ""

            # Some countries have short numbers, even with their country code.
            # A local number (starting with 0) is refused, since GatewayAPI
            # expects a number and losing the 0 would notify someone else.
            if phone.startswith("0") or not is_phone_no(
                phone, min_len=7, max_len=15
            ):
                self.logger.warning(
                    "Dropped invalid phone # (%s) specified.", target
                )
                self.invalid_targets.append(target)
                continue

            # GatewayAPI expects digits only, without a leading +
            self.targets.append(phone)

        # The same number can be written several ways; only notify it once
        self.targets = list(dict.fromkeys(self.targets))

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform GatewayAPI Notification."""

        if not self.targets:
            # There were no targets to notify
            self.logger.warning("There are no GatewayAPI targets to notify.")
            return False

        # Send in batches if identified to do so
        batch_size = 1 if not self.batch else self.default_batch_size

        # Error tracking (used for function return)
        has_error = False

        # Prepare our URL
        notify_url = GATEWAYAPI_API_LOOKUP[self.region]

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Authorization": f"Token {self.apikey}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        # GatewayAPI requires a sender; use our application name if none was
        # given
        sender = (
            self.sender
            if self.sender
            else self.app_id[: self.default_sender_maxlen]
        )

        for index in range(0, len(self.targets), batch_size):
            # Filter out targets that already accepted this message so
            # a retry does not deliver it twice.
            pending = [
                target
                for target in self.targets[index : index + batch_size]
                if not self.is_delivered(target)
            ]
            if not pending:
                continue

            # Prepare our payload; each phone number has its own message
            payload = {
                "messages": [
                    {
                        "sender": sender,
                        "recipient": int(target),
                        "message": body,
                        "priority": self.priority,
                    }
                    for target in pending
                ],
            }

            # Name who is notified in our logs
            p_targets = (
                pending[0]
                if len(pending) == 1
                else f"{len(pending)} phone numbers"
            )

            # Some Debug Logging
            self.logger.debug(
                "GatewayAPI POST URL: %s (cert_verify=%s)",
                notify_url,
                self.verify_certificate,
            )
            self.logger.debug("GatewayAPI Payload: %s", payload)

            # Always call throttle before any remote server i/o is made
            self.throttle()
            try:
                r = requests.post(
                    notify_url,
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
                ):
                    # We had a problem
                    status_str = self.http_response_code_lookup(
                        r.status_code, GATEWAYAPI_HTTP_ERROR_MAP
                    )

                    self.logger.warning(
                        "Failed to send GatewayAPI notification to %s: "
                        "%s%serror=%s.",
                        p_targets,
                        status_str,
                        ", " if status_str else "",
                        r.status_code,
                    )

                    self.logger.debug(
                        "Response Details:\r\n%r", (r.content or b"")[:2000]
                    )

                    # Mark our failure
                    has_error = True
                    continue

                self.logger.info(
                    "Sent GatewayAPI notification to %s.", p_targets
                )

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending GatewayAPI "
                    "notification to %s.",
                    p_targets,
                )
                self.logger.debug("Socket Exception: %s", str(e))

                # Mark our failure
                has_error = True
                continue

            for target in pending:
                # Delivered; a retry can safely skip this target.
                self.mark_delivered(target)

        return not has_error

    @property
    def url_identifier(self) -> tuple[str, str, Optional[str], str]:
        """Returns all of the identifiers that make this URL unique from
        another similar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.apikey, self.sender, self.region)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {
            "region": self.region,
            "priority": self.priority,
            "batch": "yes" if self.batch else "no",
        }

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        return "{schema}://{sender}{apikey}/{targets}/?{params}".format(
            schema=self.secure_protocol,
            sender=(
                f"{self.quote(self.sender, safe='')}@" if self.sender else ""
            ),
            apikey=self.pprint(self.apikey, privacy, safe=""),
            # Refused phone numbers are written back after the valid ones
            targets="/".join(
                self.quote(x, safe="")
                for x in self.targets + self.invalid_targets
            ),
            params=self.urlencode(params),
        )

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""
        # A batch counts as one request, so round up to include a partial one
        batch_size = 1 if not self.batch else self.default_batch_size
        targets = (len(self.targets) + batch_size - 1) // batch_size

        # Always return at least 1 so this instance is counted
        return max(1, targets)

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Get our path entries; these are our targets
        results["targets"] = NotifyGatewayAPI.split_path(results["fullpath"])

        # The host is our API Token unless it was provided separately
        host = NotifyGatewayAPI.unquote(results["host"])
        if results["qsd"].get("key"):
            results["apikey"] = NotifyGatewayAPI.unquote(results["qsd"]["key"])
            if host and all(
                validate_regex(
                    entry,
                    *NotifyGatewayAPI.template_tokens["target_phone"]["regex"],
                )
                for entry in parse_list(host)
            ):
                # The host is then the first of our targets.  Anything else
                # is an API Token that key= takes priority over.
                results["targets"].insert(0, host)

        else:
            results["apikey"] = host

        # Sender ID
        if results["qsd"].get("from"):
            results["sender"] = NotifyGatewayAPI.unquote(
                results["qsd"]["from"]
            )

        elif results.get("user"):
            results["sender"] = NotifyGatewayAPI.unquote(results["user"])

        # Support the 'to' variable so that we can support targets this way too
        # The 'to' makes it easier to use yaml configuration
        if results["qsd"].get("to"):
            results["targets"] += NotifyGatewayAPI.parse_phone_no(
                results["qsd"]["to"]
            )

        # Region
        if results["qsd"].get("region"):
            results["region"] = NotifyGatewayAPI.unquote(
                results["qsd"]["region"]
            )

        # Priority
        if results["qsd"].get("priority"):
            results["priority"] = NotifyGatewayAPI.unquote(
                results["qsd"]["priority"]
            )

        # Batch Mode
        if results["qsd"].get("batch"):
            results["batch"] = parse_bool(results["qsd"]["batch"])

        return results
