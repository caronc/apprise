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

"""Notily notification service."""

from json import dumps
import re
from uuid import uuid4

import requests

from ..common import NotifyFormat
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..url import PrivacyMode
from ..utils.json import requests_json_payload
from .base import NotifyBase

# API Endpoint tokens are distinct from Notily MCP and CLI credentials.
API_TOKEN = re.compile(r"notily_api_[A-Za-z0-9_-]{43}")
TARGET_ID = re.compile(
    r"(?:topic:)?[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}"
    r"-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)


class NotifyNotily(NotifyBase):
    """Send a text notification to a Notily receiving endpoint or Topic."""

    service_name = "Notily"
    service_url = "https://www.notily.app/"
    secure_protocol = "notily"
    setup_url = "https://appriseit.com/services/notily/"
    notify_url = "https://api.notily.app/api/v1/messages"

    notify_format = NotifyFormat.TEXT
    title_maxlen = 200
    body_maxlen = 1000
    attachment_support = False
    service_retry = 0

    templates = ("{schema}://{token}/{target}",)
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "token": {
                "name": _("API Key"),
                "type": "string",
                "required": True,
                "private": True,
            },
            "target": {
                "name": _("Target ID"),
                "type": "string",
                "required": True,
            },
        },
    )

    def __init__(self, token=None, target=None, **kwargs):
        """Require an API Endpoint token and an explicit stable destination."""
        super().__init__(**kwargs)
        if not isinstance(token, str) or not API_TOKEN.fullmatch(token):
            raise AppriseImproperlyConfigured(
                "An invalid Notily API token was specified."
            )
        if not isinstance(target, str) or not TARGET_ID.fullmatch(target):
            raise AppriseImproperlyConfigured(
                "An invalid Notily endpoint or Topic ID was specified."
            )

        self.token = token
        self.target = target.lower()

    @property
    def url_identifier(self):
        """Identify the service account, without identifying the recipient."""
        return (self.secure_protocol, self.token)

    def url(self, privacy=False, *args, **kwargs):
        """Return a round-trippable URL, hiding the token in privacy mode."""
        return self.construct_url(
            host=self.pprint(
                self.token, privacy, mode=PrivacyMode.Secret, quote=False
            ),
            targets=[self.target],
            privacy=privacy,
        )

    @staticmethod
    def parse_url(url):
        """Parse an API token and exactly one receiver ID."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            return results

        # The origin is fixed; reject userinfo and ports rather than silently
        # treating them as part of the token.
        if (
            results.get("user")
            or results.get("password")
            or results.get("port")
        ):
            return None

        entries = NotifyNotily.split_path(results["fullpath"])
        results["token"] = results["host"]
        results["target"] = entries[0] if len(entries) == 1 else None
        return results

    def send(self, body, title="", **kwargs):
        """Submit a message and verify dispatch acceptance."""
        if not title.strip() and not body.strip():
            self.logger.warning(
                "Notily requires a non-empty title or content."
            )
            return False

        if len(title) > self.title_maxlen or len(body) > self.body_maxlen:
            self.logger.warning("Notily message exceeds the service limits.")
            return False

        if self.is_delivered(self.target):
            return True

        # A Topic can have more than one concrete recipient. A terminal
        # partial failure is not permission to repeat any accepted sends.
        if self.recall("notily-terminal-failure"):
            return False

        # A lost response can leave dispatch status unknown. The same unique
        # key is reused by Apprise retries of this message piece. Notily
        # retains its result for 24 hours; new notifications use new keys.
        key = self.recall("notily-idempotency-key")
        if key is None:
            key = str(uuid4())
            self.remember("notily-idempotency-key", key)

        headers = {
            "User-Agent": self.app_id,
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Idempotency-Key": key,
        }
        payload = {"to": [self.target], "title": title, "content": body}

        self.throttle()
        try:
            response = requests.post(
                self.notify_url,
                data=dumps(payload),
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=False,
            )
        except requests.RequestException:
            # Raw exceptions and response contents may expose credentials or
            # private messages. Log a safe, actionable message instead.
            self.logger.warning(
                "Could not confirm the Notily response; "
                "check delivery history before resending."
            )
            return False

        if response.status_code != requests.codes.accepted:
            self.logger.warning(
                "Notily rejected the send (HTTP %d); "
                "check credential and delivery history.",
                response.status_code,
            )
            # An explicit rejected request or an all-failed original receipt
            # should be inspected in Notily; don't blindly retry it.
            self.remember("notily-terminal-failure", True)
            return False

        receipt = requests_json_payload(response)
        targets = receipt.get("to")
        if not (
            receipt.get("status") == "accepted"
            and isinstance(receipt.get("id"), str)
            and receipt["id"]
            and isinstance(targets, list)
            and targets
            and all(
                isinstance(target, dict) and target.get("status") == "accepted"
                for target in targets
            )
        ):
            self.logger.warning(
                "Notily dispatch was not fully accepted; "
                "inspect the delivery receipt before retrying."
            )
            self.remember("notily-terminal-failure", True)
            return False

        # Dispatch acceptance isn't a guarantee of device receipt.
        self.mark_delivered(self.target)
        self.logger.info("Notily accepted the notification for dispatch.")
        return True
