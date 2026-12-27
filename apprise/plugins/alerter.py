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

"""Local macOS alerts using https://github.com/vjeantet/alerter."""

from __future__ import annotations

import os
from pathlib import Path
import platform
import re
import subprocess
from typing import Any, Optional, Union

from ..common import NotifyImageSize, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import parse_bool
from .base import NotifyBase


class NotifyAlerter(NotifyBase):
    """Send one timed notification to the current macOS desktop."""

    enabled = platform.system() == "Darwin"
    service_name = "alerter"
    service_url = "https://github.com/vjeantet/alerter"
    setup_url = "https://appriseit.com/services/alerter/"
    protocol = "alerter"
    templates = ("{schema}://",)
    url_identifier = False
    request_rate_per_sec = 0
    image_size = NotifyImageSize.XY_128
    notify_paths = ("/opt/homebrew/bin/alerter", "/usr/local/bin/alerter")
    requirements = {
        "details": _("Requires macOS and the alerter command-line tool.")
    }
    default_timeout = 15
    template_args = {
        **NotifyBase.template_args,
        "timeout": {
            "name": _("Display Time (seconds)"),
            "type": "int",
            "min": 1,
            "max": 60,
            "default": default_timeout,
        },
        "subtitle": {"name": _("Subtitle"), "type": "string"},
        "sound": {"name": _("Sound"), "type": "string"},
        "group": {"name": _("Group"), "type": "string"},
        "close": {"name": _("Close Button Label"), "type": "string"},
        "image": {
            "name": _("Include Image"),
            "type": "bool",
            "default": True,
            "map_to": "include_image",
        },
    }

    def __init__(
        self,
        timeout: Union[int, str] = default_timeout,
        subtitle: str = "",
        sound: str = "",
        group: str = "",
        close: str = "",
        include_image: bool = True,
        **kwargs: Any,
    ) -> None:
        """Validate display options before invoking alerter."""
        super().__init__(**kwargs)
        if not re.fullmatch(r"[1-9][0-9]?", str(timeout)) or int(timeout) > 60:
            raise AppriseImproperlyConfigured("Expected 1 to 60 seconds")
        # alerter removes the previous group before posting. ALL clears
        # every delivered notification for the sender.
        if group.strip().upper() == "ALL":
            raise AppriseImproperlyConfigured("Reserved alerter group")
        self.timeout = int(timeout)
        self.subtitle = subtitle
        self.sound = sound
        self.group = group
        self.close_label = close
        self.include_image = include_image

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Wait for a click, dismissal or alerter's own display timeout."""
        if not self.enabled:
            return False
        path = next(
            (p for p in self.notify_paths if os.access(p, os.X_OK)), None
        )
        if not path:
            self.logger.warning("Could not find the alerter executable.")
            return False

        # Bind each value to its option, even when text starts with '--'.
        cmd = [
            path,
            f"--title={title or self.app_desc}",
            f"--message={body}",
            f"--timeout={self.timeout}",
        ]
        for option, value in (
            ("subtitle", self.subtitle),
            ("sound", self.sound),
            ("group", self.group),
            ("close-label", self.close_label),
        ):
            if value:
                cmd.append(f"--{option}={value}")
        if self.include_image:
            icon = self.image_path(notify_type, extension=".png")
            if icon and Path(icon).is_file():
                cmd.append(f"--app-icon={Path(icon).resolve()}")

        self.throttle()
        try:
            # Allow for process startup in addition to the display timer.
            subprocess.run(
                cmd,
                check=True,
                timeout=self.timeout + self.socket_read_timeout,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            # Exception strings can include the full notification.
            self.logger.warning("alerter failed (%s).", type(exc).__name__)
            return False
        return True

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Return the local service URL."""
        params = self.url_parameters(privacy=privacy, *args, **kwargs)
        params.update(
            timeout=self.timeout, image="yes" if self.include_image else "no"
        )
        for key, value in (
            ("subtitle", self.subtitle),
            ("sound", self.sound),
            ("group", self.group),
            ("close", self.close_label),
        ):
            if value:
                params[key] = "****" if privacy else value
        return f"{self.protocol}://?{self.urlencode(params)}"

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Accept only local destinations."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results or results["host"] not in ("", "_"):
            return None
        if results["fullpath"] not in (None, "/") or any(
            results.get(k) for k in ("user", "password", "port")
        ):
            return None
        query = results["qsd"]
        for key in ("timeout", "subtitle", "sound", "group", "close"):
            if query.get(key):
                results[key] = query[key]
        results["include_image"] = parse_bool(query.get("image", True))
        return results
