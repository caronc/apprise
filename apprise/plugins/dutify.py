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


# Each notification becomes a new task in a Dutify list.
#
#  1. In Dutify, open your workspace settings, then API keys, and create a
#     key with the tasks:write scope.  It starts with dk_live_.
#  2. Find the identifier of each list you want tasks created in.
#
# The title becomes the task title and the body becomes its description.
# A message without a title uses the first line of its body as the title.
#
# Your Apprise URL should be assembled as:
#     dutify://{apikey}/{list_id}
#     dutify://{apikey}/{list_id1}/{list_id2}/{list_idN}
#
# Resources:
# - https://dutify.ai/mp/api/v1/api-catalog

from __future__ import annotations

from json import dumps, loads
import re
from typing import Any, Optional

import requests

from ..common import NotifyFormat, NotifyType
from ..conversion import html_to_text
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import parse_list, validate_regex
from .base import NotifyBase

# Used when Dutify gives no message of its own
DUTIFY_HTTP_ERROR_MAP = {
    401: "The API key was refused.",
    403: "The API key can not add tasks to this list.",
    404: "The list was not found.",
    429: "Too many requests were sent.",
}

# A Dutify list identifier
IS_LIST_ID = re.compile(r"^[a-z0-9_-]+$", re.I)


class NotifyDutify(NotifyBase):
    """A wrapper for Dutify Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Dutify"

    # The services URL
    service_url = "https://dutify.ai/"

    # The default secure protocol
    secure_protocol = "dutify"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/dutify/"

    # Where tasks are created
    notify_url = "https://dutify.ai/mp/api/v1/tasks/lite"

    # Task descriptions are shown as rich text (HTML)
    notify_format = NotifyFormat.HTML

    # The longest title and description Dutify accepts
    title_maxlen = 500
    body_maxlen = 50000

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
                "regex": (r"^[a-z0-9_.-]{8,1024}$", "i"),
            },
            "target_list": {
                "name": _("Target ID"),
                "type": "string",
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
            "apikey": {"alias_of": "apikey"},
            "to": {"alias_of": "targets"},
        },
    )

    def __init__(
        self,
        apikey: str,
        targets: Optional[Any] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize Dutify Object."""
        super().__init__(**kwargs)

        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            msg = f"An invalid Dutify API key ({apikey}) was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The lists a new task is created in
        self.targets = []

        # Targets that are not valid, kept so url() writes them back
        self.invalid_targets = []

        for target in parse_list(targets):
            if not IS_LIST_ID.match(target):
                self.logger.warning(
                    "Dropped invalid Dutify list ID (%s) specified.", target
                )
                self.invalid_targets.append(target)
                continue

            self.targets.append(target)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform Dutify Notification."""

        if not self.targets:
            self.logger.warning("There are no Dutify lists to notify.")
            return False

        # A task needs a title; fall back to the first line of the body
        task_title = title.strip() or next(
            (
                line.strip()
                for line in html_to_text(body).splitlines()
                if line.strip()
            ),
            self.app_desc,
        )

        payload = {"title": task_title[: self.title_maxlen]}
        if body:
            payload["description"] = body

        has_error = False

        for list_id in self.targets:
            # A retry must not create the same task twice
            if self.is_delivered(list_id):
                continue

            if not self._send(dict(payload, list=list_id), list_id):
                has_error = True
                continue

            self.mark_delivered(list_id)
            self.logger.info("Sent Dutify notification to list %s.", list_id)

        return not has_error

    def _send(self, payload: dict[str, Any], list_id: str) -> bool:
        """Create one task; return True if Dutify accepted it."""

        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-API-Key": self.apikey,
        }

        self.logger.debug(
            "Dutify POST URL: %s (cert_verify=%r)",
            self.notify_url,
            self.verify_certificate,
        )
        self.logger.debug("Dutify Payload: %s", payload)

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

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending Dutify notification"
                " to list %s.",
                list_id,
            )
            self.logger.debug("Socket Exception: %s", str(e))
            return False

        if r.status_code in (requests.codes.ok, requests.codes.created):
            return True

        try:
            message = loads(r.content).get("message")

        except (AttributeError, TypeError, ValueError):
            # The reply was empty, not JSON, or not a JSON object
            message = None

        status_str = (
            message
            if isinstance(message, str) and message
            else NotifyDutify.http_response_code_lookup(
                r.status_code, DUTIFY_HTTP_ERROR_MAP
            )
        )

        self.logger.warning(
            "Failed to send Dutify notification to list %s: %s%serror=%s.",
            list_id,
            status_str,
            ", " if status_str else "",
            r.status_code,
        )
        self.logger.debug("Response Details:\r\n%r", (r.content or b"")[:2000])
        return False

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""
        return len(self.targets) if self.targets else 1

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another similar one."""
        return (self.secure_protocol, self.apikey)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        return "{schema}://{apikey}/{targets}/?{params}".format(
            schema=self.secure_protocol,
            apikey=self.pprint(self.apikey, privacy, safe=""),
            targets="/".join(
                NotifyDutify.quote(x, safe="")
                for x in self.targets + self.invalid_targets
            ),
            params=NotifyDutify.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        results["targets"] = NotifyDutify.split_path(results["fullpath"])

        if results["qsd"].get("apikey"):
            # With ?apikey=, what sits in the host spot is a list
            results["apikey"] = NotifyDutify.unquote(results["qsd"]["apikey"])
            if results["host"]:
                results["targets"].insert(
                    0, NotifyDutify.unquote(results["host"])
                )

        else:
            results["apikey"] = NotifyDutify.unquote(results["host"])

        if results["qsd"].get("to"):
            results["targets"] += NotifyDutify.parse_list(results["qsd"]["to"])

        return results
