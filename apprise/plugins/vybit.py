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

"""Send a message with the sound selected for a Vybit webhook."""

import re
from urllib.parse import urlsplit

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from .base import NotifyBase


class NotifyVybit(NotifyBase):
    """Use vybit://KEY or the HTTPS Trigger URI from Trigger Settings."""

    service_name = "Vybit"
    service_url = "https://www.vybit.net/"
    setup_url = "https://www.vybit.net/how-it-works"
    secure_protocol = "vybit"
    templates = ("{schema}://{token}",)
    title_maxlen = 0
    template_tokens = {
        **NotifyBase.template_tokens,
        "token": {
            "name": _("Trigger Key"),
            "type": "string",
            "private": True,
            "required": True,
            "regex": (r"^[a-zA-Z0-9_-]+$", ""),
        },
    }
    template_args = {
        **NotifyBase.template_args,
        "token": {"alias_of": "token"},
        "click": {"name": _("Click URL"), "type": "string"},
        "imageurl": {"name": _("Image URL"), "type": "string"},
    }

    def __init__(self, token, click=None, imageurl=None, **kwargs):
        """Keep each trigger key bound to one sound."""
        super().__init__(**kwargs)
        if not isinstance(token, str) or not re.fullmatch(
            r"[a-zA-Z0-9_-]+", token
        ):
            raise AppriseImproperlyConfigured("Invalid Vybit trigger key.")
        self.token = token
        self.click = self._link(click)
        self.imageurl = self._link(imageurl, image=True)

    @staticmethod
    def _link(value, image=False):
        """Validate the remote URL without fetching any content."""
        if value is None:
            return None
        try:
            parsed = urlsplit(value)
            if (
                parsed.scheme == "https"
                and parsed.hostname
                and parsed.port != 0
                and parsed.username is None
                and not re.search(r"[\\\s\x00-\x1f\x7f]", value)
                and (
                    not image
                    or parsed.path.lower().endswith((".png", ".jpg", ".jpeg"))
                )
            ):
                return value
        except (ValueError, TypeError, AttributeError):
            pass
        raise AppriseImproperlyConfigured("Invalid Vybit link or image URL.")

    def send(self, body, title="", notify_type=NotifyType.INFO, **kwargs):
        """Check Vybit's application result even when HTTP succeeds."""
        payload = {"message": f"{title}\n{body}" if title else body}
        if self.click:
            payload["linkUrl"] = self.click
        if self.imageurl:
            payload["imageUrl"] = self.imageurl
        self.throttle()
        try:
            response = requests.post(
                f"https://vybit.net/trigger/{self.token}",
                json=payload,
                headers={"User-Agent": self.app_id},
                timeout=self.request_timeout,
                verify=self.verify_certificate,
                allow_redirects=False,
            )
            if response.status_code != 200:
                self.logger.warning(
                    "Vybit HTTP error %d", response.status_code
                )
                return False
            data = response.json()
        except (requests.RequestException, ValueError):
            self.logger.warning(
                "Vybit request failed or returned invalid JSON."
            )
            return False
        if isinstance(data, dict) and str(data.get("result")) == "1":
            return True
        if isinstance(data, dict) and data.get("reason") == "vybit_off":
            self.logger.warning("This Vybit is turned off.")
        elif isinstance(data, dict) and data.get("reason") == "monthly_limit":
            self.logger.warning("Vybit monthly notification limit reached.")
        else:
            self.logger.warning("Vybit did not confirm delivery.")
        return False

    @property
    def url_identifier(self):
        """Identify a single trigger."""
        return (self.secure_protocol, self.token)

    def url(self, privacy=False, *args, **kwargs):
        """Serialize the URL with optional credential masking."""
        key = self.pprint(self.token, privacy, safe="")
        options = self.url_parameters(privacy=privacy, **kwargs)
        if not privacy:
            if self.click:
                options["click"] = self.click
            if self.imageurl:
                options["imageurl"] = self.imageurl
        params = self.urlencode(options)
        return f"vybit://{key}/?{params}"

    @staticmethod
    def parse_url(url):
        """Parse an Apprise URL or a YAML token override."""
        result = NotifyBase.parse_url(url, verify_host=False)
        if (
            not result
            or result.get("user")
            or result.get("port")
            or result.get("fullpath") not in ("", "/", None)
        ):
            return None
        result["token"] = result["qsd"].get("token") or result["host"]
        for field in ("click", "imageurl"):
            if field in result["qsd"]:
                result[field] = result["qsd"][field]
        return result

    @staticmethod
    def parse_native_url(url):
        """Accept a copied HTTPS Trigger URI."""
        match = re.fullmatch(
            r"https://vybit\.net/trigger/([A-Za-z0-9_-]+)/?", url
        )
        if match:
            return NotifyVybit.parse_url("vybit://" + match[1])
        return None
