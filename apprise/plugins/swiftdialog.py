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

from __future__ import annotations

import json
import os
import platform
import subprocess
from typing import Any, Optional

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from .base import NotifyBase


class NotifySwiftDialog(NotifyBase):
    """Display a timed dialog or a Notification Center alert on this Mac."""

    enabled = platform.system() == "Darwin"
    service_name = _("swiftDialog")
    service_url = "https://github.com/swiftDialog/swiftDialog"
    setup_url = "https://appriseit.com/services/swiftdialog/"
    protocol = "swiftdialog"
    templates = ("{schema}://",)
    url_identifier = False
    request_rate_per_sec = 0
    notify_path = "/usr/local/bin/dialog"
    requirements = {
        "details": _(
            "Requires macOS and swiftDialog at /usr/local/bin/dialog."
        )
    }

    modes = ("dialog", "notification")
    default_timer = 15
    icons = {
        NotifyType.INFO: "info.circle",
        NotifyType.SUCCESS: "checkmark.circle",
        NotifyType.WARNING: "exclamationmark.triangle",
        NotifyType.FAILURE: "xmark.octagon",
    }

    template_args = {
        **NotifyBase.template_args,
        "mode": {
            "name": _("Display Mode"),
            "type": "choice:string",
            "values": modes,
            "default": modes[0],
        },
        "timer": {
            "name": _("Dialog Timer (seconds)"),
            "type": "int",
            "min": 1,
            "max": 300,
            "default": default_timer,
        },
    }

    def __init__(
        self, mode: str = "dialog", timer: int = default_timer, **kwargs: Any
    ) -> None:
        """Validate the display mode and bound the wait for dismissal."""
        super().__init__(**kwargs)
        self.mode = str(mode).lower()
        if self.mode not in self.modes:
            raise AppriseImproperlyConfigured("Invalid swiftDialog mode.")
        try:
            self.timer = int(str(timer))
        except ValueError as exc:
            raise AppriseImproperlyConfigured(
                "Invalid swiftDialog timer."
            ) from exc
        if not 1 <= self.timer <= 300:
            raise AppriseImproperlyConfigured(
                "The swiftDialog timer must be between 1 and 300 seconds."
            )

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Run swiftDialog without interpreting message text as CLI options."""
        if not self.enabled or not os.access(self.notify_path, os.X_OK):
            self.logger.warning("swiftDialog is unavailable on this system.")
            return False

        # swiftDialog loads messages ending in .md from disk or the network.
        if body.lower().endswith(".md"):
            body += "\u200b"
        payload = {"title": title or self.app_desc, "message": body}
        cmd = [self.notify_path, "--jsonstring", json.dumps(payload)]
        timeout = 15
        if self.mode == "notification":
            cmd.append("--notification")
        else:
            cmd.extend(
                [
                    "--timer",
                    str(self.timer),
                    "--button1text",
                    str(_("OK")),
                    "--icon",
                    "SF=" + self.icons[notify_type],
                ]
            )
            timeout += self.timer

        self.throttle()
        try:
            result = subprocess.run(
                cmd, capture_output=True, timeout=timeout, check=False
            )
        except (OSError, subprocess.SubprocessError):
            self.logger.warning("Failed to run swiftDialog.")
            return False

        # A dialog that closed on its own timer was displayed successfully.
        if result.returncode == 0 or (
            self.mode == "dialog" and result.returncode == 4
        ):
            return True
        self.logger.warning(
            "swiftDialog exited with code %d.", result.returncode
        )
        return False

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Return the local notification URL."""
        params = self.url_parameters(privacy=privacy, *args, **kwargs)
        params.update(mode=self.mode, timer=self.timer)
        return f"{self.protocol}://_/?{self.urlencode(params)}"

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Read swiftDialog options from a local URL."""
        results = NotifyBase.parse_url(url, verify_host=False)
        # A remote-looking destination must never display on the local Mac.
        if not results or results["host"] not in ("", "_"):
            return None
        if results["fullpath"] not in (None, "/") or any(
            results.get(key) for key in ("user", "password", "port")
        ):
            return None
        for key in ("mode", "timer"):
            if key in results["qsd"]:
                results[key] = results["qsd"][key]
        return results
