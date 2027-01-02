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


# ITOC360 receives alerts through an alert source:
#  1. Log in to ITOC360 and open "Management" -> "Alert sources".
#  2. Click "Create source" and pick "Zapier" from the list.
#  3. Open the detail page of the new source and copy its token.
#
#  Your Apprise URL should be assembled as:
#     itoc360://{token}
#
# Resources:
# - https://docs.itoc360.com/integrations/inbound-integrations/workflow-and-automation/zapier-integration

from __future__ import annotations

from hashlib import sha256
from json import dumps
import re
from typing import Any, Optional
from uuid import uuid4

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import parse_choice, validate_regex
from .base import NotifyBase


class ITOC360Action:
    """Tracks the actions supported by the ITOC360 plugin."""

    # Resolve alerts on success, trigger them otherwise
    MAP = "map"

    # Always trigger a new alert
    TRIGGER = "trigger"

    # Always resolve the alert that shares the same deduplication key
    RESOLVE = "resolve"


# Define our ITOC360 actions
ITOC360_ACTIONS = (
    ITOC360Action.MAP,
    ITOC360Action.TRIGGER,
    ITOC360Action.RESOLVE,
)


class ITOC360Severity:
    """Tracks the severities ITOC360 accepts."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


# The severities a user can force with ?severity=
ITOC360_SEVERITIES = (
    ITOC360Severity.CRITICAL,
    ITOC360Severity.HIGH,
    ITOC360Severity.MEDIUM,
    ITOC360Severity.LOW,
)

# The severity used for each notification type
ITOC360_SEVERITY_MAP = {
    NotifyType.INFO: ITOC360Severity.LOW,
    NotifyType.SUCCESS: ITOC360Severity.LOW,
    NotifyType.WARNING: ITOC360Severity.MEDIUM,
    NotifyType.FAILURE: ITOC360Severity.CRITICAL,
}


class NotifyITOC360(NotifyBase):
    """A wrapper for ITOC360 Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "ITOC360"

    # The services URL
    service_url = "https://www.itoc360.com/"

    # The default secure protocol
    secure_protocol = "itoc360"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/itoc360/"

    # ITOC360 events URL
    notify_url = "https://api.itoc360.app/functions/v1/events"

    # Define object URL templates
    templates = ("{schema}://{token}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "token": {
                "name": _("Token"),
                "type": "string",
                "private": True,
                "required": True,
                # Our token is sent as a header, so it has to be made of
                # printable ASCII characters
                "regex": (r"^[!-~]+$", None),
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
            "action": {
                "name": _("Action"),
                "type": "choice:string",
                "values": ITOC360_ACTIONS,
                "default": ITOC360_ACTIONS[0],
            },
            "severity": {
                "name": _("Severity"),
                "type": "choice:string",
                "values": ITOC360_SEVERITIES,
            },
            "dedup": {
                "name": _("Deduplication Key"),
                "type": "string",
            },
        },
    )

    def __init__(
        self,
        token: str,
        action: Optional[str] = None,
        severity: Optional[str] = None,
        dedup: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize ITOC360 Object."""
        super().__init__(**kwargs)

        # The token identifies the alert source our alerts go to
        self.token = validate_regex(
            token, *self.template_tokens["token"]["regex"]
        )
        if not self.token:
            msg = "An invalid ITOC360 token was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Resolve our action; partial names such as "r" are accepted
        if action and isinstance(action, str) and action.strip():
            self.action = parse_choice(action, ITOC360_ACTIONS)
            if not self.action:
                msg = "The ITOC360 action specified ({}) is invalid.".format(
                    action
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        else:
            # Default to mapping our notification type
            self.action = self.template_args["action"]["default"]

        # Without a severity, the notification type decides it
        self.severity = None
        if severity and isinstance(severity, str) and severity.strip():
            self.severity = parse_choice(severity, ITOC360_SEVERITIES)
            if not self.severity:
                msg = "The ITOC360 severity specified ({}) is invalid.".format(
                    severity
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # A fixed key lets several notifications share one alert; an
        # unquoted number in a YAML configuration arrives as an integer
        self.dedup = None if dedup is None else str(dedup).strip() or None

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform ITOC360 Notification."""

        # Work out whether we trigger or resolve the alert
        resolve = self.action == ITOC360Action.RESOLVE or (
            self.action == ITOC360Action.MAP
            and notify_type == NotifyType.SUCCESS
        )

        # A title is required.  Without one, the first line of the body
        # stands in for it.
        summary = title if title else body.strip().split("\n", 1)[0].strip()

        # Our own key always wins
        dedup = self.dedup
        if not dedup and self.action == ITOC360Action.TRIGGER:
            # Each notification triggers its own alert.  The key is kept
            # across retries so a retry never triggers a second one.
            dedup = self.recall("dedup")
            if dedup is None:
                dedup = str(uuid4())
                self.remember("dedup", dedup)

        elif not dedup:
            # Map and resolve need a key that stays the same between
            # notifications, so a later success can find the alert a
            # failure triggered.
            dedup = sha256(summary.encode("utf-8")).hexdigest()

        # Prepare our payload
        payload = {
            "id": dedup,
            "title": summary[: self.title_maxlen] or self.app_desc,
            "status": "resolve" if resolve else "trigger",
            "severity": (
                self.severity
                if self.severity
                else ITOC360_SEVERITY_MAP[notify_type]
            ),
            "message": body,
        }

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
            "Authorization": "Bearer {}".format(self.token),
        }

        self.logger.debug(
            "ITOC360 POST URL: %s (cert_verify=%s)",
            self.notify_url,
            self.verify_certificate,
        )
        self.logger.debug("ITOC360 Payload: %s", payload)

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
            if r.status_code not in (
                requests.codes.ok,
                requests.codes.created,
                requests.codes.accepted,
                requests.codes.no_content,
            ):
                # We had a problem
                status_str = NotifyITOC360.http_response_code_lookup(
                    r.status_code
                )

                self.logger.warning(
                    "Failed to send ITOC360 alert: %s%serror=%s.",
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )

                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )

                # Return; we're done
                return False

            self.logger.info("Sent ITOC360 alert.")

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending ITOC360 alert."
            )
            self.logger.debug("Socket Exception: %s", str(e))

            # Return; we're done
            return False

        return True

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        # The token identifies the connection
        return (self.secure_protocol, self.token)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {}

        if self.action != self.template_args["action"]["default"]:
            params["action"] = self.action

        if self.severity:
            params["severity"] = self.severity

        if self.dedup:
            params["dedup"] = self.dedup

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        return "{schema}://{token}/?{params}".format(
            schema=self.secure_protocol,
            token=self.pprint(self.token, privacy, safe=""),
            params=NotifyITOC360.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Our token is kept in the host
        results["token"] = NotifyITOC360.unquote(results["host"])

        # Support ?token= for an easier yaml configuration
        if "token" in results["qsd"] and results["qsd"]["token"]:
            results["token"] = NotifyITOC360.unquote(results["qsd"]["token"])

        if "action" in results["qsd"] and results["qsd"]["action"]:
            results["action"] = NotifyITOC360.unquote(results["qsd"]["action"])

        if "severity" in results["qsd"] and results["qsd"]["severity"]:
            results["severity"] = NotifyITOC360.unquote(
                results["qsd"]["severity"]
            )

        if "dedup" in results["qsd"] and results["qsd"]["dedup"]:
            results["dedup"] = NotifyITOC360.unquote(results["qsd"]["dedup"])

        return results

    @staticmethod
    def parse_native_url(url: str) -> Optional[dict[str, Any]]:
        """Support https://api.itoc360.app/functions/v1/events?token=TOKEN."""
        result = re.match(
            r"^https?://api\.itoc360\.app/functions/v1/events/?"
            r"(?P<params>\?.+)$",
            url,
            re.I,
        )

        if result:
            # The token is part of the URL ITOC360 documents
            return NotifyITOC360.parse_url(
                "{schema}://{params}".format(
                    schema=NotifyITOC360.secure_protocol,
                    params=result.group("params"),
                )
            )

        return None
