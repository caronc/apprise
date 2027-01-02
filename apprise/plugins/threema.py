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

# Create an account https://gateway.threema.ch/en/ if you don't already have
# one
#
# Read more about Threema Gateway API here:
#   - https://gateway.threema.ch/en/developer/api
#   - https://gateway.threema.ch/en/developer/e2e
#
# Two messaging modes are supported:
#
#  Basic Mode (default):
#    Messages are encrypted server-side by Threema. Requires a "Basic"
#    Gateway ID. Supports Threema ID, phone number, and email targets.
#
#  End-to-End (E2E) Mode (?mode=e2e):
#    Messages are encrypted on your machine before transmission using
#    NaCl (Curve25519 + XSalsa20-Poly1305). Requires an "E2E" Gateway
#    ID and your Curve25519 private key. Only Threema ID targets are
#    supported in this mode. Requires: pip install PyNaCl
#
# Syntax:
#   Basic:  threema://{gateway_id}@{secret}/{targets}
#   E2E:    threema://{gateway_id}@{secret}/{privkey}/{targets}
#           threema://{gateway_id}@{secret}/{targets}?privkey={privkey}
#
# Where:
#   gateway_id   - Your 8-character Gateway ID (e.g., *MYGWYID)
#   secret       - The API secret associated with your Gateway ID
#   targets      - Threema ID, phone number(s), or email address(es)
#   privkey      - Your Curve25519 private key (E2E mode only). It is the
#                  private half of the key pair you generated to request
#                  your Gateway ID. Both of these forms work:
#                    aabbcc...          (raw hex, 64 chars)
#                    private:aabbcc...  (Threema SDK format)

from __future__ import annotations

import re
import secrets
from typing import Any, Optional

import requests

try:
    from nacl.exceptions import CryptoError as _CryptoError
    from nacl.public import (
        Box as _NaclBox,
        PrivateKey as _NaclPrivateKey,
        PublicKey as _NaclPublicKey,
    )

    # End-to-end encryption is available
    NACL_SUPPORT = True

except ImportError:
    # PyNaCl is only required for E2E mode
    NACL_SUPPORT = False

from ..common import NotifyType, PersistentStoreMode
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..url import PrivacyMode
from ..utils.parse import (
    is_email,
    is_phone_no,
    parse_choice,
    parse_list,
    validate_regex,
)
from .base import NotifyBase


class ThreemaMode:
    """Tracks the mode of operation for the Threema plugin."""

    # Basic mode: server-side encryption, no private key required
    BASIC = "basic"

    # End-to-end mode: client-side NaCl encryption, private key required
    E2E = "e2e"


# Define our Threema Modes
THREEMA_MODES = (
    ThreemaMode.BASIC,
    ThreemaMode.E2E,
)

# E2E encrypted-message endpoint
THREEMA_E2E_URL = "https://msgapi.threema.ch/send_e2e"

# Public key lookup endpoint; format with the recipient Threema ID
THREEMA_PUBKEY_URL = "https://msgapi.threema.ch/pubkeys/{}"

# Threema-specific HTTP status messages
THREEMA_HTTP_ERROR_MAP = {
    400: "Invalid recipient, or Gateway ID not set up for this mode.",
    401: "Invalid Gateway ID or API Secret.",
    402: "Insufficient credits.",
    404: "Recipient not found.",
    413: "Message too large.",
    429: "Rate limited; try again later.",
}

# Finds a private key in the URL path. Anything too long to be a Threema ID or
# a phone number counts, so a mistyped key is refused. Read as a recipient
# instead, it would be logged and the message sent without being encrypted
IS_PATH_PRIVKEY = re.compile(r"private:.*|[^@]{32,}", re.I | re.S)


class ThreemaRecipientTypes:
    """The supported recipient specifiers."""

    THREEMA_ID = "to"
    PHONE = "phone"
    EMAIL = "email"


