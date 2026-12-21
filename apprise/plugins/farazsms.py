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

from json import dumps, loads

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


class FarazSMSNumberFormat:
    """Defines the supported digit formatting options for Faraz SMS."""

    ENGLISH = "english"
    PERSIAN = "persian"


FARAZSMS_NUMBER_FORMATS = (
    FarazSMSNumberFormat.ENGLISH,
    FarazSMSNumberFormat.PERSIAN,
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

    # The maximum number of recipients allowed in a single batch request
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
            },
            "from_phone": {
                "name": _("From Phone No"),
                "type": "string",
                "required": True,
                "regex": (r"^+?[0-9s)(+-]+$", "i"),
                "map_to": "source",
            },
            "target_phone": {
                "name": _("Target Phone No"),
                "type": "string",
                "prefix": "+",
                "regex": (r"^[0-9s)(+-]+$", "i"),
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
        apikey=None,
        source=None,
        targets=None,
        batch=None,
        number_format=None,
        **kwargs,
    ):
        """Initialize Faraz SMS Object."""
        super().__init__(**kwargs)

        # API Key (required for the case-sensitive Api-Key HTTP header)
        self.apikey = validate_regex(apikey)
        if not self.apikey:
            msg = f"An invalid Faraz SMS API Key ({apikey}) was specified."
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
        if number_format is None:
            self.number_format = self.template_args["number_format"]["default"]
        elif isinstance(number_format, str):
            self.number_format = next(
                (
                    f
                    for f in FARAZSMS_NUMBER_FORMATS
                    if f.startswith(number_format.strip().lower())
                ),
                None,
            )
            if not self.number_format:
                msg = (
                    "The Faraz SMS number_format specified "
                    f"({number_format}) is invalid."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)
        else:
            msg = (
                "The Faraz SMS number_format specified "
                f"({number_format}) is invalid."
            )
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Parse our targets
        self.targets = []
        for target in parse_phone_no(targets):
            result = is_phone_no(target)
            if not result:
                self.logger.warning(
                    f"Dropped invalid phone # ({target}) specified."
                )
                continue

            self.targets.append(result["full"])

        return

    def send(self, body, title="", notify_type=NotifyType.INFO, **kwargs):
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

            # Some Debug Logging
            self.logger.debug(
                "Faraz SMS POST URL:"
                f" {self.notify_url} (cert_verify={self.verify_certificate})"
            )
            self.logger.debug(f"Faraz SMS Payload: {payload}")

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
                json_response = None
                try:
                    json_response = loads(r.content) if r.content else None
                except (AttributeError, TypeError, ValueError):
                    self.logger.debug(
                        "Failed to parse Faraz SMS JSON response; body: %r",
                        (r.content or b"")[:2000],
                    )

                api_error = isinstance(json_response, dict) and str(
                    json_response.get("status", "")
                ).lower() in ("error", "false", "failed")

                if (
                    r.status_code
                    not in (
                        requests.codes.created,
                        requests.codes.ok,
                    )
                    or api_error
                ):
                    status_str = NotifyBase.http_response_code_lookup(
                        r.status_code, FARAZSMS_HTTP_ERROR_MAP
                    )

                    if isinstance(json_response, dict) and json_response.get(
                        "message"
                    ):
                        status_str = json_response["message"]

                    self.logger.warning(
                        "Failed to send Faraz SMS notification to {}: "
                        "{}{}error={}.".format(
                            p_targets,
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

                # If we reach here; the message was sent
                self.logger.info(
                    f"Sent Faraz SMS notification to {p_targets}."
                )
                self.logger.debug(f"Response Details:\r\n{r.content}")

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending Faraz SMS:"
                    f"{p_targets} notification."
                )
                self.logger.debug(f"Socket Exception: {e!s}")

                # Mark our failure
                has_error = True
                continue

            # Delivered; a retry can safely skip these targets.
            for target in pending:
                self.mark_delivered(target)

        return not has_error

    @property
    def url_identifier(self):
        """Returns all of the identifiers that make this URL unique from
        another similar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.source, self.apikey)

    def url(self, privacy=False, *args, **kwargs):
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
            targets="/".join(
                [NotifyFarazSMS.quote(x, safe="+") for x in self.targets]
            ),
            params=NotifyFarazSMS.urlencode(params),
        )

    def __len__(self):
        """Returns the number of targets associated with this notification."""
        batch_size = 1 if not self.batch else self.default_batch_size
        targets = len(self.targets)
        if batch_size > 1:
            targets = int(targets / batch_size) + (
                1 if targets % batch_size else 0
            )
        return targets if targets > 0 else 1

    @staticmethod
    def parse_url(url):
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
