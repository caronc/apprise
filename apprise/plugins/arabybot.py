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

# ArabyBot connects a business to WhatsApp through Meta's official API.
# Apprise sends through its Send API, from the account's own number.
#
# Steps to get your API key:
#  1. Sign in to https://app.arabybot.com/ and connect a WhatsApp number.
#  2. Open "Developer tools" and create a send key; it starts with abk_.
#  3. WhatsApp only accepts free text within 24 hours of the last message
#     the person sent to your number.  To notify at any other time, name
#     an approved template with ?template=.
#
#  Your Apprise URL should be assembled as:
#     arabybot://{apikey}/{to_phone}
#     arabybot://{apikey}/{to_phone1}/{to_phone2}
#     arabybot://{apikey}/{to_phone}?template={name}&lang={code}&:body=1
#
#  A template's variables are filled with :{variable}={value}, where the
#  variable is its number or its name.  Use :body={variable} and
#  :type={variable} to place the message and the notification type.
#
#  The API sends text and templates, so attachments are not supported.
#
# Resources:
# - https://arabybot.com/guides/whatsapp-send-api-reference
# - https://arabybot.com/openapi-send.json

from __future__ import annotations

from json import dumps, loads
import re
from typing import Any, Optional
from uuid import uuid4

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import is_phone_no, parse_phone_no, validate_regex
from .base import NotifyBase

# Extend HTTP Error Messages
ARABYBOT_HTTP_ERROR_MAP = {
    401: "Unauthorized - Invalid API Key.",
    402: "The plan's monthly limit was reached or the subscription ended.",
    403: "The account's plan does not include the Send API.",
    404: "The template was not found.",
    409: "The template is not approved or no WhatsApp number is connected.",
    422: "The phone number, the message or a template value was refused.",
    429: "Too many requests were made.",
    503: "WhatsApp is busy, try again later.",
}

# A template variable is written as a number ({{1}}) or a name ({{order}})
IS_TEMPLATE_VARIABLE = re.compile(r"^[a-z0-9_]{1,64}$", re.I)


