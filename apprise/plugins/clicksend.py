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

# To use this plugin, simply signup with clicksend:
#  https://www.clicksend.com/
#
# You're done at this point, you only need to know your user/pass that
# you signed up with.

#  The following URLs would be accepted by Apprise:
#   - clicksend://{user}:{password}@{phoneno}
#   - clicksend://{user}:{password}@{phoneno1}/{phoneno2}

# The API reference used to build this plugin was documented here:
#  https://developers.clicksend.com/docs/rest/v3/
#
from json import dumps
from typing import Any, Optional, Union

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..url import PrivacyMode
from ..utils.json import requests_json_payload
from ..utils.parse import is_phone_no, parse_bool, parse_phone_no
from .base import NotifyBase

# Extend HTTP Error Messages
CLICKSEND_HTTP_ERROR_MAP = {
    401: "Unauthorized - Invalid Token.",
}

# The status of a message that ClickSend accepted
CLICKSEND_ACCEPTED = "SUCCESS"

# ClickSend answers with HTTP 200 even if it refuses a message.  These explain
# the statuses that a refused message can have.
#  https://developers.clicksend.com/docs
CLICKSEND_REFUSED_MAP = {
    "ACCOUNT_NOT_ACTIVATED": "The account is not activated.",
    "COUNTRY_NOT_ENABLED": "The country is not enabled on the account.",
    "EMPTY_MESSAGE": "The message is empty.",
    "INSUFFICIENT_CREDIT": "The account is out of credit.",
    "INTERNAL_ERROR": "ClickSend had an internal error.",
    "INVALID_CREDENTIALS": "The user name or API key is not valid.",
    "INVALID_RECIPIENT": "The phone number is not valid.",
    "INVALID_SENDER_ID": "The sender ID is not valid.",
    "MISSING_CREDENTIALS": "The user name or API key is missing.",
    "MISSING_REQUIRED_FIELDS": "A required field is missing.",
    "REGISTRATION_NEEDED": "The country needs a registered sender ID.",
    "SOMETHING_IS_WRONG": "ClickSend had an unknown error.",
    "THROTTLED": "The same message was just sent to this number.",
    "TOO_MANY_RECIPIENTS": "There are too many recipients.",
}


