# BSD 2-Clause License
#
# Apprise - Push Notification Library.
# Copyright (c) 2027, Chris Caron <lead2gold@gmail.com>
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

# NotifyMe (https://notifyme.wzn556.top/)
#
# Examples:
#   notifyme://CWYMVYWQHoPGXEkh9yP5Nd
#   notifyme://CWYMVYWQHoPGXEkh9yP5Nd?group=Alerts&urgent=yes
#   notifymes://uuid1/uuid2?priority=normal&ttl=3600
#   notifyme://CWYMVYWQHoPGXEkh9yP5Nd?format=markdown&bigtext=yes
#
# API reference:
#   https://notifyme.wzn556.top/advanced_use.html
#   https://notifyme.wzn556.top/response.html

from base64 import b64decode, b64encode
from json import dumps, loads
import os
import re
import string

import requests

from ..common import NotifyFormat, NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..url import PrivacyMode
from ..utils.json import requests_json_payload
from ..utils.parse import parse_bool, parse_list, validate_regex
from .base import NotifyBase

# NotifyMe device UUID (as displayed in the app)
UUID_RE = (r"^[A-Za-z0-9_-]{1,128}$", None)

# Supported priorities
NOTIFYME_PRIORITIES = ("normal", "high")

# Map camelCase query keys used by the NotifyMe API to our lower-case options
QSD_ALIASES = {
    "bigtext": "bigtext",
    "bigText": "bigtext",
    "icontype": "icontype",
    "iconType": "icontype",
    "smallicon": "smallicon",
    "smallIcon": "smallicon",
    "largeicon": "largeicon",
    "largeIcon": "largeicon",
    "smalltolarge": "smalltolarge",
    "smallToLarge": "smalltolarge",
    "actiontype": "actiontype",
    "actionType": "actiontype",
    "aeskey": "aeskey",
    "aesKey": "aeskey",
}

# Optional per-send AES/CBC/PKCS5Padding encryption settings
ENCRYPTION_DEFAULTS = {
    "encryption": False,
    "aeskey": None,
    "iv": None,
}


def _derive_aes_key(aeskey):
    """Turn an AesKey string into a 16/24/32-byte key.

    Accepts either a base64-encoded key or a raw ASCII/UTF-8 key of exactly
    16, 24 or 32 bytes (the key configured in NotifyMe/Settings).
    """
    if not isinstance(aeskey, str) or not aeskey.strip():
        return None

    key = aeskey.strip()
    raw = key.encode("utf-8")
    if len(raw) in (16, 24, 32):
        return raw
    try:
        raw = b64decode(key, validate=True)
    except Exception:
        return None
    return raw if len(raw) in (16, 24, 32) else None


def _aes_encrypt(text, key, iv):
    """Encrypt ``text`` using AES/CBC/PKCS7 (PKCS5Padding) -> base64 str."""
    try:
        from cryptography.hazmat.primitives import padding
        from cryptography.hazmat.primitives.ciphers import (
            Cipher,
            algorithms,
            modes,
        )
    except ImportError:
        return None

    padder = padding.PKCS7(128).padder()
    padded = padder.update(text.encode("utf-8")) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return b64encode(encryptor.update(padded) + encryptor.finalize()).decode(
        "ascii"
    )


def _random_iv():
    """NotifyMe expects a 16-byte IV represented as a 16-character string."""
    alphabet = string.ascii_letters + string.digits
    return "".join(alphabet[b % len(alphabet)] for b in os.urandom(16))


