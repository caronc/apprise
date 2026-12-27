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

# Great sources
# - https://github.com/matrix-org/matrix-python-sdk
# - https://github.com/matrix-org/synapse/blob/master/docs/reverse_proxy.rst
#
# End-to-End Encryption references:
# - https://spec.matrix.org/v1.11/client-server-api/
#   #end-to-end-encryption
# - https://gitlab.matrix.org/matrix-org/olm/-/blob/master/docs/olm.md
# - https://gitlab.matrix.org/matrix-org/olm/-/blob/master/docs/megolm.md
#
import contextlib
from json import dumps, loads
import os
import re
import threading
from time import monotonic, time
from typing import Any, Optional
import uuid

import requests

from ...common import (
    NotifyFormat,
    NotifyImageSize,
    NotifyType,
    PersistentStoreMode,
)
from ...conversion import html_to_text, markdown_to_html
from ...exception import AppriseImproperlyConfigured, ApprisePluginException
from ...locale import gettext_lazy as _
from ...url import PrivacyMode
from ...utils.http import is_secure_http_url, read_bounded_response
from ...utils.parse import (
    is_hostname,
    parse_bool,
    parse_list,
    validate_regex,
)
from ..base import NotifyBase
from . import sas
from .e2ee import (
    MATRIX_E2EE_SUPPORT,
    MatrixMegOlmSession,
    MatrixOlmAccount,
    encrypt_attachment,
    verify_device_keys,
    verify_signed_otk,
)
from .sizing import (
    MATRIX_EVENT_BYTE_LIMIT,
    MATRIX_EVENT_SAFETY_MARGIN,
    body_char_limit as _matrix_body_char_limit,
    effective_body_maxlen as _matrix_effective_body_maxlen_var,
    payload_preview as _matrix_payload_preview,
    sanitize_text as _matrix_sanitize_text,
)

# Define default path
MATRIX_V1_WEBHOOK_PATH = "/api/v1/matrix/hook"
MATRIX_V2_API_PATH = "/_matrix/client/r0"
MATRIX_V3_API_PATH = "/_matrix/client/v3"
MATRIX_V3_MEDIA_PATH = "/_matrix/media/v3"
MATRIX_V2_MEDIA_PATH = "/_matrix/media/r0"


class MatrixDiscoveryException(ApprisePluginException):
    """Apprise Matrix Exception Class."""


# Extend HTTP Error Messages
MATRIX_HTTP_ERROR_MAP = {
    403: "Unauthorized - Invalid Token.",
    429: "Rate limit imposed; wait 2s and try again",
}

# Matrix Room Syntax
IS_ROOM_ALIAS = re.compile(
    r"^\s*(#|%23)?(?P<room>[A-Za-z0-9._=-]+)((:|%3A)"
    r"(?P<home_server>[A-Za-z0-9.-]+))?\s*$",
    re.I,
)

# Room ID MUST start with an exclamation to avoid ambiguity
IS_ROOM_ID = re.compile(
    r"^\s*(!|&#33;|%21)(?P<room>[A-Za-z0-9._=-]+)((:|%3A)"
    r"(?P<home_server>[A-Za-z0-9.-]+))?\s*$",
    re.I,
)

# Matrix User ID (for DM targets); must start with @
IS_USER = re.compile(
    r"^\s*(@|%40)(?P<user>[A-Za-z0-9._=+/-]+)((:|%3A)"
    r"(?P<home_server>[A-Za-z0-9.-]+))?\s*$",
    re.I,
)


# Matrix is_image check
IS_IMAGE = re.compile(r"^image/.*", re.I)


class MatrixMessageType:
    """The Matrix Message types."""

    TEXT = "text"
    NOTICE = "notice"


# matrix message types are placed into this list for validation purposes
MATRIX_MESSAGE_TYPES = (
    MatrixMessageType.TEXT,
    MatrixMessageType.NOTICE,
)


class MatrixVersion:
    # Version 2
    V2 = "2"

    # Version 3
    V3 = "3"


# webhook modes are placed into this list for validation purposes
MATRIX_VERSIONS = (
    MatrixVersion.V2,
    MatrixVersion.V3,
)


class MatrixWebhookMode:
    # Webhook Mode is disabled
    DISABLED = "off"

    # The default webhook mode is to just be set to Matrix
    MATRIX = "matrix"

    # Support the slack webhook plugin
    SLACK = "slack"

    # Support the t2bot webhook plugin
    T2BOT = "t2bot"

    # Support matrix-hookshot generic webhooks
    HOOKSHOT = "hookshot"


# webhook modes are placed into this list for validation purposes
MATRIX_WEBHOOK_MODES = (
    MatrixWebhookMode.DISABLED,
    MatrixWebhookMode.MATRIX,
    MatrixWebhookMode.SLACK,
    MatrixWebhookMode.T2BOT,
    MatrixWebhookMode.HOOKSHOT,
)


