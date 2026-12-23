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

"""easysendsms SMS notifications using REST API v1."""

from __future__ import annotations

import re

import requests

from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import parse_list
from .base import NotifyBase

# GSM 03.38 default alphabet and extension table. Extension characters
# occupy two septets; all other characters require Unicode.
GSM_BASIC = frozenset(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ"
    " !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿"
    "abcdefghijklmnopqrstuvwxyzäöñüà"
)
GSM_EXTENDED = frozenset("\f^{}\\[~]|€")

# Fully qualified international numbers only (no national trunk prefix).
PHONE = re.compile(r"^[1-9][0-9]{6,14}$")
SENDER = re.compile(r"(?:\+?[0-9]{1,15}|[A-Za-z0-9 ]{1,11})")


class NotifyEasySendSMS(NotifyBase):
    """Send text alerts to easysendsms REST API v1."""

    service_name = "easysendsms"
    service_url = "https://www.easysendsms.com"
    secure_protocol = "easysendsms"
    setup_url = "https://appriseit.com/services/easysendsms/"
    notify_url = "https://restapi.easysendsms.app/v1/rest/sms/send"
    title_maxlen = 0
    body_maxlen = 765

    templates = ("{schema}://{apikey}/{sender}/{targets}",)
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "private": True,
                "required": True,
            },
            "sender": {
                "name": _("Sender ID"),
                "type": "string",
                "required": True,
            },
            "target_phone": {
                "name": _("Target Phone No"),
                "type": "string",
                "prefix": "+",
                "regex": (r"^\+?[0-9]{7,15}$", "i"),
                "map_to": "targets",
            },
            "targets": {
                "name": _("Targets"),
                "type": "list:string",
                "required": True,
            },
        },
    )
    template_args = dict(
        NotifyBase.template_args,
        **{
            "key": {"alias_of": "apikey"},
            "from": {"alias_of": "sender"},
            "to": {"alias_of": "targets"},
        },
    )

    def __init__(self, apikey=None, sender=None, targets=None, **kwargs):
        """Validate credentials and all recipients before sending."""
        super().__init__(**kwargs)
        if (
            not isinstance(apikey, str)
            or not apikey
            or not all(33 <= ord(char) <= 126 for char in apikey)
        ):
            raise AppriseImproperlyConfigured("Invalid easysendsms API key.")
        self.apikey = apikey

        if not isinstance(sender, str) or not SENDER.fullmatch(sender):
            raise AppriseImproperlyConfigured("Invalid easysendsms sender ID.")
        if not sender.strip():
            raise AppriseImproperlyConfigured("Missing easysendsms sender ID.")
        self.sender = sender

        self.targets = []
        for target in parse_list(targets, allow_whitespace=False, sort=False):
            if target.startswith("+"):
                target = target[1:]
            if not PHONE.fullmatch(target):
                raise AppriseImproperlyConfigured(
                    "Invalid easysendsms international recipient."
                )
            if target not in self.targets:
                self.targets.append(target)
        if not self.targets:
            raise AppriseImproperlyConfigured("No easysendsms recipients.")

    @staticmethod
    def _message_type(body):
        """Return the API encoding type, or None for invalid/long messages."""
        if not isinstance(body, str) or not body.strip():
            return None
        if all(char in GSM_BASIC or char in GSM_EXTENDED for char in body):
            units = sum(2 if char in GSM_EXTENDED else 1 for char in body)
            return "0" if units <= 765 else None
        try:
            units = len(body.encode("utf-16-be")) // 2
        except UnicodeError:
            return None
        return "1" if units <= 335 else None

    def send(self, body, title="", **kwargs):
        """Submit one SMS per recipient; record successful acceptances."""
        msg_type = self._message_type(body)
        if msg_type is None:
            self.logger.warning("Invalid or oversized easysendsms message.")
            return False

        headers = {
            "User-Agent": self.app_id,
            "apikey": self.apikey,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        has_error = False
        for target in self.targets:
            if self.is_delivered(target):
                continue

            # No idempotency key is documented. Never automatically retry
            # an ambiguous response or a definitive non-retryable failure.
            if self.recall(("no-retry", target), False):
                has_error = True
                continue

            self.throttle()
            try:
                response = requests.post(
                    self.notify_url,
                    json={
                        "from": self.sender,
                        "to": target,
                        "text": body,
                        "type": msg_type,
                    },
                    headers=headers,
                    verify=True,
                    timeout=self.request_timeout,
                    allow_redirects=False,
                )
                if response.status_code == 429:
                    # The gateway rejected this request before processing.
                    self.logger.warning("easysendsms rate limit reached.")
                    has_error = True
                    continue

                data = response.json()
                ids = (
                    data.get("messageIds") if isinstance(data, dict) else None
                )
                accepted = (
                    response.status_code == 200
                    and isinstance(data, dict)
                    and data.get("status") == "OK"
                    and "error" not in data
                    and isinstance(ids, list)
                    and len(ids) == 1
                    and isinstance(ids[0], str)
                    and ids[0].startswith("OK: ")
                    and bool(ids[0][4:].strip())
                )
                if accepted:
                    self.mark_delivered(target)
                    self.logger.info("easysendsms accepted an SMS submission.")
                    continue

                self.logger.warning(
                    "easysendsms rejected or did not confirm submission "
                    "(HTTP %s).",
                    response.status_code,
                )

            except (requests.RequestException, ValueError):
                # Do not log exceptions or response bodies: they may
                # contain API credentials, recipient numbers or message text.
                self.logger.warning(
                    "easysendsms submission was not confirmed."
                )

            self.remember(("no-retry", target), True)
            has_error = True

        return not has_error

    @property
    def url_identifier(self):
        """Distinguish accounts and senders, independent of recipients."""
        return (self.secure_protocol, self.apikey, self.sender)

    def url(self, privacy=False, *args, **kwargs):
        """Serialize the configuration, optionally masking the API key."""
        params = self.url_parameters(privacy=privacy, *args, **kwargs)
        return "{schema}://{apikey}/{sender}/{targets}?{params}".format(
            schema=self.secure_protocol,
            apikey="****" if privacy else self.quote(self.apikey, safe=""),
            sender=self.quote(self.sender, safe=""),
            targets="/".join(self.targets),
            params=self.urlencode(params),
        )

    def __len__(self):
        """Return the number of recipients."""
        return len(self.targets)

    @staticmethod
    def parse_url(url):
        """Translate the URL and aliases into constructor arguments."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results or results["schema"] != "easysendsms":
            return None

        path = NotifyBase.split_path(results["fullpath"])
        query = results["qsd"]
        results["apikey"] = (
            query["key"]
            if "key" in query
            else NotifyBase.unquote(results["host"])
        )
        results["sender"] = query.get("from")
        if results["sender"] is None and path:
            results["sender"] = path.pop(0)
        results["targets"] = path
        if query.get("to"):
            results["targets"].extend(query["to"].split(","))
        return results