class NotifyNotifyMe(NotifyBase):
    """A wrapper for NotifyMe push notifications."""

    # The default descriptive name associated with the Notification
    service_name = "NotifyMe"

    # The services URL
    service_url = "https://notifyme.wzn556.top/"

    # Insecure protocol (always posts to the HTTPS NotifyMe server, but
    # provided to stay consistent with Apprise's schema conventions)
    protocol = "notifyme"

    # Secure protocol
    secure_protocol = "notifymes"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://notifyme.wzn556.top/advanced_use.html"

    # NotifyMe servers
    notify_url = "https://notifyme-server.wzn556.top"

    # No documented hard limit; allow long messages with bigText/markdown
    body_maxlen = 32768
    title_maxlen = 256

    # Define object templates
    templates = (
        "{schema}://{uuid}",
        "{schema}://{targets}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "uuid": {
                "name": _("Target Device"),
                "type": "string",
                "private": True,
                "required": True,
                "map_to": "targets",
                "regex": UUID_RE,
            },
            "targets": {
                "name": _("Target Devices"),
                "type": "list:string",
                "private": True,
                "required": True,
                "regex": UUID_RE,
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
            "server": {
                "name": _("Server URL"),
                "type": "string",
                "default": notify_url,
            },
            "ttl": {
                "name": _("Time To Live"),
                "type": "int",
                "min": 0,
                "max": 2419200,
                "default": 86400,
            },
            "priority": {
                "name": _("Priority"),
                "type": "choice:string",
                "values": NOTIFYME_PRIORITIES,
                "default": "high",
            },
            "group": {
                "name": _("Group"),
                "type": "string",
            },
            "subgroup": {
                "name": _("Subgroup"),
                "type": "string",
            },
            "bigtext": {
                "name": _("Big Text"),
                "type": "bool",
                "default": False,
            },
            "icontype": {
                "name": _("Icon Type"),
                "type": "int",
                "min": 0,
                "max": 9,
                "default": 0,
            },
            "smallicon": {
                "name": _("Small Icon"),
                "type": "string",
            },
            "largeicon": {
                "name": _("Large Icon"),
                "type": "string",
            },
            "smalltolarge": {
                "name": _("Small To Large"),
                "type": "bool",
                "default": False,
            },
            "id": {
                "name": _("Notification ID"),
                "type": "string",
                "default": "0",
            },
            "encryption": {
                "name": _("Encrypt Title and Body"),
                "type": "bool",
                "default": False,
            },
            "aeskey": {
                "name": _("Encryption Key"),
                "type": "string",
                "private": True,
            },
            "iv": {
                "name": _("Initialization Vector"),
                "type": "string",
            },
            "invisible": {
                "name": _("Invisible"),
                "type": "bool",
                "default": False,
            },
            "actiontype": {
                "name": _("Action Type"),
                "type": "int",
                "min": 0,
                "max": 5,
                "default": 0,
            },
            "action": {
                "name": _("Action"),
                "type": "string",
            },
            "channel": {
                "name": _("Channel"),
                "type": "string",
            },
            "record": {
                "name": _("Record"),
                "type": "float",
                "default": 1,
            },
            "markdown": {
                "name": _("Markdown Detail"),
                "type": "string",
            },
            "urgent": {
                "name": _("Urgent"),
                "type": "bool",
                "default": False,
            },
            "callback": {
                "name": _("Callback URL"),
                "type": "string",
            },
            "button": {
                "name": _("Buttons (JSON)"),
                "type": "string",
            },
        },
    )

    def __init__(
        self,
        targets=None,
        server=None,
        ttl=None,
        priority=None,
        group=None,
        subgroup=None,
        bigtext=None,
        icontype=None,
        smallicon=None,
        largeicon=None,
        smalltolarge=None,
        id=None,
        encryption=None,
        aeskey=None,
        iv=None,
        invisible=None,
        actiontype=None,
        action=None,
        channel=None,
        record=None,
        markdown=None,
        urgent=None,
        callback=None,
        button=None,
        **kwargs,
    ):
        """Initialize NotifyMe Object."""
        super().__init__(**kwargs)

        # Build a list of valid device UUIDs
        self.targets = []
        for entry in parse_list(targets):
            uuid = validate_regex(entry, *UUID_RE)
            if not uuid:
                self.logger.warning(
                    "An invalid NotifyMe UUID was specified; ignoring"
                )
                continue
            if uuid not in self.targets:
                self.targets.append(uuid)

        if not self.targets:
            msg = "No valid NotifyMe device UUID was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Server URL (optionally self-hosted / proxied)
        self.server = (
            server.strip().rstrip("/")
            if isinstance(server, str) and server.strip()
            else self.notify_url
        )

        # Message delivery options
        self.ttl = self._int(
            ttl,
            self.template_args["ttl"]["min"],
            self.template_args["ttl"]["max"],
            self.template_args["ttl"]["default"],
            "ttl",
        )
        self.priority = (
            priority.strip().lower()
            if isinstance(priority, str)
            and priority.strip().lower() in NOTIFYME_PRIORITIES
            else self.template_args["priority"]["default"]
        )
        self.group = group if isinstance(group, str) and group else None
        self.subgroup = (
            subgroup if isinstance(subgroup, str) and subgroup else None
        )
        # None means auto: enable bigText for long or multi-line bodies
        self.bigtext = (
            parse_bool(bigtext, default=None) if bigtext is not None else None
        )
        self.icontype = self._int(
            icontype,
            self.template_args["icontype"]["min"],
            self.template_args["icontype"]["max"],
            self.template_args["icontype"]["default"],
            "icontype",
        )
        self.smallicon = (
            smallicon if isinstance(smallicon, str) and smallicon else None
        )
        self.largeicon = (
            largeicon if isinstance(largeicon, str) and largeicon else None
        )
        self.smalltolarge = parse_bool(smalltolarge, default=False)
        self.id = (
            str(id) if id is not None else self.template_args["id"]["default"]
        )
        self.invisible = parse_bool(invisible, default=False)
        self.actiontype = self._int(
            actiontype,
            self.template_args["actiontype"]["min"],
            self.template_args["actiontype"]["max"],
            self.template_args["actiontype"]["default"],
            "actiontype",
        )
        self.action = action if isinstance(action, str) and action else None
        self.channel = (
            channel if isinstance(channel, str) and channel else None
        )
        self.record = self._float(
            record, self.template_args["record"]["default"], "record"
        )
        self.markdown = (
            markdown if isinstance(markdown, str) and markdown else None
        )
        self.urgent = parse_bool(urgent, default=False)
        self.callback = (
            callback if isinstance(callback, str) and callback else None
        )

        # Encryption (optional; requires cryptography at send-time)
        self.encryption = parse_bool(encryption, default=False)
        self.aeskey = aeskey if isinstance(aeskey, str) and aeskey else None
        self.iv = iv if isinstance(iv, str) and iv else None

        # Notification buttons (JSON object with button_1 .. button_3)
        self.button = self._parse_button(button)

    def _int(self, value, minimum, maximum, default, name):
        try:
            result = int(value)
        except (TypeError, ValueError):
            return default
        if result < minimum or result > maximum:
            self.logger.warning(
                "NotifyMe %s=%s is out of range (%d..%d); using default %s",
                name,
                value,
                minimum,
                maximum,
                default,
            )
            return default
        return result

    def _float(self, value, default, name):
        try:
            return float(value)
        except (TypeError, ValueError):
            self.logger.warning(
                "Invalid NotifyMe %s=%s; using default %s",
                name,
                value,
                default,
            )
            return default

    def _parse_button(self, button):
        if button is None:
            return None
        try:
            data = loads(button) if isinstance(button, str) else button
        except (TypeError, ValueError):
            self.logger.warning("Invalid NotifyMe button JSON; ignoring")
            return None
        if not isinstance(data, dict):
            self.logger.warning(
                "NotifyMe button must be a JSON object; ignoring"
            )
            return None
        return {
            k: v
            for k, v in data.items()
            if k in ("button_1", "button_2", "button_3")
            and isinstance(v, dict)
        } or None

    def send(self, body, title="", notify_type=NotifyType.INFO, **kwargs):
        """Perform NotifyMe Notification."""
        if not self.targets:
            self.logger.warning("There are no NotifyMe devices to notify")
            return False

        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
        }

        has_error = False
        for uuid in self.targets:
            # Skip a target already delivered on a previous attempt
            if self.is_delivered(uuid):
                continue

            content = {}

            if title:
                content["title"] = title
            if body:
                content["body"] = body

            # NotifyMe shows `markdown` in the message detail view. Use an
            # explicit markdown= option first, otherwise forward a Markdown
            # formatted Apprise body there as well.
            if self.markdown:
                content["markdown"] = self.markdown
            elif self.notify_format == NotifyFormat.MARKDOWN and body:
                content["markdown"] = body

            bigtext = self.bigtext
            if bigtext is None:
                bigtext = bool(body and ("\n" in body or len(body) > 120))
            content["bigText"] = bigtext

            # Optional fields
            for key, value in (
                ("group", self.group),
                ("subgroup", self.subgroup),
                ("largeIcon", self.largeicon),
                ("smallToLarge", self.smalltolarge),
                ("id", self.id),
                ("invisible", self.invisible),
                ("channel", self.channel),
                ("record", self.record),
                ("urgent", self.urgent),
                ("callback", self.callback),
                ("button", self.button),
            ):
                if value is not None:
                    content[key] = value

            if self.icontype or self.smallicon:
                content["iconType"] = self.icontype
                if self.smallicon:
                    content["smallIcon"] = self.smallicon

            if self.actiontype or self.action:
                content["actionType"] = self.actiontype
                if self.action:
                    content["action"] = self.action

            # AES/CBC/PKCS5Padding encryption of title and body
            if self.encryption:
                key = _derive_aes_key(self.aeskey)
                iv_str = self.iv if self.iv else _random_iv()
                iv = iv_str.encode("utf-8")
                if not key or len(iv) != 16:
                    self.logger.warning(
                        "NotifyMe encryption needs a valid aeskey (16/24/32 "
                        "bytes) and a 16-byte iv"
                    )
                    has_error = True
                    continue

                enc_ok = True
                for field in ("title", "body"):
                    if field in content:
                        encrypted = _aes_encrypt(content[field], key, iv)
                        if encrypted is None:
                            self.logger.warning(
                                "NotifyMe encryption requires the "
                                "'cryptography' package"
                            )
                            enc_ok = False
                            break
                        content[field] = encrypted

                if not enc_ok:
                    has_error = True
                    continue

                content["encryption"] = True
                content["iv"] = iv_str

            payload = {
                "data": {
                    "uuid": uuid,
                    "ttl": self.ttl,
                    "priority": self.priority,
                    "data": content,
                }
            }

            self.logger.debug(f"NotifyMe POST URL: {self.server}")
            self.logger.debug(f"NotifyMe Payload: {payload}")

            # Always call throttle before any remote server i/o is made
            self.throttle()
            try:
                r = requests.post(
                    self.server,
                    data=dumps(payload, ensure_ascii=False).encode("utf-8"),
                    headers=headers,
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )

                if r.status_code != requests.codes.ok:
                    status_str = NotifyNotifyMe.http_response_code_lookup(
                        r.status_code
                    )
                    self.logger.warning(
                        "Failed to send NotifyMe notification: "
                        "{}{}error={}.".format(
                            status_str,
                            ", " if status_str else "",
                            r.status_code,
                        )
                    )
                    self.logger.debug(
                        "Response Details:\r\n%r", (r.content or b"")[:2000]
                    )
                    has_error = True
                    continue

                response = requests_json_payload(r)
                if (
                    not isinstance(response, dict)
                    or response.get("isSuccess") is not True
                ):
                    self.logger.warning(
                        "NotifyMe refused the notification (isSuccess != true)"
                    )
                    self.logger.debug(
                        "Response Details:\r\n%r", (r.content or b"")[:2000]
                    )
                    has_error = True
                    continue

                self.logger.info(
                    "Sent NotifyMe notification (msgCloudId=%s).",
                    response.get("msgCloudId"),
                )
                self.mark_delivered(uuid)

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending NotifyMe notification"
                )
                self.logger.debug(f"Socket Exception: {e!s}")
                has_error = True

        return not has_error

    @property
    def url_identifier(self):
        """Returns all of the identifiers that make this URL unique."""
        return (
            self.secure_protocol if self.secure else self.protocol,
            self.server,
            self.aeskey,
        )

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified arguments."""
        params = {}

        for key, value, default in (
            ("server", self.server, self.notify_url),
            ("ttl", self.ttl, self.template_args["ttl"]["default"]),
            (
                "priority",
                self.priority,
                self.template_args["priority"]["default"],
            ),
            ("group", self.group, None),
            ("subgroup", self.subgroup, None),
            (
                "bigtext",
                None
                if self.bigtext is None
                else ("yes" if self.bigtext else "no"),
                None,
            ),
            (
                "icontype",
                self.icontype,
                self.template_args["icontype"]["default"],
            ),
            ("smallicon", self.smallicon, None),
            ("largeicon", self.largeicon, None),
            ("smalltolarge", "yes" if self.smalltolarge else "no", "no"),
            ("id", self.id, self.template_args["id"]["default"]),
            ("encryption", "yes" if self.encryption else "no", "no"),
            ("aeskey", self.aeskey, None),
            ("iv", self.iv, None),
            ("invisible", "yes" if self.invisible else "no", "no"),
            (
                "actiontype",
                self.actiontype,
                self.template_args["actiontype"]["default"],
            ),
            ("action", self.action, None),
            ("channel", self.channel, None),
            ("record", self.record, self.template_args["record"]["default"]),
            ("markdown", self.markdown, None),
            ("urgent", "yes" if self.urgent else "no", "no"),
            ("callback", self.callback, None),
            (
                "button",
                dumps(self.button, ensure_ascii=False)
                if self.button
                else None,
                None,
            ),
        ):
            if value is not None and value != default:
                params[key] = value

        return self.construct_url(
            schema=self.secure_protocol if self.secure else self.protocol,
            host="",
            targets=self.targets,
            target_privacy=PrivacyMode.Outer,
            params=params,
            privacy=privacy,
        )

    def __len__(self):
        """Returns the number of targets associated with this notification."""
        return len(self.targets)

    @staticmethod
    def parse_url(url):
        """Parses the URL and returns arguments to instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            return results

        # Normalize camelCase API keys used in query strings
        qsd = results["qsd"]
        for src, dst in QSD_ALIASES.items():
            if src in qsd and src != dst:
                qsd[dst] = qsd[src]

        # Map query-string options to __init__ arguments
        option_types = {
            "ttl": int,
            "priority": str,
            "group": str,
            "subgroup": str,
            "bigtext": parse_bool,
            "icontype": int,
            "smallicon": str,
            "largeicon": str,
            "smalltolarge": parse_bool,
            "id": str,
            "encryption": parse_bool,
            "aeskey": str,
            "iv": str,
            "invisible": parse_bool,
            "actiontype": int,
            "action": str,
            "channel": str,
            "record": float,
            "markdown": str,
            "urgent": parse_bool,
            "callback": str,
            "button": str,
            "server": str,
        }
        for key, caster in option_types.items():
            if key in qsd:
                try:
                    results[key] = caster(qsd[key])
                except (TypeError, ValueError):
                    NotifyNotifyMe.logger.warning(
                        "Invalid NotifyMe option %s=%s; ignoring",
                        key,
                        qsd[key],
                    )

        # Acquire targets from host, path segments and ?to=
        targets = []
        if results.get("host"):
            targets.append(results["host"])
        targets += NotifyNotifyMe.split_path(results["fullpath"])
        if qsd.get("to"):
            targets += parse_list(qsd["to"])

        results["targets"] = targets
        results["host"] = None
        return results

    @staticmethod
    def parse_native_url(url):
        """Support NotifyMe's quick-send browser URL."""
        match = re.match(
            r"^https?://notifyme-server\.wzn556\.top/\?"
            r"(?P<params>.+)$",
            url,
            re.IGNORECASE,
        )
        if not match:
            return None

        params = match.group("params")
        if not re.search(r"(?:^|&)uuid=", params, re.IGNORECASE):
            return None

        # Extract uuid and rewrite to our schema
        uuid = None
        rest = []
        for part in params.split("&"):
            if "=" not in part:
                continue
            key, value = part.split("=", 1)
            if key.lower() == "uuid":
                uuid = value
            else:
                rest.append(part)

        if not uuid:
            return None

        query = "&".join(rest)
        return NotifyNotifyMe.parse_url(
            f"{NotifyNotifyMe.secure_protocol}://{uuid}"
            + (f"?{query}" if query else "")
        )