class NotifyThreema(NotifyBase):
    """A wrapper for Threema Gateway Notifications."""

    requirements = {
        # PyNaCl is only needed for E2E encrypted mode; basic mode
        # works without it.
        "packages_recommended": "PyNaCl",
    }

    # Enable persistent storage so that fetched public keys survive
    # across plugin instances and process restarts
    storage_mode = PersistentStoreMode.AUTO

    # Cache fetched public keys for 30 days; Threema keys are stable
    # but may be rotated, so an expiry prevents stale key use.
    pubkey_cache_expiry_sec = 60 * 60 * 24 * 30

    # The default descriptive name associated with the Notification
    service_name = "Threema Gateway"

    # The services URL
    service_url = "https://gateway.threema.ch/"

    # The default protocol
    secure_protocol = "threema"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/threema/"

    # Basic (send_simple) endpoint
    notify_url = "https://msgapi.threema.ch/send_simple"

    # The maximum length of the body
    body_maxlen = 3500

    # Threema counts the message in bytes
    maxlen_in_bytes = True

    # No title support
    title_maxlen = 0

    # Define object templates
    templates = (
        "{schema}://{gateway_id}@{secret}/{targets}",
        # E2E mode, with the private key written into the URL path
        "{schema}://{gateway_id}@{secret}/{privkey}/{targets}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "gateway_id": {
                "name": _("Gateway ID"),
                "type": "string",
                "private": True,
                "required": True,
                "map_to": "user",
            },
            "secret": {
                "name": _("API Secret"),
                "type": "string",
                "private": True,
                "required": True,
            },
            "privkey": {
                "name": _("Private Key"),
                "type": "string",
                "private": True,
                "regex": (r"^(private:)?[0-9a-f]{64}$", "i"),
            },
            "target_phone": {
                "name": _("Target Phone No"),
                "type": "string",
                "prefix": "+",
                "regex": (r"^[0-9\s)(+-]+$", "i"),
                "map_to": "targets",
            },
            "target_email": {
                "name": _("Target Email"),
                "type": "email",
                "map_to": "targets",
            },
            "target_threema_id": {
                "name": _("Target Threema ID"),
                "type": "string",
                "map_to": "targets",
            },
            "targets": {
                "name": _("Targets"),
                "type": "list:string",
                "required": True,
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "from": {
                "alias_of": "gateway_id",
            },
            "gwid": {
                "alias_of": "gateway_id",
            },
            "secret": {
                "alias_of": "secret",
            },
            "to": {
                "alias_of": "targets",
            },
            "mode": {
                "name": _("Mode"),
                "type": "choice:string",
                "values": THREEMA_MODES,
                # mode is e2e when a private key is given, otherwise basic
            },
            "privkey": {
                "alias_of": "privkey",
            },
        },
    )

    def __init__(
        self,
        secret: Optional[str] = None,
        targets: Optional[Any] = None,
        mode: Optional[str] = None,
        privkey: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize Threema Gateway Object."""
        super().__init__(**kwargs)

        # Validate our params here.

        if not self.user:
            msg = "Threema Gateway ID must be specified"
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Normalize Gateway ID: prepend * if the user omitted it
        if len(self.user) == 7 and not self.user.startswith("*"):
            self.user = f"*{self.user}"

        # Verify our Gateway ID
        if len(self.user) != 8:
            msg = "Threema Gateway ID must be 8 characters in length"
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Verify our secret
        self.secret = validate_regex(secret)
        if not self.secret:
            msg = "An invalid Threema API Secret was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Resolve operating mode
        if mode:
            self.mode = parse_choice(mode, THREEMA_MODES)
            if not self.mode:
                msg = f"The Threema mode specified ({mode}) is invalid."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        else:
            # Auto-detect E2E when a private key is supplied
            self.mode = ThreemaMode.E2E if privkey else ThreemaMode.BASIC

        # Our private key; only E2E mode has one
        self.privkey = None
        if self.mode == ThreemaMode.E2E:
            privkey = validate_regex(
                privkey, *self.template_tokens["privkey"]["regex"]
            )
            if not privkey:
                # The refused key is never shown
                msg = "An invalid Threema Private Key was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            # Keep only the key itself, without its private: prefix
            self.privkey = privkey[-64:].lower()

        # Parse our targets
        self.targets = []

        # Used for URL generation afterwards only
        self.invalid_targets = []

        for target in parse_list(targets, allow_whitespace=False):
            if len(target) == 8:
                # Store our user
                self.targets.append((ThreemaRecipientTypes.THREEMA_ID, target))
                continue

            if self.mode == ThreemaMode.E2E:
                # Messages can only be encrypted for a Threema ID
                self.logger.warning(
                    "Dropped Threema target (%s); E2E mode only supports "
                    "Threema IDs",
                    target,
                )
                self.invalid_targets.append(target)
                continue

            # Check if an email was defined
            result = is_email(target)
            if result:
                # Store our user
                self.targets.append(
                    (ThreemaRecipientTypes.EMAIL, result["full_email"])
                )
                continue

            # Validate targets and drop bad ones:
            result = is_phone_no(target)
            if result:
                # store valid phone number
                self.targets.append(
                    (ThreemaRecipientTypes.PHONE, result["full"])
                )
                continue

            self.logger.warning(
                f"Dropped invalid user/email/phone ({target}) specified",
            )
            self.invalid_targets.append(target)

        return

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform Threema Gateway Notification."""

        if len(self.targets) == 0:
            # There were no services to notify
            self.logger.warning(
                "There were no Threema Gateway targets to notify"
            )
            return False

        # Both modes send the same way; only what is sent differs
        e2e = self.mode == ThreemaMode.E2E
        if e2e and not NACL_SUPPORT:
            self.logger.warning(
                "Threema E2E mode requires PyNaCl;"
                " install with: pip install PyNaCl"
            )
            return False

        # error tracking (used for function return)
        has_error = False

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
            "Accept": "*/*",
        }

        # Prepare our URL
        notify_url = THREEMA_E2E_URL if e2e else self.notify_url

        # Prepare our payload
        payload_ = {
            "secret": self.secret,
            "from": self.user,
        }
        if not e2e:
            # Threema encrypts this for us
            payload_["text"] = body.encode("utf-8")

        # Create a copy of the targets list
        targets = list(self.targets)

        while len(targets):
            # Get our target to notify
            key, target = targets.pop(0)

            # Skip a target that already accepted this message so
            # a retry does not deliver it twice.
            if self.is_delivered(target):
                continue

            # Prepare a payload object
            payload = payload_.copy()

            # Set Target
            payload[key] = target

            if e2e:
                # Every recipient has their own key, so the message is
                # encrypted again for each of them
                encrypted = self.encrypt_message(body, target)
                if not encrypted:
                    # Mark our failure
                    has_error = True
                    continue

                payload.update(encrypted)

            # Some Debug Logging
            self.logger.debug(
                "Threema Gateway POST URL:"
                f" {notify_url} (cert_verify={self.verify_certificate})"
            )
            self.logger.debug(f"Threema Gateway Payload: {payload}")

            # Always call throttle before any remote server i/o is made
            self.throttle()

            try:
                r = requests.post(
                    notify_url,
                    data=payload,
                    headers=headers,
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )

                if r.status_code != requests.codes.ok:
                    # We had a problem
                    status_str = NotifyThreema.http_response_code_lookup(
                        r.status_code, THREEMA_HTTP_ERROR_MAP
                    )

                    self.logger.warning(
                        "Failed to send Threema Gateway notification to {}: "
                        "{}{}error={}".format(
                            target,
                            status_str,
                            ", " if status_str else "",
                            r.status_code,
                        )
                    )

                    self.logger.debug(
                        "Response Details:\r\n%r", (r.content or b"")[:2000]
                    )

                    # Mark our failure
                    has_error = True
                    continue

                # We were successful
                self.logger.info(
                    f"Sent Threema Gateway notification to {target}"
                )

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending Threema"
                    f" Gateway:{target} notification"
                )
                self.logger.debug(f"Socket Exception: {e!s}")

                # Mark our failure
                has_error = True
                continue

            # Delivered; a retry can safely skip this target.
            self.mark_delivered(target)

        return not has_error

    def fetch_pubkey(self, threema_id: str) -> Optional[bytes]:
        """Return the public key of a Threema ID, or None on failure."""
        # Keys are kept to avoid repeated API calls across sends and restarts
        store_key = f"pubkey_{threema_id}"
        cached = self.store.get(store_key)
        if cached is not None:
            return cached

        self.logger.debug("Fetching Threema public key for %s", threema_id)

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            r = requests.get(
                # Encoded so an ID can not change which page is requested
                THREEMA_PUBKEY_URL.format(self.quote(threema_id, safe="")),
                params={"secret": self.secret, "from": self.user},
                headers={"User-Agent": self.app_id},
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred fetching the public key of "
                "Threema ID %s",
                threema_id,
            )
            self.logger.debug("Socket Exception: %s", str(e))
            return None

        if r.status_code != requests.codes.ok:
            # We had a problem
            status_str = NotifyThreema.http_response_code_lookup(
                r.status_code, THREEMA_HTTP_ERROR_MAP
            )
            self.logger.warning(
                "Failed to fetch the public key of Threema ID %s: "
                "%s%serror=%s",
                threema_id,
                status_str,
                ", " if status_str else "",
                r.status_code,
            )
            self.logger.debug(
                "Response Details:\r\n%r", (r.content or b"")[:2000]
            )
            return None

        # A public key is 32 bytes written as hex
        pubkey = validate_regex(r.text.strip(), r"^[0-9a-f]{64}$", "i")
        if not pubkey:
            self.logger.warning(
                "An invalid public key was received for Threema ID %s",
                threema_id,
            )
            return None

        # Remember our key for next time
        pubkey = bytes.fromhex(pubkey)
        self.store.set(store_key, pubkey, expires=self.pubkey_cache_expiry_sec)
        return pubkey

    def encrypt_message(
        self, body: str, threema_id: str
    ) -> Optional[dict[str, str]]:
        """Return the encrypted payload fields, or None on failure."""
        # Messages are encrypted with the recipient's public key
        pubkey = self.fetch_pubkey(threema_id)
        if not pubkey:
            return None

        # Message container: type byte (0x01 = text message) + UTF-8 body
        content = b"\x01" + body.encode("utf-8")

        # Threema hides the message length behind 1 to 255 bytes of padding,
        # and wants at least 32 bytes in total. Each added byte holds the
        # number of bytes that were added
        padding = max(secrets.randbelow(255) + 1, 32 - len(content))
        content += bytes([padding]) * padding

        try:
            # A new random nonce is generated for every message
            encrypted = _NaclBox(
                _NaclPrivateKey(bytes.fromhex(self.privkey)),
                _NaclPublicKey(pubkey),
            ).encrypt(content)

        except _CryptoError as e:
            # The recipient's public key can not be used
            self.logger.warning(
                "Failed to encrypt the message for Threema ID %s", threema_id
            )
            self.logger.debug("Encryption Exception: %s", str(e))
            return None

        return {
            "nonce": encrypted.nonce.hex(),
            "box": encrypted.ciphertext.hex(),
        }

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (
            self.secure_protocol,
            self.mode,
            self.user,
            self.secret,
            self.privkey,
        )

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {}
        if self.mode == ThreemaMode.E2E:
            params["mode"] = self.mode
            params["privkey"] = self.pprint(
                self.privkey, privacy, mode=PrivacyMode.Secret, quote=False
            )

        # Return our constructed URL
        return self.construct_url(
            user=self.user,
            host=self.pprint(
                self.secret, privacy, mode=PrivacyMode.Secret, quote=False
            ),
            targets=[*(x[1] for x in self.targets), *self.invalid_targets],
            params=params,
            privacy=privacy,
        )

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""
        targets = len(self.targets)
        return targets if targets > 0 else 1

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""

        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        results["targets"] = []

        if "secret" in results["qsd"] and len(results["qsd"]["secret"]):
            results["secret"] = results["qsd"]["secret"]

        else:
            results["secret"] = results["host"]

        # A private key may be written in the path next to our targets. Lists
        # are split first, so a long one is not mistaken for a key
        for entry in parse_list(
            NotifyThreema.split_path(results["fullpath"]),
            allow_whitespace=False,
        ):
            if IS_PATH_PRIVKEY.fullmatch(entry):
                results["privkey"] = entry
                continue

            results["targets"].append(entry)

        if "from" in results["qsd"] and len(results["qsd"]["from"]):
            results["user"] = results["qsd"]["from"]

        elif "gwid" in results["qsd"] and len(results["qsd"]["gwid"]):
            results["user"] = results["qsd"]["gwid"]

        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += parse_list(
                results["qsd"]["to"], allow_whitespace=False
            )

        # Support the 'mode' variable
        if "mode" in results["qsd"] and results["qsd"]["mode"]:
            results["mode"] = results["qsd"]["mode"]

        # Our private key; this one wins over one found in the path
        if "privkey" in results["qsd"] and results["qsd"]["privkey"]:
            results["privkey"] = results["qsd"]["privkey"]

        # Basic mode has no use for a private key
        mode = parse_choice(results.get("mode"), THREEMA_MODES)
        if mode == ThreemaMode.BASIC:
            results["privkey"] = None

        return results

    @staticmethod
    def runtime_deps() -> tuple[str, ...]:
        """Return a tuple of top-level Python package names that this
        plugin imported as optional runtime dependencies.
        """
        return ("nacl",)
