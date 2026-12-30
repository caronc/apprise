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


# To use this plugin, install the WirePusher app on your Android phone and
# open it: your WirePusher ID is shown on its Home screen.
#
# Syntax:
#   wirepusher://{id}
#   wirepusher://{id1}/{id2}/{idN}
#
# Optional arguments:
#   type=      the notification type, as configured in the app
#   priority=  normal (default) or emergency: an emergency alarm keeps
#              sounding until it is acknowledged (needs a subscription)
#   callback=  URL WirePusher calls when an emergency is acknowledged
#   action=    URL opened when the notification is tapped (or click=)
#   image_url= image to show in the notification
#   password=  end-to-end encrypt the title and message; set the same
#              password on that type in the app (needs 'cryptography')
#
# API reference: https://wirepusher.com/

from __future__ import annotations

import binascii
import hashlib
from json import loads
import os
from typing import Any, Optional, Union

import requests

try:
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import (
        Cipher,
        algorithms,
        modes,
    )

    WIREPUSHER_CRYPTO_SUPPORT = True

except ImportError:  # pragma: no cover
    WIREPUSHER_CRYPTO_SUPPORT = False

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..url import PrivacyMode
from ..utils.parse import parse_choice, parse_list, validate_regex
from .base import NotifyBase

# WirePusher IDs: letters and digits (a seed prefix may be included)
WIREPUSHER_ID_REGEX = (r"^[a-z0-9]{4,32}$", "i")


class WirePusherPriority:
    """WirePusher priorities."""

    NORMAL = "normal"
    EMERGENCY = "emergency"


WIREPUSHER_PRIORITIES = (
    WirePusherPriority.NORMAL,
    WirePusherPriority.EMERGENCY,
)