class NotifyMatrix(NotifyBase):
    """A wrapper for Matrix Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Matrix"

    # The services URL
    service_url = "https://matrix.org/"

    # The default protocol
    protocol = "matrix"

    # The default secure protocol
    secure_protocol = "matrixs"

    # Support Attachments
    attachment_support = True

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/matrix/"

    # Matrix supports plain text, HTML, and Markdown (rendered to HTML).
    # TEXT remains the default to preserve existing URLs' behavior.
    notify_format = (
        NotifyFormat.TEXT,
        NotifyFormat.HTML,
        NotifyFormat.MARKDOWN,
    )

    # Allows the user to specify the NotifyImageSize object
    image_size = NotifyImageSize.XY_32

    # Matrix sizing accounts for titles separately from body chunks.
    title_maxlen = 250
    overflow_amalgamate_title = False

    # The maximum allowable characters allowed in the body per message
    # https://spec.matrix.org/v1.6/client-server-api/#size-limits
    # The complete event MUST NOT be larger than 65536 bytes, when formatted
    # with the federation event format, including any signatures, and encoded
    # as Canonical JSON.
    #
    # These are fallback values used outside content-aware message preparation.
    # They leave room for event structure when body_maxlen is read before a
    # message is prepared or while a webhook uses its own payload shape.
    body_maxlen_default = 65000

    # Encrypted events use a lower fallback limit because encryption and its
    # JSON wrapper increase the final message size.
    body_maxlen_e2ee = 40000

    # Throttle a wee-bit to avoid thrashing
    request_rate_per_sec = 0.5

    # How many retry attempts we'll make in the event the server asks us to
    # throttle back.
    default_retries = 2

    # The number of micro seconds to wait if we get a 429 error code and
    # the server doesn't remind us how long we should wait for
    default_wait_ms = 1000

    # The longest we'll wait when the server asks us to slow down.  Servers
    # can ask for several minutes between logins, but one that asks for more
    # than this must not be able to tie us up.
    max_wait_ms = 600000

    # Logging out happens while we're being cleaned up, so whoever used us is
    # held up by it.  Give up on it once we've waited this long.
    logout_retry_wait_sec = 5.0

    # Our default is to no not use persistent storage beyond in-memory
    # reference
    storage_mode = PersistentStoreMode.AUTO

    # Keep our cache for 20 days
    default_cache_expiry_sec = 60 * 60 * 24 * 20

    # Maximum time an opt-in verification bootstrap waits for SAS events.
    default_autoverify_timeout_sec = 120

    # Delay retries so each send does not repeat the full verification timeout.
    default_autoverify_retry_cooldown_sec = 60 * 15

    # Refresh trust daily instead of rewriting private identity data after
    # every successful notification.
    default_autoverify_refresh_interval_sec = 60 * 60 * 24

    # Used for server discovery
    discovery_base_key = "__discovery_base"
    discovery_identity_key = "__discovery_identity"

    # Defines how long we cache our discovery for
    discovery_cache_length_sec = 86400

    # Discovery and login answers are a few hundred bytes, so we cap what
    # we are willing to read back from them.
    max_response_bytes = 1024 * 1024

    # Define object templates
    templates = (
        # Targets are ignored when using t2bot/hookshot mode; only a token is
        # required
        "{schema}://{token}",
        "{schema}://{user}@{token}",
        # Matrix Server
        "{schema}://{user}:{password}@{host}/{targets}",
        "{schema}://{user}:{password}@{host}:{port}/{targets}",
        "{schema}://{token}@{host}/{targets}",
        "{schema}://{token}@{host}:{port}/{targets}",
        # Webhook mode
        "{schema}://{user}:{token}@{host}/{targets}",
        "{schema}://{user}:{token}@{host}:{port}/{targets}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "host": {
                "name": _("Hostname"),
                "type": "string",
                "required": True,
            },
            "port": {
                "name": _("Port"),
                "type": "int",
                "min": 1,
                "max": 65535,
            },
            "user": {
                "name": _("Username"),
                "type": "string",
            },
            "password": {
                "name": _("Password"),
                "type": "string",
                "private": True,
            },
            "token": {
                "name": _("Access Token"),
                "type": "string",
                "private": True,
                "map_to": "password",
                "required": True,
            },
            "target_user": {
                "name": _("Target User"),
                "type": "string",
                "prefix": "@",
                "map_to": "targets",
            },
            "target_room_id": {
                "name": _("Target Room ID"),
                "type": "string",
                "prefix": "!",
                "map_to": "targets",
            },
            "target_room_alias": {
                "name": _("Target Room Alias"),
                "type": "string",
                "prefix": "#",
                "map_to": "targets",
            },
            "targets": {
                "name": _("Targets"),
                "type": "list:string",
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "image": {
                "name": _("Include Image"),
                "type": "bool",
                "default": False,
                "map_to": "include_image",
            },
            "discovery": {
                "name": _("Server Discovery"),
                "type": "bool",
                "default": True,
            },
            "hsreq": {
                "name": _("Force Home Server on Room IDs"),
                "type": "bool",
                "default": True,
            },
            "mode": {
                "name": _("Webhook Mode"),
                "type": "choice:string",
                "values": MATRIX_WEBHOOK_MODES,
                "default": MatrixWebhookMode.DISABLED,
            },
            "path": {
                "name": _("Webhook Path"),
                "type": "string",
                "map_to": "webhook_path",
                "default": "/webhook",
            },
            "version": {
                "name": _("Matrix API Version"),
                "type": "choice:string",
                "values": MATRIX_VERSIONS,
                "default": MatrixVersion.V3,
            },
            "msgtype": {
                "name": _("Message Type"),
                "type": "choice:string",
                "values": MATRIX_MESSAGE_TYPES,
                "default": MatrixMessageType.TEXT,
            },
            "e2ee": {
                "name": _("End-to-End Encryption"),
                "type": "bool",
                "default": True,
            },
            "autoverify": {
                "name": _("Automatic Device Verification"),
                "type": "bool",
                "default": False,
            },
            "token": {
                "alias_of": "token",
            },
            "to": {
                "alias_of": "targets",
            },
        },
    )

    def __init__(
        self,
        targets=None,
        mode=None,
        msgtype=None,
        version=None,
        include_image=None,
        discovery=None,
        hsreq=None,
        webhook_path=None,
        e2ee=None,
        autoverify=None,
        **kwargs,
    ):
        """Initialize Matrix Object."""
        # This gets initialized after a login/registration. It is set first
        # so __del__() still works when the setup below is refused
        self.access_token = None

        super().__init__(**kwargs)

        # Prepare a list of rooms to connect and notify; separate
        # @user DM targets from room identifiers.
        self.rooms = []
        self.users = []
        for _target in parse_list(targets):
            if IS_USER.match(_target):
                self.users.append(_target)
            else:
                self.rooms.append(_target)

        # our home server gets populated after a login/registration
        self.home_server = None

        # our user_id gets populated after a login/registration
        self.user_id = None

        # Our device ID assigned by the Matrix server during login
        self.device_id = None

        # Lazy-initialized E2EE account (MatrixOlmAccount or None)
        self._e2ee_account = None

        # MegOLM sessions only this process knows about, used when the shared
        # one can't be used safely (see _e2ee_encrypt).  Kept in memory only,
        # as (process ID, lock, {room: session}).  The lock lets one thread at
        # a time take an index; the process ID stops a forked child from
        # carrying on from its parent's sessions.
        self._e2ee_own = (os.getpid(), threading.Lock(), {})

        # Place an image inline with the message body
        self.include_image = (
            self.template_args["image"]["default"]
            if include_image is None
            else include_image
        )

        # Prepare Delegate Server Lookup Check
        self.discovery = (
            self.template_args["discovery"]["default"]
            if discovery is None
            else discovery
        )

        # When enabled, room IDs missing a ':homeserver' segment will
        # be treated as legacy identifiers and automatically suffixed
        # with the authenticated homeserver.
        self.hsreq = (
            self.template_args["hsreq"]["default"] if hsreq is None else hsreq
        )

        # Public webhook path used by matrix-hookshot
        self.webhook_path = (
            self.template_args["path"]["default"]
            if not isinstance(webhook_path, str) or not webhook_path.strip()
            else webhook_path.strip()
        )
        if not self.webhook_path.startswith("/"):
            self.webhook_path = f"/{self.webhook_path}"
        self.webhook_path = self.webhook_path.rstrip("/") or "/"

        # Resolve autoverify first: requesting it implies e2ee=yes unless
        # e2ee was explicitly supplied, so turning on automatic device
        # verification never also requires spelling out e2ee=yes.
        self.autoverify = (
            self.template_args["autoverify"]["default"]
            if autoverify is None
            else parse_bool(autoverify)
        )

        # End-to-end encryption (server mode only; requires cryptography)
        self.e2ee = (
            parse_bool(e2ee)
            if e2ee is not None
            else (
                True
                if self.autoverify
                else self.template_args["e2ee"]["default"]
            )
        )

        # Let only one notification poll for a verification request at a time.
        # This prevents concurrent calls from accepting the same request.
        self._autoverify_lock = threading.Lock()

        # Setup our mode
        self.mode = (
            self.template_args["mode"]["default"]
            if not isinstance(mode, str) or not mode
            else mode.lower()
        )
        if self.mode not in MATRIX_WEBHOOK_MODES:
            msg = f"The mode specified ({mode}) is invalid."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Setup our version
        self.version = (
            self.template_args["version"]["default"]
            if not isinstance(version, str)
            else version
        )
        if self.version not in MATRIX_VERSIONS:
            msg = f"The version specified ({version}) is invalid."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Setup our message type
        self.msgtype = (
            self.template_args["msgtype"]["default"]
            if not isinstance(msgtype, str)
            else msgtype.lower()
        )
        if self.msgtype and self.msgtype not in MATRIX_MESSAGE_TYPES:
            msg = f"The msgtype specified ({msgtype}) is invalid."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        if self.mode == MatrixWebhookMode.T2BOT:
            # t2bot configuration requires that a webhook id is specified
            self.access_token = validate_regex(
                self.password, r"^[a-z0-9]{64}$", "i"
            )
            if not self.access_token:
                msg = "An invalid T2Bot/Matrix Webhook ID was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        elif not is_hostname(self.host):
            msg = f"An invalid Matrix Hostname ({self.host}) was specified"
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        else:
            # Verify port if specified
            if self.port is not None and not (
                isinstance(self.port, int)
                and self.port >= self.template_tokens["port"]["min"]
                and self.port <= self.template_tokens["port"]["max"]
            ):
                msg = f"An invalid Matrix Port ({self.port}) was specified"
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        if self.mode != MatrixWebhookMode.DISABLED:
            # Discovery only works when we're not using webhooks
            self.discovery = False

        #
        # Initialize from cache if present
        #
        if self.mode != MatrixWebhookMode.T2BOT:
            # our home server gets populated after a login/registration
            self.home_server = self.store.get("home_server")

            # our user_id gets populated after a login/registration
            self.user_id = self.store.get("user_id")

            # This gets initialized after a login/registration
            self.access_token = self.store.get("access_token")

            # Device ID assigned by server
            self.device_id = self.store.get("device_id")

            # Older cache entries may have user_id/access_token persisted
            # without home_server. Recover it from @user:homeserver so room
            # aliases do not degrade into '#room:None'.
            self._resolve_home_server()

        # Restore E2EE account from store if available
        if self.e2ee and MATRIX_E2EE_SUPPORT:
            acct_data = self.store.get("e2ee_account")
            if acct_data:
                with contextlib.suppress(Exception):
                    self._e2ee_account = MatrixOlmAccount.from_dict(acct_data)

    def _build_send_calls(
        self, body=None, title=None, body_format=None, **kwargs
    ):
        """Choose a content-aware limit before normal framework splitting.

        A normalized preview sizes direct events without changing the values
        passed to the framework. This preserves its trimming behavior and
        warnings while accounting for JSON, rich text, titles, and E2EE.
        """
        if self.mode == MatrixWebhookMode.DISABLED:
            # Build a bounded preview without changing framework inputs.
            preview_body, preview_title = _matrix_payload_preview(
                self.asset, body, title
            )

            # Resolve the actual format used by this individual send.
            resolved_format = self.resolve_format(body_format)

            # Encryption is possible only with TLS and optional E2EE support.
            e2ee_capable = self.e2ee and self.secure and MATRIX_E2EE_SUPPORT

            # Keep concurrent calls from sharing temporary sizing state.
            token = _matrix_effective_body_maxlen_var.set(
                _matrix_body_char_limit(
                    preview_body,
                    preview_title[: self.title_maxlen],
                    resolved_format,
                    e2ee_capable,
                    self.device_id,
                    self.escape_html,
                )
            )
        else:
            token = None

        try:
            # Split and repair the original values through the framework.
            yield from super()._build_send_calls(
                body=body, title=title, body_format=body_format, **kwargs
            )
        finally:
            # Restore the previous value after this generator finishes.
            if token is not None:
                _matrix_effective_body_maxlen_var.reset(token)

    def send(
        self,
        body,
        title="",
        notify_type=NotifyType.INFO,
        body_format=None,
        **kwargs,
    ):
        """Perform Matrix Notification."""

        # Sanitize each bounded chunk before any delivery mode serializes it.
        body = _matrix_sanitize_text(body)
        title = _matrix_sanitize_text(title)

        # Call the _send_ function applicable to whatever mode we're in
        # - calls _send_webhook_notification if the mode variable is set
        # - calls _send_server_notification if the mode variable is not set
        return getattr(
            self,
            "_send_{}_notification".format(
                "webhook"
                if self.mode != MatrixWebhookMode.DISABLED
                else "server"
            ),
        )(
            body=body,
            title=title,
            notify_type=notify_type,
            body_format=body_format,
            **kwargs,
        )

    def dialect_convert(
        self,
        body: str,
        body_format: Optional[NotifyFormat] = None,
        *args: Any,
        **kwargs: Any,
    ) -> str:
        """Render CommonMark as HTML for Matrix's rich-text fields.

        Slack webhooks keep CommonMark and receive HTML as plain text.
        """
        # Slack-style text is escaped before it is sent, so HTML tags would
        # show up literally. Send HTML as plain text instead.
        if self.mode == MatrixWebhookMode.SLACK:
            return (
                html_to_text(body)
                if body_format == NotifyFormat.HTML
                else body
            )

        # Non-Markdown bodies need no dialect conversion.
        if body_format != NotifyFormat.MARKDOWN:
            return body

        # Other Matrix paths receive rendered HTML.  Matrix keeps plain
        # Python-Markdown line handling, so no extensions are enabled.
        return markdown_to_html(body, extensions=())

    def _matrix_html_body(
        self,
        body: str,
        body_format: Optional[NotifyFormat],
        body_passthrough: Optional[bool],
    ) -> str:
        """Return the HTML sent in Matrix's formatted body."""
        # The framework skips dialect_convert() for passthrough content,
        # so Markdown steered here by ?format=markdown is rendered now.
        if body_passthrough and body_format == NotifyFormat.MARKDOWN:
            return markdown_to_html(body, extensions=())

        # HTML and already rendered Markdown are used as they are.
        return body

    def _matrix_plain_fallback(self, body, body_format, body_passthrough):
        """Build Matrix's plain-text fallback.

        Strip confirmed HTML or Markdown. Preserve plain and passthrough
        content because its source format is unknown.
        """
        # Preserve undeclared content because its source format is unknown.
        if body_passthrough:
            return body

        # Plain text already is its own fallback.
        if body_format not in (NotifyFormat.HTML, NotifyFormat.MARKDOWN):
            return body

        # Strip markup for clients that cannot display formatted content.
        return html_to_text(body)

    def _send_webhook_notification(
        self, body, title="", notify_type=NotifyType.INFO, **kwargs
    ):
        """Perform Matrix Notification as a webhook."""

        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
        }

        if self.mode == MatrixWebhookMode.T2BOT:
            #
            # t2bot Setup
            #

            # Prepare our URL
            url = (
                "https://webhooks.t2bot.io/api/v1/matrix/hook/"
                f"{self.access_token}"
            )

        elif self.mode == MatrixWebhookMode.HOOKSHOT:
            # Acquire our access token from our URL
            access_token = self.password if self.password else self.user

            # Prepare our public hookshot URL
            url = "{schema}://{hostname}{port}{webhook_path}/{token}".format(
                schema="https" if self.secure else "http",
                hostname=self.host,
                port=("" if not self.port else f":{self.port}"),
                webhook_path=self.webhook_path.rstrip("/"),
                token=access_token,
            )

        else:
            # Acquire our access token from our URL
            access_token = self.password if self.password else self.user

            # Prepare our URL
            url = "{schema}://{hostname}{port}{webhook_path}/{token}".format(
                schema="https" if self.secure else "http",
                hostname=self.host,
                port=("" if not self.port else f":{self.port}"),
                webhook_path=MATRIX_V1_WEBHOOK_PATH,
                token=access_token,
            )

        # Build the payload for the configured webhook mode.
        payload = getattr(self, f"_{self.mode}_webhook_payload")(
            body=body, title=title, notify_type=notify_type, **kwargs
        )

        self.logger.debug(
            "Matrix POST URL: {} (cert_verify={!r})".format(
                url, self.verify_certificate
            )
        )
        self.logger.debug(f"Matrix Payload: {payload!s}")

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            r = requests.post(
                url,
                # ensure_ascii=False avoids inflating multi-byte content
                # (emoji, non-Latin text) into \uXXXX escapes.
                data=dumps(payload, ensure_ascii=False),
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )
            if r.status_code not in (
                requests.codes.ok,
                requests.codes.accepted,
            ):
                # We had a problem
                status_str = NotifyMatrix.http_response_code_lookup(
                    r.status_code, MATRIX_HTTP_ERROR_MAP
                )

                self.logger.warning(
                    "Failed to send Matrix notification: {}{}error={}.".format(
                        status_str,
                        ", " if status_str else "",
                        r.status_code,
                    )
                )

                self.logger.debug(
                    "Response Details:\r\n%r",
                    (r.content or b"")[:2000],
                )

                # Return; we're done
                return False

            else:
                self.logger.info("Sent Matrix notification.")

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending Matrix notification."
            )
            self.logger.debug(f"Socket Exception: {e!s}")
            # Return; we're done
            return False

        return True

    def _slack_webhook_payload(
        self,
        body,
        title="",
        notify_type=NotifyType.INFO,
        body_format=None,
        **kwargs,
    ):
        """Format the payload for a Slack based message."""

        if not hasattr(self, "_re_slack_formatting_rules"):
            # Prepare some one-time slack formatting variables

            self._re_slack_formatting_map = {
                # New lines must become the string version
                r"\r\*\n": "\\n",
                # Escape other special characters
                r"&": "&amp;",
                r"<": "&lt;",
                r">": "&gt;",
            }

            # Iterate over above list and store content accordingly
            self._re_slack_formatting_rules = re.compile(
                r"(" + "|".join(self._re_slack_formatting_map.keys()) + r")",
                re.IGNORECASE,
            )

        # Perform Formatting
        title = self._re_slack_formatting_rules.sub(  # pragma: no branch
            lambda x: self._re_slack_formatting_map[x.group()],
            title,
        )

        body = self._re_slack_formatting_rules.sub(  # pragma: no branch
            lambda x: self._re_slack_formatting_map[x.group()],
            body,
        )

        # Build Slack's attachment-style JSON payload.
        payload = {
            "username": self.user if self.user else self.app_id,
            # Slack renders the CommonMark body itself.
            "mrkdwn": body_format == NotifyFormat.MARKDOWN,
            "attachments": [
                {
                    "title": title,
                    "text": body,
                    "color": self.color(notify_type),
                    "ts": time(),
                    "footer": self.app_id,
                }
            ],
        }

        return payload

    def _matrix_webhook_payload(
        self,
        body,
        title="",
        notify_type=NotifyType.INFO,
        body_format=None,
        body_passthrough=None,
        **kwargs,
    ):
        """Format the payload for a Matrix based message."""

        # Tell the bridge whether the supplied text is plain or HTML.
        payload = {
            "displayName": self.user if self.user else self.app_id,
            "format": (
                "plain" if body_format == NotifyFormat.TEXT else "html"
            ),
            "text": "",
        }

        # Markdown is rendered to HTML here; HTML is used as it is.
        if body_format in (NotifyFormat.HTML, NotifyFormat.MARKDOWN):
            # Rendered Markdown already starts on its own line. Any other
            # body needs a break so clients that drop headings keep the
            # title separate.
            title_break = (
                "<br/>" if body_format != NotifyFormat.MARKDOWN else ""
            )
            payload["text"] = "{title}{body}".format(
                title=(
                    ""
                    if not title
                    else "<h1>{}</h1>{}".format(
                        NotifyMatrix.escape_html(title), title_break
                    )
                ),
                body=self._matrix_html_body(
                    body, body_format, body_passthrough
                ),
            )

        else:  # NotifyFormat.TEXT
            payload["text"] = body if not title else f"{title}\r\n{body}"

        return payload

    def _t2bot_webhook_payload(
        self, body, title="", notify_type=NotifyType.INFO, **kwargs
    ):
        """Format the payload for a T2Bot Matrix based messages."""

        # Retrieve our payload
        payload = self._matrix_webhook_payload(
            body=body, title=title, notify_type=notify_type, **kwargs
        )

        # Acquire our image url if we're configured to do so
        image_url = (
            None if not self.include_image else self.image_url(notify_type)
        )

        if image_url:
            # t2bot can take an avatarUrl Entry
            payload["avatarUrl"] = image_url

        return payload

    def _hookshot_webhook_payload(
        self,
        body,
        title="",
        notify_type=NotifyType.INFO,
        body_format=None,
        body_passthrough=None,
        **kwargs,
    ):
        """Format the payload for a matrix-hookshot webhook."""

        # Hookshot accepts a plain fallback and optional formatted HTML.
        payload = {
            "username": self.user if self.user else self.app_id,
            "text": "",
        }

        # Markdown is rendered to HTML here; HTML is used as it is.
        if body_format in (NotifyFormat.HTML, NotifyFormat.MARKDOWN):
            # Keep confirmed markup out of the plain-text fallback.
            plain_body = self._matrix_plain_fallback(
                body, body_format, body_passthrough
            )
            payload["text"] = (
                plain_body if not title else f"{title}\r\n{plain_body}"
            )

            # Rendered Markdown already starts on its own line. Any other
            # body needs a break so clients that drop headings keep the
            # title separate.
            title_break = (
                "<br/>" if body_format != NotifyFormat.MARKDOWN else ""
            )
            payload["html"] = "{title}{body}".format(
                title=(
                    ""
                    if not title
                    else "<h1>{}</h1>{}".format(
                        NotifyMatrix.escape_html(title), title_break
                    )
                ),
                body=self._matrix_html_body(
                    body, body_format, body_passthrough
                ),
            )

        else:  # NotifyFormat.TEXT
            payload["text"] = body if not title else f"{title}\r\n{body}"
            payload["html"] = NotifyMatrix.escape_html(
                payload["text"], convert_new_lines=True, whitespace=False
            )

        return payload

    def _send_server_notification(
        self,
        body,
        title="",
        notify_type=NotifyType.INFO,
        attach=None,
        body_format=None,
        body_passthrough=None,
        **kwargs,
    ):
        """Perform Direct Matrix Server Notification (no webhook)"""

        if self.access_token is None and self.password and not self.user:
            self.access_token = self.password

        if (
            self.access_token is None
            and not self._login()
            and not self._register()
        ):
            # We need to register
            return False

        # Fetch identity values omitted by raw-token or incomplete login paths.
        # Without a user ID, direct-message lookup may create duplicate rooms.
        # _whoami also derives the home server when possible.
        if not self.user_id:
            self._whoami()

        # Last-resort fallback: if home_server is still unknown, assume
        # it matches the Matrix host we are connecting to.
        if not self.home_server:
            self.home_server = self.host

        if len(self.rooms) == 0 and not self.users:
            # Attempt to retrieve a list of already joined channels
            self.rooms = self._joined_rooms()

            if len(self.rooms) == 0:
                # Nothing to notify
                self.logger.warning(
                    "There were no Matrix rooms specified to notify."
                )
                return False

        # Pair each room with its configured target and record delivery only
        # after all content for that room arrives
        rooms = [(("room", room), room) for room in self.rooms]

        # Initialize our error tracking
        has_error = False

        # Resolve DM user targets (@user) to room IDs
        for _user in self.users:
            # Skip a target that already accepted this message so
            # a retry does not deliver it twice.
            delivery_key = ("user", _user)
            if self.is_delivered(delivery_key):
                continue

            dm_room_id = self._dm_room_find_or_create(_user)
            if dm_room_id:
                rooms.append((delivery_key, dm_room_id))
            else:
                self.logger.warning(
                    "Could not find or create a DM room for Matrix user %s.",
                    _user,
                )
                has_error = True

        # E2EE setup (once per send call, not per room).
        # e2ee_capable means prerequisites are met; encryption is still
        # decided per-room based on whether that room requires E2EE.
        e2ee_capable = False
        if self.e2ee and self.secure and MATRIX_E2EE_SUPPORT:
            e2ee_capable = self._e2ee_setup()
            if not e2ee_capable:
                self.logger.warning(
                    "Matrix E2EE setup failed; "
                    "messages will be sent unencrypted."
                )

        # Automatic verification is best-effort and does not decide delivery.
        # Failed attempts remain unverified and retry on a later send.
        if e2ee_capable and self.autoverify and not self._e2ee_auto_verify():
            self.logger.warning(
                "Matrix E2EE automatic device verification did not "
                "complete; continuing without confirming device trust."
            )

        # Plaintext attachment payloads for unencrypted rooms.
        # Lazy-initialized on the first unencrypted room so that purely
        # E2EE setups never upload attachments in plaintext.
        attachments = None
        attachments_ready = False

        while len(rooms) > 0:
            # Get the resolved room and its configured target
            delivery_key, room = rooms.pop(0)
            if self.is_delivered(delivery_key):
                continue

            target_error = False
            message_key = ("message", delivery_key)

            # Get our room_id from our response
            room_id = self._room_join(room)
            if not room_id:
                # Notify our user about our failure
                self.logger.warning(f"Could not join Matrix room {room}.")

                # Mark our failure
                has_error = True
                continue

            if e2ee_capable and self._e2ee_room_encrypted(room_id):
                # E2EE path: encrypt message and any attachments
                if not self.is_delivered(message_key):
                    if not self._e2ee_send_to_room(
                        room_id,
                        body,
                        title,
                        notify_type,
                        body_format,
                        body_passthrough,
                        txn_key=message_key,
                    ):
                        # Mark our failure
                        has_error = True
                        continue

                    # The encrypted message is visible now.
                    self.mark_delivered(message_key)

                if attach and self.attachment_support:
                    session = self._e2ee_get_megolm(room_id)
                    for attachment_no, attachment in enumerate(
                        attach, start=1
                    ):
                        attachment_key = (
                            "attachment",
                            delivery_key,
                            attachment_no,
                        )
                        if self.is_delivered(attachment_key):
                            continue

                        if not attachment:
                            # Mark our failure
                            has_error = True
                            target_error = True
                            break
                        if not self._e2ee_send_attachment(
                            attachment,
                            room_id,
                            session,
                            txn_key=attachment_key,
                        ):
                            has_error = True
                            target_error = True
                            continue

                        # The encrypted attachment event is visible now.
                        self.mark_delivered(attachment_key)

                if not target_error:
                    self.mark_delivered(delivery_key)
                continue

            # --- Unencrypted path (existing behaviour) ---

            # Upload attachments once; reuse content_uris for every
            # subsequent unencrypted room in this send call.
            if attach and self.attachment_support and not attachments_ready:
                attachments = self._send_attachments(attach)
                attachments_ready = True
                if attachments is False:
                    return False

            # Acquire our image url if we're configured to do so
            image_url = (
                None if not self.include_image else self.image_url(notify_type)
            )

            # Always use PUT with a transaction ID
            # (spec-compliant since 2015).  Each event appends its own
            # ID, which only a retry of that same event sends again.
            path = "/rooms/{}/send/m.room.message/".format(
                NotifyMatrix.quote(room_id)
            )

            if image_url and self.version == MatrixVersion.V2:
                # The image is its own event and belongs to the whole
                # notification, so it is only ever posted once.
                image_key = ("image", delivery_key)
                if not self.is_delivered(image_key, per_message=True):
                    # Define our payload
                    image_payload = {
                        "msgtype": "m.image",
                        "url": image_url,
                        "body": f"{title if title else notify_type}",
                    }

                    # Post our content
                    postokay, _, _ = self._fetch(
                        path + self._txn_id(image_key, per_message=True),
                        payload=image_payload,
                        method="PUT",
                    )
                    if not postokay:
                        # Mark our failure
                        has_error = True
                        continue

                    self.mark_delivered(image_key, per_message=True)

            if attachments:
                for attachment_no, attachment in enumerate(
                    attachments, start=1
                ):
                    attachment_key = (
                        "attachment",
                        delivery_key,
                        attachment_no,
                    )
                    if self.is_delivered(attachment_key):
                        continue

                    attachment["room_id"] = room_id
                    attachment["type"] = "m.room.message"

                    # Post the attachment event
                    postokay, _, _ = self._fetch(
                        path + self._txn_id(attachment_key),
                        payload=attachment,
                        method="PUT",
                    )

                    if not postokay:
                        # Mark our failure
                        has_error = True
                        target_error = True
                        continue

                    # The attachment reference is now visible in this room.
                    self.mark_delivered(attachment_key)

            # Matrix clients use this fallback when they cannot display HTML.
            plain_body = self._matrix_plain_fallback(
                body, body_format, body_passthrough
            )

            # Define our payload
            payload = {
                "msgtype": f"m.{self.msgtype}",
                "body": "{title}{body}".format(
                    title="" if not title else f"# {title}\r\n",
                    body=plain_body,
                ),
            }

            # HTML and rendered Markdown share a formatted body. Titles
            # always arrive as plain text, so they are escaped.
            if body_format in (NotifyFormat.HTML, NotifyFormat.MARKDOWN):
                title_html = (
                    ""
                    if not title
                    else "<h1>{}</h1>".format(
                        NotifyMatrix.escape_html(title, whitespace=False)
                    )
                )

                # Rendered Markdown already starts on its own line. Any other
                # body needs a break so clients that drop headings keep the
                # title separate.
                if title_html and body_format != NotifyFormat.MARKDOWN:
                    title_html += "<br/>"

                payload.update(
                    {
                        "format": "org.matrix.custom.html",
                        "formatted_body": "{}{}".format(
                            title_html,
                            self._matrix_html_body(
                                body, body_format, body_passthrough
                            ),
                        ),
                    }
                )

            if not self.is_delivered(message_key):
                # Post the visible message
                postokay, _, _ = self._fetch(
                    path + self._txn_id(message_key),
                    payload=payload,
                    method="PUT",
                )

                if not postokay:
                    # Report the failed room
                    self.logger.warning(
                        f"Could not send notification Matrix room {room}."
                    )

                    # Mark our failure
                    has_error = True
                    continue

                self.mark_delivered(message_key)

            if not target_error:
                self.mark_delivered(delivery_key)

        successful = not has_error
        if (
            successful
            and e2ee_capable
            and self.autoverify
            and not self._e2ee_refresh_verified_state()
        ):
            self.logger.warning(
                "Matrix E2EE verified device state could not be refreshed."
            )

        return successful

    def _send_attachments(self, attach):
        """Posts all of the provided attachments."""

        payloads = []

        for attachment in attach:
            if not attachment:
                # invalid attachment (bad file)
                return False

            if (
                not IS_IMAGE.match(attachment.mimetype)
                and self.version == MatrixVersion.V2
            ):
                # unsuppored at this time
                continue

            postokay, response, _ = self._fetch(
                "/upload", attachment=attachment
            )
            if not (postokay and isinstance(response, dict)):
                # Failed to perform upload
                return False

            # If we get here, we'll have a response that looks like:
            # {
            #     "content_uri": "mxc://example.com/a-unique-key"
            # }

            if self.version == MatrixVersion.V3:
                # Prepare our payload
                is_image = IS_IMAGE.match(attachment.mimetype)
                payloads.append(
                    {
                        "body": attachment.name,
                        "info": {
                            "mimetype": attachment.mimetype,
                            "size": len(attachment),
                        },
                        "msgtype": "m.image" if is_image else "m.file",
                        "url": response.get("content_uri"),
                    }
                )
                if not is_image:
                    # Setup `m.file'
                    payloads[-1]["filename"] = attachment.name

            else:
                # Prepare our payload
                payloads.append(
                    {
                        "info": {
                            "mimetype": attachment.mimetype,
                        },
                        "msgtype": "m.image",
                        "body": "tta.webp",
                        "url": response.get("content_uri"),
                    }
                )

        return payloads

    def _register(self):
        """Register with the service if possible."""

        # Prepare our Registration Payload. This will only work if
        # registration is enabled for the public
        payload = {
            "kind": "user",
            "auth": {"type": "m.login.dummy"},
        }

        # parameters
        params = {
            "kind": "user",
        }

        # If a user is not specified, one will be randomly generated for
        # you. If you do not specify a password, you will be unable to
        # login to the account if you forget the access_token.
        if self.user:
            payload["username"] = self.user

        if self.password:
            payload["password"] = self.password

        # Register
        if not self._authenticate("/register", payload, params=params):
            return False

        self.logger.debug("Registered successfully with Matrix server.")
        return True

    def _login(self):
        """Acquires the matrix token required for making future requests.

        If we fail we return False, otherwise we return True
        """

        if self.access_token:
            # Login not required; silently skip-over
            return True

        if self.user and self.password:
            # Prepare our Authentication Payload
            if self.version == MatrixVersion.V3:
                payload = {
                    "type": "m.login.password",
                    "identifier": {
                        "type": "m.id.user",
                        "user": self.user,
                    },
                    "password": self.password,
                }

            else:
                payload = {
                    "type": "m.login.password",
                    "user": self.user,
                    "password": self.password,
                }

        else:
            # It's not possible to register since we need these 2 values
            # to make the action possible.
            self.logger.warning(
                "Failed to login to Matrix server: "
                "token or user/pass combo is missing."
            )
            return False

        # Login
        if not self._authenticate("/login", payload):
            return False

        self.logger.debug("Authenticated successfully with Matrix server.")
        return True

    def _authenticate(
        self,
        path: str,
        payload: dict[str, Any],
        params: Optional[dict[str, str]] = None,
    ) -> bool:
        """Login or register, and remember the token and device we're given.

        Returns True once we have a token to send notifications with.
        """
        # Reuse our last-known device ID when possible to avoid creating a
        # brand-new Matrix device every time.
        if self.device_id:
            payload["device_id"] = self.device_id
        else:
            payload["initial_device_display_name"] = self.app_id

        # Keep the password out of logs and redirected requests
        postokay, response, _ = self._fetch(
            path,
            payload=payload,
            params=params,
            credentials=True,
            max_response_bytes=self.max_response_bytes,
        )
        if not (postokay and isinstance(response, dict)):
            # The server refused us; the reason was already logged
            return False

        # Our token must be text to be of any use to us
        access_token = response.get("access_token")
        if not (isinstance(access_token, str) and access_token):
            self.logger.warning(
                "The Matrix server did not provide an access token."
            )
            return False

        # Keep our token for this and future notifications
        self.access_token = access_token
        self.store.set(
            "access_token",
            self.access_token,
            expires=self.default_cache_expiry_sec,
        )

        # Keep who we're signed in as; this saves our token too
        self._save_identity(response)
        return True

    def _save_identity(self, response: dict[str, Any]) -> None:
        """Remember who the server says we are.

        - Reads the user, device and homeserver from a server reply.
        - Anything missing (or that isn't text) leaves what we had alone.
        - It's saved right away so other senders reuse the same login and
          device instead of creating their own.
        """
        keys = ("user_id", "device_id", "home_server")
        for key in keys:
            value = response.get(key)
            if isinstance(value, str) and value:
                setattr(self, key, value)

        # Newer servers no longer tell us our homeserver
        self._resolve_home_server()

        for key in keys:
            value = getattr(self, key)
            if value:
                self.store.set(
                    key, value, expires=self.default_cache_expiry_sec
                )

        # Save now instead of when we're no longer used
        self.store.flush()

    def _resolve_home_server(self) -> None:
        """Get our homeserver from our user ID if we don't know it yet.

        A user ID looks like ``@user:homeserver``.  Room aliases can't be
        looked up without the homeserver.
        """
        if self.user_id and not self.home_server:
            # Stays None when the user ID has no homeserver in it
            self.home_server = self.user_id.partition(":")[2] or None

    def _whoami(self):
        """Resolve user_id, device_id, and home_server via GET /account/whoami.

        Raw access tokens skip login, so this fetches the missing identity
        values and caches them. Returns ``True`` on success.
        """
        ok, response, _ = self._fetch(
            "/account/whoami", payload=None, method="GET"
        )
        if not (ok and isinstance(response, dict)):
            return False

        self._save_identity(response)
        return True

    def _logout(self):
        """Relinquishes token from remote server."""

        if not self.access_token:
            # Login not required; silently skip-over
            return True

        # Prepare our Registration Payload
        payload = {}

        # Expire our token
        postokay, response, _ = self._fetch(
            "/logout",
            payload=payload,
            max_retry_wait=self.logout_retry_wait_sec,
        )
        if not postokay and response.get("errcode") != "M_UNKNOWN_TOKEN":
            # If we get here, the token was declared as having already
            # been expired.  The response looks like this:
            # {
            #    u'errcode': u'M_UNKNOWN_TOKEN',
            #    u'error': u'Access Token unknown or expired',
            # }
            #
            # In this case it's okay to safely return True because
            # we're logged out in this case.
            return False

        # else: The response object looks like this if we were successful:
        #  {}

        # Pull the response details
        self.access_token = None
        self.home_server = None
        self.user_id = None
        self.device_id = None
        self._e2ee_account = None

        # clear our tokens (including E2EE upload flag so it re-uploads
        # after a fresh login)
        self.store.clear(
            "access_token",
            "home_server",
            "user_id",
            "device_id",
            "e2ee_keys_uploaded",
        )

        self.logger.debug("Unauthenticated successfully with Matrix server.")

        return True

    def _room_join(self, room):
        """Joins a matrix room if we're not already in it.

        Otherwise it attempts to create it if it doesn't exist and
        always returns the room_id if it was successful, otherwise it
        returns None
        """

        if not self.access_token:
            # We can't join a room if we're not logged in
            return None

        if not isinstance(room, str):
            # Not a supported string
            return None

        # Prepare our Join Payload
        payload = {}

        # Check if it's a room id...
        result = IS_ROOM_ID.match(room)
        if result:
            room_token = result.group("room")
            explicit_home_server = result.group("home_server")

            # Determine the homeserver context (used for cache metadata)
            home_server = (
                explicit_home_server
                if explicit_home_server
                else self.home_server
            )

            # When hsreq is enabled (legacy behaviour), we always require
            # a ':homeserver' segment on room IDs. Otherwise, we honour
            # exactly what the caller provided and do not synthesise a
            # homeserver when it was not specified.
            cache_key = f"!{room_token}:{home_server}"
            if explicit_home_server or self.hsreq:
                room_id = cache_key
            else:
                room_id = f"!{room_token}"

            # Check our cache for speed:
            try:
                return self.store[cache_key]["id"]

            except KeyError:
                pass

            # Build our URL
            path = f"/join/{NotifyMatrix.quote(room_id)}"

            # Attempt to join the channel
            postokay, response, _status_code = self._fetch(
                path, payload=payload
            )
            if not postokay:
                return None

            # Prefer the server-provided room_id if one was returned,
            # otherwise fall back to whatever we joined with.
            joined_id = (
                response.get("room_id") if isinstance(response, dict) else None
            ) or room_id

            # Cache mapping for faster future lookups.
            self.store.set(
                cache_key,
                {
                    "id": joined_id,
                    "home_server": home_server,
                },
            )

            return joined_id

        # Try to see if it's an alias then...
        result = IS_ROOM_ALIAS.match(room)
        if not result:
            # There is nothing else it could be
            self.logger.warning(
                f"Ignoring illegally formed room {room} "
                "from Matrix server list."
            )
            return None

        # If we reach here, we're dealing with a channel alias
        home_server = (
            self.home_server
            if not result.group("home_server")
            else result.group("home_server")
        )
        if not home_server and self.user_id:
            parts = self.user_id.split(":", 1)
            if len(parts) == 2:
                home_server = parts[1]
        if not home_server:
            self.logger.warning(
                "Could not resolve a homeserver for Matrix room alias %s.",
                room,
            )
            return None

        # tidy our room (alias) identifier
        room = "#{}:{}".format(result.group("room"), home_server)

        # Check our cache for speed:
        try:
            # We're done as we've already joined the channel
            return self.store[room]["id"]

        except KeyError:
            # No worries, we'll try to acquire the info
            pass

        # If we reach here, we need to join the channel

        # Build our URL
        path = f"/join/{NotifyMatrix.quote(room)}"

        # Attempt to join the channel
        postokay, response, status_code = self._fetch(path, payload=payload)
        if postokay:
            # Cache our entry for fast access later
            self.store.set(
                room,
                {
                    "id": response.get("room_id"),
                    "home_server": home_server,
                },
            )

            return response.get("room_id")

        # Only attempt to create a room when the server clearly indicates
        # the alias does not exist. A join can fail for many reasons, such
        # as invite required, auth failure, or permissions, and in those
        # cases auto-creating is both noisy and incorrect.
        if (
            status_code == requests.codes.not_found
            or response.get("errcode") == "M_NOT_FOUND"
        ):
            return self._room_create(room)

        self.logger.warning(
            "Could not join Matrix room alias %s (error=%s). "
            "If this is a private room, ensure the user is invited or "
            "already joined, or specify the room_id (!...).",
            room,
            status_code,
        )
        return None

    def _room_create(self, room):
        """Creates a matrix room and return it's room_id if successful
        otherwise None is returned."""
        if not self.access_token:
            # We can't create a room if we're not logged in
            return None

        if not isinstance(room, str):
            # Not a supported string
            return None

        # Build our room if we have to:
        result = IS_ROOM_ALIAS.match(room)
        if not result:
            # Illegally formed room
            return None

        # Our home_server
        home_server = (
            result.group("home_server")
            if result.group("home_server")
            else self.home_server
        )
        if not home_server and self.user_id:
            parts = self.user_id.split(":", 1)
            if len(parts) == 2:
                home_server = parts[1]
        if not home_server:
            return None

        # update our room details
        room = "#{}:{}".format(result.group("room"), home_server)

        # Prepare our Create Payload
        payload = {
            "room_alias_name": result.group("room"),
            # Set our channel name
            "name": "#{} - {}".format(result.group("room"), self.app_desc),
            # hide the room by default; let the user open it up if they
            # wish to others.
            "visibility": "private",
            "preset": "trusted_private_chat",
        }

        # When E2EE is requested, enable encryption at room-creation time so
        # that the room is encrypted from its very first message.  This only
        # applies when Apprise is the one creating the room; pre-existing
        # rooms keep whatever encryption state the server already has.
        if self.e2ee and self.secure and MATRIX_E2EE_SUPPORT:
            payload["initial_state"] = [
                {
                    "type": "m.room.encryption",
                    "state_key": "",
                    "content": {"algorithm": "m.megolm.v1.aes-sha2"},
                }
            ]

        postokay, response, _ = self._fetch("/createRoom", payload=payload)
        if not postokay:
            # Failed to create channel
            # Typical responses:
            #   - {u'errcode': u'M_ROOM_IN_USE',
            #      u'error': u'Room alias already taken'}
            #   - {u'errcode': u'M_UNKNOWN',
            #      u'error': u'Internal server error'}
            if response and response.get("errcode") == "M_ROOM_IN_USE":
                return self._room_id(room)
            return None

        room_id = response.get("room_id")

        # Cache our entry for fast access later
        self.store.set(
            response.get("room_alias"),
            {
                "id": room_id,
                "home_server": home_server,
            },
        )

        # Pre-seed the room encryption cache so _e2ee_room_encrypted() does
        # not issue a redundant GET -- we just set the encryption state.
        if room_id and self.e2ee and self.secure and MATRIX_E2EE_SUPPORT:
            self.store.set(
                "e2ee_room_enc_{}".format(room_id),
                True,
                expires=self.default_cache_expiry_sec,
            )

        return room_id

    def _joined_rooms(self):
        """Returns a list of the current rooms the logged in user is a
        part of."""

        if not self.access_token:
            # No list is possible
            return []

        postokay, response, _ = self._fetch(
            "/joined_rooms", payload=None, method="GET"
        )
        if not postokay:
            # Failed to retrieve listings
            return []

        # Return our list of rooms
        return response.get("joined_rooms", [])

    def _room_id(self, room):
        """Get room id from its alias.
        Args:
            room (str): The room alias name.

        Returns:
            returns the room id if it can, otherwise it returns None
        """

        if not self.access_token:
            # We can't get a room id if we're not logged in
            return None

        if not isinstance(room, str):
            # Not a supported string
            return None

        # Build our room if we have to:
        result = IS_ROOM_ALIAS.match(room)
        if not result:
            # Illegally formed room
            return None

        # Our home_server
        home_server = (
            result.group("home_server")
            if result.group("home_server")
            else self.home_server
        )
        if not home_server and self.user_id:
            parts = self.user_id.split(":", 1)
            if len(parts) == 2:
                home_server = parts[1]
        if not home_server:
            return None

        # update our room details
        room = "#{}:{}".format(result.group("room"), home_server)

        # Make our request
        postokay, response, _ = self._fetch(
            f"/directory/room/{NotifyMatrix.quote(room)}",
            payload=None,
            method="GET",
        )

        if postokay:
            return response.get("room_id")

        return None

    def _loggable_content(self, content, credentials=False):
        """Return enough of a reply for a useful debug log entry.

        A reply to a request that carried our password is held back while
        secure logging is on.
        """
        if credentials and self.asset.secure_logging:
            return "<hidden>"

        if not isinstance(content, (bytes, str)):
            # Nothing worth showing, and this is called while handling an
            # error, so it must not raise one of its own.
            return b""

        return content[:2000]

    def _txn_id(self, key: Any = None, per_message: bool = False) -> str:
        """Return the transaction ID for one event of this notification.

        - Each event gets its own random ID.
        - A retry of the same notification gets the same ID back for the
          same ``key``, so Matrix sees a resend and never posts it twice.
        - Without a ``key``, a new ID is returned every time.
        """
        # A random ID for a request no retry needs to match
        if key is None:
            return uuid.uuid4().hex

        # Reuse the ID an earlier attempt of this notification sent
        txn_id = self.recall(("txn", key), per_message=per_message)
        if txn_id is None:
            # First attempt; keep the new ID in case a retry follows
            txn_id = uuid.uuid4().hex
            self.remember(("txn", key), txn_id, per_message=per_message)

        return txn_id

    def _fetch(
        self,
        path,
        payload=None,
        params=None,
        attachment=None,
        method="POST",
        url_override=None,
        ok_status=None,
        timeout=None,
        max_retry_wait=None,
        max_response_bytes=None,
        credentials=False,
        auth=True,
    ):
        """Send a Matrix HTTP request and normalize its result.

        Returns ``(success, response, status_code)``. Invalid JSON uses an
        empty response. Optional arguments accept expected status codes and
        limit request time, retry delays, or response size.

        Set ``credentials`` when the payload contains a password. This hides
        the payload from logs and prevents redirects to another server.

        Set ``auth`` to False for probes that must not carry our access token.
        """

        # Define our headers
        if params is None:
            params = {}
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        if auth and self.access_token is not None:
            headers["Authorization"] = f"Bearer {self.access_token}"

        # Server Discovery / Well-known URI
        if url_override:
            url = url_override

        else:
            try:
                url = self.base_url

            except MatrixDiscoveryException:
                # Discovery failed; we're done
                return (False, {}, requests.codes.internal_server_error)

        # Default return status code
        status_code = requests.codes.internal_server_error

        if path == "/upload":
            if self.version == MatrixVersion.V3:
                url += MATRIX_V3_MEDIA_PATH + path

            else:
                url += MATRIX_V2_MEDIA_PATH + path

            params.update({"filename": attachment.name})
            with open(attachment.path, "rb") as fp:
                payload = fp.read()

            # Update our content type
            headers["Content-Type"] = attachment.mimetype

        elif not url_override:
            if self.version == MatrixVersion.V3:
                url += MATRIX_V3_API_PATH + path

            else:
                url += MATRIX_V2_API_PATH + path

        # Our response object
        response = {}

        # fetch function
        fn = (
            requests.post
            if method == "POST"
            else (requests.put if method == "PUT" else requests.get)
        )

        # Always call throttle before any remote server i/o is made
        self.throttle()

        # Define how many attempts we'll make if we get caught in a
        # throttle event
        retries = self.default_retries if self.default_retries > 0 else 1

        # Share one retry-wait budget across every 429 response in this call.
        retry_deadline = (
            monotonic() + max_retry_wait
            if max_retry_wait is not None
            else None
        )

        # Every path below returns, except for the one that tries again
        while True:
            # Decrement our throttle retry count
            retries -= 1

            self.logger.debug(
                "Matrix {} URL: {} (cert_verify={!r})".format(
                    (
                        "POST"
                        if method == "POST"
                        else ("PUT" if method == "PUT" else "GET")
                    ),
                    url,
                    self.verify_certificate,
                )
            )
            self.logger.debug(
                "Matrix Payload: %s",
                (
                    "<hidden>"
                    if credentials and self.asset.secure_logging
                    else f"{payload!s}"
                ),
            )

            # Initialize our response object
            r = None
            content = b""

            try:
                r = fn(
                    url,
                    # ensure_ascii=False avoids inflating multi-byte
                    # content (emoji, non-Latin text) into \uXXXX escapes.
                    data=(
                        dumps(payload, ensure_ascii=False)
                        if not attachment
                        else payload
                    ),
                    params=params if params else None,
                    headers=headers,
                    verify=self.verify_certificate,
                    timeout=(
                        timeout
                        if timeout is not None
                        else self.request_timeout
                    ),
                    allow_redirects=(False if credentials else self.redirects),
                    stream=max_response_bytes is not None,
                )

                # Store status code
                status_code = r.status_code

                if max_response_bytes is not None:
                    content = read_bounded_response(r, max_response_bytes)
                    if content is None:
                        self.logger.warning(
                            "Matrix response exceeded %d bytes; "
                            "discarding it.",
                            max_response_bytes,
                        )
                        return (False, {}, status_code)
                else:
                    content = r.content

                self.logger.debug(
                    "Matrix Response: code=%s, %s",
                    r.status_code,
                    self._loggable_content(content, credentials),
                )
                response = loads(content)

                if r.status_code == requests.codes.too_many_requests:
                    # The wait is at the top level, or inside of the error.
                    # The error is usually just text though.
                    error = response.get("error")
                    wait_ms = response.get(
                        "retry_after_ms",
                        error.get("retry_after_ms")
                        if isinstance(error, dict)
                        else None,
                    )

                    # Use our default when no wait we can use was given.
                    # - True and False count as numbers in Python, so they
                    #   are ruled out separately.
                    # - "not >= 0" catches NaN (not a number) as well as
                    #   anything negative.
                    if (
                        isinstance(wait_ms, bool)
                        or not isinstance(wait_ms, (int, float))
                        or not wait_ms >= 0
                    ):
                        wait_ms = self.default_wait_ms

                    # Never let the server tie us up for too long
                    wait_ms = min(wait_ms, self.max_wait_ms)

                    if retry_deadline is not None:
                        # Subtract earlier waits from the shared budget.
                        remaining_wait = max(0.0, retry_deadline - monotonic())
                        if remaining_wait <= 0:
                            # Stop before another request when the budget ends.
                            self.logger.warning(
                                "Matrix server requested we throttle "
                                "back, but our retry budget is "
                                "exhausted; giving up."
                            )
                            return (False, response, status_code)
                        wait_ms = min(wait_ms, remaining_wait * 1000)

                    self.logger.warning(
                        "Matrix server requested we throttle back "
                        "{}ms; retries left {}.".format(wait_ms, retries)
                    )
                    self.logger.debug(
                        "Response Details:\r\n%r",
                        self._loggable_content(content, credentials),
                    )

                    if retries <= 0:
                        # That was our last attempt, so there is nothing left
                        # to wait for
                        return (False, {}, status_code)

                    # Throttle for specified wait
                    self.throttle(wait=wait_ms / 1000)

                    if (
                        retry_deadline is not None
                        and monotonic() >= retry_deadline
                    ):
                        # Do not retry when the wait consumed the budget.
                        return (False, response, status_code)

                    # Try again
                    continue

                elif r.status_code not in (
                    requests.codes.ok,
                    requests.codes.accepted,
                ):
                    # We had a problem
                    if ok_status and r.status_code in ok_status:
                        # Caller declared this status code acceptable
                        # (e.g. 404 on a state-event probe).  Return
                        # failure tuple silently -- no warning logged.
                        return (False, response, status_code)

                    status_str = NotifyMatrix.http_response_code_lookup(
                        r.status_code, MATRIX_HTTP_ERROR_MAP
                    )

                    self.logger.warning(
                        "Failed to handshake with Matrix server: "
                        "{}{}error={}.".format(
                            status_str,
                            ", " if status_str else "",
                            r.status_code,
                        )
                    )

                    self.logger.debug(
                        "Response Details:\r\n%r",
                        self._loggable_content(content, credentials),
                    )

                    # Return; we're done
                    return (False, response, status_code)

            except (AttributeError, RecursionError, TypeError, ValueError):
                # Reject missing or invalid JSON responses.
                self.logger.warning("Invalid response from Matrix server.")
                self.logger.debug(
                    "Response Details:\r\n%r",
                    self._loggable_content(content, credentials),
                )
                return (False, {}, status_code)

            except (
                requests.TooManyRedirects,
                requests.RequestException,
            ) as e:
                self.logger.warning(
                    "A Connection error occurred while registering "
                    "with Matrix server."
                )
                self.logger.debug("Socket Exception: %s", e)
                # Return; we're done
                return (False, response, status_code)

            except OSError as e:
                self.logger.warning(
                    "An I/O error occurred while reading {}.".format(
                        attachment.name if attachment else "unknown file"
                    )
                )
                self.logger.debug("I/O Exception: %s", e)
                return (False, {}, status_code)

            return (True, response, status_code)

    # ---------------------------------------------------------------
    # E2EE helpers
    # ---------------------------------------------------------------

    def _e2ee_room_encrypted(self, room_id):
        """Return ``True`` if *room_id* has E2EE enabled on the server.

        The result is cached in the persistent store so subsequent sends
        to the same room do not issue additional network requests.
        """
        cache_key = "e2ee_room_enc_{}".format(room_id)
        cached = self.store.get(cache_key)
        if cached is not None:
            return cached

        ok, response, _ = self._fetch(
            "/rooms/{}/state/m.room.encryption".format(
                NotifyMatrix.quote(room_id)
            ),
            method="GET",
            # 404 = no encryption state event = room is not encrypted;
            # suppress the warning that _fetch would otherwise log.
            ok_status={requests.codes.not_found},
        )
        result = ok and bool(response)
        self.store.set(
            cache_key,
            result,
            expires=self.default_cache_expiry_sec,
        )
        return result

    def _e2ee_binding_key(self):
        """Return the identity shared by this device and E2EE account.

        Keys uploaded status must match the current Matrix device identity
        and the account keys we are about to use. This lets us recover from
        cached state where the homeserver assigned a different device_id or
        where the local E2EE account changed.  A changed user, device, or
        account key must not reuse cached trust.
        """
        if self._e2ee_account is None:
            # No account means there is no reusable encrypted identity.
            return ""

        # Include every value that must stay stable for cached trust.
        return "{}|{}|{}|{}".format(
            self.user_id or "",
            self.device_id or "",
            self._e2ee_account.identity_key,
            self._e2ee_account.signing_key,
        )

    def _e2ee_auto_verify(self):
        """Automatically complete one same-user SAS verification.

        This delegates the opt-in bootstrap to the Matrix SAS helper.
        """
        return sas.auto_verify(self)

    def _e2ee_refresh_verified_state(self):
        """Extend SAS verification trust after a successful send.

        The Matrix SAS helper refreshes only identity-related state.
        """
        return sas.refresh_verified_state(self)

    def _e2ee_setup(self):
        """Ensure the E2EE device account exists and keys are uploaded.

        Restores or creates the local account, then uploads device keys when
        the current server identity has not received them. Returns a boolean.
        """
        if self._e2ee_account is None:
            # Other senders may share this device.  The lock makes sure only
            # one of them creates its keys, and the rest pick up the ones it
            # saved.  We carry on even when the lock can't be had, since
            # stopping here would send the message unencrypted.
            with self.store.lock():
                # Prefer a saved identity so Matrix sees the same device again.
                acct_data = self.store.get("e2ee_account")
                if acct_data:
                    try:
                        self._e2ee_account = MatrixOlmAccount.from_dict(
                            acct_data
                        )
                    except Exception as e:
                        # The saved keys are damaged; they're replaced below.
                        self.logger.debug(
                            "Matrix E2EE: replacing the saved device keys "
                            "(%s).",
                            type(e).__name__,
                        )

                if self._e2ee_account is None:
                    # First use or invalid storage requires a fresh local
                    # identity.  It is saved as the lock is let go, so it is
                    # shared even when the upload below fails.
                    self._e2ee_account = MatrixOlmAccount()
                    self.store.set(
                        "e2ee_account",
                        self._e2ee_account.to_dict(),
                        expires=self.default_cache_expiry_sec,
                    )

        # Discard upload state when the server device or local account changes.
        if self.store.get("e2ee_device_binding") != self._e2ee_binding_key():
            self.store.clear("e2ee_keys_uploaded")

        if not self.store.get("e2ee_keys_uploaded"):
            return self._e2ee_upload_keys()

        return True

    def _e2ee_upload_keys(self):
        """POST device keys to ``/_matrix/client/v3/keys/upload``.

        No one-time keys are published.  Apprise only sends, and a key
        share consumes the recipient's one-time keys, never ours, so any
        we upload would sit unused on the server.
        """
        if not self.user_id or not self.device_id:
            self.logger.warning(
                "Matrix E2EE: cannot upload keys without user_id "
                "and device_id; ensure login completes first."
            )
            return False

        payload = {
            "device_keys": self._e2ee_account.device_keys_payload(
                self.user_id, self.device_id
            ),
            "fallback_keys": self._e2ee_account.fallback_keys_payload(
                self.user_id, self.device_id
            ),
        }
        postokay, _, _ = self._fetch("/keys/upload", payload=payload)
        if not postokay:
            self.logger.warning("Matrix E2EE: device key upload failed.")
            return False

        # Persist the fallback key generated for this upload.
        self.store.set(
            "e2ee_account",
            self._e2ee_account.to_dict(),
            expires=self.default_cache_expiry_sec,
        )

        self.store.set(
            "e2ee_keys_uploaded",
            True,
            expires=self.default_cache_expiry_sec,
        )
        self.store.set(
            "e2ee_device_binding",
            self._e2ee_binding_key(),
            expires=self.default_cache_expiry_sec,
        )

        # Save now so other senders do not upload the same keys again
        self.store.flush()

        self.logger.debug(
            "Matrix E2EE: device keys uploaded for %s / %s.",
            self.user_id,
            self.device_id,
        )
        return True

    def _e2ee_get_megolm(self, room_id: str) -> MatrixMegOlmSession:
        """Return the current outbound MegOLM session for *room_id*.

        Creates a new session when none exists or when the existing one
        has reached the rotation threshold.  Also clears the
        ``e2ee_key_shared_*`` flag so the new session key is re-shared.
        """
        store_key = "e2ee_megolm_{}".format(room_id)

        # Other senders on this login may share the session.  The lock
        # makes sure only one of them creates (or rotates) it, and the rest
        # pick up the one it saved.
        with self.store.lock():
            session_data = self.store.get(store_key)

            if session_data:
                try:
                    session = MatrixMegOlmSession.from_dict(session_data)
                    if not session.should_rotate():
                        return session
                except Exception as e:
                    # Cached session is unreadable or from an older
                    # incompatible format; force creation of a fresh one
                    # below.
                    self.logger.debug(
                        "Matrix E2EE: replacing the saved MegOLM session for "
                        "%s (%s).",
                        room_id,
                        type(e).__name__,
                    )

            # New or rotated session
            session = MatrixMegOlmSession()
            self.store.set(
                store_key,
                session.to_dict(),
                expires=self.default_cache_expiry_sec,
            )
            # Clear key-shared flag so we share the new session key
            self.store.clear("e2ee_key_shared_{}".format(room_id))
            return session

    def _e2ee_save_megolm(
        self, room_id: str, session: MatrixMegOlmSession
    ) -> bool:
        """Persist the updated MegOLM session state.

        Returns True only once it is saved for every other sender to see.
        """
        # Save straight away rather than when the lock is let go, so we
        # know it worked
        return bool(
            self.store.set(
                "e2ee_megolm_{}".format(room_id),
                session.to_dict(),
                expires=self.default_cache_expiry_sec,
            )
            and self.store.flush()
        )

    def _e2ee_encrypt(
        self,
        room_id: str,
        session: MatrixMegOlmSession,
        inner_event: dict[str, Any],
    ) -> Optional[tuple[MatrixMegOlmSession, str]]:
        """Encrypt *inner_event* with the room's MegOLM session.

        Every MegOLM message needs its own message index.  Reusing one
        weakens the encryption, and room members can't decrypt the second
        message.  Other senders on this login (such as several Apprise API
        workers) may have used *session* since we loaded it:

        - We hold the store's lock while we reload the session, take the
          next index and save it back, so nobody else can take it too.
        - The message only uses that index once the save worked.  Otherwise
          the next sender (or our next run) would start from the same one.
        - We only carry on from the saved copy, so an index never goes
          back.  If another sender switched to a newer session that the
          room already has the key for, we switch to it as well.
        - When the lock or the save fails (such as on a network share or
          a read-only folder), or the saved session is gone or can't be
          used, a session of our own is used instead.  It costs a few more
          requests, but the message still goes out.

        Returns ``(session, ciphertext)``; build the event from the session
        returned, since it may not be the one passed in.  Returns None when
        our own session's key could not be shared with the room.
        """
        store_key = "e2ee_megolm_{}".format(room_id)

        with self.store.lock() as locked:
            if locked:
                # Reload it, in case another sender saved a newer copy
                session_data = self.store.get(store_key)
                try:
                    current = (
                        MatrixMegOlmSession.from_dict(session_data)
                        if session_data
                        else None
                    )

                except Exception as e:
                    # Unreadable or an older format, so it can't be carried
                    # on from
                    self.logger.debug(
                        "Matrix E2EE: ignoring the saved MegOLM session for "
                        "%s (%s).",
                        room_id,
                        type(e).__name__,
                    )
                    current = None

                if current is None:
                    # Removed, expired or unreadable since we loaded ours.
                    # Others may have moved past our copy meanwhile, so it
                    # is not safe to carry on from it.
                    session = None

                elif current.session_id == session.session_id:
                    if current._counter > session._counter:
                        # Another sender used it since; pick up where they
                        # left off
                        session = current

                elif (
                    self.store.get("e2ee_key_shared_{}".format(room_id))
                    == current.session_id
                ):
                    # Another sender switched to a newer session the room
                    # already has the key for, so use it too
                    session = current

                else:
                    # Another sender switched to a newer session the room
                    # may not have the key for yet.  Others may have used
                    # ours further before they switched, so neither is safe.
                    session = None

                if session is not None:
                    # Take the next index
                    ciphertext = session.encrypt(inner_event)

                    # Keep it, so the next sender carries on past it
                    if self._e2ee_save_megolm(room_id, session):
                        return session, ciphertext

                    # Our unsaved copy would otherwise be saved later, over
                    # a newer one other senders carried on with.  Drop it,
                    # so the next send starts a new session instead.
                    self.store.clear(store_key)

        # Any storage trouble was logged already.  A session of our own
        # keeps every index unique whatever the reason.
        self.logger.debug(
            "Matrix E2EE: using a MegOLM session of our own for %s, since "
            "the shared one could not be used safely.",
            room_id,
        )
        return self._e2ee_encrypt_own(room_id, inner_event)

    def _e2ee_encrypt_own(
        self, room_id: str, inner_event: dict[str, Any]
    ) -> Optional[tuple[MatrixMegOlmSession, str]]:
        """Encrypt *inner_event* with a MegOLM session only we know about.

        - It's made (and its key shared with the room) on first use, and
          again whenever it's due to rotate.
        - It's kept in memory only, so no other sender can take its next
          index.  A forked child starts its own, since its parent (or
          another child) may carry on from the same index.
        - Returns ``(session, ciphertext)``, or None when its key could not
          be shared with the room (the reason was logged).
        """
        own = self._e2ee_own
        if own[0] != os.getpid():
            # We're a forked copy.  The lock may have been held when we
            # forked, so we start over with a new one as well.  If two
            # threads do this at once, each uses its own, which is still
            # safe.
            own = (os.getpid(), threading.Lock(), {})
            self._e2ee_own = own

        _, lock, sessions = own
        with lock:
            session = sessions.get(room_id)
            if session is None or session.should_rotate():
                # Start a new one, and give the room its key first
                session = MatrixMegOlmSession()
                if not self._e2ee_share_room_key(room_id, session):
                    return None

                sessions[room_id] = session

            # Take our next index
            return session, session.encrypt(inner_event)

    def _e2ee_room_members(self, room_id):
        """Query device keys for all joined members of *room_id*.

        Returns a nested dict::

            {user_id: {device_id: {"curve25519": ..., "ed25519": ...}}}

        Returns ``None`` on HTTP failure, empty dict when the room has
        no members (unlikely but tolerated).
        """
        path = "/rooms/{}/joined_members".format(NotifyMatrix.quote(room_id))
        postokay, response, _ = self._fetch(path, payload=None, method="GET")
        if not postokay or not isinstance(response, dict):
            return None

        member_ids = list(response.get("joined", {}).keys())
        if not member_ids:
            return {}

        postokay, resp, _ = self._fetch(
            "/keys/query",
            payload={"device_keys": {uid: [] for uid in member_ids}},
        )
        if not postokay or not isinstance(resp, dict):
            return None

        result = {}
        for uid, devices in resp.get("device_keys", {}).items():
            result[uid] = {}
            for dev_id, dev_info in devices.items():
                if not verify_device_keys(dev_info, uid, dev_id):
                    self.logger.debug(
                        "Matrix E2EE: device key signature invalid "
                        "for %s / %s; device skipped.",
                        uid,
                        dev_id,
                    )
                    continue
                keys = dev_info.get("keys", {})
                result[uid][dev_id] = {
                    "curve25519": keys.get("curve25519:{}".format(dev_id), ""),
                    "ed25519": keys.get("ed25519:{}".format(dev_id), ""),
                }
        return result

    def _e2ee_share_room_key(self, room_id, session):
        """Send the MegOLM session key to all devices in *room_id*.

        Flow:
          1. Fetch joined-member device keys via /keys/query
          2. Claim one-time keys via /keys/claim
          3. Create outbound Olm sessions and encrypt the room-key event
          4. Deliver via PUT /sendToDevice/m.room.encrypted/{txnId}

        Returns ``True`` on success (partial device failures are
        tolerated), ``False`` only when a critical step fails.
        """
        members = self._e2ee_room_members(room_id)
        if members is None:
            self.logger.warning(
                "Matrix E2EE: failed to query room members for %s.",
                room_id,
            )
            return False

        if not members:
            self.logger.trace(
                "Matrix E2EE: no room members found for %s; "
                "skipping key share.",
                room_id,
            )
            return True

        # Count total device slots being requested (for diagnostics)
        total_devices = sum(len(devs) for devs in members.values())
        self.logger.debug(
            "Matrix E2EE: sharing session %s for room %s with "
            "%d member(s) / %d device(s).",
            session.session_id[:12],
            room_id,
            len(members),
            total_devices,
        )

        # Build the claim request for all member devices.
        # "signed_curve25519" is the algorithm Matrix clients publish and
        # servers are required to support; "curve25519" (unsigned) is
        # deprecated and usually yields no keys on current servers.
        otk_request = {}
        for uid, devs in members.items():
            otk_request[uid] = dict.fromkeys(devs, "signed_curve25519")

        postokay, otk_resp, _ = self._fetch(
            "/keys/claim",
            payload={"one_time_keys": otk_request},
        )
        if not postokay:
            self.logger.warning("Matrix E2EE: failed to claim one-time keys.")
            return False

        otk_keys = (
            otk_resp.get("one_time_keys", {})
            if isinstance(otk_resp, dict)
            else {}
        )

        # Log failures from the claim response
        # spec: server populates failures{} with unreachable servers
        failures = (
            otk_resp.get("failures", {}) if isinstance(otk_resp, dict) else {}
        )
        if failures:
            self.logger.debug(
                "Matrix E2EE: /keys/claim reported failures for server(s): %s",
                list(failures.keys()),
            )

        # Build to-device message payload
        to_device_msgs = {}
        room_key_content = {
            "algorithm": "m.megolm.v1.aes-sha2",
            "room_id": room_id,
            "session_id": session.session_id,
            "session_key": session.session_key(),
        }
        self.logger.trace(
            "Matrix E2EE: room_key session_id=%s counter=%d",
            session.session_id[:12],
            session._counter,
        )

        skipped_own = 0
        skipped_no_ik = 0
        skipped_no_otk = 0
        skipped_otk_invalid = 0
        skipped_olm_fail = 0
        built_count = 0

        for uid, devices in members.items():
            to_device_msgs[uid] = {}
            for dev_id, dev_info in devices.items():
                # Skip our own device to avoid self-Olm-session setup
                if uid == self.user_id and dev_id == self.device_id:
                    skipped_own += 1
                    self.logger.trace(
                        "Matrix E2EE: skipping own device %s / %s.",
                        uid,
                        dev_id,
                    )
                    continue

                their_ik = dev_info.get("curve25519", "")
                if not their_ik:
                    skipped_no_ik += 1
                    self.logger.trace(
                        "Matrix E2EE: no curve25519 key for "
                        "%s / %s; device skipped.",
                        uid,
                        dev_id,
                    )
                    continue

                # Locate and verify the OTK for this device.
                # Servers return signed_curve25519 keys (the algorithm we
                # requested) as {"key": ..., "signatures": ...} dicts.
                # signed_curve25519 OTKs are always KeyObjects
                # {"key": ..., "signatures": ...}; plain-string values
                # are not valid for this algorithm and are rejected.
                their_otk = None
                otk_entry = otk_keys.get(uid, {}).get(dev_id, {})
                self.logger.trace(
                    "Matrix E2EE: OTK entry for %s / %s: keys=%s",
                    uid,
                    dev_id,
                    list(otk_entry.keys())
                    if isinstance(otk_entry, dict)
                    else repr(type(otk_entry)),
                )
                if isinstance(otk_entry, dict):
                    for k, v in otk_entry.items():
                        if not k.startswith("signed_curve25519:"):
                            self.logger.trace(
                                "Matrix E2EE: OTK key %r for %s / %s "
                                "is not signed_curve25519; skipped.",
                                k,
                                uid,
                                dev_id,
                            )
                            continue
                        if not isinstance(v, dict):
                            self.logger.trace(
                                "Matrix E2EE: OTK for %s / %s is "
                                "not a KeyObject (got %s); skipped.",
                                uid,
                                dev_id,
                                type(v).__name__,
                            )
                            break
                        ed25519_pub = dev_info.get("ed25519", "")
                        if not ed25519_pub or not verify_signed_otk(
                            v, uid, dev_id, ed25519_pub
                        ):
                            skipped_otk_invalid += 1
                            # Keep at debug -- invalid signature is unexpected
                            # and worth surfacing at -vv.
                            self.logger.debug(
                                "Matrix E2EE: OTK signature "
                                "invalid for %s / %s (ed25519_pub=%s); "
                                "skipped.",
                                uid,
                                dev_id,
                                ed25519_pub[:12] if ed25519_pub else "(empty)",
                            )
                        else:
                            their_otk = v.get("key")
                            self.logger.trace(
                                "Matrix E2EE: OTK accepted for "
                                "%s / %s (key_id=%s).",
                                uid,
                                dev_id,
                                k,
                            )
                        break
                else:
                    self.logger.trace(
                        "Matrix E2EE: no OTK dict for %s / %s "
                        "(type=%s); device skipped.",
                        uid,
                        dev_id,
                        type(otk_entry).__name__,
                    )

                if not their_otk:
                    skipped_no_otk += 1
                    self.logger.trace(
                        "Matrix E2EE: no usable OTK for %s / %s; "
                        "device skipped.",
                        uid,
                        dev_id,
                    )
                    continue

                try:
                    olm_session = self._e2ee_account.create_outbound_session(
                        their_ik, their_otk
                    )
                except Exception as exc:
                    skipped_olm_fail += 1
                    # Keep at debug -- Olm session failure is unexpected.
                    self.logger.debug(
                        "Matrix E2EE: failed to build Olm session "
                        "for %s / %s: %s",
                        uid,
                        dev_id,
                        exc,
                    )
                    continue

                # Build the m.room_key inner plaintext per Matrix spec:
                #   https://spec.matrix.org/v1.11/client-server-api/#mroomkey
                #
                # Required fields only; non-standard extension fields
                # (sender_device_keys, org.matrix.msc4147.device_keys) have
                # been removed because they:
                #   - Add ~930 bytes to an otherwise ~400-byte payload,
                #     bloating the Olm ciphertext from ~400B to ~1640B.
                #   - Are not part of the spec and may confuse strict
                #     implementations (Element/matrix-sdk-crypto warns on
                #     unknown fields in to-device events in some builds).
                #   - Contain unsigned device-key material that recipients
                #     should instead fetch via /keys/query for authenticity.
                inner = dumps(
                    {
                        "type": "m.room_key",
                        "content": room_key_content,
                        "sender": self.user_id,
                        "recipient": uid,
                        "recipient_keys": {
                            "ed25519": dev_info.get("ed25519", "")
                        },
                        "keys": {"ed25519": self._e2ee_account.signing_key},
                    }
                )
                ciphertext = olm_session.encrypt(inner)
                built_count += 1

                self.logger.trace(
                    "Matrix E2EE: Olm-encrypted room key for "
                    "%s / %s (ciphertext type=%d, inner_len=%d).",
                    uid,
                    dev_id,
                    ciphertext.get("type", -1),
                    len(inner),
                )

                to_device_msgs[uid][dev_id] = {
                    "algorithm": "m.olm.v1.curve25519-aes-sha2",
                    "ciphertext": {their_ik: ciphertext},
                    "sender_key": self._e2ee_account.identity_key,
                }

        self.logger.debug(
            "Matrix E2EE: key-share summary for room %s: "
            "built=%d skipped_own=%d skipped_no_ik=%d "
            "skipped_no_otk=%d skipped_otk_invalid=%d "
            "skipped_olm_fail=%d",
            room_id,
            built_count,
            skipped_own,
            skipped_no_ik,
            skipped_no_otk,
            skipped_otk_invalid,
            skipped_olm_fail,
        )

        if skipped_no_otk:
            # The recipient owns its key pool; it is only replenished
            # when one of its own clients next comes online.
            self.logger.warning(
                "Matrix E2EE: %d device(s) in %s had no one-time key "
                "available; those device(s) will not be able to decrypt "
                "this message.",
                skipped_no_otk,
                room_id,
            )

        # Only send if at least one device message was built
        if not any(v for v in to_device_msgs.values()):
            self.logger.trace(
                "Matrix E2EE: no to-device messages built for "
                "room %s; nothing to send.",
                room_id,
            )
            return True

        # This share gets its own ID, separate from the room messages,
        # since Conduit and its forks refuse one used on another endpoint.
        # A retry of this share for the same session sends the same ID.
        # Keep it for the log entry below.
        txn_id = self._txn_id(("share", room_id, session.session_id))
        path = "/sendToDevice/m.room.encrypted/{}".format(txn_id)
        postokay, _, _ = self._fetch(
            path,
            payload={"messages": to_device_msgs},
            method="PUT",
        )

        if not postokay:
            self.logger.warning(
                "Matrix E2EE: failed to deliver room key to devices in %s.",
                room_id,
            )
            return False

        self.logger.debug(
            "Matrix E2EE: room key delivered to %d device(s) in %s "
            "(txnId=%s).",
            built_count,
            room_id,
            txn_id,
        )
        return True

    def _e2ee_send_to_room(
        self,
        room_id,
        body,
        title,
        notify_type,
        body_format=None,
        body_passthrough=None,
        txn_key: Any = None,
    ):
        """Encrypt and send one message to *room_id* via MegOLM.

        Shares the MegOLM session key with room members when the
        session is new or has just been rotated.
        ``txn_key`` lets a retry resend the event with the same
        transaction ID.
        Returns ``True`` on success, ``False`` on failure.
        """
        session = self._e2ee_get_megolm(room_id)

        self.logger.trace(
            "Matrix E2EE: using MegOLM session %s counter=%d for %s.",
            session.session_id[:12],
            session._counter,
            room_id,
        )

        # Share the room key unless this exact MegOLM session was already
        # announced. Older stores may contain a legacy boolean flag; treat it
        # as stale so the next send re-shares the key and repairs recipients
        # that never received the original m.room_key.
        shared_flag = "e2ee_key_shared_{}".format(room_id)
        cached_shared = self.store.get(shared_flag)
        if cached_shared != session.session_id:
            self.logger.trace(
                "Matrix E2EE: session key not yet shared "
                "(cached=%r current=%r); sharing now.",
                cached_shared[:12]
                if isinstance(cached_shared, str)
                else cached_shared,
                session.session_id[:12],
            )
            if not self._e2ee_share_room_key(room_id, session):
                return False
            self.store.set(
                shared_flag,
                session.session_id,
                expires=self.default_cache_expiry_sec,
            )
        else:
            self.logger.trace(
                "Matrix E2EE: session key already shared for "
                "session %s; skipping key share.",
                session.session_id[:12],
            )

        # Matrix clients use this fallback when they cannot display HTML.
        plain_body = self._matrix_plain_fallback(
            body, body_format, body_passthrough
        )

        # Build the inner plaintext event
        msg_content = {
            "msgtype": "m.{}".format(self.msgtype),
            "body": "{title}{body}".format(
                title="" if not title else "# {}\r\n".format(title),
                body=plain_body,
            ),
        }

        # HTML and rendered Markdown share a formatted body. Titles
        # always arrive as plain text, so they are escaped.
        if body_format in (NotifyFormat.HTML, NotifyFormat.MARKDOWN):
            title_html = (
                ""
                if not title
                else "<h1>{}</h1>".format(
                    NotifyMatrix.escape_html(title, whitespace=False)
                )
            )

            # Rendered Markdown already starts on its own line. Any other
            # body needs a break so clients that drop headings keep the
            # title separate.
            if title_html and body_format != NotifyFormat.MARKDOWN:
                title_html += "<br/>"

            msg_content.update(
                {
                    "format": "org.matrix.custom.html",
                    "formatted_body": "{}{}".format(
                        title_html,
                        self._matrix_html_body(
                            body, body_format, body_passthrough
                        ),
                    ),
                }
            )

        inner_event = {
            "type": "m.room.message",
            "content": msg_content,
            "room_id": room_id,
        }

        # Encrypt it using a fresh message index
        encrypted = self._e2ee_encrypt(room_id, session, inner_event)
        if encrypted is None:
            # The room never got a key to read it with; logged already
            return False

        session, ciphertext = encrypted

        self.logger.trace(
            "Matrix E2EE: MegOLM ciphertext produced for room %s "
            "(session_id=%s counter_before_encrypt=%d).",
            room_id,
            session.session_id[:12],
            # _advance() already ran; counter is now N+1 after encrypt
            session._counter - 1,
        )

        # This event's own transaction ID; a retry reuses it
        path = "/rooms/{}/send/m.room.encrypted/{}".format(
            NotifyMatrix.quote(room_id), self._txn_id(txn_key)
        )
        encrypted_payload = {
            "algorithm": "m.megolm.v1.aes-sha2",
            "ciphertext": ciphertext,
            "sender_key": self._e2ee_account.identity_key,
            "session_id": session.session_id,
            "device_id": self.device_id or "",
        }

        # A device ID learned after sizing may exceed the fallback.
        # Measure the finished encrypted content before sending it.
        encrypted_bytes = len(
            dumps(encrypted_payload, ensure_ascii=False).encode("utf-8")
        )

        # Prepare budget
        safe_byte_budget = MATRIX_EVENT_BYTE_LIMIT - MATRIX_EVENT_SAFETY_MARGIN
        if encrypted_bytes > safe_byte_budget:
            self.logger.warning(
                "Matrix E2EE: encrypted event for room %s is %d bytes, "
                "over the safe %d-byte budget (device_id is %d "
                "characters); message not sent.",
                room_id,
                encrypted_bytes,
                safe_byte_budget,
                len(self.device_id or ""),
            )
            return False

        postokay, _, _ = self._fetch(
            path, payload=encrypted_payload, method="PUT"
        )

        return postokay

    def _e2ee_send_attachment(
        self, attachment, room_id, session, txn_key: Any = None
    ):
        """Encrypt *attachment* and deliver it to *room_id* via MegOLM.

        Steps:
        1. Read the file into memory and encrypt with AES-256-CTR.
        2. Upload the ciphertext to the media server (content_uri).
        3. Build an ``m.room.message`` inner event whose ``file`` field
           carries the EncryptedFile metadata (key + iv + sha256).
        4. Encrypt the inner event with MegOLM and PUT to the room.

        ``txn_key`` lets a retry resend the event with the same
        transaction ID.

        Returns ``True`` on success, ``False`` on any failure.
        """
        # Read file bytes
        try:
            with open(attachment.path, "rb") as fh:
                file_data = fh.read()
        except OSError as e:
            self.logger.warning(
                "Matrix E2EE: could not read attachment {}.".format(
                    attachment.name or "file"
                )
            )
            self.logger.debug(f"I/O Exception: {e!s}")
            return False

        # Encrypt locally with AES-256-CTR
        ciphertext, file_info = encrypt_attachment(file_data)

        # Upload the ciphertext to the media server.
        # The encrypted bytes are posted directly rather than from a file
        # path, so we call requests.post() directly instead of _fetch().
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/octet-stream",
            "Accept": "application/json",
        }
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"

        try:
            base = self.base_url
        except Exception:
            return False

        media_path = (
            MATRIX_V3_MEDIA_PATH
            if self.version == MatrixVersion.V3
            else MATRIX_V2_MEDIA_PATH
        )
        upload_url = base + media_path + "/upload"

        self.logger.debug(
            "Matrix E2EE: uploading encrypted attachment to %s "
            "(name=%s size=%d iv=%s sha256=%s).",
            upload_url,
            attachment.name or "file",
            len(ciphertext),
            file_info.get("iv", "?"),
            file_info.get("hashes", {}).get("sha256", "?"),
        )

        self.throttle()
        try:
            r = requests.post(
                upload_url,
                data=ciphertext,
                params={"filename": attachment.name or "file"},
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )
        except requests.RequestException as e:
            self.logger.warning(
                "Matrix E2EE: connection error uploading encrypted attachment."
            )
            self.logger.debug(f"Socket Exception: {e!s}")
            return False

        try:
            upload_resp = loads(r.content)
        except Exception:
            upload_resp = {}

        self.logger.debug(
            "Matrix E2EE: upload response HTTP %d body=%r.",
            r.status_code,
            r.content[:200],
        )

        if r.status_code != requests.codes.ok or not upload_resp.get(
            "content_uri"
        ):
            self.logger.warning(
                "Matrix E2EE: media upload failed (HTTP {}).".format(
                    r.status_code
                )
            )
            return False

        file_info["url"] = upload_resp["content_uri"]
        self.logger.debug(
            "Matrix E2EE: attachment content_uri=%s.",
            upload_resp["content_uri"],
        )

        # Build the inner plaintext attachment event
        is_image = IS_IMAGE.match(attachment.mimetype)
        content = {
            "msgtype": "m.image" if is_image else "m.file",
            "body": attachment.name or "file",
            "file": file_info,
            "info": {
                "mimetype": attachment.mimetype,
                "size": len(attachment),
            },
        }
        if not is_image:
            content["filename"] = attachment.name or "file"

        inner_event = {
            "type": "m.room.message",
            "content": content,
            "room_id": room_id,
        }

        # Encrypt it with MegOLM using a fresh message index
        encrypted = self._e2ee_encrypt(room_id, session, inner_event)
        if encrypted is None:
            # The room never got a key to read it with; logged already
            return False

        session, ciphertext_event = encrypted

        # This event's own transaction ID; a retry reuses it
        path = "/rooms/{}/send/m.room.encrypted/{}".format(
            NotifyMatrix.quote(room_id), self._txn_id(txn_key)
        )
        encrypted_payload = {
            "algorithm": "m.megolm.v1.aes-sha2",
            "ciphertext": ciphertext_event,
            "sender_key": self._e2ee_account.identity_key,
            "session_id": session.session_id,
            "device_id": self.device_id or "",
        }
        postokay, _, _ = self._fetch(
            path, payload=encrypted_payload, method="PUT"
        )
        return postokay

    def _dm_room_find_or_create(self, user):
        """Resolve *user* (``@localpart`` or ``@localpart:homeserver``)
        to a Matrix room ID suitable for direct messaging.

        Lookup order:
        1. Persistent-store cache.
        2. ``GET /user/{selfId}/account_data/m.direct`` -- check whether
           an existing DM room already exists for this user.
        3. ``POST /createRoom`` with ``is_direct=true`` and an invite for
           the target user.  The ``m.direct`` account-data entry is then
           updated so other clients also recognise the room as a DM.

        Returns the room ID string on success, or ``None`` on failure.
        """
        result = IS_USER.match(user)
        if not result:
            self.logger.warning("Matrix DM: invalid user identifier %r.", user)
            return None

        home_server = (
            result.group("home_server")
            if result.group("home_server")
            else self.home_server
        )
        user_id = "@{}:{}".format(result.group("user"), home_server)

        cache_key = "dm_room_{}".format(user_id)
        cached = self.store.get(cache_key)
        if cached:
            return cached

        # Fetch existing m.direct mapping from the server
        mdirect = {}
        if self.user_id:
            ok, resp, _ = self._fetch(
                "/user/{}/account_data/m.direct".format(
                    NotifyMatrix.quote(self.user_id)
                ),
                method="GET",
            )
            if ok and isinstance(resp, dict):
                mdirect = resp
                rooms = mdirect.get(user_id, [])
                if rooms:
                    room_id = rooms[0]
                    self.store.set(
                        cache_key,
                        room_id,
                        expires=self.default_cache_expiry_sec,
                    )
                    return room_id

        # No existing DM room -- create one
        dm_payload = {
            "is_direct": True,
            "preset": "trusted_private_chat",
            "invite": [user_id],
        }

        # When E2EE is requested, enable encryption at room-creation time.
        if self.e2ee and self.secure and MATRIX_E2EE_SUPPORT:
            dm_payload["initial_state"] = [
                {
                    "type": "m.room.encryption",
                    "state_key": "",
                    "content": {"algorithm": "m.megolm.v1.aes-sha2"},
                }
            ]

        ok, response, _ = self._fetch("/createRoom", payload=dm_payload)
        if not ok or not isinstance(response, dict):
            self.logger.warning(
                "Matrix DM: failed to create room for %s.", user_id
            )
            return None

        room_id = response.get("room_id")
        if not room_id:
            return None

        self.store.set(
            cache_key,
            room_id,
            expires=self.default_cache_expiry_sec,
        )

        # Pre-seed the room encryption cache.
        if self.e2ee and self.secure and MATRIX_E2EE_SUPPORT:
            self.store.set(
                "e2ee_room_enc_{}".format(room_id),
                True,
                expires=self.default_cache_expiry_sec,
            )

        # Update the m.direct account-data mapping so other clients
        # recognise this room as a DM conversation.
        if self.user_id:
            mdirect[user_id] = [*mdirect.get(user_id, []), room_id]
            self._fetch(
                "/user/{}/account_data/m.direct".format(
                    NotifyMatrix.quote(self.user_id)
                ),
                payload=mdirect,
                method="PUT",
            )

        return room_id

    # ---------------------------------------------------------------
    # Destructor / URL / parse
    # ---------------------------------------------------------------

    def __del__(self):
        """Ensure we relinquish our token."""
        if not self.access_token:
            # Never logged in (or the setup was refused), so there is no
            # token to give back
            return

        if self.mode == MatrixWebhookMode.T2BOT:
            # nothing to do
            return

        if self.store.mode != PersistentStoreMode.MEMORY:
            # We no longer have to log out as we have persistant storage
            # to re-use our credentials with
            return

        if self.access_token == self.password and not self.user:
            return

        # Best-effort cleanup only
        with contextlib.suppress(Exception):
            self._logout()

    @property
    def body_maxlen(self):
        """Return the body character limit for the current message.

        Direct sends use the content-aware value while chunks are prepared.
        Reads outside preparation use the normal encrypted fallback, while
        webhook modes always retain their standard flat limit.
        """
        # Use the temporary content-aware value during message preparation.
        # Context-local state isolates concurrent notification calls.
        effective = _matrix_effective_body_maxlen_var.get()
        if effective is not None:
            return effective

        # Webhook payloads retain their normal flat limit.
        if self.mode != MatrixWebhookMode.DISABLED:
            return self.body_maxlen_default

        # Direct sends use the encrypted fallback only when E2EE is possible.
        e2ee_capable = self.e2ee and self.secure and MATRIX_E2EE_SUPPORT
        return (
            self.body_maxlen_e2ee if e2ee_capable else self.body_maxlen_default
        )

    @property
    def url_identifier(self):
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (
            self.secure_protocol if self.secure else self.protocol,
            self.mode,
            (
                self.host
                if self.mode != MatrixWebhookMode.T2BOT
                else self.access_token
            ),
            self.port if self.port else (443 if self.secure else 80),
            (
                self.webhook_path
                if self.mode == MatrixWebhookMode.HOOKSHOT
                else None
            ),
            self.user if self.mode != MatrixWebhookMode.T2BOT else None,
            self.password if self.mode != MatrixWebhookMode.T2BOT else None,
        )

    @staticmethod
    def runtime_deps():
        """Return runtime dependency package names.

        E2EE support requires the `cryptography` package.
        """
        return ("cryptography",)

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified
        arguments."""

        # Define any URL parameters
        params = {
            "image": "yes" if self.include_image else "no",
            "mode": self.mode,
            "version": self.version,
            "msgtype": self.msgtype,
            "discovery": "yes" if self.discovery else "no",
            "hsreq": "yes" if self.hsreq else "no",
        }

        if self.mode == MatrixWebhookMode.HOOKSHOT:
            params["path"] = self.webhook_path

        if not self.e2ee:
            params["e2ee"] = "no"
        if self.autoverify:
            params["autoverify"] = "yes"

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        auth = ""
        if self.mode != MatrixWebhookMode.T2BOT:
            # Determine Authentication
            if self.user and self.password:
                auth = "{user}:{password}@".format(
                    user=NotifyMatrix.quote(self.user, safe=""),
                    password=self.pprint(
                        self.password,
                        privacy,
                        mode=PrivacyMode.Secret,
                        safe="",
                    ),
                )

            elif self.password:
                # Access token provided on its own
                auth = "{token}@".format(
                    token=self.pprint(self.password, privacy, safe=""),
                )

            elif self.user:
                auth = "{user}@".format(
                    user=NotifyMatrix.quote(self.user, safe=""),
                )

        elif self.user:
            # The display name of the message; the token is our hostname
            auth = "{user}@".format(
                user=NotifyMatrix.quote(self.user, safe=""),
            )

        return "{schema}://{auth}{hostname}{port}/{rooms}?{params}".format(
            schema=(self.secure_protocol if self.secure else self.protocol),
            auth=auth,
            hostname=(
                NotifyMatrix.quote(self.host, safe="")
                if self.mode != MatrixWebhookMode.T2BOT
                else self.pprint(self.access_token, privacy, safe="")
            ),
            port=("" if not self.port else f":{self.port}"),
            # Each room and user is quoted as one path segment, so a name
            # such as team/red is not read back as team and red
            rooms="/".join(
                NotifyMatrix.quote(x, safe="") for x in self.rooms + self.users
            ),
            params=NotifyMatrix.urlencode(params),
        )

    def __len__(self):
        """Returns the number of targets associated with this
        notification."""
        targets = len(self.rooms) + len(self.users)
        return targets if targets > 0 else 1

    @staticmethod
    def parse_url(url):
        """Parses the URL and returns enough arguments that can allow us
        to re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        if not results.get("host"):
            return None

        # Get our rooms
        results["targets"] = NotifyMatrix.split_path(results["fullpath"])

        # Support the 'to' variable so that we can support rooms this
        # way too.  The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyMatrix.parse_list(results["qsd"]["to"])

        # Boolean to include an image or not
        results["include_image"] = parse_bool(
            results["qsd"].get(
                "image",
                NotifyMatrix.template_args["image"]["default"],
            )
        )

        # Boolean to perform a server discovery
        results["discovery"] = parse_bool(
            results["qsd"].get(
                "discovery",
                NotifyMatrix.template_args["discovery"]["default"],
            )
        )

        # Boolean to enforce ':homeserver' on room IDs when missing
        results["hsreq"] = parse_bool(
            results["qsd"].get(
                "hsreq",
                NotifyMatrix.template_args["hsreq"]["default"],
            )
        )

        if "path" in results["qsd"]:
            results["webhook_path"] = NotifyMatrix.unquote(
                results["qsd"]["path"]
            )

        # E2EE flag
        if "e2ee" in results["qsd"]:
            results["e2ee"] = parse_bool(results["qsd"]["e2ee"])

        if "autoverify" in results["qsd"]:
            results["autoverify"] = parse_bool(results["qsd"]["autoverify"])

        # Get our mode; an empty ?mode= counts as not set, so the default
        # mode and t2bot detection below still apply
        results["mode"] = results["qsd"].get("mode") or None

        # t2bot detection... look for just a hostname, and/or just a
        # user/host if we match this; we can go ahead and set the mode
        # (but only if it was otherwise not set)
        if (
            results["mode"] is None
            and not results["password"]
            and not results["targets"]
        ):
            # Default mode to t2bot
            results["mode"] = MatrixWebhookMode.T2BOT

        if (
            results["mode"]
            and results["mode"].lower() == MatrixWebhookMode.T2BOT
        ):
            # unquote our hostname and pass it in as the password/token
            results["password"] = NotifyMatrix.unquote(results["host"])

            # t2bot has no host of our own; reporting one would read the
            # webhook token twice
            results["host"] = None

        # Support the message type keyword
        if "msgtype" in results["qsd"] and len(results["qsd"]["msgtype"]):
            results["msgtype"] = NotifyMatrix.unquote(
                results["qsd"]["msgtype"]
            )

        # Support the use of the token= keyword
        if "token" in results["qsd"] and len(results["qsd"]["token"]):
            results["password"] = NotifyMatrix.unquote(results["qsd"]["token"])

        elif not results["password"] and results["user"]:
            # swap
            results["password"] = results["user"]
            results["user"] = None

        # Support the use of the version= or v= keyword
        if "version" in results["qsd"] and len(results["qsd"]["version"]):
            results["version"] = NotifyMatrix.unquote(
                results["qsd"]["version"]
            )

        elif "v" in results["qsd"] and len(results["qsd"]["v"]):
            results["version"] = NotifyMatrix.unquote(results["qsd"]["v"])

        return results

    @staticmethod
    def parse_native_url(url):
        """
        Support https://webhooks.t2bot.io/api/v1/matrix/hook/WEBHOOK_TOKEN/
        """

        result = re.match(
            r"^https?://webhooks\.t2bot\.io/api/v[0-9]+/matrix/hook/"
            r"(?P<webhook_token>[A-Z0-9_-]+)/?"
            r"(?P<params>\?.+)?$",
            url,
            re.I,
        )

        if result:
            mode = f"mode={MatrixWebhookMode.T2BOT}"

            return NotifyMatrix.parse_url(
                "{schema}://{webhook_token}/{params}".format(
                    schema=NotifyMatrix.secure_protocol,
                    webhook_token=result.group("webhook_token"),
                    params=(
                        f"?{mode}"
                        if not result.group("params")
                        else "{}&{}".format(result.group("params"), mode)
                    ),
                )
            )

        return None

    def server_discovery(self):
        """
        Home Server Discovery as documented here:
           https://spec.matrix.org/v1.11/client-server-api/#well-known-uri
        """

        if not (self.discovery and self.secure):
            # Nothing further to do with insecure server setups
            return ""

        # Get our content from cache
        base_url, identity_url = (
            self.store.get(self.discovery_base_key),
            self.store.get(self.discovery_identity_key),
        )

        if not (base_url is None and identity_url is None):
            # We can use our cached value and return early
            return base_url

        # the Matrix ID at the first colon.
        verify_url = (
            "{schema}://{hostname}{port}/.well-known/matrix/client".format(
                schema="https" if self.secure else "http",
                hostname=self.host,
                port=("" if not self.port else f":{self.port}"),
            )
        )

        _, response, status_code = self._fetch(
            None,
            method="GET",
            url_override=verify_url,
            max_response_bytes=self.max_response_bytes,
            # A probe; our token does not belong here
            auth=False,
        )

        # Output may look as follows:
        # {
        #     "m.homeserver": {
        #         "base_url": "https://matrix.example.com"
        #     },
        #     "m.identity_server": {
        #         "base_url": "https://nuxref.com"
        #     }
        # }

        if status_code == requests.codes.not_found:
            # This is an acceptable response; we're done
            self.logger.debug(
                "Matrix Well-Known Base URI not found at %s",
                verify_url,
            )

            # Set our keys out for fast recall later on
            self.store.set(
                self.discovery_base_key,
                "",
                expires=self.discovery_cache_length_sec,
            )
            self.store.set(
                self.discovery_identity_key,
                "",
                expires=self.discovery_cache_length_sec,
            )
            return ""

        elif status_code != requests.codes.ok:
            # We're done early as we couldn't load the results
            msg = "Matrix Well-Known Base URI Discovery Failed"
            self.logger.warning(
                "%s - %s returned error code: %d",
                msg,
                verify_url,
                status_code,
            )
            raise MatrixDiscoveryException(msg, error_code=status_code)

        if not response:
            # This is an acceptable response; we simply do nothing
            self.logger.debug(
                "Matrix Well-Known Base URI not defined %s", verify_url
            )

            # Set our keys out for fast recall later on
            self.store.set(
                self.discovery_base_key,
                "",
                expires=self.discovery_cache_length_sec,
            )
            self.store.set(
                self.discovery_identity_key,
                "",
                expires=self.discovery_cache_length_sec,
            )
            return ""

        #
        # Parse our m.homeserver information
        #
        try:
            base_url = response["m.homeserver"]["base_url"].rstrip("/")
            # Discovery chooses where the access token is sent. Accept only
            # an HTTPS address without embedded credentials.
            results = is_secure_http_url(base_url) and "?" not in base_url

        except (AttributeError, TypeError, KeyError):
            # AttributeError: result wasn't a string (rstrip failed)
            # TypeError     : response wasn't a dictionary
            # KeyError      : response not to standards
            results = None

        if not results:
            msg = "Matrix Well-Known Base URI Discovery Failed"
            self.logger.warning(
                "%s - m.homeserver payload is missing or invalid: %.200s",
                msg,
                response,
            )
            raise MatrixDiscoveryException(msg)

        #
        # Our .well-known extraction was successful; now we need to
        # verify that the version information resolves.
        #
        verify_url = f"{base_url}/_matrix/client/versions"
        # Post our content
        _, _, status_code = self._fetch(
            None,
            method="GET",
            url_override=verify_url,
            max_response_bytes=self.max_response_bytes,
            # A probe; our token does not belong here
            auth=False,
        )
        if status_code != requests.codes.ok:
            # We're done early as we couldn't load the results
            msg = "Matrix Well-Known Base URI Discovery Verification Failed"
            self.logger.warning(
                "%s - %s returned error code: %d",
                msg,
                verify_url,
                status_code,
            )
            raise MatrixDiscoveryException(msg, error_code=status_code)

        #
        # Phase 2: Handle m.identity_server IF defined
        #
        if "m.identity_server" in response:
            try:
                identity_url = response["m.identity_server"][
                    "base_url"
                ].rstrip("/")
                # Checked the same way as the homeserver address above.
                results = (
                    is_secure_http_url(identity_url)
                    and "?" not in identity_url
                )

            except (AttributeError, TypeError, KeyError):
                # AttributeError: result wasn't a string (rstrip failed)
                # TypeError     : response wasn't a dictionary
                # KeyError      : response not to standards
                results = None

            if not results:
                msg = "Matrix Well-Known Identity URI Discovery Failed"
                self.logger.warning(
                    "%s - m.identity_server payload is missing or"
                    " invalid: %.200s",
                    msg,
                    response,
                )
                raise MatrixDiscoveryException(msg)

            #
            #  Verify identity server found
            #
            verify_url = f"{identity_url}/_matrix/identity/v2"

            # Post our content
            _postokay, _, status_code = self._fetch(
                None,
                method="GET",
                url_override=verify_url,
                max_response_bytes=self.max_response_bytes,
                # A probe; our token does not belong here
                auth=False,
            )
            if status_code != requests.codes.ok:
                # We're done early as we couldn't load the results
                msg = "Matrix Well-Known Identity URI Discovery Failed"
                self.logger.warning(
                    "%s - %s returned error code: %d",
                    msg,
                    verify_url,
                    status_code,
                )
                raise MatrixDiscoveryException(msg, error_code=status_code)

            # Update our cache
            self.store.set(
                self.discovery_identity_key,
                identity_url,
                # Add 2 seconds to prevent this key from expiring before
                # base
                expires=self.discovery_cache_length_sec + 2,
            )
        else:
            # No identity server
            self.store.set(
                self.discovery_identity_key,
                "",
                # Add 2 seconds to prevent this key from expiring before
                # base
                expires=self.discovery_cache_length_sec + 2,
            )

        # Update our cache
        self.store.set(
            self.discovery_base_key,
            base_url,
            expires=self.discovery_cache_length_sec,
        )

        return base_url

    @property
    def base_url(self):
        """Returns the base_url if known."""
        try:
            base_url = self.server_discovery()
            if base_url:
                # We can use our cached value and return early
                return base_url

        except MatrixDiscoveryException:
            self.store.clear(
                self.discovery_base_key, self.discovery_identity_key
            )
            raise

        # If we get hear, we need to build our URL dynamically based on
        # what was provided to us during the plugins initialization
        return "{schema}://{hostname}{port}".format(
            schema="https" if self.secure else "http",
            hostname=self.host,
            port=("" if not self.port else f":{self.port}"),
        )

    @property
    def identity_url(self):
        """Returns the identity_url if known."""
        base_url = self.base_url
        identity_url = self.store.get(self.discovery_identity_key)
        return identity_url if identity_url else base_url
