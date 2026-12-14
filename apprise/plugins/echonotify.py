# SPDX-License-Identifier: BSD-2-Clause
"""Send messages to an EchoNotify (Echo酱) channel over HTTPS.

echonotify://{push_id}/
echonotify://{push_id}/?secret={signing_key}
"""

import hmac
import json
import time
from typing import Any, Optional

import requests

from ..common import NotifyType, OverflowMode
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..url import PrivacyMode
from ..utils.parse import validate_regex
from .base import NotifyBase


class NotifyEchoNotify(NotifyBase):
    """Send a plain text message to one EchoNotify channel."""

    service_name = "EchoNotify"
    service_url = "https://echo.dorimu.cn/"
    setup_url = "https://echo.dorimu.cn/guide/api/"
    secure_protocol = "echonotify"
    notify_url = "https://echo.dorimu.cn/push/{push_id}"
    title_maxlen = 120
    body_maxlen = 4000
    overflow_mode = OverflowMode.TRUNCATE

    templates = ("{schema}://{push_id}",)
    template_tokens = {
        **NotifyBase.template_tokens,
        "push_id": {
            "name": _("Push ID"),
            "type": "string",
            "private": True,
            "required": True,
            "regex": (r"^[A-Za-z0-9_-]+$", ""),
        },
    }
    template_args = {
        **NotifyBase.template_args,
        "secret": {
            "name": _("Signing Key"),
            "type": "string",
            "private": True,
            "regex": (r"^[A-Fa-f0-9]{64}$", ""),
        },
    }

    def __init__(
        self, push_id: str, secret: Optional[str] = None, **kwargs: Any
    ) -> None:
        """Validate the channel and the optional hexadecimal signing key."""
        super().__init__(**kwargs)
        self.push_id = validate_regex(
            push_id, *self.template_tokens["push_id"]["regex"]
        )
        if not self.push_id:
            raise AppriseImproperlyConfigured(
                "Enter the Push ID from EchoNotify Channel Management."
            )

        self.secret = None
        if secret is not None:
            self.secret = validate_regex(
                secret, *self.template_args["secret"]["regex"]
            )
            if not self.secret:
                raise AppriseImproperlyConfigured(
                    "EchoNotify requires a 64-character hex signing key."
                )

    def send(
        self, body: str, title: str = "", notify_type=NotifyType.INFO, **kwargs
    ) -> bool:
        """Return success when EchoNotify acknowledges the message."""
        title = (title or "").strip()
        content = body if body and body.strip() else title
        if not content:
            return False

        payload = {
            "title": (title or self.app_id)[: self.title_maxlen],
            "content": content[: self.body_maxlen],
        }
        data = json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        headers = {"Content-Type": "application/json"}

        self.throttle()
        if self.secret:
            # The timestamp and the exact bytes sent on the wire are signed.
            timestamp = str(int(time.time()))
            digest = hmac.digest(
                bytes.fromhex(self.secret),
                timestamp.encode("ascii") + b"." + data,
                "sha256",
            )
            headers["X-Timestamp"] = timestamp
            headers["X-Signature-256"] = "sha256=" + digest.hex()

        try:
            response = requests.post(
                self.notify_url.format(push_id=self.push_id),
                data=data,
                headers=headers,
                timeout=self.request_timeout,
                verify=self.verify_certificate,
                allow_redirects=False,
            )
        except requests.RequestException:
            # The exception may include the full webhook URL.
            self.logger.warning("Could not reach EchoNotify.")
            return False

        if response.status_code != requests.codes.ok:
            self.logger.warning(
                "EchoNotify request failed (HTTP %s).", response.status_code
            )
            return False

        try:
            reply = response.json()
        except ValueError:
            self.logger.warning("Invalid JSON response from EchoNotify.")
            return False

        if (
            not isinstance(reply, dict)
            or reply.get("code") != 200
            or not isinstance(reply.get("result"), dict)
            or not reply["result"].get("message_id")
        ):
            self.logger.warning(
                "Could not confirm that EchoNotify received the message."
                " Check the message list before retrying."
            )
            return False

        self.logger.info("EchoNotify accepted the notification.")
        return True

    @property
    def url_identifier(self):
        """Identify a channel independently of its current signing key."""
        return (self.secure_protocol, self.push_id)

    def url(self, privacy: bool = False, *args, **kwargs) -> str:
        """Build a reusable or redacted Apprise URL."""
        params = self.url_parameters(privacy=privacy, *args, **kwargs)
        if self.secret:
            params["secret"] = self.pprint(
                self.secret, privacy, mode=PrivacyMode.Secret, safe=""
            )
        push_id = self.pprint(
            self.push_id, privacy, mode=PrivacyMode.Secret, safe=""
        )
        return f"{self.secure_protocol}://{push_id}/?{self.urlencode(params)}"

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parse a Push ID and an optional channel signing key."""
        result = NotifyBase.parse_url(url, verify_host=False)
        if not result or result.get("user") or result.get("port"):
            return None
        if result.get("fullpath") not in ("", "/", None):
            return None
        result["push_id"] = NotifyEchoNotify.unquote(result["host"])
        result["host"] = None
        if "secret" in result["qsd"]:
            result["secret"] = result["qsd"]["secret"]
        return result
