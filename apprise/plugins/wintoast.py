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

"""Windows desktop app notifications through the optional PyWinRT bindings."""

import ctypes
from pathlib import Path
import re
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from ..common import NotifyImageSize, NotifyType
from ..locale import gettext_lazy as _
from ..utils.parse import parse_bool
from .base import NotifyBase

try:
    from winrt.windows.data.xml.dom import XmlDocument
    from winrt.windows.ui.notifications import (
        ToastNotification,
        ToastNotificationManager,
    )
except (ImportError, OSError):
    ToastNotificationManager = None


class NotifyWinToast(NotifyBase):
    """Send a local ToastGeneric notification to the interactive desktop."""

    enabled = ToastNotificationManager is not None
    requirements = {
        "details": _("A local Microsoft Windows environment is required."),
        "packages_required": [
            "winrt-Windows.Data.Xml.Dom >= 4!0",
            "winrt-Windows.UI.Notifications >= 4!0",
        ],
    }
    service_name = "Windows Toast"
    protocol = "wintoast"
    setup_url = "https://appriseit.com/services/wintoast/"
    request_rate_per_sec = 0
    image_size = NotifyImageSize.XY_128
    url_identifier = False
    templates = ("{schema}://",)
    app_id = "Apprise.WinToast"
    template_args = {
        **NotifyBase.template_args,
        "sound": {
            "name": _("Sound"),
            "type": "choice:string",
            "values": ("default", "silent", "alarm"),
            "default": "default",
        },
        "image": {
            "name": _("Include Image"),
            "type": "bool",
            "default": True,
            "map_to": "include_image",
        },
        "group": {"name": _("Group"), "type": "string"},
        "replace": {"name": _("Notification ID"), "type": "string"},
        "link": {"name": _("Link"), "type": "string"},
        "progress": {
            "name": _("Progress"),
            "type": "int",
            "min": 0,
            "max": 100,
        },
    }

    def __init__(
        self,
        sound="default",
        include_image=True,
        group="",
        replace="",
        link="",
        progress=None,
        **kwargs,
    ):
        """Validate options before passing any data to Windows."""
        super().__init__(**kwargs)
        if sound not in ("default", "silent", "alarm"):
            raise ValueError("Unsupported Windows sound")
        for value in (group, replace):
            if value and not re.fullmatch(r"[A-Za-z0-9._-]{1,16}", value):
                raise ValueError("Invalid Windows notification ID")
        if link:
            target = urlsplit(link)
            if (
                target.scheme != "https"
                or not target.hostname
                or target.username is not None
                or re.search(r"[\\\x00-\x20]", link)
            ):
                raise ValueError("Expected an HTTPS link")
        if progress is not None and not re.fullmatch(
            r"(?:[0-9]|[1-9][0-9]|100)", str(progress)
        ):
            raise ValueError("Expected a percentage from 0 to 100")
        self.sound = sound
        self.include_image = include_image
        self.toast_group = group
        self.replace = replace
        self.link = link
        self.progress = int(progress) if progress is not None else None

    @staticmethod
    def runtime_deps():
        """Identify optional Windows Runtime modules."""
        return ("winrt",)

    @staticmethod
    def _packaged():
        """Store Python must use its own registered application identity."""
        length = ctypes.c_uint32()
        result = ctypes.windll.kernel32.GetCurrentPackageFullName(
            ctypes.byref(length), None
        )
        # ERROR_INSUFFICIENT_BUFFER means a package name is available.
        if result == 122:
            return True
        if result == 15700:  # APPMODEL_ERROR_NO_PACKAGE
            return False
        raise OSError(result, "Unable to determine package identity")

    def _xml(self, title, body, notify_type):
        """Construct XML without interpreting message content as markup."""
        root = ET.Element("toast")
        binding = ET.SubElement(
            ET.SubElement(root, "visual"), "binding", template="ToastGeneric"
        )
        for text in (title, body):
            if text:
                ET.SubElement(binding, "text").text = text
        if self.include_image:
            image = self.image_path(notify_type, extension=".png")
            if image and Path(image).is_file():
                ET.SubElement(
                    binding,
                    "image",
                    placement="appLogoOverride",
                    src=Path(image).resolve().as_uri(),
                )
        if self.progress is not None:
            ET.SubElement(
                binding,
                "progress",
                value=str(self.progress / 100),
                status=str(_("Progress")),
            )
        if self.link:
            ET.SubElement(
                ET.SubElement(root, "actions"),
                "action",
                content=str(_("Open")),
                activationType="protocol",
                arguments=self.link,
            )
        if self.sound == "silent":
            ET.SubElement(root, "audio", silent="true")
        elif self.sound == "alarm":
            ET.SubElement(
                root, "audio", src="ms-winsoundevent:Notification.Alarm"
            )
        return ET.tostring(root, encoding="unicode")

    def send(self, body, title="", notify_type=NotifyType.INFO, **kwargs):
        """Submit to the local Windows shell without waiting for dismissal."""
        if not self.enabled:
            return False
        try:
            document = XmlDocument()
            document.load_xml(self._xml(title, body, notify_type))
            toast = ToastNotification(document)
            if self.toast_group:
                toast.group = self.toast_group
            if self.replace:
                toast.tag = self.replace
            manager = ToastNotificationManager
            if self._packaged():
                notifier = manager.create_toast_notifier()
            else:
                notifier = manager.create_toast_notifier(self.app_id)
            notifier.show(toast)
        except (OSError, RuntimeError, ValueError) as exc:
            self.logger.warning(
                "Windows toast failed (%s)", type(exc).__name__
            )
            return False
        return True

    def url(self, privacy=False, *args, **kwargs):
        """Return a reusable URL and conceal links in private output."""
        params = self.url_parameters(privacy=privacy, *args, **kwargs)
        params.update(
            sound=self.sound, image="yes" if self.include_image else "no"
        )
        if self.toast_group:
            params["group"] = self.toast_group
        if self.replace:
            params["replace"] = self.replace
        if self.progress is not None:
            params["progress"] = str(self.progress)
        if self.link:
            params["link"] = "****" if privacy else self.link
        return f"{self.protocol}://?{self.urlencode(params)}"

    @staticmethod
    def parse_url(url):
        """Read the local desktop notification options."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            return results
        query = results["qsd"]
        for key in ("sound", "group", "replace", "link", "progress"):
            if key in query:
                results[key] = query[key]
        results["include_image"] = parse_bool(query.get("image", True))
        return results
