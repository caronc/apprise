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

# To use this service you will need a Faraz SMS account from their website
# at https://farazsms.com/
#
# Official Web Service Documentation: https://docs.farazsms.com/
#
# After you've established your account you can generate an API Key from your
# panel under "Web Service" -> "Access Keys" and use one of your assigned
# sender line numbers (e.g., 90008361 or 3000505).

from __future__ import annotations

from json import dumps, loads
import re
from typing import Any, Optional, Union
from uuid import uuid4

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import (
    is_phone_no,
    parse_bool,
    parse_choice,
    parse_phone_no,
    validate_regex,
)
from .base import NotifyBase


class FarazSMSNumberFormat:
    """Defines the supported digit formatting options for Faraz SMS."""

    # Digits are shown as 0123456789
    ENGLISH = "english"

    # Digits are shown in Persian script
    PERSIAN = "persian"


# Define our supported number formats
FARAZSMS_NUMBER_FORMATS = (
    FarazSMSNumberFormat.ENGLISH,
    FarazSMSNumberFormat.PERSIAN,
)

# An Iranian mobile number, with or without its country code or leading zero.
# A number starting with + or 00 must carry Iran's country code (98).
IS_IRAN_MOBILE = re.compile(r"^(?:(?:\+|00)?98)?0?(?P<line>9[0-9]{9})$")

# A request can be accepted and still never be sent. These are the states
# found in the response that identify this.
FARAZSMS_FAILED_STATES = (
    "insufficient-balance",
    "cancelled",
    "rejected",
)

# Extend HTTP Error Messages
FARAZSMS_HTTP_ERROR_MAP = {
    400: "Bad Request - One or more parameters are missing or invalid.",
    401: "Unauthorized - The API Key provided is invalid or expired.",
    402: "Insufficient account balance to send the SMS.",
    403: "Forbidden - Access denied for the provided API Key or line number.",
    422: "Unprocessable Entity - Invalid recipient, line number, or payload.",
    429: "Too Many Requests - Rate limit exceeded.",
}


