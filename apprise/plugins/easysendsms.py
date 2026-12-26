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

# To use this service you will need an EasySendSMS account from their website
# at https://www.easysendsms.com
#
# After you've established your account:
#  1. Sign in and open your Account Settings.
#  2. Generate a REST API Key.
#  3. Choose a Sender ID your account is permitted to use.
#
#  Your Apprise URL should be assembled as:
#     easysendsms://{apikey}/{sender}/{phone_no}
#
# Resources:
# - https://www.easysendsms.com/rest-api

from __future__ import annotations

from json import dumps, loads
from typing import Any, Optional, Union

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import (
    is_phone_no,
    parse_bool,
    parse_phone_no,
    validate_regex,
)
from .base import NotifyBase

# The characters of the GSM 03.38 alphabet and its extension table. A message
# holding anything else must be sent as Unicode.
GSM_CHARACTERS = frozenset(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ"
    " !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿"
    "abcdefghijklmnopqrstuvwxyzäöñüà"
    "\f^{}\\[~]|€"
)

# Extend HTTP Error Messages
# Based on: https://www.easysendsms.com/rest-api
EASYSENDSMS_HTTP_ERROR_MAP = {
    400: "Bad Request - One or more parameters are missing or invalid.",
    401: "Unauthorized - The API Key is missing or invalid.",
    402: "Insufficient account credits to send the SMS.",
    403: "Forbidden - The account, API Key or IP address is not permitted.",
    429: "Too Many Requests - Rate limit exceeded.",
}


