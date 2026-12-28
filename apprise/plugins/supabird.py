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

# SupaBird is a social media scheduler (https://supabird.io).  By default a
# notification is saved as a draft, where it waits for you to review it.
# Nothing is published.
#
# To get your API key:
#  1. Sign in at https://x.supabird.io (a paid app with a free trial; no
#     free plan).
#  2. Open Profile -> API & Apps and create a key.  It is shown only once.
#
# Your Apprise URL is:
#     supabird://{apikey}
#     supabird://{apikey}/{social_set}
#     supabird://{apikey}/{social_set1}/{social_set2}
#
# Add ?schedule=next_slot to put each notification into the next free posting
# slot instead.  It is then published automatically at that time.  There is
# no option to publish immediately.
#
# API reference: https://api.supabird.io/v1/docs

from __future__ import annotations

from contextlib import suppress
from json import dumps
from typing import Any, Optional, Union

import requests

from ..attachment.base import AttachBase
from ..common import NotifyType
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.json import requests_json_payload
from ..utils.parse import parse_list, validate_regex
from .base import NotifyBase


class SupaBirdSchedule:
    """Defines what happens to a notification sent to SupaBird."""

    # Save it as a draft (nothing is published)
    OFF = "off"

    # Schedule it into the next free posting slot
    NEXT_SLOT = "next_slot"


# Define our SupaBird schedules
SUPABIRD_SCHEDULES = (
    SupaBirdSchedule.OFF,
    SupaBirdSchedule.NEXT_SLOT,
)

# The networks SupaBird names in its answers.  This only decides which names
# are repeated in a warning; any network can be used in the URL.
SUPABIRD_NETWORKS = (
    "x",
    "linkedin",
    "threads",
    "bluesky",
    "instagram",
    "tiktok",
    "facebook",
)

# What the error codes SupaBird answers with mean
# Based on: https://api.supabird.io/v1/docs/errors-and-limits
SUPABIRD_ERROR_MAP = {
    "invalid_api_key": "The API key is wrong or was revoked.",
    "plan_required": "The SupaBird API needs a paid or trial account.",
    "social_set_required": (
        "This account has several social sets; name one in the URL, such as "
        "supabird://apikey/SetName."
    ),
    "social_set_not_found": "No social set has the name in the URL.",
    "social_set_ambiguous": "Several social sets match the name in the URL.",
    "social_set_paused": "The social set is paused; check its billing.",
    "no_free_slot": "There is no free posting slot in the next 8 days.",
    "media_not_supported": "X can not take these attachments.",
    "media_too_many": "There are too many attachments for one post.",
    "rate_limited": "The rate limit was reached; try again later.",
}

# The ids SupaBird hands out are placed into the address of a later request,
# so anything that could change that address is refused
SUPABIRD_ID_RE = (r"^[a-z0-9_-]{1,128}$", "i")


