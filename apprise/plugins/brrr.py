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


"""Send brrr notifications using a shared or device-specific webhook."""

import re

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from .base import NotifyBase

TOKEN = r"br_[A-Za-z0-9_-]+"
SOUNDS = (
    "default",
    "system",
    "brrr",
    "bell_ringing",
    "bubble_ding",
    "bubbly_success_ding",
    "cat_meow",
    "calm1",
    "calm2",
    "cha_ching",
    "dog_barking",
    "door_bell",
    "duck_quack",
    "emergency",
    "short_triple_blink",
    "upbeat_bells",
    "warm_soft_error",
)
LEVELS = ("passive", "active", "time-sensitive", "critical")


class NotifyBrrr(NotifyBase):
    """Send Apple push notifications via brrr."""

    service_name = "brrr"
    service_url = "https://brrr.now/"
    setup_url = "https://brrr.now/docs/"
    secure_protocol = "brrr"
    notify_url = "https://api.brrr.now/v1/send"
    templates = ("{schema}://{token}",)
    template_tokens = {
        **NotifyBase.template_tokens,
        "token": {
            "name": _("Webhook Secret"),
            "type": "string",
            "private": True,
            "required": True,
            "regex": (rf"^{TOKEN}$", ""),
        },
    }
    template_args = {
        **NotifyBase.template_args,
        "sound": {
            "name": _("Sound"),
            "type": "choice:string",
            "values": SOUNDS,
        },
        "thread_id": {"name": _("Thread ID"), "type": "string"},
        "interruption_level": {
            "name": _("Interruption Level"),
            "type": "choice:string",
            "values": LEVELS,
        },
        "volume": {
            "name": _("Critical Alert Volume"),
            "type": "float",
            "min": 0,
            "max": 1,
        },
    }

    def __init__(
        self,
        token,
        sound=None,
        thread_id=None,
        interruption_level=None,
        volume=None,
        **kwargs,
    ):
        """Validate the webhook and optional alert settings."""
        super().__init__(**kwargs)
        if not isinstance(token, str) or not re.fullmatch(TOKEN, token):
            raise AppriseImproperlyConfigured("Invalid brrr webhook secret.")
        self.token = token
        if sound is not None and sound not in SOUNDS:
            raise AppriseImproperlyConfigured("Invalid brrr sound.")
        if interruption_level is not None and interruption_level not in LEVELS:
            raise AppriseImproperlyConfigured(
                "Invalid brrr interruption level."
            )
        if volume is not None:
            try:
                volume = float(volume)
            except (ValueError, TypeError) as exc:
                raise AppriseImproperlyConfigured(
                    "Invalid brrr volume."
                ) from exc
            if interruption_level != "critical" or not 0 <= volume <= 1:
                raise AppriseImproperlyConfigured(
                    "Use brrr volume 0 to 1 only with critical alerts."
                )
        self.options = {
            key: value
            for key, value in {
                "thread_id": thread_id,
                "sound": sound,
                "interruption_level": interruption_level,
                "volume": volume,
            }.items()
            if value is not None
        }

    def send(self, body, title="", notify_type=NotifyType.INFO, **kwargs):
        """POST to the fixed endpoint with the secret outside the URL."""
        payload = {"message": body, **self.options}
        if title:
            payload["title"] = title
        self.throttle()
        try:
            response = requests.post(
                self.notify_url,
                json=payload,
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "User-Agent": self.app_id,
                },
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=False,
            )
        except requests.RequestException:
            self.logger.warning("Could not connect to brrr.")
            return False
        if not 200 <= response.status_code < 300:
            self.logger.warning("brrr returned HTTP %d.", response.status_code)
            return False
        self.logger.info("Sent brrr notification.")
        return True

    @property
    def url_identifier(self):
        """Identify the webhook independently of presentation options."""
        return (self.secure_protocol, self.token)

    def url(self, privacy=False, *args, **kwargs):
        """Rebuild the Apprise URL with optional secret masking."""
        params = self.url_parameters(privacy=privacy, *args, **kwargs)
        params.update(self.options)
        token = self.pprint(self.token, privacy, safe="")
        return f"{self.secure_protocol}://{token}/?{self.urlencode(params)}"

    @staticmethod
    def parse_url(url):
        """Parse brrr://SECRET and optional notification fields."""
        result = NotifyBase.parse_url(url, verify_host=False)
        if (
            not result
            or result.get("user")
            or result.get("port")
            or result.get("fullpath") not in (None, "", "/")
        ):
            return None
        result["token"] = result.pop("host", None)
        for key in ("sound", "thread_id", "interruption_level", "volume"):
            if key in result["qsd"]:
                result[key] = result["qsd"][key]
        return result

    @staticmethod
    def parse_native_url(url):
        """Accept the HTTPS webhook copied from the app."""
        match = re.fullmatch(rf"https://api\.brrr\.now/v1/({TOKEN})/?", url)
        if match:
            return NotifyBrrr.parse_url(f"brrr://{match[1]}")
        return None