class NotifyFarazSMS(NotifyBase):
    """A wrapper for Faraz SMS Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Faraz SMS"

    # The services URL
    service_url = "https://farazsms.com/"

    # All notification requests are secure
    secure_protocol = "farazsms"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/farazsms/"

    # Faraz SMS simple SMS REST endpoint
    notify_url = "https://api.iranpayamak.com/ws/v1/sms/simple"

    # Faraz SMS does not publish a rate limit for sending; keep a small gap
    # between requests
    request_rate_per_sec = 0.20

    # The maximum number of recipients placed in a single batch request
    default_batch_size = 100

    # The maximum length of the body
    body_maxlen = 160

    # A title can not be used for SMS Messages.  Setting this to zero will
    # cause any title (if defined) to get placed into the message body.
    title_maxlen = 0

    # Define object templates
    templates = ("{schema}://{apikey}/{from_phone}/{targets}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "required": True,
                "private": True,
                "regex": (r"^[^\s]{1,128}$", None),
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
                "alias_of": "from_phone",
            },
            "to": {
                "alias_of": "targets",
            },
            "batch": {
                "name": _("Batch Mode"),
                "type": "bool",
                "default": False,
            },
            "number_format": {
                "name": _("Number Format"),
                "type": "choice:string",
                "values": FARAZSMS_NUMBER_FORMATS,
                "default": FarazSMSNumberFormat.ENGLISH,
            },
        },
    )

    def __init__(
        self,
        apikey: Optional[str] = None,
        source: Optional[str] = None,
        targets: Optional[Union[str, list[str]]] = None,
        batch: Optional[bool] = None,
        number_format: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize Faraz SMS Object."""
        super().__init__(**kwargs)

        # API Key (required for the case-sensitive Api-Key HTTP header)
        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            # The key itself is left out so it never reaches a log
            msg = "An invalid Faraz SMS API Key was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Sender line number (dedicated or shared service line, e.g. 90008361)
        result = is_phone_no(source, min_len=3)
        if not result:
            msg = (
                "The Faraz SMS source line number specified "
                f"({source}) is invalid."
            )
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        self.source = result["full"]

        # Define whether or not we should operate in batch mode
        self.batch = (
            self.template_args["batch"]["default"]
            if batch is None
            else bool(batch)
        )

        # Setup our number_format (english or persian)
        self.number_format = (
            self.template_args["number_format"]["default"]
            if number_format is None
            else parse_choice(number_format, FARAZSMS_NUMBER_FORMATS)
        )
        if not self.number_format:
            msg = (
                "The Faraz SMS number_format specified "
                f"({number_format}) is invalid."
            )
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Parse our targets
        self.targets = []

        # Phone numbers that are not valid, kept so url() writes them back
        self.invalid_targets = []

        for target in parse_phone_no(targets):
            # Faraz SMS only accepts Iranian mobiles. Any other number is
            # dropped so it can not fail the batch it would be sent in.
            # The + is kept for this check, as it tells a foreign number apart
            # from a local one holding the same digits.
            mobile = (
                IS_IRAN_MOBILE.match(re.sub(r"[^0-9+]+", "", target))
                if is_phone_no(target)
                else None
            )
            if not mobile:
                self.logger.warning(
                    "Dropped invalid Iranian mobile # (%s) specified.", target
                )
                self.invalid_targets.append(target)
                continue

            # Mobiles must be written as 09XXXXXXXXX
            self.targets.append(f"0{mobile.group('line')}")

        # The same mobile can be written several ways; only notify it once
        self.targets = list(dict.fromkeys(self.targets))

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform Faraz SMS Notification."""

        if not self.targets:
            # There were no targets to notify
            self.logger.warning("There are no Faraz SMS targets to notify.")
            return False

        # Send in batches if identified to do so
        batch_size = 1 if not self.batch else self.default_batch_size

        # Error tracking (used for function return)
        has_error = False

        # Prepare our headers (Api-Key is case-sensitive)
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Api-Key": self.apikey,
        }

        # Prepare our base payload
        payload = {
            "text": body,
            "line_number": self.source,
            "number_format": self.number_format,
            # Populated per request in the loop below
            "recipients": [],
        }

        # Split targets into batches
        batches = [
            self.targets[index : index + batch_size]
            for index in range(0, len(self.targets), batch_size)
        ]

        for batch in batches:
            # Filter out targets that already accepted this message so
            # a retry does not deliver it twice.
            pending = [t for t in batch if not self.is_delivered(t)]
            if not pending:
                continue

            payload["recipients"] = pending
            p_targets = ", ".join(pending)

            # The Idempotency-Key is kept across retries of this
            # notification. Faraz SMS uses it to avoid sending (and charging
            # for) a batch twice when a retry follows a lost response.
            key = ("idempotency", tuple(pending))
            idempotency_key = self.recall(key)
            if idempotency_key is None:
                idempotency_key = str(uuid4())
                self.remember(key, idempotency_key)

            headers["Idempotency-Key"] = idempotency_key

            # Some Debug Logging
            self.logger.debug(
                "Faraz SMS POST URL: %s (cert_verify=%s)",
                self.notify_url,
                self.verify_certificate,
            )
            self.logger.debug("Faraz SMS Payload: %s", payload)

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

                # Attempt to parse JSON response for error reporting
                try:
                    json_response = loads(r.content)

                except (AttributeError, TypeError, ValueError):
                    # Without a readable answer, this is handled as a
                    # failure below
                    json_response = {}

                if not isinstance(json_response, dict):
                    # Anything but an object holds nothing we can use
                    json_response = {}

                # The state of our request once it was accepted
                data = json_response.get("data")
                state = data.get("status") if isinstance(data, dict) else None

                # A good HTTP code is not enough; the service must also confirm
                # that it accepted our message
                api_error = (
                    json_response.get("status") != "success"
                    or state in FARAZSMS_FAILED_STATES
                )

                if (
                    r.status_code
                    not in (
                        requests.codes.created,
                        requests.codes.ok,
                    )
                    or api_error
                ):
                    # Prefer the reason given to us by the service
                    status_str = (
                        json_response.get("message")
                        or state
                        or NotifyBase.http_response_code_lookup(
                            r.status_code, FARAZSMS_HTTP_ERROR_MAP
                        )
                    )

                    self.logger.warning(
                        "Failed to send Faraz SMS notification to %s: "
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

                # If we reach here; the message was sent
                self.logger.info(
                    "Sent Faraz SMS notification to %s.", p_targets
                )
                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending Faraz SMS "
                    "notification to %s.",
                    p_targets,
                )
                self.logger.debug("Socket Exception: %s", str(e))

                # Mark our failure
                has_error = True
                continue

            # Delivered; a retry can safely skip these targets.
            for target in pending:
                self.mark_delivered(target)

        return not has_error

    @property
    def url_identifier(self) -> tuple[str, str, str]:
        """Returns all of the identifiers that make this URL unique from
        another similar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.source, self.apikey)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {
            "batch": "yes" if self.batch else "no",
            "number_format": self.number_format,
        }

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        return "{schema}://{apikey}/{source}/{targets}?{params}".format(
            schema=self.secure_protocol,
            apikey=self.pprint(self.apikey, privacy, safe=""),
            source=NotifyFarazSMS.quote(self.source, safe="+"),
            # Refused phone numbers are written back after the valid ones
            targets="/".join(
                NotifyFarazSMS.quote(x, safe="")
                for x in self.targets + self.invalid_targets
            ),
            params=NotifyFarazSMS.urlencode(params),
        )

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""
        batch_size = 1 if not self.batch else self.default_batch_size
        targets = len(self.targets)
        if batch_size > 1:
            targets = int(targets / batch_size) + (
                1 if targets % batch_size else 0
            )
        return targets if targets > 0 else 1

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Get our path entries
        entries = NotifyFarazSMS.split_path(results["fullpath"])

        # API Key
        if "key" in results["qsd"] and len(results["qsd"]["key"]):
            results["apikey"] = NotifyFarazSMS.unquote(results["qsd"]["key"])
            if results["host"]:
                entries.insert(0, NotifyFarazSMS.unquote(results["host"]))
        else:
            results["apikey"] = NotifyFarazSMS.unquote(results["host"])

        # Source / Sender line number
        if "from" in results["qsd"] and len(results["qsd"]["from"]):
            results["source"] = NotifyFarazSMS.unquote(results["qsd"]["from"])
        elif entries:
            results["source"] = entries.pop(0)

        # Remaining path entries are recipient targets
        results["targets"] = entries

        # Support the 'to' variable so that we can support targets this way too
        # The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyFarazSMS.parse_phone_no(
                results["qsd"]["to"]
            )

        # Batch mode
        if "batch" in results["qsd"] and len(results["qsd"]["batch"]):
            results["batch"] = parse_bool(results["qsd"]["batch"])

        # Number format (english / persian)
        if "number_format" in results["qsd"] and len(
            results["qsd"]["number_format"]
        ):
            results["number_format"] = NotifyFarazSMS.unquote(
                results["qsd"]["number_format"]
            )

        return results
