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

# Teltonika routers and gateways with a SIM card (RUT, RUTX, RUTM, RUTC,
# TRB and others) can send SMS messages themselves through the RutOS web
# API, so no SMS provider is needed.
#
#  - The API is part of RutOS 7.6 and newer.
#  - Sign in with any router user allowed to send messages (such as admin).
#  - Use teltonikas:// when the router's web page is reached over HTTPS.
#    Add ?verify=no if the router still uses its own self-signed
#    certificate.
#
#  Syntax:
#    teltonikas://{user}:{password}@{host}/{phone}
#    teltonikas://{user}:{password}@{host}:{port}/{phone1}/{phone2}
#    teltonikas://{user}:{password}@{host}/{phone}?modem=2-1
#
# Resources:
# - https://developers.teltonika-networks.com/

from __future__ import annotations

from json import dumps, loads
from typing import Any, Optional

import requests

from ..common import NotifyType, PersistentStoreMode
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import is_phone_no, parse_phone_no, validate_regex
from .base import NotifyBase

# Extend HTTP Error Messages
TELTONIKA_HTTP_ERROR_MAP = {
    401: "Unauthorized - Invalid username and/or password.",
    403: "Forbidden - The user is not allowed to send messages.",
    422: "The router could not send the message.",
}


class NotifyTeltonika(NotifyBase):
    """A wrapper for Teltonika SMS Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Teltonika"

    # The services URL
    service_url = "https://teltonika-networks.com/"

    # The default protocol
    protocol = "teltonika"

    # The default secure protocol
    secure_protocol = "teltonikas"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/teltonika/"

    # The router joins a long message into up to 3 SMS parts on every
    # firmware with this API (newer firmware allows up to 8)
    body_maxlen = 459

    # SMS messages have no title.  Setting this to zero will cause
    # any title (if defined) to get placed into the message body.
    title_maxlen = 0

    # The router has no published limit; give its modem a short pause
    # between messages
    request_rate_per_sec = 0.5

    # Keep our login token and modem between runs when a storage path
    # is available
    storage_mode = PersistentStoreMode.AUTO

    # Login token lifetime when one is not returned (5 minutes)
    token_expiry = 300

    # Renew our login token this many seconds before it expires
    token_expiry_edge = 10

    # The longest we keep a login token (1 day)
    token_expiry_max = 86400

    # How long a modem we looked up is remembered (1 day)
    modem_expiry = 86400

    # Define object templates
    templates = (
        "{schema}://{user}:{password}@{host}/{targets}",
        "{schema}://{user}:{password}@{host}:{port}/{targets}",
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
                "required": True,
            },
            "password": {
                "name": _("Password"),
                "type": "string",
                "private": True,
                "required": True,
            },
            "target_phone": {
                "name": _("Target Phone No"),
                "type": "string",
                "prefix": "+",
                "regex": (r"^[0-9\s)(+-]+$", "i"),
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
            "to": {
                "alias_of": "targets",
            },
            "modem": {
                "name": _("Modem"),
                "type": "string",
                "regex": (r"^[0-9][0-9.-]{0,31}$", "i"),
            },
        },
    )

    def __init__(
        self,
        targets: Optional[Any] = None,
        modem: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize Teltonika Object."""
        super().__init__(**kwargs)

        # The router always asks for both a username and a password
        if not (self.user and self.password):
            msg = "A Teltonika username and password must be specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The modem the messages are sent from; when none is given, the
        # router's primary modem is looked up the first time we send
        self.modem = None
        if modem:
            self.modem = validate_regex(
                modem, *self.template_args["modem"]["regex"]
            )
            if not self.modem:
                msg = f"An invalid Teltonika modem ({modem}) was specified."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        # Parse our targets
        self.targets = []

        # Phone numbers that are not valid, kept so url() writes them back
        self.invalid_targets = []

        for target in parse_phone_no(targets, prefix=True):
            # Validate targets and drop bad ones
            result = is_phone_no(target)
            if result:
                # The router wants the full international number
                self.targets.append(f"+{result['full']}")
                continue

            self.logger.warning(
                "Dropped invalid phone # (%s) specified.", target
            )
            self.invalid_targets.append(target)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        **kwargs: Any,
    ) -> bool:
        """Perform Teltonika Notification."""

        if not self.targets:
            # There were no services to notify
            self.logger.warning("There were no Teltonika targets to notify.")
            return False

        # Use our cached login token, or sign in again
        token = self.store.get("session_token") or self.login()
        if not token:
            return False

        # Use the modem we were given, or the router's primary one
        modem = self.modem or self.store.get("modem") or self.find_modem(token)
        if not modem:
            return False

        # error tracking (used for function return)
        has_error = False

        for target in self.targets:
            # Skip a target that already accepted this message so a
            # retry does not deliver it twice.
            if self.is_delivered(target):
                continue

            # Prepare our payload
            payload = {
                "data": {
                    "number": target,
                    "message": body,
                    "modem": modem,
                },
            }

            status, _ = self._fetch(
                "/messages/actions/send",
                payload,
                token=token,
                name=f"SMS to {target}",
            )
            if not status:
                # Mark our failure
                has_error = True

                # A refused login token is dropped by _fetch(); every
                # other target would be refused too, so stop here and
                # let a retry sign in again
                if not self.store.get("session_token"):
                    break

                continue

            self.logger.info("Sent Teltonika SMS to %s.", target)

            # Delivered; a retry can safely skip this target.
            self.mark_delivered(target)

        return not has_error

    def login(self) -> Optional[str]:
        """Sign in to the router and return a login token."""

        # Reset our cached login token
        self.store.clear("session_token")

        # Prepare our payload
        payload = {
            "username": self.user,
            "password": self.password,
        }

        status, response = self._fetch(
            "/login", payload, name="login", throttle=False, secret=True
        )

        # Our token and its lifetime are found in the response's data
        data = response.get("data") if status else None
        if not isinstance(data, dict):
            data = {}

        # Go ahead and store our token if it's available
        token = data.get("token")
        if not token:
            self.logger.warning(
                "Teltonika did not return a login token%s.",
                (
                    "; turn off two-factor sign-in for this user"
                    if data.get("2fa_login")
                    else ""
                ),
            )
            return None

        try:
            # How long the router says our token lasts
            expires = int(data.get("expires"))

        except (TypeError, ValueError, OverflowError):
            # expires was missing or not a number
            expires = self.token_expiry

        # Renew a little early so a send never uses a stale token, and
        # never keep it longer than a day whatever the router says
        self.store.set(
            "session_token",
            token,
            expires=min(
                max(expires - self.token_expiry_edge, self.token_expiry_edge),
                self.token_expiry_max,
            ),
        )

        # We're authenticated
        return token

    def find_modem(self, token: str) -> Optional[str]:
        """Look up the router's primary modem."""

        status, response = self._fetch(
            "/modems/status",
            token=token,
            name="modem lookup",
            throttle=False,
        )

        # The router lists its modems in the response's data
        data = response.get("data") if status else None

        # Only keep the modems the router described properly
        modems = [
            entry
            for entry in (data if isinstance(data, list) else [])
            if isinstance(entry, dict) and entry.get("id")
        ]

        # Prefer the modem the router marks as primary
        modem = next(
            (str(m["id"]) for m in modems if m.get("primary")),
            str(modems[0]["id"]) if modems else None,
        )
        if not modem:
            self.logger.warning(
                "Teltonika could not find a modem to send from; "
                "set one with ?modem=."
            )
            return None

        self.logger.debug("Teltonika is sending from modem %s.", modem)

        # The modem rarely changes, so remember it
        self.store.set("modem", modem, expires=self.modem_expiry)
        return modem

    def _fetch(
        self,
        path: str,
        payload: Optional[dict[str, Any]] = None,
        token: Optional[str] = None,
        name: str = "notification",
        throttle: bool = True,
        secret: bool = False,
    ) -> tuple[bool, dict[str, Any]]:
        """Shared helper for every call made to the router's API.

        - A payload is sent as a POST; without one a GET is made.
        - Returns the success flag and the response's JSON content.
        """

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
        }

        if payload is not None:
            headers["Content-Type"] = "application/json"

        if token:
            headers["Authorization"] = f"Bearer {token}"

        # Prepare our URL
        url = "{schema}://{host}{port}/api{path}".format(
            schema="https" if self.secure else "http",
            host=self.host,
            port=f":{self.port}" if self.port else "",
            path=path,
        )

        self.logger.debug(
            "Teltonika %s URL: %s (cert_verify=%r)",
            "POST" if payload is not None else "GET",
            url,
            self.verify_certificate,
        )

        if payload is not None and not secret:
            # Our login payload holds the password, so it is never shown
            self.logger.debug("Teltonika Payload: %s", payload)

        if throttle:
            # Login and modem calls skip this; messages are rate limited
            self.throttle()

        # A payload is posted; otherwise we are only reading
        method = requests.post if payload is not None else requests.get

        try:
            r = method(
                url,
                data=dumps(payload) if payload is not None else None,
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            try:
                content = loads(r.content)

            except (AttributeError, TypeError, ValueError):
                # The response was not JSON; rely on the status code
                content = {}

            if not isinstance(content, dict):
                content = {}

            if (
                r.status_code != requests.codes.ok
                or content.get("success") is not True
            ):
                # An expired or revoked token is fetched again next time
                if r.status_code == requests.codes.unauthorized:
                    self.store.clear("session_token")

                # Prefer the router's own explanation when it gave one
                errors = content.get("errors")
                status_str = (
                    errors[0].get("error")
                    if isinstance(errors, list)
                    and errors
                    and isinstance(errors[0], dict)
                    else None
                ) or NotifyTeltonika.http_response_code_lookup(
                    r.status_code, TELTONIKA_HTTP_ERROR_MAP
                )

                self.logger.warning(
                    "Failed to send Teltonika %s: %s%serror=%s.",
                    name,
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )

                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )
                return (False, content)

            # We were successful
            return (True, content)

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending Teltonika %s.", name
            )
            self.logger.debug("Socket Exception: %s", str(e))

        return (False, {})

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""
        # Always return at least 1 so the framework counts this instance
        return len(self.targets) if self.targets else 1

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (
            self.secure_protocol if self.secure else self.protocol,
            self.user,
            self.password,
            self.host,
            self.port,
        )

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Our URL parameters
        params = {}

        if self.modem:
            params["modem"] = self.modem

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        return "{schema}://{auth}{hostname}{port}/{targets}?{params}".format(
            schema=self.secure_protocol if self.secure else self.protocol,
            auth=self.url_auth(privacy),
            # never encode hostname since we're expecting it to be a valid one
            hostname=self.host,
            port="" if not self.port else f":{self.port}",
            # Refused phone numbers are written back after the valid ones
            targets="/".join(
                NotifyTeltonika.quote(x, safe="+")
                for x in self.targets + self.invalid_targets
            ),
            params=NotifyTeltonika.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Get our entries; split_path() looks after unquoting content for us
        # by default
        results["targets"] = NotifyTeltonika.split_path(results["fullpath"])

        # Support the 'to' variable so that we can support targets this way
        # too.  The 'to' makes it easier to use yaml configuration
        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyTeltonika.parse_phone_no(
                results["qsd"]["to"]
            )

        # The modem to send from
        if "modem" in results["qsd"] and len(results["qsd"]["modem"]):
            results["modem"] = NotifyTeltonika.unquote(results["qsd"]["modem"])

        return results
