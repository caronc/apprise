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

# Create an account https://voip.ms/ if you don't already have one
#
# Enable API and set an API password here:
#   - https://voip.ms/m/api.php
#
# Read more about VoIP.ms API here:
#   - https://voip.ms/m/apidocs.php

import contextlib
from json import loads

import requests

from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import is_email, is_phone_no, parse_phone_no
from .base import NotifyBase


class NotifyVoipms(NotifyBase):
    """A wrapper for VoIPms Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "VoIPms"

    # The services URL
    service_url = "https://voip.ms"

    # The default protocol
    secure_protocol = "voipms"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/voipms/"

    # VoIPms uses the http protocol with JSON requests
    notify_url = "https://voip.ms/api/v1/rest.php"

    # The maximum length of the body
    body_maxlen = 160

    # The supported country code by VoIP.ms
    voip_ms_country_code = "1"

    # A title can not be used for SMS Messages.  Setting this to zero will
    # cause any title (if defined) to get placed into the message body.
    title_maxlen = 0

    # Define object templates
    templates = ("{schema}://{password}:{email}/{from_phone}/{targets}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "email": {
                "name": _("User Email"),
                "type": "email",
                "required": True,
            },
            "password": {
                "name": _("Password"),
                "type": "string",
                "private": True,
                "required": True,
            },
            "from_phone": {
                "name": _("From Phone No"),
                "type": "string",
                "required": True,
                "regex": (r"^\+?[0-9\s)(+-]+$", "i"),
                "map_to": "source",
            },
            "target_phone": {
                "name": _("Target Phone No"),
                "type": "string",
                "prefix": "+",
                "regex": (r"^[0-9\s)(+-]+$", "i"),
                "map_to": "targets",
            },
            "targets": {
                "name": _("Target Phone Numbers"),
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
            "from": {
                "alias_of": "from_phone",
            },
        },
    )

    def __init__(self, email, source=None, targets=None, **kwargs):
        """Initialize VoIPms Object."""
        super().__init__(**kwargs)

        # Validate our params here.
        if self.password is None:
            msg = "Password has to be specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # User is the email associated with the account
        result = is_email(email)
        if not result:
            msg = f"An invalid VoIPms user email: ({email}) was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)
        self.email = result["full_email"]

        # Validate our source Phone #
        result = is_phone_no(source)
        if not result:
            msg = f"An invalid VoIPms source phone # ({source}) was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Source Phone # only supports +1 country code
        # Allow 7 digit phones (presume they're local with +1 country code)
        if (
            result["country"]
            and result["country"] != self.voip_ms_country_code
        ):
            msg = (
                "VoIPms only supports +1 country code "
                f"({source}) was specified."
            )
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # Store our source phone number (without country code)
        self.source = result["area"] + result["line"]

        # Parse our targets
        self.targets = []

        # Keep refused phone numbers so url() can write them back
        self.invalid_targets = []

        for target in parse_phone_no(targets):
            # Validate targets and drop bad ones:
            result = is_phone_no(target)

            # Keep valid North American phone numbers only.
            if not result or (
                result["country"]
                and result["country"] != self.voip_ms_country_code
            ):
                self.logger.warning(
                    f"Ignoring invalid phone # ({target}) specified.",
                )
                self.invalid_targets.append(target)
                continue

            # store valid phone number
            self.targets.append(result["area"] + result["line"])

        # Fall back to ourselves only when no phone numbers were given.
        # If every number given was refused, there is nobody to notify
        if not self.targets and not self.invalid_targets:
            # Send a message to ourselves
            self.targets.append(self.source)

        return

    def send(self, body, title="", notify_type=NotifyType.INFO, **kwargs):
        """Perform VoIPms Notification."""

        if len(self.targets) == 0:
            # There were no services to notify
            self.logger.warning("There were no VoIPms targets to notify.")
            return False

        # error tracking (used for function return)
        has_error = False

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Content-Type": "application/x-www-form-urlencoded",
        }

        # Prepare our payload
        payload = {
            "api_username": self.email,
            "api_password": self.password,
            "did": self.source,
            "message": body,
            "method": "sendSMS",
            # Gets filled in the loop below
            "dst": None,
        }

        # Create a copy of the targets list
        targets = list(self.targets)

        while len(targets):
            # Get our target to notify
            target = targets.pop(0)

            # Skip a target that already accepted this message so
            # a retry does not deliver it twice.
            if self.is_delivered(target):
                continue

            # Add target Phone #
            payload["dst"] = target

            # Some Debug Logging
            self.logger.debug(
                "VoIPms GET URL:"
                f" {self.notify_url} (cert_verify={self.verify_certificate})"
            )
            self.logger.debug(f"VoIPms Payload: {payload}")

            # Always call throttle before any remote server i/o is made
            self.throttle()

            response = {"status": "unknown", "message": ""}

            try:
                r = requests.get(
                    self.notify_url,
                    params=payload,
                    headers=headers,
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )

                with contextlib.suppress(
                    AttributeError, RecursionError, TypeError, ValueError
                ):
                    # Load our JSON object if valid
                    # ValueError = r.content is Unparsable
                    # TypeError = r.content is None
                    # AttributeError = r is None
                    # RecursionError = r.content is nested too deeply
                    response = loads(r.content)

                if r.status_code != requests.codes.ok:
                    # We had a problem
                    status_str = NotifyVoipms.http_response_code_lookup(
                        r.status_code
                    )

                    self.logger.warning(
                        "Failed to send VoIPms SMS notification to {}: "
                        "{}{}error={}.".format(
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

                # VoIPms sends 200 OK even if there is an error
                # check if status in response and if it is not success

                if response is not None and response["status"] != "success":
                    self.logger.warning(
                        "Failed to send VoIPms SMS notification to {}: "
                        "status: {}, message: {}".format(
                            target, response["status"], response["message"]
                        )
                    )

                    # Mark our failure
                    has_error = True
                    continue
                else:
                    self.logger.info(
                        f"Sent VoIPms SMS notification to {target}"
                    )

            except requests.RequestException as e:
                self.logger.warning(
                    f"A Connection error occurred sending VoIPms:{target} "
                    "SMS notification."
                )
                self.logger.debug(f"Socket Exception: {e!s}")

                # Mark our failure
                has_error = True
                continue

            # Delivered; a retry can safely skip this target.
            self.mark_delivered(target)

        return not has_error

    @property
    def url_identifier(self):
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (
            self.secure_protocol,
            self.email,
            self.password,
            self.source,
        )

    def url(self, privacy=False, *args, **kwargs):
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        schemaStr = (
            "{schema}://{password}:{email}/{from_phone}/{targets}/?{params}"
        )
        return schemaStr.format(
            schema=self.secure_protocol,
            email=self.email,
            password=self.pprint(self.password, privacy, safe=""),
            from_phone=self.voip_ms_country_code
            + self.pprint(self.source, privacy, safe=""),
            # Refused phone numbers are written back as they were given,
            # after the valid ones, so loading this URL again still has
            # nobody to notify
            targets="/".join(
                [
                    self.voip_ms_country_code + NotifyVoipms.quote(x, safe="")
                    for x in self.targets
                ]
                + [
                    NotifyVoipms.quote(x, safe="")
                    for x in self.invalid_targets
                ]
            ),
            params=NotifyVoipms.urlencode(params),
        )

    def __len__(self):
        """Returns the number of targets associated with this notification."""
        targets = len(self.targets)
        return targets if targets > 0 else 1

    @staticmethod
    def parse_url(url):
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""

        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        results["targets"] = NotifyVoipms.split_path(results["fullpath"])

        if "from" in results["qsd"] and len(results["qsd"]["from"]):
            results["source"] = NotifyVoipms.unquote(results["qsd"]["from"])

        elif results["targets"]:
            # The from phone no is the first entry in the list otherwise
            results["source"] = results["targets"].pop(0)

        # Swap user for pass since our input is: password:email
        #   where email is user@hostname (or user@domain)
        user = results["password"]
        password = results["user"]
        results["password"] = password
        results["user"] = user

        results["email"] = "{}@{}".format(
            NotifyVoipms.unquote(user),
            NotifyVoipms.unquote(results["host"]),
        )

        if "to" in results["qsd"] and len(results["qsd"]["to"]):
            results["targets"] += NotifyVoipms.parse_phone_no(
                results["qsd"]["to"]
            )

        return results
