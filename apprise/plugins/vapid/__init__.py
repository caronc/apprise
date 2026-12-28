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

import contextlib
from itertools import chain
from json import dumps
import re
import time
from urllib.parse import urlparse

import requests

from ...common import (
    JSON_COMPACT_SEPARATORS,
    NotifyImageSize,
    NotifyType,
    PersistentStoreMode,
)
from ...exception import AppriseImproperlyConfigured, AppriseInvalidData
from ...locale import gettext_lazy as _
from ...url import PrivacyMode
from ...utils import pem as _pem
from ...utils.base64 import base64_urlencode
from ...utils.parse import (
    GET_SCHEMA_RE,
    is_email,
    parse_bool,
    parse_list,
)
from ..base import NotifyBase
from . import subscription


class VapidPushMode:
    """Supported Vapid Push Services."""

    CHROME = "chrome"
    FIREFOX = "firefox"
    EDGE = "edge"
    OPERA = "opera"
    APPLE = "apple"
    SAMSUNG = "samsung"
    BRAVE = "brave"
    GENERIC = "generic"


# Published push-service URLs retained for compatibility and reference.
# Delivery always uses the endpoint stored in each subscription.
VAPID_API_LOOKUP = {
    VapidPushMode.CHROME: "https://fcm.googleapis.com/fcm/send",
    VapidPushMode.FIREFOX: (
        "https://updates.push.services.mozilla.com/wpush/v1"
    ),
    VapidPushMode.EDGE: (
        "https://fcm.googleapis.com/fcm/send"
    ),  # Edge uses FCM too
    VapidPushMode.OPERA: (
        "https://fcm.googleapis.com/fcm/send"
    ),  # Opera is Chromium-based
    VapidPushMode.APPLE: (
        "https://web.push.apple.com"
    ),  # Apple Web Push base endpoint
    VapidPushMode.BRAVE: "https://fcm.googleapis.com/fcm/send",
    VapidPushMode.SAMSUNG: "https://fcm.googleapis.com/fcm/send",
    VapidPushMode.GENERIC: "https://fcm.googleapis.com/fcm/send",
}

VAPID_PUSH_MODES = (
    VapidPushMode.CHROME,
    VapidPushMode.FIREFOX,
    VapidPushMode.EDGE,
    VapidPushMode.OPERA,
    VapidPushMode.APPLE,
)

# A browser's public key (p256dh) is 65 bytes written as base64url text.
# Its first byte is always 0x04, so the text always starts with a B.
# Both letter cases are spelled out, so only ASCII characters match
IS_P256DH = re.compile(r"^B[A-Za-z0-9_-]{86}=?$")

# A browser's auth secret is 16 bytes written as base64url text
IS_AUTH = re.compile(r"^[A-Za-z0-9_-]{22}(==)?$")

# A VAPID private key written as text: its 32-byte secret in base64url
IS_RAW_KEY = _pem.RAW_PRIVATE_KEY_RE


def endpoint_has_path(endpoint: str) -> bool:
    """Returns True if a push endpoint has a path after its host.

    - The https:// may be left off
    - Slashes inside a ?query value are not part of the path
    - One that cannot be read at all (such as an unclosed [ in its host)
      has no path
    """
    try:
        parsed = urlparse(endpoint)
        if not parsed.netloc:
            # Without a scheme, the host would be read as part of the path
            parsed = urlparse(f"https://{endpoint}")

    except ValueError:
        return False

    return bool(parsed.path.strip("/"))