class NotifyEasySendSMS(NotifyBase):
    """A wrapper for EasySendSMS Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "EasySendSMS"

    # The services URL
    service_url = "https://www.easysendsms.com"

    # All notification requests are secure
    secure_protocol = "easysendsms"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/easysendsms/"

    # EasySendSMS REST API endpoint
    notify_url = "https://restapi.easysendsms.app/v1/rest/sms/send"

    # EasySendSMS accepts 30 requests per second for each account
    request_rate_per_sec = 0.04

    # The maximum number of recipients placed in a single batch request
    default_batch_size = 30

    # A title can not be used for SMS Messages.  Setting this to zero will
    # cause any title (if defined) to get placed into the message body.
    title_maxlen = 0

    # Define object templates
    templates = ("{schema}://{apikey}/{sender}/{targets}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "private": True,
                "required": True,
                # The key is sent as an HTTP header, so it must be plain ASCII
                "regex": (r"^[!-~]{1,128}$", None),
            },
            "sender": {
                "name": _("Sender ID"),
                "type": "string",
                "required": True,
                # Up to 15 digits, or up to 11 characters of text
                "regex": (r"^(\+?[0-9]{1,15}|.{1,11})$", None),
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
                "required": True,
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "key": {"alias_of": "apikey"},
            "from": {"alias_of": "sender"},
            "to": {"alias_of": "targets"},
            "unicode": {
                # Send every message as Unicode, with its shorter limit
                "name": _("Unicode Characters"),
                "type": "bool",
                "default": False,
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
        sender: Optional[str] = None,
        targets: Optional[Union[str, list[str]]] = None,
        unicode: Optional[bool] = None,
        batch: Optional[bool] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize EasySendSMS Object."""
        super().__init__(**kwargs)

        # API Key (associated with your account)
        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            # The key itself is left out so it never reaches a log
            msg = "An invalid EasySendSMS API Key was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The Sender ID shown to the person receiving the message
        self.sender = validate_regex(
            sender, *self.template_tokens["sender"]["regex"]
        )
        if not self.sender:
            msg = f"The EasySendSMS Sender ID specified ({sender}) is invalid."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Prepare our Unicode flag
        self.unicode = (
            self.template_args["unicode"]["default"]
            if unicode is None
            else parse_bool(unicode)
        )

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
            # Some countries have short numbers, even with their country code
            result = is_phone_no(target, min_len=7)
            if not result:
                self.logger.warning(
                    "Dropped invalid phone # (%s) specified.", target
                )
                self.invalid_targets.append(target)
                continue

            # EasySendSMS expects digits only, without a leading +
            self.targets.append(result["full"])

        # The same number can be written several ways; only notify it once
        self.targets = list(dict.fromkeys(self.targets))

    @property
    def body_maxlen(self) -> int:
        """The maximum allowable characters allowed in the body per message."""
        # A message can use 5 SMS parts.  Each one holds 67 Unicode characters
        # or 153 plain text characters.
        return 335 if self.unicode else 765

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform EasySendSMS Notification."""

        if not self.targets:
            # There were no targets to notify
            self.logger.warning("There are no EasySendSMS targets to notify.")
            return False

        # Send in batches if identified to do so
        batch_size = 1 if not self.batch else self.default_batch_size

        # Error tracking (used for function return)
        has_error = False

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "apikey": self.apikey,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        # Prepare our payload
        payload = {
            "from": self.sender,
            # Populated per request in the loop below
            "to": None,
            "text": body,
            # 0 is plain text (GSM), and 1 is Unicode.  Text that does not fit
            # the GSM alphabet is always sent as Unicode so it stays readable.
            "type": (
                "1"
                if self.unicode or not GSM_CHARACTERS.issuperset(body)
                else "0"
            ),
        }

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

            # An earlier attempt may have been accepted without telling us, so
            # a retry leaves these targets alone
            if self.recall(("no-retry", index)):
                has_error = True
                continue

            # Multiple phone numbers are separated with a comma
            payload["to"] = ",".join(pending)
            p_targets = ", ".join(pending)

            # Some Debug Logging
            self.logger.debug(
                "EasySendSMS POST URL: %s (cert_verify=%s)",
                self.notify_url,
                self.verify_certificate,
            )
            self.logger.debug("EasySendSMS Payload: %s", payload)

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

                try:
                    content = loads(r.content)

                except (AttributeError, TypeError, ValueError):
                    # Without a readable answer, this is handled as a
                    # failure below
                    content = {}

                if not isinstance(content, dict):
                    # Anything but an object holds nothing we can use
                    content = {}

                # One entry is returned for each phone number, in the order
                # they were sent
                results = content.get("messageIds")

                # A good HTTP code is not enough; the service must also report
                # back on every phone number
                if (
                    r.status_code != requests.codes.ok
                    or content.get("status") != "OK"
                    or not isinstance(results, list)
                    or len(results) != len(pending)
                ):
                    # Prefer the reason given to us by the service
                    status_str = content.get(
                        "description"
                    ) or self.http_response_code_lookup(
                        r.status_code, EASYSENDSMS_HTTP_ERROR_MAP
                    )

                    self.logger.warning(
                        "Failed to send EasySendSMS notification to %s: "
                        "%s%serror=%s.",
                        p_targets,
                        status_str,
                        ", " if status_str else "",
                        r.status_code,
                    )

                    self.logger.debug(
                        "Response Details:\r\n%r", (r.content or b"")[:2000]
                    )

                    # EasySendSMS asks that a message is not sent again after
                    # one of its server errors
                    if r.status_code >= requests.codes.internal_server_error:
                        self.remember(("no-retry", index), True)

                    # Mark our failure
                    has_error = True
                    continue

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending EasySendSMS "
                    "notification to %s.",
                    p_targets,
                )
                self.logger.debug("Socket Exception: %s", str(e))

                # The message may have been accepted when only the answer to
                # it was lost, so it is not sent again
                if isinstance(e, requests.ReadTimeout):
                    self.remember(("no-retry", index), True)

                # Mark our failure
                has_error = True
                continue

            for target, result in zip(pending, results):
                # An accepted phone number reads "OK: <id>", and a refused one
                # reads "ERR: <code>"
                if not str(result).startswith("OK"):
                    self.logger.warning(
                        "EasySendSMS did not accept %s: %s.", target, result
                    )

                    # Mark our failure
                    has_error = True
                    continue

                self.logger.info(
                    "Sent EasySendSMS notification to %s.", target
                )

                # Delivered; a retry can safely skip this target.
                self.mark_delivered(target)

        return not has_error

    @property
    def url_identifier(self) -> tuple[str, str, str]:
        """Returns all of the identifiers that make this URL unique from
        another similar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.apikey, self.sender)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {
            "unicode": "yes" if self.unicode else "no",
            "batch": "yes" if self.batch else "no",
        }

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        return "{schema}://{apikey}/{sender}/{targets}?{params}".format(
            schema=self.secure_protocol,
            apikey=self.pprint(self.apikey, privacy, safe=""),
            sender=self.quote(self.sender, safe=""),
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

        # Get our path entries
        entries = NotifyBase.split_path(results["fullpath"])
        host = NotifyBase.unquote(results["host"])

        # API Key
        if results["qsd"].get("key"):
            results["apikey"] = results["qsd"]["key"]
            if host:
                # The host is then the first of our remaining entries
                entries.insert(0, host)

        else:
            results["apikey"] = host

        # Sender ID
        if results["qsd"].get("from"):
            results["sender"] = results["qsd"]["from"]

        elif entries:
            results["sender"] = entries.pop(0)

        # Remaining path entries are our targets
        results["targets"] = entries

        # Support the 'to' variable so that we can support targets this way too
        # The 'to' makes it easier to use yaml configuration
        if results["qsd"].get("to"):
            results["targets"] += parse_phone_no(results["qsd"]["to"])

        # Unicode Characters
        if results["qsd"].get("unicode"):
            results["unicode"] = parse_bool(results["qsd"]["unicode"])

        # Batch Mode
        if results["qsd"].get("batch"):
            results["batch"] = parse_bool(results["qsd"]["batch"])

        return results
