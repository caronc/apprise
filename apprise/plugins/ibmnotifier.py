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

"""Display a local IBM Notifier message on macOS."""

from contextlib import suppress
import os
import platform
import signal
import subprocess
import time

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from .base import NotifyBase


class NotifyIBMNotifier(NotifyBase):
    """Use only the installed IBM Notifier and a fixed set of arguments."""

    service_name = "IBM Notifier"
    service_url = "https://github.com/IBM/mac-ibm-notifications"
    setup_url = "https://appriseit.com/services/ibmnotifier/"
    protocol = "ibmnotifier"
    templates = ("{schema}://",)
    enabled = platform.system() == "Darwin"
    notify_path = "/Applications/IBM Notifier.app/Contents/MacOS/IBM Notifier"
    requirements = {
        "details": _("Requires IBM Notifier in /Applications on macOS.")
    }
    url_identifier = False
    request_rate_per_sec = 0
    modes = ("banner", "popup")
    template_args = {
        **NotifyBase.template_args,
        "mode": {
            "name": _("Display Mode"),
            "type": "choice:string",
            "values": modes,
            "default": "banner",
        },
        "timer": {
            "name": _("Timeout"),
            "type": "int",
            "min": 1,
            "max": 45,
            "default": 10,
        },
    }

    def __init__(self, mode="banner", timer=10, **kwargs):
        """Validate display mode and bounded timeout before launching."""
        super().__init__(**kwargs)
        if (
            mode not in self.modes
            or not str(timer).isascii()
            or not str(timer).isdigit()
            or len(str(timer)) > 2
            or not 1 <= int(timer) <= 45
        ):
            raise AppriseImproperlyConfigured(
                "Invalid IBM Notifier mode or timer."
            )
        self.mode = mode
        self.timer = int(timer)

    @staticmethod
    def _literal(text):
        """Keep user text from being recognized as a command option."""
        return "\u200b" + text if text.lstrip().startswith("-") else text

    @staticmethod
    def _banner_status(pid):
        """Check the acknowledgement from this launch's helper."""
        child = subprocess.run(
            ["/usr/bin/pgrep", "-P", str(pid), "-x", "IBM Notifier Banner"],
            capture_output=True,
            timeout=1,
            check=False,
        )
        helper = child.stdout.strip()
        if child.returncode or not helper.isdigit():
            return None
        # See IBM mac-ibm-notifications, UserNotificationController.swift.
        # IBM logs the first marker only after UNUserNotificationCenter.add
        # completes successfully. Denied permission can leave the app running.
        accepted = "Rich notification center sent request:"
        denied = "Rich notification authorization not granted"
        predicate = (
            f"processIdentifier == {int(helper)} AND "
            'process == "IBM Notifier Banner" AND '
            f'(eventMessage BEGINSWITH "{accepted}" OR '
            f'eventMessage == "{denied}")'
        )
        result = subprocess.run(
            [
                "/usr/bin/log",
                "show",
                "--last",
                "60s",
                "--style",
                "compact",
                "--predicate",
                predicate,
            ],
            capture_output=True,
            timeout=4,
            check=False,
        )
        if not result.returncode:
            if accepted.encode() in result.stdout:
                return True
            if denied.encode() in result.stdout:
                return False
        return None

    def _send_banner(self, cmd):
        """Wait for submission or user action, then stop tracking."""
        with subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        ) as proc:
            deadline = time.monotonic() + self.timer + 5
            try:
                while (remaining := deadline - time.monotonic()) > 0:
                    try:
                        code = proc.wait(timeout=min(2, remaining))
                    except subprocess.TimeoutExpired:
                        if remaining < 2:
                            break
                        status = self._banner_status(proc.pid)
                        if status is None:
                            continue
                        if not status:
                            self.logger.warning(
                                "IBM Notifier banner permission denied."
                            )
                        return status
                    if code in (0, 200, 239):
                        return True
                    self.logger.warning(
                        "IBM Notifier banner exited with code %d.", code
                    )
                    return False
                self.logger.warning(
                    "IBM Notifier banner submission could not be confirmed."
                )
                return False
            finally:
                # Isolate cleanup to this launch, including its banner helper.
                if proc.poll() is None:
                    try:
                        os.killpg(proc.pid, signal.SIGINT)
                        proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        with suppress(ProcessLookupError):
                            os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass

    def send(self, body, title="", notify_type=NotifyType.INFO, **kwargs):
        """Wait for the local notification to finish within a bounded time."""
        if not self.enabled or not os.access(self.notify_path, os.X_OK):
            self.logger.warning("IBM Notifier is unavailable.")
            return False
        cmd = [
            self.notify_path,
            "-type",
            self.mode,
            "-title",
            self._literal(title or self.app_desc),
            "-subtitle",
            self._literal(body),
        ]
        try:
            if self.mode == "banner":
                return self._send_banner(cmd)
            cmd.extend(["-timeout", str(self.timer)])
            result = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=self.timer + 5,
                check=False,
            )
        except (OSError, ValueError, subprocess.SubprocessError):
            self.logger.warning("Could not complete IBM Notifier request.")
            return False
        # Main button, native timeout, untracked success, or dismissal.
        if result.returncode in (0, 4, 200, 239):
            return True
        self.logger.warning(
            "IBM Notifier exited with code %d.", result.returncode
        )
        return False

    def url(self, privacy=False, *args, **kwargs):
        """Return the local notification URL."""
        params = self.url_parameters(privacy=privacy, *args, **kwargs)
        params.update(mode=self.mode, timer=self.timer)
        return f"{self.protocol}://?{self.urlencode(params)}"

    @staticmethod
    def parse_url(url):
        """Reject network destinations and credential-bearing URLs."""
        result = NotifyBase.parse_url(url, verify_host=False)
        if (
            not result
            or result["host"] not in ("", "_")
            or result["fullpath"] not in (None, "/")
            or any(result.get(key) for key in ("user", "password", "port"))
        ):
            return None
        for key in ("mode", "timer"):
            if key in result["qsd"]:
                result[key] = result["qsd"][key]
        return result
