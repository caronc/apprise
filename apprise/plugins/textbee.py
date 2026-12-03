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

# textbee sends each text from your own Android device, from your own
# number, so the people you notify see a number they know and can reply
# to it.
#     https://textbee.dev
#
#  1. Sign up at https://textbee.dev, install the textbee app on your
#     Android device (https://textbee.dev/download) and connect it to your
#     account.  The dashboard walks you through it.
#  2. Create an API key in the dashboard.
#
#  Your Apprise URL should be assembled as:
#     textbee://{apikey}/{to_phone}
#     textbee://{apikey}/{to_phone1}/{to_phone2}/{to_phoneN}
#
#  Every request goes to https://api.textbee.dev over https.
#
#  Write each phone number with its country code (+15555550123).  A number
#  written without one is sent as written, and your device reads it in the
#  country of its SIM.  Short codes (such as 900) work too.
#
#  textbee sends from your default device.  When more than one device is
#  connected to your account, ?device= picks the one that sends.  Copy its
#  Device ID from the device list in the textbee dashboard.
#
#  ?sim=2 sends from the second SIM of a dual SIM device (?sim=1 is the
#  first one).  The device needs textbee app 2.10.0 or later for this.
#
#  ?delay= sends the text later.  It takes a duration counted from the
#  moment of the notification (30m, 2h, 1d, 1h30m or 45s), or a fixed time
#  in ISO 8601 (2026-12-24T09:00:00Z).  A time written without an offset is
#  read in the ?tz= time zone, or in the system's time zone (with its
#  summer time rules) when ?tz= is not set.  ?schedule= is another name for
#  it.
#
#  Up to 50 phone numbers go in one request; ?batch=no sends one request
#  per phone number instead.
#
#  Each request carries an Idempotency-Key that stays the same when
#  ?retry= sends it again.  textbee uses the key to avoid sending a batch
#  twice when a retry follows a lost response.
#
#  Attachments are not supported.
#
# Resources:
# - https://textbee.dev/docs

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from json import dumps, loads
import re
from typing import Any, Optional
from uuid import uuid4
from zoneinfo import ZoneInfo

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

# Extend HTTP Error Messages; textbee's own explanation is shown instead
# whenever it gives one
TEXTBEE_HTTP_ERROR_MAP = {
    400: "Bad Request - Check the phone numbers, the message and options.",
    401: "Unauthorized - The API Key is missing or invalid.",
    403: "Forbidden - This API Key may not send messages.",
    404: (
        "Not Found - The device was not found on this account; check the "
        "Device ID."
    ),
    409: "Conflict - An earlier attempt is still being processed.",
    422: "Unprocessable Entity - The Idempotency-Key was reused.",
    429: "Too Many Requests - A message limit of your plan was reached.",
}

# What an error response holds when it only names the status code; the
# text above says more
TEXTBEE_STATUS_NAMES = (
    "bad request",
    "unauthorized",
    "forbidden",
    "not found",
    "conflict",
    "unprocessable entity",
    "too many requests",
)

# A phone number written with its leading + (international format)
IS_INTERNATIONAL = re.compile(r"^[\s(]*\+")

# The textbee API, written out as the host
IS_TEXTBEE_HOST = re.compile(r"^api\.textbee\.dev\.?$", re.I)

# A ?delay= duration such as 30m, 2h, 1d, 1h30m or 45s
TEXTBEE_DELAY_DURATION = re.compile(
    r"^(?:(?P<days>\d{1,5})d)?(?:(?P<hours>\d{1,5})h)?"
    r"(?:(?P<minutes>\d{1,5})m)?(?:(?P<seconds>\d{1,5})s)?$",
    re.I,
)

# A ?delay= time in ISO 8601 such as 2026-12-24T09:00:00Z
TEXTBEE_DELAY_TIME = re.compile(
    r"^(?P<date>\d{4}-\d{2}-\d{2})[T ](?P<clock>\d{2}:\d{2})"
    r"(?::(?P<second>\d{2})(?:\.(?P<fraction>\d+))?)?"
    r"(?P<offset>Z|[+-]\d{2}:?\d{2})?$",
    re.I,
)