class NotifySupaBird(NotifyBase):
    """A wrapper for SupaBird Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "SupaBird"

    # The services URL
    service_url = "https://supabird.io/"

    # The default secure protocol
    secure_protocol = "supabird"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/supabird/"

    # SupaBird REST API
    api_url = "https://api.supabird.io/v1"

    # SupaBird tells us where to upload files to; it must start with this
    upload_url_prefix = "https://api.supabird.io/"

    # Images and videos can be attached
    attachment_support = True

    # The longest text SupaBird accepts
    body_maxlen = 25000

    # There is no title field; any title is placed into the body
    title_maxlen = 0

    # SupaBird answers a request itself for up to about 20 seconds before
    # it hands back a job (202), so wait longer than that
    socket_read_timeout = 30.0

    # SupaBird allows 20 writes a minute per API key (one every 3 seconds)
    request_rate_per_sec = 3.0

    # The longest we will wait out a 429 before giving up
    retry_after_max = 30.0

    # Slow requests and uploads have to be checked on; how often to do so,
    # and how many times.  This is kept short enough to normally finish before
    # Apprise stops waiting for the service (60 seconds by default).
    poll_interval = 2.0
    poll_attempts = 15

    # Define object templates
    templates = (
        "{schema}://{apikey}",
        "{schema}://{apikey}/{targets}",
    )

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "apikey": {
                "name": _("API Key"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[a-z0-9_-]{16,128}$", "i"),
            },
            "social_set": {
                "name": _("Social Set"),
                "type": "string",
                "map_to": "targets",
            },
            "targets": {
                "name": _("Social Sets"),
                "type": "list:string",
                "group": ["social_set"],
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "key": {
                "alias_of": "apikey",
            },
            "apikey": {
                "alias_of": "apikey",
            },
            "set": {
                "alias_of": "targets",
            },
            "to": {
                "alias_of": "targets",
            },
            "networks": {
                "name": _("Networks"),
                "type": "list:string",
            },
            "schedule": {
                "name": _("Schedule"),
                "type": "choice:string",
                "values": SUPABIRD_SCHEDULES,
                "default": SupaBirdSchedule.OFF,
            },
        },
    )

    def __init__(
        self,
        apikey: str,
        targets: Optional[Union[str, list[str]]] = None,
        networks: Optional[Union[str, list[str]]] = None,
        schedule: Optional[Union[str, bool]] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize SupaBird Object."""
        super().__init__(**kwargs)

        self.apikey = validate_regex(
            apikey, *self.template_tokens["apikey"]["regex"]
        )
        if not self.apikey:
            # The value is left out so a mistyped key is not logged
            msg = "An invalid SupaBird API Key was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # A social set is named by its name, id or one of its handles.  Text
        # is split up, but a list already holds one name per entry.  Those are
        # kept whole since a name may hold a space, comma or slash.
        self.targets = (
            parse_list(targets, allow_whitespace=False, sort=False)
            if isinstance(targets, str)
            else [t.strip() for t in targets or [] if t.strip()]
        )

        # Post only once to a social set that was named more than once
        self.targets = list(dict.fromkeys(self.targets))

        # Networks the post goes to; SupaBird uses X when none are given
        self.networks = list(
            dict.fromkeys(n.lower() for n in parse_list(networks, sort=False))
        )

        # Scheduling is opt-in.  An unrecognized value is rejected rather than
        # guessed at, since guessing wrong publishes a post.
        if schedule is None or schedule is False:
            # YAML reads a bare "off" as False
            schedule = SupaBirdSchedule.OFF

        self.schedule = str(schedule).strip().lower()
        if self.schedule not in SUPABIRD_SCHEDULES:
            msg = "An invalid SupaBird schedule was specified: {}".format(
                schedule
            )
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        attach: Optional[list[AttachBase]] = None,
        **kwargs: Any,
    ) -> bool:
        """Perform SupaBird Notification."""

        # Track our failures
        has_error = False

        # SupaBird picks the social set itself when none are named
        for target in self.targets or [None]:
            # Skip a social set that already has this message
            if self.is_delivered(target):
                continue

            if not self.send_post(body, target, attach):
                # Mark our failure and move onto the next social set
                has_error = True
                continue

            # A retry can safely skip this social set
            self.mark_delivered(target)

        return not has_error

    def send_post(
        self,
        body: str,
        target: Optional[str],
        attach: Optional[list[AttachBase]] = None,
    ) -> bool:
        """Saves a draft, or schedules a post, for one social set."""

        # An earlier attempt may have left SupaBird still working on this
        # post.  Sending it again would post it twice, so follow it instead.
        job_key = ("job", target)
        job_id = self.recall(job_key)
        if job_id:
            return self.wait_for_job(job_id, job_key)

        # Prepare our payload
        payload: dict[str, Any] = {"text": body}

        if target:
            payload["social_set"] = target

        if self.networks:
            payload["networks"] = self.networks

        if self.schedule == SupaBirdSchedule.NEXT_SLOT:
            url = "{}/posts".format(self.api_url)
            payload["next_slot"] = True

        else:
            url = "{}/drafts".format(self.api_url)

        if attach and self.attachment_support:
            # An upload can only be used by one post, so each social set
            # needs its own
            media_id = self.upload(attach)
            if not media_id:
                return False

            payload["media_ids"] = [media_id]

        self.logger.debug("SupaBird Payload: %r", payload)

        status_code, content = self.api_write(url, payload)
        if status_code is None:
            # The reason was already logged
            return False

        if status_code != requests.codes.accepted:
            # We were successful
            self.log_success(content)
            return True

        # A slow request is answered with a job to follow
        job_id = validate_regex(content.get("job_id"), *SUPABIRD_ID_RE)
        if not job_id:
            self.logger.warning(
                "SupaBird accepted the notification but returned no job id; "
                "check SupaBird before sending it again."
            )
            return False

        # Keep the job so a retry can pick up where we left off
        self.remember(job_key, job_id)
        return self.wait_for_job(job_id, job_key)

    def upload(self, attach: list[AttachBase]) -> Optional[str]:
        """Uploads our attachments and returns the id to share them with."""

        # Ask where to send our files.  An "image" upload takes videos too.
        status_code, content = self.api_write(
            "{}/media".format(self.api_url), {"type": "image"}
        )
        if status_code is None:
            # The reason was already logged
            return None

        media_id = validate_regex(content.get("id"), *SUPABIRD_ID_RE)
        upload_url = content.get("upload_url")
        if (
            not media_id
            or not isinstance(upload_url, str)
            or not upload_url.startswith(self.upload_url_prefix)
        ):
            # Only upload to an address that belongs to SupaBird
            self.logger.warning(
                "SupaBird did not return a usable upload address."
            )
            return None

        # Track our open files so they can be closed again
        handles = []

        try:
            files = []
            for attachment in attach:
                # Perform some simple error checking
                if not attachment:
                    # We could not access the attachment
                    self.logger.warning(
                        "Could not access SupaBird attachment %s.",
                        attachment.url(privacy=True),
                    )
                    return None

                handle = attachment.open()
                handles.append(handle)
                files.append(
                    (
                        "images",
                        (attachment.name, handle, attachment.mimetype),
                    )
                )

            self.logger.debug(
                "SupaBird Upload URL: %s (cert_verify=%r)",
                upload_url,
                self.verify_certificate,
            )

            # Always call throttle before any remote server i/o is made
            self.throttle()

            # The address itself grants access, so our API key is not sent
            r = requests.post(
                upload_url,
                headers={
                    "User-Agent": self.app_id,
                    "Accept": "application/json",
                },
                files=files,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred uploading SupaBird attachments."
            )
            self.logger.debug("Socket Exception: %s", str(e))
            return None

        except OSError as e:
            self.logger.warning(
                "An I/O error occurred while reading SupaBird attachments."
            )
            self.logger.debug("I/O Exception: %s", str(e))
            return None

        finally:
            # Close our files whether we succeeded or not; a failed close does
            # not undo an upload, or stop the other files from being closed
            for handle in handles:
                with suppress(OSError):
                    handle.close()

        if r.status_code not in (
            requests.codes.ok,
            requests.codes.created,
            requests.codes.accepted,
            requests.codes.no_content,
        ):
            self.logger.warning(
                "Failed to upload SupaBird attachments: error=%s.",
                r.status_code,
            )
            self.logger.debug(
                "Response Details:\r\n%r", (r.content or b"")[:2000]
            )
            return None

        # The upload can be shared once SupaBird has processed our files
        content = self.poll(
            "{}/media/{}".format(self.api_url, media_id), "pending"
        )
        if content is None or content.get("status") != "ready":
            self.logger.warning(
                "SupaBird could not prepare the attachments for posting."
            )
            return None

        return media_id

    def api_write(
        self, url: str, payload: dict[str, Any]
    ) -> tuple[Optional[int], dict[str, Any]]:
        """Performs a POST, waiting out a short rate limit once.

        Returns the status code (None on a failure, which is logged) and the
        JSON response.
        """

        # Always call throttle before any remote server i/o is made
        self.throttle()

        status_code, content, retry_after = self.api_request(url, payload)

        if (
            status_code == requests.codes.too_many_requests
            and retry_after is not None
            and retry_after <= self.retry_after_max
        ):
            # A rate limited request changed nothing, so it is safe to repeat
            self.logger.warning(
                "SupaBird rate limit reached; retrying in %.0fs.", retry_after
            )
            self.throttle(wait=retry_after)
            status_code, content, retry_after = self.api_request(url, payload)

        if status_code in (
            requests.codes.ok,
            requests.codes.created,
            requests.codes.accepted,
        ):
            return (status_code, content)

        if status_code is not None:
            self.log_failure(status_code, content)

        return (None, content)

    def api_request(
        self, url: str, payload: Optional[dict[str, Any]] = None
    ) -> tuple[Optional[int], dict[str, Any], Optional[float]]:
        """Performs a POST (when there is a payload) or a GET.

        Returns the status code (None on a connection problem), the JSON
        response and the number of seconds found in Retry-After.
        """

        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
            "Authorization": "Bearer {}".format(self.apikey),
        }

        if payload is not None:
            headers["Content-Type"] = "application/json"

        self.logger.debug(
            "SupaBird %s URL: %s (cert_verify=%r)",
            "GET" if payload is None else "POST",
            url,
            self.verify_certificate,
        )

        try:
            if payload is None:
                r = requests.get(
                    url,
                    headers=headers,
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )

            else:
                r = requests.post(
                    url,
                    data=dumps(payload),
                    headers=headers,
                    verify=self.verify_certificate,
                    timeout=self.request_timeout,
                    allow_redirects=self.redirects,
                )

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending SupaBird notification."
            )
            if payload and "text" in payload:
                # Only a request holding our message can leave a post behind
                self.logger.warning(
                    "SupaBird may still have received it; check your drafts "
                    "and scheduled posts before sending it again."
                )

            self.logger.debug("Socket Exception: %s", str(e))
            return (None, {}, None)

        # A reply we can not use is treated as one without any details
        content = requests_json_payload(r)

        retry_after = None
        if r.status_code == requests.codes.too_many_requests:
            # The header may be missing or unreadable
            with suppress(TypeError, ValueError):
                retry_after = max(1.0, float(r.headers.get("Retry-After")))

        if r.status_code >= requests.codes.bad_request:
            self.logger.debug(
                "Response Details:\r\n%r", (r.content or b"")[:2000]
            )

        return (r.status_code, content, retry_after)

    def poll(self, url: str, waiting: str) -> Optional[dict[str, Any]]:
        """Checks ``url`` until its status is no longer ``waiting``.

        Returns the JSON response, or None if it could not be confirmed.
        """

        for _attempt in range(self.poll_attempts):
            # Give SupaBird time to work before we check on it
            self.throttle(wait=self.poll_interval)

            status_code, content, _ = self.api_request(url)

            if status_code != requests.codes.ok:
                # This includes being rate limited (429); ?retry= can be used
                # to try again later
                if status_code is not None:
                    self.log_failure(status_code, content)

                return None

            if content.get("status") != waiting:
                # We're done
                return content

        # We ran out of attempts
        return None

    def wait_for_job(self, job_id: str, job_key: tuple[Any, ...]) -> bool:
        """Follows a slow request (202 Accepted) until its job has ended."""

        content = self.poll(
            "{}/jobs/{}".format(self.api_url, job_id), "running"
        )
        if content is None:
            # The job is still remembered, so a retry checks on it again
            self.logger.warning(
                "SupaBird has not confirmed the notification (job %s); check "
                "SupaBird before sending it again.",
                job_id,
            )
            return False

        # The answer the request would have had if it was not a slow one
        completed = content.get("status") == "completed"
        result = content.get("result")
        if not isinstance(result, dict):
            result = {}

        # A completed job without a status code is still done.  Calling it a
        # failure would have a retry post it a second time.
        http_status = content.get(
            "http_status", requests.codes.ok if completed else 0
        )
        if not isinstance(http_status, int):
            # Not a status code, so it can not be read as a success
            http_status = 0

        if completed and (
            requests.codes.ok <= http_status < requests.codes.multiple_choices
        ):
            self.log_success(result)
            return True

        # The job ended without a post, so a retry has to start a new one
        self.logger.debug("SupaBird Job Details: %r", content)
        self.remember(job_key, None)
        self.log_failure(http_status, result)
        return False

    def log_success(self, content: dict[str, Any]) -> None:
        """Reports what SupaBird did with the notification."""

        if self.schedule == SupaBirdSchedule.OFF:
            self.logger.info(
                "Saved SupaBird draft %s.", content.get("id", "(no id)")
            )

        else:
            self.logger.info(
                "Scheduled SupaBird post %s for %s.",
                content.get("id", "(no id)"),
                content.get("scheduled_at", "the next free slot"),
            )

        # Networks that could not take the post
        cross_post = content.get("cross_post")
        skipped = (
            cross_post.get("skipped") if isinstance(cross_post, dict) else None
        )
        refused = [
            item.get("network")
            for entry in (content.get("warnings"), skipped)
            if isinstance(entry, list)
            for item in entry
            if isinstance(item, dict)
        ]
        if refused:
            self.logger.warning(
                "SupaBird can not send this post to every network: %s.",
                ", ".join(n for n in SUPABIRD_NETWORKS if n in refused)
                or "unknown",
            )
            self.logger.debug("Response Details:\r\n%r", content)

    def log_failure(self, status_code: int, content: dict[str, Any]) -> None:
        """Logs why SupaBird refused a request."""

        status_str = NotifySupaBird.http_response_code_lookup(status_code)
        self.logger.warning(
            "Failed to send SupaBird notification: %s%serror=%s.",
            status_str,
            ", " if status_str else "",
            status_code,
        )

        # Explain the error codes we know of.  SupaBird's own wording is only
        # shown while debugging since it may repeat what we sent.
        code = content.get("error")
        if isinstance(code, str) and code in SUPABIRD_ERROR_MAP:
            self.logger.warning("SupaBird: %s", SUPABIRD_ERROR_MAP[code])

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""
        # No social set still counts as one, since SupaBird picks it
        return max(1, len(self.targets))

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        return (self.secure_protocol, self.apikey)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Define any URL parameters
        params: dict[str, Any] = {}

        if self.networks:
            params["networks"] = ",".join(self.networks)

        if self.schedule != SupaBirdSchedule.OFF:
            params["schedule"] = self.schedule

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        return "{schema}://{apikey}/{targets}?{params}".format(
            schema=self.secure_protocol,
            apikey=self.pprint(self.apikey, privacy, safe=""),
            targets="".join(
                "{}/".format(NotifySupaBird.quote(t, safe=""))
                for t in self.targets
            ),
            params=NotifySupaBird.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to
        re-instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early
            return results

        # The host is our API key, and each path entry is a social set
        entries = [
            NotifySupaBird.unquote(results["host"]),
            *NotifySupaBird.split_path(results["fullpath"]),
        ]

        # Support ?key= and ?apikey= so the key can be set in yaml.  The host
        # is then a social set like the rest.
        if "key" in results["qsd"] and results["qsd"]["key"]:
            results["apikey"] = NotifySupaBird.unquote(results["qsd"]["key"])

        elif "apikey" in results["qsd"] and results["qsd"]["apikey"]:
            results["apikey"] = NotifySupaBird.unquote(
                results["qsd"]["apikey"]
            )

        else:
            results["apikey"] = entries.pop(0)

        # An empty host leaves a blank entry behind
        results["targets"] = [x for x in entries if x]

        # Support ?set= and ?to= as a list of social sets
        for key in ("set", "to"):
            if key in results["qsd"] and results["qsd"][key]:
                results["targets"] += NotifySupaBird.parse_list(
                    results["qsd"][key], allow_whitespace=False
                )

        if "networks" in results["qsd"] and results["qsd"]["networks"]:
            results["networks"] = NotifySupaBird.parse_list(
                results["qsd"]["networks"]
            )

        if "schedule" in results["qsd"] and results["qsd"]["schedule"]:
            results["schedule"] = NotifySupaBird.unquote(
                results["qsd"]["schedule"]
            )

        return results