class NotifyWirePusher(NotifyBase):
    """A wrapper for WirePusher Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "WirePusher"

    # The services URL
    service_url = "https://wirepusher.com/"

    # The default secure protocol
    secure_protocol = "wirepusher"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/wirepusher/"

    # WirePusher notification endpoint
    notify_url = "https://wirepusher.com/send"

    # WirePusher accepts at most this many IDs in one request
    default_batch_size = 5

    # No rate limit is published; pause briefly between batches so a
    # long ID list does not hit the service in one burst
    request_rate_per_sec = 0.2

    requirements = {
        "packages_recommended": "cryptography",
    }

    # Define object templates
    templates = ("{schema}://{targets}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "target_id": {
                "name": _("Target ID"),
                "type": "string",
                "private": True,
                "map_to": "targets",
            },
            "targets": {
                "name": _("Target IDs"),
                "type": "list:string",
                "required": True,
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "to": {
                "alias_of": "targets",
            },
            "type": {
                "name": _("Message Type"),
                "type": "string",
                "map_to": "wp_type",
            },
            "priority": {
                "name": _("Priority"),
                "type": "choice:string",
                "values": WIREPUSHER_PRIORITIES,
                "default": WirePusherPriority.NORMAL,
            },
            "callback": {
                "name": _("Callback URL"),
                "type": "string",
            },
            "action": {
                "name": _("Click URL"),
                "type": "string",
            },
            # click= is the project-wide name for a tap link
            "click": {
                "alias_of": "action",
            },
            "image_url": {
                "name": _("Image URL"),
                "type": "string",
            },
            "password": {
                "name": _("Password"),
                "type": "string",
                "private": True,
            },
        },
    )

    def __init__(
        self,
        targets: Optional[Union[str, list[str]]] = None,
        wp_type: Optional[str] = None,
        priority: Optional[str] = None,
        callback: Optional[str] = None,
        action: Optional[str] = None,
        image_url: Optional[str] = None,
        password: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize WirePusher Object."""
        super().__init__(**kwargs)

        # Our WirePusher IDs
        self.targets = []
        self.invalid_targets = []
        for target in parse_list(targets):
            result = validate_regex(target, *WIREPUSHER_ID_REGEX)
            if result:
                self.targets.append(result)
                continue

            # An ID is all it takes to send to a phone, so keep even a
            # rejected one out of the logs
            self.logger.warning(
                "Dropped invalid WirePusher ID (%s) specified.",
                self.pprint(target, privacy=True, safe=""),
            )
            self.invalid_targets.append(target)

        # The notification type configured in the app
        self.wp_type = wp_type.strip() if isinstance(wp_type, str) else None
        if not self.wp_type:
            self.wp_type = None

        # Priority; abbreviations such as "e" are accepted
        self.priority = (
            parse_choice(priority, WIREPUSHER_PRIORITIES)
            if priority
            else self.template_args["priority"]["default"]
        )
        if not self.priority:
            msg = f"An invalid WirePusher priority ({priority}) was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Optional links shown with (or reported back from) the alert
        self.callback = callback or None
        self.action = action or None
        self.image_url = image_url or None

        # End-to-end encryption
        self.password = password or None
        if self.password:
            # Fail closed; never send plaintext when encryption was asked for
            if not WIREPUSHER_CRYPTO_SUPPORT:
                msg = (
                    "WirePusher encryption requires the 'cryptography' "
                    "package. Install Apprise with the 'all-plugins' extra."
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            if not self.wp_type:
                # The app keeps passwords per notification type
                self.logger.warning(
                    "A WirePusher password was given without a type; the "
                    "app can only decrypt types that have that password."
                )

        return

    @staticmethod
    def encrypt(text: str, password: str, iv: bytes) -> str:
        """Encrypt text the way the WirePusher app expects.

        AES-128-CBC with PKCS#7 padding; the key is the first 32 hex
        characters of SHA-1(password) and the base64 result uses '-', '.'
        and '_' for '+', '/' and '='.
        """
        # The app derives its key from SHA-1, as its own libraries do
        key = binascii.unhexlify(
            hashlib.sha1(password.encode("utf-8")).hexdigest()[:32]
        )

        # Pad to the AES block size, then encrypt
        padder = padding.PKCS7(algorithms.AES.block_size).padder()
        data = padder.update(text.encode("utf-8")) + padder.finalize()
        encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
        encrypted = encryptor.update(data) + encryptor.finalize()

        # Base64 with the characters the app expects in a form field
        return (
            binascii.b2a_base64(encrypted, newline=False)
            .decode("ascii")
            .translate(str.maketrans("+/=", "-._"))
        )

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform WirePusher Notification."""

        if not self.targets:
            # There were no services to notify
            self.logger.warning("There are no WirePusher IDs to notify.")
            return False

        # WirePusher requires a title, so fall back to our own name
        payload = {
            "title": title if title else self.app_desc,
            "message": body,
        }

        if self.password:
            # One random IV per request, sent alongside so the app can
            # decrypt both fields
            iv = os.urandom(16)
            payload["iv"] = binascii.hexlify(iv).decode("ascii")
            payload["title"] = self.encrypt(
                payload["title"], self.password, iv
            )
            payload["message"] = self.encrypt(body, self.password, iv)

        if self.wp_type:
            payload["type"] = self.wp_type

        if self.priority == WirePusherPriority.EMERGENCY:
            # The callback only applies to emergencies
            payload["priority"] = WirePusherPriority.EMERGENCY
            if self.callback:
                payload["callback"] = self.callback

        if self.action:
            payload["action"] = self.action

        if self.image_url:
            payload["image_url"] = self.image_url

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
        }

        # error tracking (used for function return)
        has_error = False

        # Skip IDs that already accepted this message so a retry does not
        # deliver it twice
        targets = [t for t in self.targets if not self.is_delivered(t)]

        for index in range(0, len(targets), self.default_batch_size):
            # Up to five IDs share one request, comma separated
            batch = targets[index : index + self.default_batch_size]
            data = dict(payload, id=",".join(batch))

            # Debug output never shows the IDs
            self.logger.debug(
                "WirePusher POST URL: %s (cert_verify=%r)",
                self.notify_url,
                self.verify_certificate,
            )
            self.logger.debug(
                "WirePusher Payload: %s",
                {k: v for k, v in data.items() if k != "id"},
            )

            # Always call throttle before any remote server i/o is made
            self.throttle()
            try:
                r = requests.post(
                    self.notify_url,
                    data=data,
                    headers=headers,
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )

                if r.status_code != requests.codes.ok:
                    # We had a problem
                    status_str = NotifyWirePusher.http_response_code_lookup(
                        r.status_code
                    )

                    self.logger.warning(
                        "Failed to send %d WirePusher notification(s): "
                        "%s%serror=%s.",
                        len(batch),
                        status_str,
                        ", " if status_str else "",
                        r.status_code,
                    )

                    self.logger.debug(
                        "Response Details:\r\n%r", r.content[:2000]
                    )

                    # Mark our failure
                    has_error = True
                    continue

                try:
                    content = loads(r.content)
                    results = content.get("results")
                    emergency = content.get("emergency")

                except (AttributeError, RecursionError, TypeError, ValueError):
                    # ValueError = r.content is not JSON
                    # TypeError / AttributeError = unexpected structure
                    self.logger.warning(
                        "WirePusher returned an unexpected response."
                    )
                    self.logger.debug(
                        "Response Details:\r\n%r", r.content[:2000]
                    )

                    # Mark our failure
                    has_error = True
                    continue

                # Each ID gets its own result; anything else in these
                # fields leaves every ID in this batch unconfirmed
                results = results if isinstance(results, dict) else {}
                emergency = emergency if isinstance(emergency, dict) else {}

                for target in batch:
                    status = results.get(target)
                    if status != "success":
                        self.logger.warning(
                            "Failed to send WirePusher notification to "
                            "%s: %s.",
                            self.pprint(target, True),
                            status,
                        )

                        # Mark our failure
                        has_error = True
                        continue

                    info = emergency.get(target)
                    if isinstance(info, dict) and "status" in info:
                        # Delivered, but as a normal notification
                        self.logger.warning(
                            "WirePusher sent a normal notification to "
                            "%s instead of an emergency: %s.",
                            self.pprint(target, True),
                            info["status"],
                        )

                    elif isinstance(info, dict) and info.get("receipt"):
                        # Delivered as an emergency
                        self.logger.info(
                            "Sent WirePusher emergency to %s (receipt %s).",
                            self.pprint(target, True),
                            info["receipt"],
                        )

                    else:
                        # Delivered as a normal notification
                        self.logger.info(
                            "Sent WirePusher notification to %s.",
                            self.pprint(target, True),
                        )

                    # Delivered; a retry can safely skip this ID
                    self.mark_delivered(target)

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending WirePusher "
                    "notification."
                )
                self.logger.debug("Socket Exception: %s", str(e))

                # Mark our failure
                has_error = True
                continue

        return not has_error

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        # The IDs are targets; there is no account to identify
        return (self.secure_protocol,)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {}
        if self.priority != self.template_args["priority"]["default"]:
            params["priority"] = self.priority

        if self.wp_type:
            params["type"] = self.wp_type

        if self.callback:
            params["callback"] = self.callback

        if self.action:
            params["action"] = self.action

        if self.image_url:
            params["image_url"] = self.image_url

        if self.password:
            params["password"] = self.pprint(
                self.password, privacy, mode=PrivacyMode.Secret, safe=""
            )

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        return "{schema}://{targets}/?{params}".format(
            schema=self.secure_protocol,
            targets="/".join(
                [
                    self.pprint(x, privacy, safe="")
                    for x in (self.targets + self.invalid_targets)
                ]
            ),
            params=NotifyWirePusher.urlencode(params),
        )

    def __len__(self) -> int:
        """Returns the number of requests a notification will make."""
        # Five IDs fit in one request; always count at least one
        targets = len(self.targets)
        if targets <= 1:
            return 1
        return (
            targets + self.default_batch_size - 1
        ) // self.default_batch_size

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""

        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # The first ID is our host; any others are in the path
        results["targets"] = (
            [NotifyWirePusher.unquote(results["host"])]
            if results["host"]
            else []
        )
        results["targets"] += NotifyWirePusher.split_path(results["fullpath"])

        # Support the 'to' variable for YAML configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyWirePusher.parse_list(
                results["qsd"]["to"]
            )

        # The notification type configured in the app
        if "type" in results["qsd"] and results["qsd"]["type"]:
            results["wp_type"] = NotifyWirePusher.unquote(
                results["qsd"]["type"]
            )

        # click= is the name other plugins use for a tap link; read it
        # first so action= (WirePusher's own name) wins when both are set
        if "click" in results["qsd"] and results["qsd"]["click"]:
            results["action"] = NotifyWirePusher.unquote(
                results["qsd"]["click"]
            )

        # The remaining options are passed through as given
        for key in ("priority", "callback", "action", "image_url"):
            if key in results["qsd"] and results["qsd"][key]:
                results[key] = NotifyWirePusher.unquote(results["qsd"][key])

        # Our password; url() writes this one encoded twice. ?password= is
        # used first when ?pass= is given too
        password = results["qsd"].get("password") or results["qsd"].get("pass")
        if password:
            results["password"] = NotifyWirePusher.unquote(
                password, normalize=True
            )

        return results

    @staticmethod
    def runtime_deps() -> tuple[str, ...]:
        """Return optional runtime dependency package names."""
        # Only needed when a password is set
        return ("cryptography",)
