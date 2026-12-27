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

"""Publish a message or severity to an existing Adafruit IO feed."""

import re

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from .base import NotifyBase


class NotifyAdafruitIO(NotifyBase):
    """Adafruit IO HTTPS feed publisher."""

    service_name = "Adafruit IO"
    service_url = "https://io.adafruit.com/"
    setup_url = "https://io.adafruit.com/api/docs/"
    secure_protocol = "adafruitio"
    templates = ("{schema}://{user}:{password}@{host}",)
    modes = ("text", "severity")
    template_tokens = {
        "user": {"name": _("Username"), "type": "string", "required": True},
        "password": {
            "name": _("API Key"),
            "type": "string",
            "private": True,
            "required": True,
        },
        "host": {"name": _("Name"), "type": "string", "required": True},
    }
    template_args = {
        **NotifyBase.template_args,
        "mode": {
            "name": _("Mode"),
            "type": "choice:string",
            "values": modes,
            "default": "text",
        },
    }
    request_rate_per_sec = 2.0

    def __init__(self, mode="text", **kwargs):
        super().__init__(**kwargs)
        self.mode = mode
        if not (
            re.fullmatch(r"[a-zA-Z0-9_-]+", self.user or "")
            and re.fullmatch(r"[a-zA-Z0-9_-]+", self.password or "")
            and re.fullmatch(
                r"[a-z0-9_-]+(?:[.][a-z0-9_-]+)?", self.host or ""
            )
            and mode in self.modes
        ):
            raise AppriseImproperlyConfigured("Invalid Adafruit IO settings.")

    def send(self, body, title="", notify_type=NotifyType.INFO, **kwargs):
        """Submit one data point, without forwarding the key on redirects."""
        if self.mode == "severity":
            value = NotifyType(notify_type).value
        else:
            value = f"{title}: {body}" if title else body
        if len(value.encode("utf-8")) > 1024:
            self.logger.warning("Adafruit IO value exceeds 1024 bytes.")
            return False
        self.throttle()
        try:
            response = requests.post(
                f"https://io.adafruit.com/api/v2/{self.user}/feeds/{self.host}/data",
                headers={
                    "X-AIO-Key": self.password,
                    "User-Agent": self.app_id,
                },
                json={"value": value},
                timeout=self.request_timeout,
                allow_redirects=False,
                verify=True,
            )
        except requests.RequestException:
            self.logger.warning("Adafruit IO connection failed.")
            return False
        if response.status_code not in (200, 201):
            self.logger.warning(
                "Adafruit IO returned HTTP %s.", response.status_code
            )
            return False
        return True

    @property
    def url_identifier(self):
        """Identify the account independently of the destination feed."""
        return (self.secure_protocol, self.user, self.password)

    def url(self, privacy=False, *args, **kwargs):
        """Rebuild the URL with optional key masking."""
        params = self.url_parameters(privacy=privacy, *args, **kwargs)
        params["mode"] = self.mode
        return f"{self.secure_protocol}://{self.url_auth(privacy)}{self.host}?{self.urlencode(params)}"

    @staticmethod
    def parse_url(url):
        """Accept a single feed key and no port or path."""
        result = NotifyBase.parse_url(url, verify_host=False)
        if (
            not result
            or result["port"] is not None
            or result["fullpath"] not in (None, "/")
        ):
            return None
        result["mode"] = result["qsd"].get("mode", "text")
        return result