class NotifyClickSend(NotifyBase):
    """A wrapper for ClickSend Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "ClickSend"

    # The services URL
    service_url = "https://clicksend.com/"

    # The default secure protocol
    secure_protocol = "clicksend"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/clicksend/"

    # ClickSend uses the http protocol with JSON requests
    notify_url = "https://rest.clicksend.com/v3/sms/send"

    # The maximum length of the body
    body_maxlen = 160

    # A title can not be used for SMS Messages.  Setting this to zero will
    # cause any title (if defined) to get placed into the message body.
    title_maxlen = 0

    # The maximum SMS batch size accepted by the ClickSend API
    default_batch_size = 1000

    # Define object templates
    templates = ("{schema}://{user}:{apikey}@{targets}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "user": {
                "name": _("User Name"),
                "type": "string",
                "required": True,
            },
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "private": True,
                "required": True,
                "map_to": "password",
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
            "to": {
                "alias_of": "targets",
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
        targets: Optional[Union[str, list[str]]] = None,
        batch: bool = False,
        **kwargs: Any,
    ) -> None:
        """Initialize ClickSend Object."""
        super().__init__(**kwargs)

        # Prepare Batch Mode Flag
        self.batch = batch

        # Parse our targets
        self.targets = []

        if not (self.user and self.password):
            msg = "A ClickSend user/pass was not provided."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        for target in parse_phone_no(targets):
            # Validate targets and drop bad ones:
            result = is_phone_no(target)
            if not result:
                self.logger.warning(
                    f"Dropped invalid phone # ({target}) specified.",
                )
                continue

            # store valid phone number
            self.targets.append(result["full"])

        # Send once to a number that is listed twice.  ClickSend refuses a
        # message that was just sent to the same number.
        self.targets = list(dict.fromkeys(self.targets))

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform ClickSend Notification."""

        if len(self.targets) == 0:
            # There were no services to notify
            self.logger.warning("There were no ClickSend targets to notify.")
            return False

        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json; charset=utf-8",
        }

        # error tracking (used for function return)
        has_error = False

        # prepare JSON Object
        payload = {"messages": []}

        # Send in batches if identified to do so
        default_batch_size = 1 if not self.batch else self.default_batch_size

        # Retry only recipients that have not accepted the message.
        pending = [t for t in self.targets if not self.is_delivered(t)]

        for index in range(0, len(pending), default_batch_size):
            # Our batch of phone numbers
            batch = pending[index : index + default_batch_size]

            payload["messages"] = [
                {
                    "source": "php",
                    "body": body,
                    "to": f"+{to}",
                }
                for to in batch
            ]

            self.logger.debug(
                "ClickSend POST URL:"
                f" {self.notify_url} (cert_verify={self.verify_certificate!r})"
            )
            self.logger.debug(f"ClickSend Payload: {payload!s}")

            # Always call throttle before any remote server i/o is made
            self.throttle()
            try:
                r = requests.post(
                    self.notify_url,
                    data=dumps(payload),
                    auth=(self.user, self.password),
                    headers=headers,
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )
                if r.status_code != requests.codes.ok:
                    # We had a problem
                    status_str = NotifyClickSend.http_response_code_lookup(
                        r.status_code, CLICKSEND_HTTP_ERROR_MAP
                    )

                    self.logger.warning(
                        "Failed to send {} ClickSend notification{}: "
                        "{}{}error={}.".format(
                            len(payload["messages"]),
                            (
                                f" to {batch[0]}"
                                if default_batch_size == 1
                                else "(s)"
                            ),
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

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending {} ClickSend "
                    "notification(s).".format(len(payload["messages"]))
                )
                self.logger.debug(f"Socket Exception: {e!s}")

                # Mark our failure
                has_error = True
                continue

            # A message can be refused even though the request was not
            refused = self.refused_targets(r, batch)
            if refused:
                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )

                # Mark our failure; a retry sends to these numbers again
                has_error = True

            for target in batch:
                if target not in refused:
                    # Delivered; a retry can safely skip this recipient.
                    self.mark_delivered(target)

            if len(refused) < len(batch):
                self.logger.info(
                    "Sent {} ClickSend notification{}.".format(
                        len(batch) - len(refused),
                        (
                            f" to {batch[0]}"
                            if default_batch_size == 1
                            else "(s)"
                        ),
                    )
                )

        return not has_error

    def refused_targets(
        self, response: requests.Response, batch: list[str]
    ) -> set[str]:
        """Return the numbers in ``batch`` that ClickSend refused."""

        # Extract JSON Payload
        content = requests_json_payload(response)

        # The HTTP status only covers the request.  Each message has a status
        # of its own:
        # {
        #   "http_code": 200,
        #   "response_code": "SUCCESS",
        #   "data": {
        #     "messages": [
        #       {"to": "+15551234567", "status": "SUCCESS"},
        #       {"to": "+15551234568", "status": "INVALID_RECIPIENT"}
        #     ]
        #   }
        # }

        # Dig out our list of messages
        data = content.get("data")
        messages = data.get("messages") if isinstance(data, dict) else None
        if not isinstance(messages, list):
            return set()

        # The numbers we sent to, and what ClickSend said about them
        targets = set(batch)
        refused = set()
        accepted = set()

        # Set when we can not tell which number a refusal is for
        unmatched = False

        for message in messages:
            if not isinstance(message, dict):
                # Not a message we can read
                continue

            # Our targets are stored as digits only
            phone = is_phone_no(message.get("to"))
            number = phone["full"] if phone else None

            # A message without a status is treated as sent.  Trying it again
            # could deliver it twice.
            status = message.get("status")
            if not isinstance(status, str) or status == CLICKSEND_ACCEPTED:
                accepted.add(number)
                continue

            # Only a status we know is shown in our warning
            known = status in CLICKSEND_REFUSED_MAP
            self.logger.warning(
                "ClickSend refused the notification to %s: %s error=%s.",
                number if number in targets else "a number",
                CLICKSEND_REFUSED_MAP[status] if known else "Unknown reason.",
                status if known else None,
            )

            if number in targets:
                refused.add(number)

            else:
                unmatched = True

        # We can not tell which number a refusal is for, so only trust those
        # that were accepted
        if unmatched:
            refused |= targets - accepted

        return refused

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {
            "batch": "yes" if self.batch else "no",
        }

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        # Setup Authentication
        auth = "{user}:{password}@".format(
            user=NotifyClickSend.quote(self.user, safe=""),
            password=self.pprint(
                self.password, privacy, mode=PrivacyMode.Secret, safe=""
            ),
        )

        return "{schema}://{auth}{targets}?{params}".format(
            schema=self.secure_protocol,
            auth=auth,
            targets="/".join(
                [NotifyClickSend.quote(x, safe="") for x in self.targets]
            ),
            params=NotifyClickSend.urlencode(params),
        )

    @property
    def url_identifier(self):
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.user, self.password)

    def __len__(self):
        """Returns the number of targets associated with this notification."""
        #
        # Factor batch into calculation
        #
        batch_size = 1 if not self.batch else self.default_batch_size
        targets = len(self.targets)
        if batch_size > 1:
            targets = int(targets / batch_size) + (
                1 if targets % batch_size else 0
            )

        return targets

    @staticmethod
    def parse_url(url):
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # All elements are targets
        results["targets"] = [NotifyClickSend.unquote(results["host"])]

        # All entries after the hostname are additional targets
        results["targets"].extend(
            NotifyClickSend.split_path(results["fullpath"])
        )

        # Get Batch Mode Flag
        results["batch"] = parse_bool(results["qsd"].get("batch", False))

        # API Key
        if "key" in results["qsd"] and len(results["qsd"]["key"]):
            # Extract the API Key from an argument
            results["password"] = results["qsd"]["key"]

        # Support the 'to' variable so that we can support rooms this way too
        # The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyClickSend.parse_phone_no(
                results["qsd"]["to"]
            )

        return results
