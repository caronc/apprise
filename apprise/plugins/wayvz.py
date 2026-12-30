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

# Create an account at https://api.wayvzgroup.com/signup if you don't
# already have one, then create an API key in the dashboard. Keys that start
# with sk_test_ are a sandbox: messages are simulated and never charged.
#
# Your Apprise URL is assembled as:
#     wayvz://{sender}@{apikey}/{phone_no}
#
# API reference: https://api.wayvzgroup.com/docs
#
from __future__ import annotations

import json
from typing import Any, Optional, Union

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import is_phone_no, parse_phone_no, validate_regex
from .base import NotifyBase


class NotifyWAYVZ(NotifyBase):
    """A wrapper for WAYVZ SMS Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "WAYVZ SMS"

    # The services URL
    service_url = "https://api.wayvzgroup.com"

    # The default protocol
    secure_protocol = "wayvz"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/wayvz/"

    # WAYVZ uses the http protocol with JSON requests
    notify_url = "https://api.wayvzgroup.com/v1/messages"

    # WAYVZ accepts up to 10 SMS parts; 670 characters fit in 10 parts
    # even when the text needs Unicode (for example Arabic).
    body_maxlen = 670

    # A title can not be used for SMS Messages.  Setting this to zero will
    # cause any title (if defined) to get placed into the message body.
    title_maxlen = 0

    # The API accepts up to 1,000 destinations in one request
    default_batch_size = 1000

    # WAYVZ allows 50 requests a second per account
    request_rate_per_sec = 0.02

    # Define object templates
    templates = (
        "{schema}://{source}@{apikey}/{targets}",
        "{schema}://{apikey}/{targets}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "required": True,
                "private": True,
                # Live keys start with sk_live_ and sandbox keys with
                # sk_test_
                "regex": (r"^sk_[a-z]+_[^\s]{1,128}$", "i"),
            },
            "source": {
                "name": _("Sender ID"),
                "type": "string",
                "required": True,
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
            "from": {
                "alias_of": "source",
            },
            "source": {
                "alias_of": "source",
            },
            "to": {
                "alias_of": "targets",
            },
        },
    )

    def __init__(
        self,
        apikey: Optional[str],
        source: Optional[str] = None,
        targets: Optional[Union[str, list[str]]] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize WAYVZ Object."""
        super().__init__(**kwargs)

        # Validate our API Key.  The key itself is never logged, since a
        # real key with a typo in it is still a secret.
        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            msg = "An invalid WAYVZ API Key was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The sender ID: up to 11 letters or digits, or a number of up to
        # 15 digits. It must be registered on the WAYVZ account where the
        # destination country requires it.
        self.source = source.strip() if isinstance(source, str) else None
        if not self.source:
            msg = "A WAYVZ sender ID (from=) must be specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Parse our targets
        self.targets = []

        # Phone numbers that are not valid, kept so url() writes them back
        self.invalid_targets = []

        for target in parse_phone_no(targets):
            # Validate targets and drop bad ones:
            result = is_phone_no(target)
            if not result:
                self.logger.warning(
                    "Dropped invalid phone # (%s) specified.", target
                )
                self.invalid_targets.append(target)
                continue

            # store valid phone number
            self.targets.append(result["full"])

    @property
    def url_identifier(self) -> tuple[str, str, str]:
        """Returns all of the identifiers that make this URL unique from
        another similar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.apikey, self.source)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform WAYVZ Notification."""

        # Skip numbers that already accepted this message on a retry
        targets = [t for t in self.targets if not self.is_delivered(t)]
        if not self.targets:
            # There were no services to notify
            self.logger.warning("There were no WAYVZ targets to notify.")
            return False

        # error tracking (used for function return)
        has_error = False

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.apikey}",
        }

        for index in range(0, len(targets), self.default_batch_size):
            # Up to 1,000 numbers share one request
            batch = targets[index : index + self.default_batch_size]

            # Prepare our payload
            payload = {
                "messages": [
                    {
                        "sender": self.source,
                        "destinations": [{"to": t} for t in batch],
                        "content": {"text": body},
                    }
                ],
                "options": {"type": "transactional"},
            }

            # Some Debug Logging
            self.logger.debug(
                "WAYVZ POST URL: %s (cert_verify=%r)",
                self.notify_url,
                self.verify_certificate,
            )
            self.logger.debug("WAYVZ Payload: %s", payload)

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
                    # We had a problem; the API explains it in the body:
                    # {"error": {"code": "...", "message": "...",
                    #            "requestId": "..."}}
                    status_str = NotifyWAYVZ.http_response_code_lookup(
                        r.status_code
                    )
                    self.logger.warning(
                        "Failed to send WAYVZ notification to %d target(s):"
                        " %s%serror=%d.",
                        len(batch),
                        status_str,
                        ", " if status_str else "",
                        r.status_code,
                    )
                    self.logger.debug("Response Details:\r\n%r", r.content)

                    # Mark our failure
                    has_error = True
                    continue

                # Sample output of a successful request (202 Accepted):
                # {
                #     "bulkId": "6f1c...",
                #     "messages": [
                #         {"messageId": "a3e0...", "to": "966500000000",
                #          "smsCount": 1,
                #          "status": {"groupName": "PENDING", ...}}
                #     ]
                # }
                # An invalid or unsupported number does not fail the request:
                # that destination comes back with status group REJECTED.
                rejected = set()
                try:
                    content = json.loads(r.content)
                    for m in content.get("messages", []):
                        group = (m.get("status") or {}).get("groupName")
                        if group == "REJECTED":
                            rejected.add(str(m.get("to", "")).lstrip("+"))

                except (AttributeError, RecursionError, TypeError, ValueError):
                    # The request was accepted; we just can't read the
                    # per-number results, so we treat them as accepted.
                    pass

                for target in batch:
                    if target in rejected:
                        self.logger.warning(
                            "WAYVZ rejected the number %s.", target
                        )
                        has_error = True
                        continue

                    self.logger.info("Sent WAYVZ notification to %s.", target)

                    # Delivered; a retry can safely skip this target.
                    self.mark_delivered(target)

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending WAYVZ notification"
                    " to %d target(s).",
                    len(batch),
                )
                self.logger.debug("Socket Exception: %s", str(e))

                # Mark our failure
                has_error = True
                continue

        return not has_error

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Extend our parameters
        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        return "{schema}://{source}@{apikey}/{targets}/?{params}".format(
            schema=self.secure_protocol,
            source=NotifyWAYVZ.quote(self.source, safe=""),
            apikey=self.pprint(self.apikey, privacy, safe=""),
            # Refused numbers are written back after the valid ones
            targets="/".join(
                [
                    NotifyWAYVZ.quote(x, safe="")
                    for x in self.targets + self.invalid_targets
                ]
            ),
            params=NotifyWAYVZ.urlencode(params),
        )

    def __len__(self) -> int:
        """Returns the number of outbound requests this notification makes."""
        # Always count at least one so the notification is not skipped
        targets = len(self.targets)
        if targets == 0:
            return 1

        # One request carries up to default_batch_size numbers
        return (targets + self.default_batch_size - 1) // (
            self.default_batch_size
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""

        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Get our entries; split_path() looks after unquoting content for us
        # by default
        results["targets"] = NotifyWAYVZ.split_path(results["fullpath"])

        # The hostname is our API key
        results["apikey"] = NotifyWAYVZ.unquote(results["host"])

        # The user (before the @) is our sender ID
        if results.get("user"):
            results["source"] = NotifyWAYVZ.unquote(results["user"])

        # Support the 'from' and 'source' variables
        if "from" in results["qsd"] and len(results["qsd"]["from"]):
            results["source"] = NotifyWAYVZ.unquote(results["qsd"]["from"])

        elif "source" in results["qsd"] and len(results["qsd"]["source"]):
            results["source"] = NotifyWAYVZ.unquote(results["qsd"]["source"])

        # Support the 'to' variable so that we can support targets this way too
        # The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyWAYVZ.parse_phone_no(
                results["qsd"]["to"]
            )

        return results
