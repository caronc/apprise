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

"""Local macOS notifications through the built-in AppleScript interpreter."""

from __future__ import annotations

import json
import platform
import subprocess
from typing import Any, Optional

from ..common import NotifyType
from ..locale import gettext_lazy as _
from .base import NotifyBase

# Keep the program constant. Read all fields as data, including strings that
# look like AppleScript source or command-line switches.
_SCRIPT = """use framework "Foundation"
use scripting additions

set fd to current application's NSFileHandle's fileHandleWithStandardInput()
set rawData to fd's readDataToEndOfFile()
set parser to current application's NSJSONSerialization
set fields to (parser's JSONObjectWithData:rawData ¬
    options:0 |error|:(missing value)) as list
set {alertTitle, subText, alertBody, alertSound} to fields
if alertSound is "" then
    display notification alertBody with title alertTitle subtitle subText
else
    display notification alertBody with title alertTitle subtitle subText ¬
        sound name alertSound
end if
"""


class NotifyAppleScript(NotifyBase):
    """Post a notification in the current macOS desktop session."""

    enabled = platform.system() == "Darwin"
    service_name = "AppleScript"
    service_url = (
        "https://developer.apple.com/library/archive/documentation/"
        "LanguagesUtilities/Conceptual/MacAutomationScriptingGuide/"
        "DisplayNotifications.html"
    )
    setup_url = "https://appriseit.com/services/applescript/"
    protocol = "applescript"
    templates = ("{schema}://",)
    url_identifier = False
    request_rate_per_sec = 0
    socket_read_timeout = 10.0
    template_args = {
        **NotifyBase.template_args,
        "subtitle": {"name": _("Subtitle"), "type": "string"},
        "sound": {"name": _("Sound"), "type": "string"},
    }

    def __init__(
        self, subtitle: str = "", sound: str = "", **kwargs: Any
    ) -> None:
        """Store the optional subtitle and macOS sound name."""
        super().__init__(**kwargs)
        self.subtitle = subtitle
        self.sound = sound

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Report whether osascript accepted the notification."""
        if not self.enabled:
            return False

        fields = [title or self.app_desc, self.subtitle, body, self.sound]
        self.throttle()
        try:
            subprocess.run(
                ["/usr/bin/osascript", "-e", _SCRIPT],
                input=json.dumps(fields).encode("utf-8"),
                check=True,
                timeout=self.socket_read_timeout,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            self.logger.warning("AppleScript failed (%s).", type(exc).__name__)
            return False
        return True

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Reconstruct the local notification URL."""
        params = self.url_parameters(privacy=privacy, *args, **kwargs)
        for name in ("subtitle", "sound"):
            value = getattr(self, name)
            if value:
                params[name] = "****" if privacy else value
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
        if results["qsd"].get("host"):
            return None
        for name in ("subtitle", "sound"):
            if results["qsd"].get(name):
                results[name] = results["qsd"][name]
        return results