class NotifyArabyBot(NotifyBase):
    """A wrapper for ArabyBot (WhatsApp) Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "ArabyBot"

    # The services URL
    service_url = "https://arabybot.com/"

    # The default secure protocol
    secure_protocol = "arabybot"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/arabybot/"

    # Our message URL; the kind is either text or template
    notify_url = "https://app.arabybot.com/api/v1/messages/{kind}"

    # ArabyBot accepts 600 requests a minute for each key
    request_rate_per_sec = 0.1

    # The longest text WhatsApp accepts
    body_maxlen = 4096

    # The longest value WhatsApp accepts for one template variable
    template_body_maxlen = 1024

    # WhatsApp messages have no title.  Setting this to zero will cause any
    # title (if defined) to get placed into the message body.
    title_maxlen = 0

    # Define object URL templates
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
                "regex": (r"^abk_[0-9a-f]{48}$", "i"),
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
            "from": {
                "name": _("From Phone No"),
                "type": "string",
                "regex": (r"^[0-9\s)(+-]+$", "i"),
                "map_to": "source",
            },
            "template": {
                "name": _("Template Name"),
                "type": "string",
                "regex": (r"^[a-z0-9_]{1,512}$", "i"),
            },
            "lang": {
                "name": _("Language"),
                "type": "string",
                "regex": (r"^[a-z]{2,3}(_[a-z]{2,4})?$", "i"),
                "map_to": "language",
            },
        },
    )

    # Define any kwargs we're using
    template_kwargs = {
        "template_mapping": {
            "name": _("Template Mapping"),
            "prefix": ":",
        },
    }

    def __init__(
        self,
        apikey: Optional[str] = None,
        targets: Optional[Any] = None,
        source: Optional[str] = None,
        template: Optional[str] = None,
        language: Optional[str] = None,
        template_mapping: Optional[dict[str, str]] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize ArabyBot Object."""
        super().__init__(**kwargs)

        # Our API Key
        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            # A mistyped key can still be a real one, so it is never shown
            msg = "An invalid ArabyBot API Key was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # ArabyBot writes its keys in lower case
        self.apikey = self.apikey.lower()

        # The number to send from; ArabyBot uses the account's default
        # number when it is not given
        self.source = None
        if source and str(source).strip():
            result = is_phone_no(source)
            if not result:
                msg = (
                    "An invalid ArabyBot From Phone No "
                    f"({source}) was specified."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            self.source = result["full"]

        # The approved template to send; free text is sent without one
        self.template = None
        if template and str(template).strip():
            self.template = validate_regex(
                template, *self.template_args["template"]["regex"]
            )
            if not self.template:
                msg = (
                    "An invalid ArabyBot Template Name "
                    f"({template}) was specified."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            # The message is one of the template's values
            self.body_maxlen = self.template_body_maxlen

        # The template's language; only needed when the same name exists in
        # more than one
        self.language = None
        if language and str(language).strip():
            self.language = validate_regex(
                language, *self.template_args["lang"]["regex"]
            )
            if not self.language:
                msg = (
                    "An invalid ArabyBot Template Language "
                    f"({language}) was specified."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # What fills each of the template's variables
        self.template_mapping = dict(template_mapping or {})
        self.variables: dict[str, str] = {}

        # The variables the message and the notification type go into
        self.body_variable = None
        self.type_variable = None

        for key, value in self.template_mapping.items():
            role = key.lower()
            variable = value if role in ("body", "type") else key
            if not IS_TEMPLATE_VARIABLE.match(variable):
                msg = (
                    "An invalid ArabyBot Template Mapping "
                    f"(:{key}={value}) was specified."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            if variable in (
                *self.variables,
                self.body_variable,
                self.type_variable,
            ):
                msg = (
                    "The ArabyBot template variable "
                    f"({variable}) was already assigned."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            if role == "body":
                self.body_variable = variable

            elif role == "type":
                self.type_variable = variable

            else:
                self.variables[variable] = value

        # The phone numbers we will notify
        self.targets = []

        # Anything we could not make sense of; kept for url()
        self.invalid_targets = []

        for target in parse_phone_no(targets):
            # Parse each phone number we found
            result = is_phone_no(target)
            if result:
                self.targets.append(result["full"])
                continue

            self.logger.warning(
                "Dropped invalid ArabyBot phone # (%s) specified.", target
            )
            self.invalid_targets.append(target)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform ArabyBot Notification."""

        if not self.targets:
            # We have nothing to notify
            self.logger.warning("There are no ArabyBot targets to notify.")
            return False

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.apikey}",
        }

        # Prepare our payload; the phone number is filled in below
        payload: dict[str, Any] = {}

        if self.template:
            payload["template"] = self.template

            if self.language:
                payload["language"] = self.language

            variables = dict(self.variables)
            if self.body_variable:
                # A template value can not hold line breaks, tabs or long
                # runs of spaces, so place the title and the message on
                # one line.
                variables[self.body_variable] = " ".join(body.split())

            if self.type_variable:
                variables[self.type_variable] = notify_type.value

            if variables:
                payload["variables"] = variables

        else:
            payload["text"] = body

        if self.source:
            payload["from"] = f"+{self.source}"

        # Prepare our URL
        url = self.notify_url.format(
            kind="template" if self.template else "text"
        )

        # error tracking (used for function return)
        has_error = False

        for target in self.targets:
            # Skip a phone number that already accepted this message so a
            # retry does not deliver it twice.
            if self.is_delivered(target):
                continue

            # ArabyBot never sends the same reference twice.  It is kept
            # across retries, so a lost answer can not cause a duplicate.
            reference = self.recall(target)
            if reference is None:
                reference = f"apprise-{uuid4()}"
                self.remember(target, reference)

            payload["to"] = f"+{target}"
            payload["reference"] = reference

            if not self._send(url, payload, headers):
                # Mark our failure
                has_error = True
                continue

            # Delivered; a retry can safely skip this target.
            self.mark_delivered(target)

        return not has_error

    def _send(
        self,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str],
    ) -> bool:
        """Post one message to ArabyBot and return whether it was accepted."""

        self.logger.debug(
            "ArabyBot POST URL: %s (cert_verify=%r)",
            url,
            self.verify_certificate,
        )
        self.logger.debug("ArabyBot Payload: %s", payload)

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
                requests.codes.accepted,
            ):
                try:
                    content = loads(r.content)

                except (AttributeError, TypeError, ValueError):
                    # The response was not JSON
                    content = {}

                # An error response looks like:
                # {
                #   "success": false,
                #   "error_code": "BAD_PHONE",
                #   "message": "...",
                #   "message_en": "..."
                # }
                message = (
                    content.get("message_en")
                    if isinstance(content, dict)
                    else None
                )

                # Prefer ArabyBot's own explanation when it gave one
                status_str = (
                    message
                    if isinstance(message, str) and message
                    else NotifyArabyBot.http_response_code_lookup(
                        r.status_code, ARABYBOT_HTTP_ERROR_MAP
                    )
                )

                self.logger.warning(
                    "Failed to send ArabyBot notification to %s: "
                    "%s%serror=%s.",
                    payload["to"],
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )

                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )
                return False

            self.logger.info(
                "Sent ArabyBot notification to %s.", payload["to"]
            )

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending ArabyBot "
                "notification to %s.",
                payload["to"],
            )
            self.logger.debug("Socket Exception: %s", str(e))
            return False

        return True

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""
        # Always return at least 1 so the framework counts this instance
        return len(self.targets) if self.targets else 1

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        # The key names the account, and the source the number it sends from
        return (self.secure_protocol, self.apikey, self.source)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {}

        if self.source:
            params["from"] = self.source

        if self.template:
            params["template"] = self.template

        if self.language:
            params["lang"] = self.language

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        # Our template values are prefixed with a colon
        params.update({f":{k}": v for k, v in self.template_mapping.items()})

        return "{schema}://{apikey}/{targets}/?{params}".format(
            schema=self.secure_protocol,
            apikey=self.pprint(self.apikey, privacy, safe=""),
            targets="/".join(
                NotifyArabyBot.quote(x, safe="")
                for x in (self.targets + self.invalid_targets)
            ),
            params=NotifyArabyBot.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Our API Key is kept in the host
        results["apikey"] = NotifyArabyBot.unquote(results["host"])

        # Our phone numbers are in the path
        results["targets"] = NotifyArabyBot.split_path(results["fullpath"])

        # Support ?key= for an easier yaml configuration; whatever is in the
        # host is then the first of our targets
        if results["qsd"].get("key"):
            if results["apikey"]:
                results["targets"].insert(0, results["apikey"])

            results["apikey"] = NotifyArabyBot.unquote(results["qsd"]["key"])

        # Support ?to= so that we can support targets this way too
        if results["qsd"].get("to"):
            results["targets"] += NotifyArabyBot.parse_phone_no(
                results["qsd"]["to"]
            )

        if results["qsd"].get("from"):
            results["source"] = NotifyArabyBot.unquote(results["qsd"]["from"])

        if results["qsd"].get("template"):
            results["template"] = NotifyArabyBot.unquote(
                results["qsd"]["template"]
            )

        if results["qsd"].get("lang"):
            results["language"] = NotifyArabyBot.unquote(
                results["qsd"]["lang"]
            )

        # Store the values of our template's variables
        results["template_mapping"] = {
            NotifyArabyBot.unquote(k): NotifyArabyBot.unquote(v)
            for k, v in results["qsd:"].items()
        }

        return results