class NotifyTextbee(NotifyBase):
    """A wrapper for textbee Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "textbee"

    # The services URL
    service_url = "https://textbee.dev"

    # The secure protocol; textbee is always reached over https
    secure_protocol = "textbee"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/textbee/"

    # textbee uses the http protocol with JSON requests
    notify_url = "https://api.textbee.dev/api/v1/gateway/send-sms"

    # textbee allows 500 requests a minute and queues each one for the
    # device, so a short pause keeps bursts in check
    request_rate_per_sec = 0.2

    # textbee takes up to 50 phone numbers in one request on every plan
    default_batch_size = 50

    # The maximum length of the body; textbee takes up to 9000 bytes, and
    # 1500 characters fit in that whatever they are (an emoji is 6 bytes)
    body_maxlen = 1500

    # A title can not be used for SMS Messages.  Setting this to zero will
    # cause any title (if defined) to get placed into the message body.
    title_maxlen = 0

    # Define object templates
    templates = ("{schema}://{apikey}/{targets}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[a-z0-9_-]{1,128}$", "i"),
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
            "to": {
                "alias_of": "targets",
            },
            "device": {
                "name": _("Device ID"),
                "type": "string",
                "regex": (r"^[0-9a-f]{24}$", "i"),
            },
            "sim": {
                "name": _("SIM Slot"),
                "type": "int",
                "min": 1,
                "max": 8,
            },
            "delay": {
                "name": _("Delay"),
                "type": "string",
            },
            "schedule": {
                "alias_of": "delay",
            },
            "batch": {
                "name": _("Batch Mode"),
                "type": "bool",
                "default": True,
            },
        },
    )

    def __init__(
        self,
        apikey: Optional[str] = None,
        targets: Optional[Any] = None,
        device: Optional[str] = None,
        sim: Optional[Any] = None,
        delay: Optional[str] = None,
        batch: Optional[bool] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize textbee Object."""
        super().__init__(**kwargs)

        # Our API Key
        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            # A mistyped key can still be a real one, so it is never shown
            msg = "An invalid textbee API Key was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The device that sends; textbee uses your default device when it
        # is not given, and so it does when the value is blank
        self.device = None
        if device and str(device).strip():
            self.device = validate_regex(
                device, *self.template_args["device"]["regex"]
            )
            if not self.device:
                msg = f"An invalid textbee Device ID ({device}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            # textbee writes its Device IDs in lower case
            self.device = self.device.lower()

        # The SIM that sends, counted from 1 as the device shows it; the
        # device's default SIM is used when it is not given
        self.sim = None
        if sim is not None and str(sim).strip():
            value = str(sim).strip()
            low = self.template_args["sim"]["min"]
            high = self.template_args["sim"]["max"]
            if not (value.isdecimal() and low <= int(value) <= high):
                msg = f"An invalid textbee SIM ({sim}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            self.sim = int(value)

        # When to send; a duration is counted from each notification, while
        # a fixed time is the same for all of them.  Blank means send now.
        self.delay = None
        self.delay_duration = None
        self.delay_time = None
        if delay is not None and str(delay).strip():
            # Kept as written for url()
            self.delay = str(delay).strip()

            duration = TEXTBEE_DELAY_DURATION.match(self.delay)
            fixed = TEXTBEE_DELAY_TIME.match(self.delay)
            if duration:
                self.delay_duration = timedelta(
                    **{
                        unit: int(amount or 0)
                        for unit, amount in duration.groupdict().items()
                    }
                )

            elif fixed:
                # Python 3.9 can not read every form ISO 8601 allows, so
                # the time is written out in one it can
                fraction = (fixed.group("fraction") or "")[:6].ljust(6, "0")
                offset = (fixed.group("offset") or "").upper()
                if offset == "Z":
                    offset = "+00:00"

                elif offset and ":" not in offset:
                    offset = f"{offset[:3]}:{offset[3:]}"

                try:
                    when = datetime.fromisoformat(
                        "{date}T{clock}:{second}.{fraction}{offset}".format(
                            date=fixed.group("date"),
                            clock=fixed.group("clock"),
                            second=fixed.group("second") or "00",
                            fraction=fraction,
                            offset=offset,
                        )
                    )

                    if when.tzinfo is None and (
                        kwargs.get("tz") or isinstance(self.tzinfo, ZoneInfo)
                    ):
                        # A time without an offset is read in the time zone
                        # that was asked for
                        when = when.replace(tzinfo=self.tzinfo)

                    # A time still without an offset is read in the
                    # system's time zone, with its summer time rules.  The
                    # default time zone is a fixed offset, so it would be
                    # an hour off for half of the year.
                    self.delay_time = when.astimezone(timezone.utc)

                except (OSError, OverflowError, ValueError):
                    # Not a real date or time (such as month 13), or one the
                    # system can not place in its time zone
                    pass

            # A duration of zero is no delay at all
            if not (self.delay_duration or self.delay_time):
                msg = f"An invalid textbee delay ({delay}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # Send up to 50 phone numbers in one request, or one at a time
        self.batch = (
            self.template_args["batch"]["default"]
            if batch is None
            else parse_bool(batch, self.template_args["batch"]["default"])
        )

        # The phone numbers we will notify, as textbee reads them: with a
        # leading + when written with their country code
        self.targets = []

        # Anything we could not make sense of; kept for url()
        self.invalid_targets = []

        for target in parse_phone_no(targets):
            # Parse each phone number we found; short codes are allowed
            result = is_phone_no(target, min_len=3)
            if not result:
                self.logger.warning(
                    "Dropped invalid textbee phone # (%s) specified.",
                    target,
                )
                self.invalid_targets.append(target)
                continue

            # A number without its + is left for the device to read in the
            # country of its SIM; no country code is ever added to it
            self.targets.append(
                ("+" if IS_INTERNATIONAL.match(target) else "")
                + result["full"]
            )

        return

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform textbee Notification."""

        if not self.targets:
            # We have nothing to notify
            self.logger.warning("There are no textbee targets to notify.")
            return False

        # The time textbee sends at.  It is worked out once, so every batch,
        # every piece of a split message and every retry of this
        # notification asks for the same time.
        scheduled_at = None
        if self.delay:
            scheduled_at = self.recall(("delay",), per_message=True)
            if scheduled_at is None:
                scheduled_at = self._scheduled_at()
                if not scheduled_at:
                    # The time has passed; it is never sent now instead
                    return False

                self.remember(("delay",), scheduled_at, per_message=True)

        # error tracking (used for function return)
        has_error = False

        # Send in batches if identified to do so
        batch_size = self.default_batch_size if self.batch else 1

        for index in range(0, len(self.targets), batch_size):
            # The phone numbers in this request
            batch = self.targets[index : index + batch_size]

            # Skip a batch that textbee already accepted so a retry does
            # not send it twice.
            key = tuple(batch)
            if self.is_delivered(key):
                continue

            # Prepare our payload
            payload = {
                "message": body,
                "recipients": batch,
            }

            if self.device:
                payload["deviceId"] = self.device

            if self.sim:
                # textbee counts its SIM slots from 0
                payload["simSlotIndex"] = self.sim - 1

            if scheduled_at:
                payload["scheduledAt"] = scheduled_at

            # The Idempotency-Key is kept across retries of this
            # notification.  textbee uses the key to avoid sending a batch
            # twice when a retry follows a lost response.
            idempotency_key = self.recall(("idempotency", key))
            if idempotency_key is None:
                idempotency_key = str(uuid4())
                self.remember(("idempotency", key), idempotency_key)

            # Some Debug Logging
            self.logger.debug("textbee Payload: %s", payload)

            okay, data = self._send(payload, idempotency_key)
            if not okay:
                # Mark our failure; the next batch is still sent
                has_error = True
                continue

            # A successful response looks like:
            # {"data": {"success": true, "smsBatchId": "...",
            #           "recipientCount": 2,
            #           "warning": {"code": "...", "message": "..."}}}
            warning = data.get("warning")
            if isinstance(warning, dict) and warning.get("message"):
                self.logger.warning(
                    "textbee accepted the notification with a warning: %s",
                    warning["message"],
                )

            # The batch exists and textbee keeps trying to reach the device
            # for these, so they are not counted as a failure
            failures = data.get("failureCount")
            if (
                isinstance(failures, int)
                and not isinstance(failures, bool)
                and failures > 0
            ):
                self.logger.warning(
                    "textbee could not reach the device for %d message(s) "
                    "yet.",
                    failures,
                )

            if data.get("estimatedCompletionAt"):
                self.logger.info(
                    "textbee expects to finish sending by %s.",
                    data["estimatedCompletionAt"],
                )

            # The id textbee gave this batch, for its dashboard
            batch_id = data.get("smsBatchId")
            self.logger.info(
                "Sent textbee notification to %d phone number(s)%s.",
                len(batch),
                f" (batch {batch_id})" if batch_id else "",
            )

            # Delivered; a retry can safely skip this batch.
            self.mark_delivered(key)

        return not has_error

    def _scheduled_at(self) -> Optional[str]:
        """Return the time ?delay= asks textbee to send at, in UTC, or
        ``None`` when its fixed time has already passed."""

        now = datetime.now(timezone.utc)
        if self.delay_duration:
            when = now + self.delay_duration

        elif self.delay_time > now:
            when = self.delay_time

        else:
            self.logger.warning(
                "The textbee delay time (%s) has passed; nothing was sent.",
                self.delay,
            )
            return None

        # textbee reads times such as 2026-12-24T08:00:00.000Z
        return when.isoformat(timespec="milliseconds").replace("+00:00", "Z")

    def _send(
        self, payload: dict[str, Any], idempotency_key: str
    ) -> tuple[bool, dict[str, Any]]:
        """POST ``payload`` to textbee and return whether it was accepted,
        with the details it gave."""

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "x-api-key": self.apikey,
            # The same on every attempt of this batch
            "Idempotency-Key": idempotency_key,
        }

        # Some Debug Logging
        self.logger.debug(
            "textbee POST URL: %s (cert_verify=%r)",
            self.notify_url,
            self.verify_certificate,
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

            try:
                content = loads(r.content)

            except (AttributeError, TypeError, ValueError):
                # The response was not JSON; rely on the status code
                content = {}

            if not isinstance(content, dict):
                # Any other JSON tells us nothing we can use
                content = {}

            data = content.get("data")
            if (
                r.status_code in (requests.codes.ok, requests.codes.created)
                and isinstance(data, dict)
                and data.get("success") is not False
            ):
                if str(r.headers.get("Idempotent-Replayed")).lower() == "true":
                    # An earlier attempt was accepted; nothing was sent now
                    self.logger.debug(
                        "textbee returned its answer to an earlier attempt."
                    )

                # We were successful
                return (True, data)

            # We had a problem
            status_str = NotifyTextbee.http_response_code_lookup(
                r.status_code, TEXTBEE_HTTP_ERROR_MAP
            )

            # An error response looks like one of:
            # {"success": false, "error": "Device not found"}
            # {"error": "Unauthorized", "code": "AUTH_INVALID"}
            # {"message": "You have reached your daily limit ...",
            #  "hasReachedLimit": true}
            # {"message": ["simSlotIndex must not be greater than 7"],
            #  "error": "Bad Request", "statusCode": 400}
            #
            # textbee explains most refusals in a sentence; it says more
            # than the status code does.  "message" comes first, as "error"
            # then only names the status code.  A sentence that only names
            # the status code is skipped for our own text.
            message = content.get("message")
            if isinstance(message, list):
                # Each detail of a request that failed validation
                message = "; ".join(str(m).rstrip(".") for m in message)

            for sentence in (message, content.get("error")):
                if not isinstance(sentence, str):
                    continue

                text = sentence.strip().rstrip(".")
                if text and text.lower() not in TEXTBEE_STATUS_NAMES:
                    status_str = text
                    break

            else:
                if r.status_code in (
                    requests.codes.ok,
                    requests.codes.created,
                ):
                    # textbee did not confirm it, or something other than
                    # textbee answered (such as a proxy)
                    status_str = "The response was not a textbee confirmation"

            self.logger.warning(
                "Failed to send textbee notification to %d phone number(s): "
                "%s%serror=%s.",
                len(payload["recipients"]),
                status_str,
                ", " if status_str else "",
                r.status_code,
            )

            self.logger.debug(
                "Response Details:\r\n%r", (r.content or b"")[:2000]
            )
            return (False, {})

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending textbee notification."
            )
            self.logger.debug("Socket Exception: %s", str(e))
            return (False, {})

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.apikey, self.device)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Our URL parameters
        params = {
            "batch": "yes" if self.batch else "no",
        }

        if self.device:
            params["device"] = self.device

        if self.sim:
            params["sim"] = str(self.sim)

        if self.delay:
            # As written, not the time it last worked out to
            params["delay"] = self.delay

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        return "{schema}://{apikey}/{targets}?{params}".format(
            schema=self.secure_protocol,
            apikey=self.pprint(self.apikey, privacy, safe=""),
            targets="/".join(
                [
                    NotifyTextbee.quote(x, safe="+")
                    for x in self.targets + self.invalid_targets
                ]
            ),
            params=NotifyTextbee.urlencode(params),
        )

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""

        # Each request counts once; always return 1 at least
        batch_size = self.default_batch_size if self.batch else 1
        return max(1, -(-len(self.targets) // batch_size))

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Our phone numbers are in the path
        results["targets"] = NotifyTextbee.split_path(results["fullpath"])

        # The host as written (an API Key, a phone number or api.textbee.dev)
        host = NotifyTextbee.unquote(results["host"] or "")

        # api.textbee.dev itself may be written out as the host
        official = bool(IS_TEXTBEE_HOST.match(host))

        if "key" in results["qsd"] and len(results["qsd"]["key"]):
            # Allow the API Key to be given as ?key= instead; the host is
            # then a phone number to notify too, unless it is
            # api.textbee.dev itself
            results["apikey"] = NotifyTextbee.unquote(results["qsd"]["key"])
            results["targets"] = [
                *NotifyTextbee.parse_phone_no("" if official else host),
                *results["targets"],
            ]

        elif not official:
            # The host is our API Key
            results["apikey"] = host

        elif results["targets"]:
            # api.textbee.dev was written out, so the API Key leads the path
            results["apikey"] = results["targets"].pop(0)

        # textbee is always reached at api.textbee.dev, so there is no host
        # of our own; reporting one would read the API Key twice
        results["host"] = None

        # Support the 'to' variable so that we can support targets this way too
        # The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyTextbee.parse_phone_no(
                results["qsd"]["to"]
            )

        # The device that sends
        if "device" in results["qsd"] and len(results["qsd"]["device"]):
            results["device"] = NotifyTextbee.unquote(results["qsd"]["device"])

        # The SIM that sends
        if "sim" in results["qsd"] and len(results["qsd"]["sim"]):
            results["sim"] = NotifyTextbee.unquote(results["qsd"]["sim"])

        # When to send; ?schedule= is another name for ?delay=
        if "delay" in results["qsd"] and len(results["qsd"]["delay"]):
            results["delay"] = NotifyTextbee.unquote(results["qsd"]["delay"])

        elif "schedule" in results["qsd"] and len(results["qsd"]["schedule"]):
            results["delay"] = NotifyTextbee.unquote(
                results["qsd"]["schedule"]
            )

        # One request for up to 50 phone numbers, or one each; a value we
        # can not read keeps the default
        default_batch = NotifyTextbee.template_args["batch"]["default"]
        results["batch"] = parse_bool(
            results["qsd"].get("batch", default_batch), default_batch
        )

        return results