class NotifyVapid(NotifyBase):
    """A wrapper for WebPush/Vapid notifications."""

    # Set our global enabled flag
    enabled = subscription.CRYPTOGRAPHY_SUPPORT and _pem.PEM_SUPPORT

    requirements = {
        # Define our required packaging in order to work
        "packages_required": "cryptography"
    }

    # The default descriptive name associated with the Notification
    service_name = "Vapid Web Push Notifications"

    # The services URL
    service_url = (
        "https://datatracker.ietf.org/doc/html/draft-thomson-webpush-vapid"
    )

    # The default protocol
    secure_protocol = "vapid"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/vapid/"

    # There is no reason we should exceed 5KB when reading in a PEM file.
    # If it is more than this, then it is not accepted.
    max_vapid_keyfile_size = 5000

    # There is no reason we should exceed 5MB when reading in a JSON file.
    # If it is more than this, then it is not accepted.
    max_vapid_subfile_size = 5242880

    # The maximum length of the messge can be 4096
    # just choosing a safe number below this to allow for padding and
    # encryption
    body_maxlen = 4000

    # A title can not be used for SMS Messages.  Setting this to zero will
    # cause any title (if defined) to get placed into the message body.
    title_maxlen = 0

    # Our default is to no not use persistent storage beyond in-memory
    # reference; this allows us to auto-generate our config if needed
    storage_mode = PersistentStoreMode.AUTO

    # 43200 = 12 hours
    vapid_jwt_expiration_sec = 43200

    # Remember expired endpoints when the subscription file cannot be updated.
    vapid_retired_key = "retired"

    # Expire the retired-endpoint cache after 30 days without updates.
    vapid_retired_expiry_sec = 60 * 60 * 24 * 30

    # Allows the user to specify the NotifyImageSize object
    image_size = NotifyImageSize.XY_72

    # Define object templates
    templates = (
        "{schema}://{subscriber}",
        "{schema}://{subscriber}/{targets}",
        # One browser subscription written into the URL itself
        "{schema}://{subscriber}/{p256dh}/{auth}/{endpoint}",
        "{schema}://{subscriber}/{p256dh}/{auth}/{endpoint}/{key}",
        "{schema}://{subscriber}/{label}/{p256dh}/{auth}/{endpoint}",
        "{schema}://{subscriber}/{label}/{p256dh}/{auth}/{endpoint}/{key}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "subscriber": {
                "name": _("API Key"),
                "type": "email",
                "private": True,
                "required": True,
            },
            "targets": {
                "name": _("Targets"),
                "type": "list:string",
            },
            "label": {
                "name": _("Label"),
                "type": "string",
            },
            "p256dh": {
                "name": _("Browser Public Key"),
                "type": "string",
                "private": True,
                "regex": (IS_P256DH.pattern, ""),
            },
            "auth": {
                "name": _("Browser Auth Secret"),
                "type": "string",
                "private": True,
                "regex": (IS_AUTH.pattern, ""),
            },
            "endpoint": {
                "name": _("Endpoint"),
                "type": "string",
                "private": True,
            },
            "key": {
                "name": _("VAPID Private Key"),
                "type": "string",
                "private": True,
                "regex": (IS_RAW_KEY.pattern, ""),
            },
        },
    )

    # Define our template args
    template_args = dict(
        NotifyBase.template_args,
        **{
            "mode": {
                "name": _("Mode"),
                "type": "choice:string",
                "values": VAPID_PUSH_MODES,
                "default": VAPID_PUSH_MODES[0],
                "map_to": "mode",
            },
            # Default Time To Live (defined in seconds)
            # 0 (Zero) - message will be delivered only if the device is
            # reacheable
            "ttl": {
                "name": _("Time To Live (seconds)"),
                "type": "int",
                "default": 0,
                "min": 0,
                "max": 60,
            },
            "to": {
                "alias_of": "targets",
            },
            "from": {
                "alias_of": "subscriber",
            },
            "label": {
                "alias_of": "label",
            },
            "p256dh": {
                "alias_of": "p256dh",
            },
            "auth": {
                "alias_of": "auth",
            },
            "endpoint": {
                "alias_of": "endpoint",
            },
            "key": {
                "alias_of": "key",
            },
            "keyfile": {
                # A Private Keyfile is required to sign header
                "name": _("PEM Private KeyFile"),
                "type": "string",
                "private": True,
            },
            "subfile": {
                # A Subscripion File is required to sign header
                "name": _("Subscripion File"),
                "type": "string",
                "private": True,
            },
            "image": {
                "name": _("Include Image"),
                "type": "bool",
                "default": True,
                "map_to": "include_image",
            },
        },
    )

    def __init__(
        self,
        subscriber,
        mode=None,
        targets=None,
        keyfile=None,
        subfile=None,
        include_image=None,
        ttl=None,
        label=None,
        p256dh=None,
        auth=None,
        endpoint=None,
        key=None,
        **kwargs,
    ):
        """Initialize Vapid Messaging."""
        super().__init__(**kwargs)

        # The VAPID private key when it is given as text
        self.key = None

        # A name logged for the subscription given on the URL, in place of
        # its endpoint (which is best kept private)
        self.label = None

        # The one browser subscription given on the URL, if any
        self.inline = None

        # Path to our Private Key file
        self.keyfile = None

        # Path to our subscription.json file
        self.subfile = None

        #
        # Our Targets
        #
        self.targets = []
        self._invalid_targets = []

        # default subscriptions
        self.subscriptions = {}
        self.private_key_loaded = False

        # Set our Time to Live Flag
        self.ttl = self.template_args["ttl"]["default"]
        if ttl is not None:
            with contextlib.suppress(ValueError, TypeError):
                # Store our TTL (Time To live) if it is a valid integer
                self.ttl = int(ttl)

            if (
                self.ttl < self.template_args["ttl"]["min"]
                or self.ttl > self.template_args["ttl"]["max"]
            ):
                msg = f"The Vapid TTL specified ({self.ttl}) is out of range."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # Place a thumbnail image inline with the message body
        self.include_image = (
            self.template_args["image"]["default"]
            if include_image is None
            else include_image
        )

        result = is_email(subscriber)
        if not result:
            msg = "An invalid Vapid Subscriber was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)
        self.subscriber = result["full_email"]

        # Store our Mode/service
        try:
            self.mode = (
                NotifyVapid.template_args["mode"]["default"]
                if mode is None
                else mode.lower()
            )

            if self.mode not in VAPID_PUSH_MODES:
                # allow the outer except to handle this common response
                raise IndexError()

        except (AttributeError, IndexError, TypeError):
            # Invalid region specified
            msg = f"The Vapid mode specified ({mode}) is invalid."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg) from None

        # Memory-only setups have no storage directory, so no key or
        # subscription file is written or read there; a key= or keyfile=
        # still works
        store_path = (
            None
            if self.store.mode == PersistentStoreMode.MEMORY
            else self.store.path
        )

        # Prepare our PEM Object
        self.pem = _pem.ApprisePEMController(store_path, asset=self.asset)

        if key:
            if keyfile:
                self.logger.warning(
                    "Vapid keyfile= is ignored because a key was given"
                )
                keyfile = None

            if not self.pem.load_private_key_raw(key):
                msg = "The Vapid private key specified is invalid."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            self.key = key.strip()

        # Our Private keyfile
        self.keyfile = keyfile

        # A subscription can be given directly instead of from a file
        inline = {"p256dh": p256dh, "auth": auth, "endpoint": endpoint}
        if any(inline.values()):
            missing = [name for name, value in inline.items() if not value]
            if missing:
                msg = "The Vapid subscription is missing its {}.".format(
                    ", ".join(missing)
                )
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            endpoint = str(endpoint).strip()
            if not GET_SCHEMA_RE.match(endpoint):
                # The https:// may be left off; Web Push always uses it.
                # Only the start is checked, since a ?query value may hold
                # a URL of its own
                endpoint = f"https://{endpoint}"

            try:
                # Both keys must be written exactly as a browser gives them.
                # The decoder quietly skips characters it does not know, and
                # anything else would not read back from the URL as keys
                if not (
                    isinstance(p256dh, str)
                    and IS_P256DH.fullmatch(p256dh)
                    and isinstance(auth, str)
                    and IS_AUTH.fullmatch(auth)
                ):
                    # allow the except below to handle this common response
                    raise AppriseInvalidData("Malformed subscription keys")

                if not endpoint_has_path(endpoint):
                    # Every push endpoint has a path after its host. One
                    # without would take in the key written after it when
                    # the URL is read back
                    raise AppriseInvalidData("Endpoint has no path")

                self.inline = subscription.WebPushSubscription(
                    {
                        "endpoint": endpoint,
                        "keys": {"p256dh": p256dh, "auth": auth},
                    }
                )

            except AppriseInvalidData:
                msg = "The Vapid subscription specified is invalid."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg) from None

            if targets or subfile:
                self.logger.warning(
                    "Vapid targets and subfile= are ignored because a "
                    "subscription was given"
                )

            if isinstance(label, str) and label.strip():
                self.label = label.strip()

            # Held in memory only; there is no file to read or tidy
            self.subscriptions = subscription.WebPushSubscriptionManager(
                asset=self.asset
            )

            # The label, or else the subscriber, names it in the logs
            self.targets = [self.label or self.subscriber]
            self.subscriptions[self.targets[0]] = self.inline

            # There is no subscription file to write into the URL
            self.subfile_specified = False
            return

        # Keep explicit paths in generated URLs, but omit internal storage.
        self.subfile_specified = subfile is not None

        # Use the storage directory unless the user supplied a file
        self.subscriptions = subscription.WebPushSubscriptionManager(
            store_path, subfile=subfile, asset=self.asset
        )

        if self.asset.pem_autogen:
            # Leave a starter file behind to fill in
            self.subscriptions.autogen()

        # Our Subscription file (there may not be one)
        self.subfile = self.subscriptions.subscription_file

        # Acquire our targets for parsing
        self.targets = parse_list(targets)
        if not self.targets:
            # Add ourselves
            self.targets.append(self.subscriber)

        return

    def send(self, body, title="", notify_type=NotifyType.INFO, **kwargs):
        """Perform Vapid Notification."""
        if not self.private_key_loaded:
            # Load the key only on the first notification
            self.private_key_loaded = True

            loaded = (
                (
                    self.pem.private_key(autogen=False, autodetect=False)
                    or self.pem.load_private_key(self.keyfile)
                )
                if self.keyfile
                else bool(self.pem)
            )

            if not loaded:
                self.logger.warning(
                    "Provided Vapid/WebPush (PEM) Private Key file could "
                    "not be loaded."
                )
                return False

        if not self.targets:
            # There is no one to notify; we're done
            self.logger.warning("There are no Vapid targets to notify")
            return False

        if self.subfile and not self.subscriptions.loaded:
            # A failed load is not attempted again on the next notification
            loaded = self.subscriptions.load(
                byte_limit=self.max_vapid_subfile_size
            )

            if not loaded:
                self.logger.warning(
                    "Provided Vapid/WebPush subscriptions file could not be "
                    "loaded."
                )
                return False

        if not self.subscriptions:
            self.logger.warning("Vapid could not load subscriptions")
            return False

        private_key = self.pem.private_key(autogen=False, autodetect=False)
        if not private_key:
            self.logger.warning(
                "No Vapid/WebPush (PEM) Private Key file could be loaded."
            )
            return False

        # Always installed here; without it this plugin is disabled
        from cryptography.hazmat.primitives.asymmetric import ec

        if not (
            isinstance(private_key, ec.EllipticCurvePrivateKey)
            and isinstance(private_key.curve, ec.SECP256R1)
        ):
            # Web Push only accepts P-256 keys (RFC 8292). Any other kind
            # (such as RSA or P-384) can load from a keyfile, but could
            # never sign a message the push service would accept
            self.logger.warning(
                "The Vapid/WebPush private key is not a P-256 (prime256v1) "
                "key."
            )
            return False

        headers = {
            "User-Agent": self.app_id,
            "TTL": str(self.ttl),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
        }

        has_error = False

        # Collect expired subscriptions for removal after sending.
        expired = []

        # Skip endpoints retired from a read-only or remote file.
        retired = self.store.get(self.vapid_retired_key, [])

        # Track skipped targets, attempts, and push-service acceptances.
        skipped = 0
        attempted = 0
        delivered = 0

        # Create a copy of the targets list
        targets = list(self.targets)
        while len(targets):
            target = targets.pop(0)

            # An endpoint reached on an earlier attempt is left alone, but
            # it still counts as delivered so a retry does not report that
            # nothing was sent.
            if self.is_delivered(target):
                delivered += 1
                continue

            if target not in self.subscriptions:
                self.logger.warning(
                    "Dropped Vapid user "
                    f"({target}) specified - not found in subscriptions.json.",
                )
                # Save ourselves from doing this again
                self._invalid_targets.append(target)
                self.targets.remove(target)
                has_error = True
                continue

            # Reuse the validated subscription details for this target.
            entry = self.subscriptions[target]

            if entry.endpoint in retired:
                # The source could not be edited when this endpoint expired.
                self.logger.debug(
                    "Skipping retired Vapid subscription: %s", target
                )
                skipped += 1
                continue

            # Deliver to the browser-issued endpoint (RFC 8030).
            notify_url = entry.endpoint

            # Each endpoint origin needs its own token and headers (RFC 8292).
            target_headers = {
                **headers,
                "Authorization": (
                    f"vapid t={self._jwt_token(entry.origin)}, "
                    f"k={self.public_key}"
                ),
            }

            # Encrypt our payload
            encrypted_payload = self.pem.encrypt_webpush(
                body,
                public_key=entry.public_key,
                auth_secret=entry.auth_secret,
            )

            self.logger.debug(
                "Vapid %s POST %s -> %s (cert_verify=%r)",
                self.mode,
                target,
                entry.origin,
                self.verify_certificate,
            )
            self.logger.debug(
                "Vapid %s Encrypted Payload: %d byte(s)", self.mode, len(body)
            )

            # Always call throttle before any remote server i/o is made
            self.throttle()
            attempted += 1
            try:
                r = requests.post(
                    notify_url,
                    data=encrypted_payload,
                    headers=target_headers,
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )
                if r.status_code in (
                    requests.codes.not_found,
                    requests.codes.gone,
                ):
                    # RFC 8030 uses 404 for expired subscriptions; services
                    # may also use 410. Remove either to avoid retrying it.
                    self.logger.info(
                        "Removing expired Vapid subscription: %s", target
                    )
                    expired.append(target)

                    # The endpoint is gone for good.  It is pruned below,
                    # so no retry will reach for it again.
                    has_error = True

                elif r.status_code not in (
                    requests.codes.ok,
                    requests.codes.no_content,
                    # Services may acknowledge queued messages with 201 or 202.
                    requests.codes.created,
                    requests.codes.accepted,
                ):
                    # We had a problem
                    status_str = NotifyBase.http_response_code_lookup(
                        r.status_code
                    )

                    self.logger.warning(
                        "Failed to send {} Vapid notification: "
                        "{}{}error={}.".format(
                            self.mode,
                            status_str,
                            ", " if status_str else "",
                            r.status_code,
                        )
                    )

                    self.logger.debug(
                        "Response Details:\r\n%r", (r.content or b"")[:2000]
                    )

                    has_error = True

                else:
                    self.logger.info("Sent %s Vapid notification.", self.mode)
                    delivered += 1

                    # Delivered; a retry can safely skip this endpoint.
                    self.mark_delivered(target)

            except requests.RequestException as e:
                self.logger.warning(
                    "A Connection error occurred sending Vapid notification."
                )
                self.logger.debug("Socket Exception: %s", e)

                has_error = True

        # Make sure expired subscriptions stay gone.
        if expired:
            # Note the endpoints before we drop the entries holding them
            endpoints = [self.subscriptions[name].endpoint for name in expired]

            for name in expired:
                self.subscriptions.remove(name)

            # Remove only the expired entries from a writable local file.
            pruned = (
                self.subscriptions.prune(expired)
                if self.subscriptions.writable
                else False
            )

            if not pruned:
                # Remember endpoints that could not be removed from the file.
                self.logger.info(
                    "Tracking %d retired Vapid endpoint(s) in persistent "
                    "storage; the subscription file was not updated",
                    len(endpoints),
                )
                self.store.set(
                    self.vapid_retired_key,
                    sorted(set(retired) | set(endpoints)),
                    expires=self.vapid_retired_expiry_sec,
                )

        if not delivered:
            # No push service accepted the message for any target.
            self.logger.warning(
                "No Vapid subscriptions could be notified "
                "(%d skipped, %d attempted)",
                skipped,
                attempted,
            )
            return False

        return not has_error

    @property
    def url_identifier(self):
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.mode, self.subscriber)

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = {
            "mode": self.mode,
            "ttl": str(self.ttl),
            "image": "yes" if self.include_image else "no",
        }

        if self.keyfile:
            # Include our keyfile if specified
            params["keyfile"] = self.keyfile

        if self.key and not self.inline:
            # A key given as text is kept, so a rebuilt URL signs with the
            # same key. A subscription in the URL writes it in the path below
            params["key"] = NotifyVapid.pprint(
                self.key, privacy, mode=PrivacyMode.Secret, safe=""
            )

        if self.subfile and self.subfile_specified:
            # Keep an explicit path, but omit machine-specific internal paths.
            params["subfile"] = self.subfile

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        if self.inline:
            # The endpoint is always written as one encoded part, so one
            # holding its own ?query (such as Edge's) reads back whole
            parts = [
                NotifyVapid.pprint(
                    self.inline.p256dh,
                    privacy,
                    mode=PrivacyMode.Secret,
                    safe="",
                ),
                NotifyVapid.pprint(
                    self.inline.auth,
                    privacy,
                    mode=PrivacyMode.Secret,
                    safe="",
                ),
                NotifyVapid.pprint(self.inline.endpoint, privacy, safe=""),
            ]

            if self.label:
                parts.insert(0, NotifyVapid.quote(self.label, safe=""))

            if self.key:
                parts.append(
                    NotifyVapid.pprint(
                        self.key, privacy, mode=PrivacyMode.Secret, safe=""
                    )
                )

            return "{schema}://{subscriber}/{parts}/?{params}".format(
                schema=self.secure_protocol,
                subscriber=NotifyVapid.quote(self.subscriber, safe="@"),
                parts="/".join(parts),
                params=NotifyVapid.urlencode(params),
            )

        # The subscriber is left out when it is the only target, since a
        # URL with no targets notifies the subscriber anyway. Not when some
        # were refused: those are written below, and alone they would read
        # back as nobody instead of the subscriber
        targets = (
            self.targets
            if not (
                len(self.targets) == 1
                and self.targets[0].lower() == self.subscriber.lower()
                and not self._invalid_targets
            )
            else []
        )
        return "{schema}://{subscriber}/{targets}?{params}".format(
            schema=self.secure_protocol,
            subscriber=NotifyVapid.quote(self.subscriber, safe="@"),
            targets="/".join(
                chain(
                    # Each target is quoted as one path segment, so a name
                    # such as team/red is not read back as team and red
                    [NotifyVapid.quote(str(t), safe="@") for t in targets],
                    [
                        NotifyVapid.quote(x, safe="@")
                        for x in self._invalid_targets
                    ],
                )
            ),
            params=NotifyVapid.urlencode(params),
        )

    def __len__(self):
        """Returns the number of targets associated with this notification."""
        targets = len(self.targets)
        return targets if targets else 1

    @staticmethod
    def parse_url(url):
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Prepare our targets
        results["targets"] = []
        if "from" in results["qsd"] and len(results["qsd"]["from"]):
            results["subscriber"] = NotifyVapid.unquote(results["qsd"]["from"])

            if results["user"] and results["host"]:
                # whatever is left on the URL goes
                results["targets"].append(
                    "{}@{}".format(
                        NotifyVapid.unquote(results["user"]),
                        NotifyVapid.unquote(results["host"]),
                    )
                )

            elif results["host"]:
                results["targets"].append(NotifyVapid.unquote(results["host"]))

        else:
            # Acquire our subscriber information
            results["subscriber"] = "{}@{}".format(
                NotifyVapid.unquote(results["user"]),
                NotifyVapid.unquote(results["host"]),
            )

        results["targets"].extend(NotifyVapid.split_path(results["fullpath"]))

        # A browser subscription may be written into the path. It is read
        # from both ends: an optional label, the p256dh and the auth from
        # the front, the private key from the back, and whatever is left
        # over is the endpoint (its own slashes split it up). It is only
        # read this way when a p256dh and an auth secret sit side by side
        # with something after them, so ordinary target names keep working
        entries = results["targets"]
        start = next(
            (
                index
                for index in range(min(2, len(entries) - 2))
                if IS_P256DH.match(entries[index])
                and IS_AUTH.match(entries[index + 1])
            ),
            None,
        )
        if start is not None:
            if start:
                results["label"] = entries[0]

            results["p256dh"] = entries[start]
            results["auth"] = entries[start + 1]
            rest = entries[start + 2 :]

            if rest[0].lower() == "https:":
                # A pasted https:// becomes an entry of its own
                rest = rest[1:]

            # The private key may follow the endpoint. A key here is taken
            # out even when ?key= is also given, so the one it replaces is
            # never sent along as part of the endpoint
            endpoint = rest[:-1]
            if len(endpoint) == 1 and endpoint_has_path(endpoint[0]):
                # An encoded endpoint is one entry with its slashes inside
                # it, so the entry after it can only be the key. It is
                # checked like any other key, so a mistyped one is refused
                # instead of being sent to the push service
                results["key"] = rest.pop()

            elif len(endpoint) > 1 and IS_RAW_KEY.match(rest[-1]):
                # An endpoint written as-is is split on its slashes, so its
                # last entry is only the key when it is shaped like one. A
                # host alone is never a whole endpoint, so one like
                # web.push.apple.com/{token} keeps its token even when the
                # token happens to look like a key
                results["key"] = rest.pop()

            results["endpoint"] = "/".join(rest)
            results["targets"] = []

        # The query string wins over the path; its values are already
        # decoded, so an endpoint's own %XX escapes are kept as given
        for name in ("label", "p256dh", "auth", "endpoint"):
            if results["qsd"].get(name):
                results[name] = results["qsd"][name]

        # Our signing key; url() writes this one encoded twice
        if results["qsd"].get("key"):
            results["key"] = NotifyVapid.unquote(
                results["qsd"]["key"], normalize=True
            )

        # Get our mode
        results["mode"] = results["qsd"].get("mode")

        # Get Image Flag
        results["include_image"] = parse_bool(
            results["qsd"].get(
                "image", NotifyVapid.template_args["image"]["default"]
            )
        )

        # The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyVapid.parse_list(results["qsd"]["to"])

        # Our Private Keyfile (PEM)
        if "keyfile" in results["qsd"] and results["qsd"]["keyfile"]:
            results["keyfile"] = NotifyVapid.unquote(results["qsd"]["keyfile"])

        # Our Subscription File (JSON)
        if "subfile" in results["qsd"] and results["qsd"]["subfile"]:
            results["subfile"] = NotifyVapid.unquote(results["qsd"]["subfile"])

        # Support the 'ttl' variable
        if "ttl" in results["qsd"] and len(results["qsd"]["ttl"]):
            results["ttl"] = NotifyVapid.unquote(results["qsd"]["ttl"])

        return results

    def _jwt_token(self, audience: str) -> str:
        """Returns a VAPID token for the endpoint origin provided.

        This internal helper requires an audience because each token is valid
        only for the endpoint origin it names.
        """
        # JWT header
        header = {"alg": "ES256", "typ": "JWT"}

        # JWT payload
        payload = {
            "aud": audience,
            "exp": int(time.time()) + self.vapid_jwt_expiration_sec,
            "sub": f"mailto:{self.subscriber}",
        }

        # Base64 URL encode header and payload
        header_b64 = base64_urlencode(
            dumps(header, separators=JSON_COMPACT_SEPARATORS).encode("utf-8")
        )
        payload_b64 = base64_urlencode(
            dumps(payload, separators=JSON_COMPACT_SEPARATORS).encode("utf-8")
        )
        signing_input = f"{header_b64}.{payload_b64}".encode()
        signature_b64 = base64_urlencode(self.pem.sign(signing_input))

        # Return final token
        return f"{header_b64}.{payload_b64}.{signature_b64}"

    @property
    def public_key(self):
        """Returns our public key representation."""
        return self.pem.x962_str

    @staticmethod
    def runtime_deps():
        """Return a tuple of top-level Python package names that this plugin
        imported as optional runtime dependencies.
        """
        return ("cryptography",)
