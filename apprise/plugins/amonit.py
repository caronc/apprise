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


# Amonit receives alerts through a "Webhook" integration:
#  1. Sign in to your instance (https://{instance}.amonit.dev) and open
#     "Integrations".
#  2. Create a new integration and pick the "Webhook" type.
#  3. Amonit shows you a webhook URL that looks like:
#     https://{instance}.amonit.dev/api/v1/integrations/{token}/events
#
#  Your Apprise URL should be assembled as:
#     amonit://{token}@{instance}
#
#  A success notification resolves the open alert that has the same
#  alias, every other type triggers one.  Set ?alias= to use this; without
#  an alias Amonit can only match an alert with the exact same message.

from __future__ import annotations

from json import dumps
import re
from typing import Any, Optional, Union

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import validate_regex
from .base import NotifyBase

# Extend HTTP Error Messages
AMONIT_HTTP_ERROR_MAP = {
    401: "Unauthorized - Invalid Token.",
    403: "The integration is inactive.",
    422: "The alert was rejected as invalid.",
    429: "Too many requests were made.",
}

# The priorities Amonit accepts
AMONIT_PRIORITIES = ("P1", "P2", "P3", "P4", "P5")

# The longest alias Amonit accepts
AMONIT_ALIAS_MAXLEN = 255


class NotifyAmonit(NotifyBase):
    """A wrapper for Amonit Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Amonit"

    # The services URL
    service_url = "https://amonit.dev/"

    # The default secure protocol
    secure_protocol = "amonit"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/amonit/"

    # Amonit events URL
    notify_url = "https://{instance}.amonit.dev/api/v1/integrations/events"

    # An alert has a single message field, so the title is placed at the
    # top of the body
    title_maxlen = 0

    # Amonit allows 60 requests a minute for each integration token
    request_rate_per_sec = 1.0

    # Amonit refuses messages that are longer than this
    body_maxlen = 1000

    # Define object URL templates
    templates = ("{schema}://{token}@{instance}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "token": {
                "name": _("Token"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[A-Z0-9]+$", "i"),
            },
            "instance": {
                "name": _("Instance Name"),
                "type": "string",
                "required": True,
                "regex": (r"^[A-Z0-9]([A-Z0-9-]{0,61}[A-Z0-9])?$", "i"),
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
            "instance": {
                "alias_of": "instance",
            },
            "priority": {
                "name": _("Priority"),
                "type": "choice:string",
                "values": AMONIT_PRIORITIES,
            },
            "alias": {
                "name": _("Alias"),
                "type": "string",
            },
        },
    )

    def __init__(
        self,
        token: str,
        instance: str,
        priority: Optional[Union[str, int]] = None,
        alias: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize Amonit Object."""
        super().__init__(**kwargs)

        # The token identifies the integration our alerts are sent to
        self.token = validate_regex(
            token, *self.template_tokens["token"]["regex"]
        )
        if not self.token:
            msg = "An invalid Amonit token was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The instance is the first part of {instance}.amonit.dev
        self.instance = validate_regex(
            instance, *self.template_tokens["instance"]["regex"]
        )
        if not self.instance:
            msg = "An invalid Amonit instance ({}) was specified.".format(
                instance
            )
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Host names are not case-sensitive
        self.instance = self.instance.lower()

        # Our priority; a plain number such as 1 is read as P1.  Amonit
        # picks its own default when there is none.
        self.priority = None
        if priority is not None and str(priority).strip():
            self.priority = str(priority).strip().upper()
            if self.priority.isdigit():
                self.priority = "P{}".format(self.priority)

            if self.priority not in AMONIT_PRIORITIES:
                msg = "The Amonit priority specified ({}) is invalid.".format(
                    priority
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # A fixed alias lets a later success resolve the alert
        self.alias = alias.strip() if alias and alias.strip() else None
        if self.alias and len(self.alias) > AMONIT_ALIAS_MAXLEN:
            msg = "The Amonit alias specified exceeds {} characters.".format(
                AMONIT_ALIAS_MAXLEN
            )
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform Amonit Notification."""

        # A success resolves the alert, everything else triggers one
        resolve = notify_type == NotifyType.SUCCESS
        if resolve and not self.alias:
            self.logger.warning(
                "Amonit can not tell which alert to resolve without an "
                "alias; only one with the same message is resolved."
            )

        # Prepare our payload.  A message that is too long is cut, as
        # Amonit would otherwise refuse the alert and page nobody.
        payload = {
            "message": body[: self.body_maxlen],
            "action": "resolve" if resolve else "trigger",
            "details": {"source": self.app_id},
        }

        if self.alias:
            payload["alias"] = self.alias

        if self.priority:
            payload["priority"] = self.priority

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": "Bearer {}".format(self.token),
        }

        # Prepare our URL
        url = self.notify_url.format(instance=self.instance)

        self.logger.debug(
            "Amonit POST URL: %s (cert_verify=%s)",
            url,
            self.verify_certificate,
        )
        self.logger.debug("Amonit Payload: %s", payload)

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            r = requests.post(
                url,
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
                status_str = NotifyAmonit.http_response_code_lookup(
                    r.status_code, AMONIT_HTTP_ERROR_MAP
                )

                self.logger.warning(
                    "Failed to send Amonit alert: %s%serror=%s.",
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )

                self.logger.debug("Response Details:\r\n%s", r.content)

                # Return; we're done
                return False

            self.logger.info("Sent Amonit alert.")

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending Amonit alert."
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
        # The instance and the integration token identify the connection
        return (self.secure_protocol, self.instance, self.token)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {}

        if self.priority:
            params["priority"] = self.priority

        if self.alias:
            params["alias"] = self.alias

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        return "{schema}://{token}@{instance}/?{params}".format(
            schema=self.secure_protocol,
            token=self.pprint(self.token, privacy, safe=""),
            instance=self.instance,
            params=NotifyAmonit.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Our token is kept in front of the instance
        results["token"] = NotifyAmonit.unquote(results["user"])
        results["instance"] = NotifyAmonit.unquote(results["host"])

        # Support ?token= and ?instance= for an easier yaml configuration
        if "token" in results["qsd"] and results["qsd"]["token"]:
            results["token"] = NotifyAmonit.unquote(results["qsd"]["token"])

        if "instance" in results["qsd"] and results["qsd"]["instance"]:
            results["instance"] = NotifyAmonit.unquote(
                results["qsd"]["instance"]
            )

        if "priority" in results["qsd"] and results["qsd"]["priority"]:
            results["priority"] = NotifyAmonit.unquote(
                results["qsd"]["priority"]
            )

        if "alias" in results["qsd"] and results["qsd"]["alias"]:
            results["alias"] = NotifyAmonit.unquote(results["qsd"]["alias"])

        return results

    @staticmethod
    def parse_native_url(url: str) -> Optional[dict[str, Any]]:
        """Support https://INSTANCE.amonit.dev/api/v1/integrations/TOKEN/events"""
        result = re.match(
            r"^https://(?P<instance>[A-Z0-9-]+)\.amonit\.dev"
            r"/api/v1/integrations/(?P<token>[A-Z0-9]+)/events/?"
            r"(?P<params>\?.+)?$",
            url,
            re.I,
        )

        if result:
            return NotifyAmonit.parse_url(
                "{schema}://{token}@{instance}/{params}".format(
                    schema=NotifyAmonit.secure_protocol,
                    token=result.group("token"),
                    instance=result.group("instance"),
                    params=result.group("params") or "",
                )
            )

        return None
