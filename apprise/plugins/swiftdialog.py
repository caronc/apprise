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

# Show a timed dialog or a Notification Center alert on the Mac running
# Apprise, using swiftDialog.
#
# Install swiftDialog with Homebrew (or its signed .pkg release):
#    brew install --cask swiftdialog
#
# Either way the `dialog` command is placed at /usr/local/bin/dialog.
#
# Post an alert to Notification Center:
#    swiftdialog://
#
# Show a dialog instead.  Apprise waits until it is closed or its timer
# runs out:
#    swiftdialog://?mode=dialog&timer=10
#
# Resources:
# - https://github.com/swiftDialog/swiftDialog
# - https://swiftdialog.app/
from __future__ import annotations

import json
import os
import platform
import signal
import subprocess
from typing import Any, Optional, Union

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import parse_choice
from .base import NotifyBase

# How long swiftDialog gets to close its window once asked to stop
NOTIFY_SWIFTDIALOG_STOP_TIMEOUT = 5.0


class NotifySwiftDialog(NotifyBase):
    """Display a timed dialog or a Notification Center alert on this Mac."""

    # swiftDialog only exists on macOS
    enabled = platform.system() == "Darwin"

    # The default descriptive name associated with the Notification
    service_name = _("swiftDialog")

    # The services URL
    service_url = "https://github.com/swiftDialog/swiftDialog"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/swiftdialog/"

    # The default protocol
    protocol = "swiftdialog"

    # Define object templates
    templates = ("{schema}://",)

    # swiftdialog:// URLs do not contain enough detail for a unique
    # identifier.
    url_identifier = False

    # Nothing leaves this Mac, so there is no rate limit to respect
    request_rate_per_sec = 0

    # Where the swiftDialog installer places its `dialog` command
    notify_path = "/usr/local/bin/dialog"

    requirements = {
        # Define our required packaging in order to work
        "details": _(
            "Requires macOS and swiftDialog at /usr/local/bin/dialog."
        )
    }

    # The ways a message can be shown.  The first one is the default, and
    # posts the message without waiting, like macosx:// does.
    modes = ("notification", "dialog")

    # How many seconds a dialog stays open when nobody closes it
    default_timer = 15

    # Extra seconds given to swiftDialog itself before we stop waiting.
    # Nothing goes over a network, so ?rto= tunes this wait instead.
    socket_read_timeout = 30.0

    # The SF Symbols icon a dialog shows for each notification type
    icons = {
        NotifyType.INFO: "info.circle",
        NotifyType.SUCCESS: "checkmark.circle",
        NotifyType.WARNING: "exclamationmark.triangle",
        NotifyType.FAILURE: "xmark.octagon",
    }

    # Define our template arguments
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
            "max": 45,
            "default": default_timer,
        },
    }

    def __init__(
        self,
        mode: Optional[str] = None,
        timer: Optional[Union[int, str]] = None,
        **kwargs: Any,
    ) -> None:
        """Validate the display mode and bound the wait for dismissal."""
        super().__init__(**kwargs)

        # Accept any case or a short form such as "dia".  Leaving the mode
        # out posts to Notification Center.
        self.mode = parse_choice(mode, self.modes) if mode else self.modes[0]
        if not self.mode:
            msg = f"The swiftDialog mode specified ({mode}) is invalid."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        try:
            # Whole seconds only, so "1.5" is refused rather than rounded
            self.timer = (
                self.default_timer if timer is None else int(str(timer))
            )

        except ValueError as exc:
            msg = f"The swiftDialog timer specified ({timer}) is invalid."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg) from exc

        # Keep the timer short since Apprise waits for the dialog to close
        if not 1 <= self.timer <= 45:
            msg = (
                f"The swiftDialog timer specified ({self.timer}) must be"
                " between 1 and 45 seconds."
            )
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Run swiftDialog without interpreting message text as CLI options."""
        # Stop early when this is not a Mac or swiftDialog is missing
        if not self.enabled or not os.access(self.notify_path, os.X_OK):
            self.logger.warning(
                "swiftDialog is unavailable on this system (expected at %s).",
                self.notify_path,
            )
            return False

        # swiftDialog loads messages ending in .md from disk or the network.
        # A zero-width space keeps the message as the text that was sent.
        if body.lower().endswith(".md"):
            body += "\u200b"

        # The title and message travel as JSON, so text that looks like a
        # command line option is never read as one.
        payload = {"title": title or self.app_desc, "message": body}
        cmd = [self.notify_path, "--jsonstring", json.dumps(payload)]

        # Give swiftDialog a moment to start and post the message
        timeout = self.socket_read_timeout
        if self.mode == "notification":
            # Post to Notification Center and return right away
            cmd.append("--notification")

        else:
            # Show a dialog that closes itself once the timer runs out.
            # swiftDialog labels its button "OK" in the Mac's own language.
            cmd.extend(
                [
                    "--timer",
                    str(self.timer),
                    "--icon",
                    "SF=" + self.icons[notify_type],
                ]
            )

            # Also wait for as long as the dialog may stay open
            timeout += self.timer

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            # swiftDialog opens its window as a second program and
            # waits for it to close
            process = subprocess.Popen(
                cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
            )

        except (OSError, subprocess.SubprocessError) as e:
            # The program can still vanish after our access check
            self.logger.warning("Failed to run swiftDialog.")
            self.logger.debug("swiftDialog Exception: %s", str(e))
            return False

        try:
            # Wait for the alert to post, or for the dialog to close
            _, stderr = process.communicate(timeout=timeout)

        except subprocess.TimeoutExpired:
            # Ask swiftDialog to close its window as it exits.
            # A plain kill would stop it but leave the window open.
            process.send_signal(signal.SIGINT)
            try:
                process.communicate(timeout=NOTIFY_SWIFTDIALOG_STOP_TIMEOUT)

            except subprocess.TimeoutExpired:
                # Force it to stop if it ignores the request
                process.kill()
                process.communicate()

            self.logger.warning(
                "swiftDialog did not finish within %.1f seconds.", timeout
            )
            return False

        # A dialog that closed on its own timer was displayed successfully.
        if process.returncode == 0 or (
            self.mode == "dialog" and process.returncode == 4
        ):
            self.logger.info("Sent swiftDialog notification.")
            return True

        # Anything else means the message was not shown
        self.logger.warning(
            "swiftDialog exited with code %d.", process.returncode
        )
        self.logger.debug(
            "swiftDialog Response: %s",
            stderr.decode("utf-8", errors="ignore").strip(),
        )
        return False

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Return the local notification URL."""
        # Our own options sit beside the ones every service shares
        params = self.url_parameters(privacy=privacy, *args, **kwargs)
        params.update(mode=self.mode, timer=self.timer)

        return f"{self.protocol}://?{self.urlencode(params)}"

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Read swiftDialog options from a local URL."""
        results = NotifyBase.parse_url(url, verify_host=False)

        # A remote-looking destination must never display on the local Mac.
        if not results or results["host"] not in ("", "_"):
            # We're done early as we couldn't load the results
            return None

        # A path, a login or a port also points somewhere else
        if results["fullpath"] not in (None, "/") or any(
            results.get(key) for key in ("user", "password", "port")
        ):
            return None

        # Support ?mode= and ?timer=.  A blank value keeps the default.
        for key in ("mode", "timer"):
            if key in results["qsd"] and results["qsd"][key]:
                results[key] = results["qsd"][key]

        return results
