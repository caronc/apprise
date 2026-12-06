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


# Each notification becomes a new task in a Taskade project.
#
#  1. Sign in to Taskade and open https://www.taskade.com/settings/api
#     (Settings > API).
#  2. Create a personal access token and copy it.  It starts with tskdp_
#     and is only shown once.
#  3. Find the ID of each project to send to.  The REST API lists the
#     projects you can reach, with their IDs:
#       curl -H "Authorization: Bearer {token}" \
#           https://www.taskade.com/api/v1/me/projects
#
# The title becomes the task, and the body becomes the task's note.  A
# message without a title uses the first line of its body as the task.
#
# Attachments are not supported.  The API uploads a file to a workspace,
# not to a task, and gives it a public download link.
#
# Your Apprise URL should be assembled as:
#     taskade://{token}/{project_id}
#     taskade://{token}/{project_id1}/{project_id2}/{project_idN}
#
# Resources:
# - https://www.taskade.com/docs
# - https://www.taskade.com/api/documentation/v1

from __future__ import annotations

from json import dumps, loads
import re
from typing import Any, Optional

import requests

from ..common import NotifyFormat, NotifyType
from ..conversion.commonmark import commonmark_headings_to_bold
from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import parse_list, validate_regex
from .base import NotifyBase

# Extend HTTP Error Messages; used when Taskade gives no message of its own
TASKADE_HTTP_ERROR_MAP = {
    401: "The access token was refused.",
    403: "The access token can not edit this project.",
    404: "The project or task was not found.",
    429: "Too many requests were sent.",
}

# A Taskade project ID
IS_PROJECT_ID = re.compile(r"^[a-z0-9_-]+$", re.I)


class NotifyTaskade(NotifyBase):
    """A wrapper for Taskade Notifications."""

    # The default descriptive name associated with the Notification
    service_name = "Taskade"

    # The services URL
    service_url = "https://www.taskade.com/"

    # The default secure protocol
    secure_protocol = "taskade"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/taskade/"

    # The Taskade REST API
    notify_url = "https://www.taskade.com/api/v1"

    # Tasks and notes take plain text or Markdown.  Each one is a single
    # line, so Markdown shows its inline styles (bold, links, code).
    notify_format = (NotifyFormat.TEXT, NotifyFormat.MARKDOWN)

    # The longest task Taskade accepts
    title_maxlen = 2000

    # Taskade allows 40 requests in 60 seconds from each IP address
    request_rate_per_sec = 1.5

    # Define object templates
    templates = ("{schema}://{token}/{targets}",)

    # Define our template tokens
    template_tokens = dict(
        NotifyBase.template_tokens,
        **{
            "token": {
                "name": _("Access Token"),
                "type": "string",
                "private": True,
                "required": True,
                "regex": (r"^[a-z0-9_.-]{8,1024}$", "i"),
            },
            "target_project": {
                "name": _("Project ID"),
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
        token: str,
        targets: Optional[Any] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize Taskade Object."""
        super().__init__(**kwargs)

        # Our personal access token
        self.token = validate_regex(
            token, *self.template_tokens["token"]["regex"]
        )
        if not self.token:
            msg = "An invalid Taskade access token was specified."
            self.logger.warning(msg)
            raise AppriseImproperlyConfigured(msg)

        # The projects a new task is created in
        self.targets = []

        # Targets that are not valid, kept so url() writes them back
        self.invalid_targets = []

        # Each project is listed once, so it gets one task
        for target in parse_list(targets):
            if not IS_PROJECT_ID.match(target):
                self.logger.warning(
                    "Dropped invalid Taskade project ID (%s) specified.",
                    target,
                )
                self.invalid_targets.append(target)
                continue

            self.targets.append(target)

    def dialect_convert(
        self,
        body: str,
        body_format: Optional[NotifyFormat] = None,
        *args: Any,
        **kwargs: Any,
    ) -> str:
        """Turn Markdown headings into bold, which still reads on one line."""
        if body_format != NotifyFormat.MARKDOWN:
            # Plain text needs no change
            return body

        # The lines of a note are joined into one, so a heading would make
        # the whole note a heading
        return commonmark_headings_to_bold(body)

    def send(
        self,
        body: str,
        title: str = "",
        notify_type: NotifyType = NotifyType.INFO,
        body_format: Optional[NotifyFormat] = None,
        **kwargs: Any,
    ) -> bool:
        """Perform Taskade Notification."""

        if not self.targets:
            # There is nowhere to send our notification
            self.logger.warning("There are no Taskade projects to notify.")
            return False

        # Markdown is sent as Markdown, and everything else as plain text
        body_type = (
            "text/markdown"
            if body_format == NotifyFormat.MARKDOWN
            else "text/plain"
        )

        # A title is always plain text, even when the body is Markdown
        task_type = "text/plain" if title else body_type

        # A task and its note are each one line of text, so line breaks
        # are turned into spaces
        lines = [x.strip() for x in body.splitlines() if x.strip()]
        if title:
            task = " ".join(x.strip() for x in title.splitlines() if x.strip())
            note = " ".join(lines)

        elif lines:
            # Without a title, the first line of the body is the task
            task = lines[0]
            note = " ".join(lines[1:])

        else:
            self.logger.warning("There is no Taskade task to create.")
            return False

        # A task longer than Taskade allows continues in the note
        if len(task) > self.title_maxlen:
            note = f"{task[self.title_maxlen :]} {note}".strip()
            task = task[: self.title_maxlen]

        # Initialize our has_error flag
        has_error = False

        for project_id in self.targets:
            # Skip a project that already accepted this message so a retry
            # does not create its task twice.
            if self.is_delivered(project_id):
                continue

            # Reuse the task an earlier attempt created, so a retry only
            # adds its note
            task_id = self.recall(project_id)
            if task_id is None:
                ok, content = self._send(
                    "post",
                    f"projects/{project_id}/tasks/",
                    {
                        "tasks": [
                            {
                                "contentType": task_type,
                                "content": task,
                                "placement": "beforeend",
                            }
                        ]
                    },
                    project_id,
                )

                # A created task is returned as {"ok": true, "item":
                # [{"id": "..."}]}
                items = content.get("item") if ok else None
                task_id = (
                    items[0].get("id")
                    if isinstance(items, list)
                    and items
                    and isinstance(items[0], dict)
                    else None
                )
                if not task_id:
                    if ok:
                        self.logger.warning(
                            "Taskade did not return the new task in"
                            " project %s.",
                            project_id,
                        )

                    # Mark our failure
                    has_error = True
                    continue

                self.remember(project_id, task_id)

            if (
                note
                and not self._send(
                    "put",
                    f"projects/{project_id}/tasks/{task_id}/note",
                    {"type": body_type, "value": note},
                    project_id,
                )[0]
            ):
                # Mark our failure
                has_error = True
                continue

            # Delivered; a retry can safely skip this project.
            self.mark_delivered(project_id)
            self.logger.info(
                "Sent Taskade notification to project %s.", project_id
            )

        return not has_error

    def _send(
        self,
        method: str,
        path: str,
        payload: dict[str, Any],
        project_id: str,
    ) -> tuple[bool, dict[str, Any]]:
        """Call the Taskade API; return its success and its parsed reply."""

        # Prepare our headers
        headers = {
            "User-Agent": self.app_id,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.token}",
        }

        # Prepare our URL
        url = f"{self.notify_url}/{path}"

        self.logger.debug(
            "Taskade %s URL: %s (cert_verify=%r)",
            method.upper(),
            url,
            self.verify_certificate,
        )
        self.logger.debug("Taskade Payload: %s", payload)

        # Always call throttle before any remote server i/o is made
        self.throttle()

        try:
            r = getattr(requests, method)(
                url,
                data=dumps(payload),
                headers=headers,
                verify=self.verify_certificate,
                timeout=self.request_timeout,
                allow_redirects=self.redirects,
            )

            try:
                content = loads(r.content)

            except (AttributeError, TypeError, ValueError):
                # ValueError = r.content is Unparsable
                # TypeError = r.content is None
                # AttributeError = r is None
                content = None

            if not isinstance(content, dict):
                content = {}

            if r.status_code != requests.codes.ok:
                # An error response looks like:
                # {"ok": false, "code": "NOT_FOUND", "message": "..."}
                message = content.get("message")

                # Prefer Taskade's own explanation when it gave one
                status_str = (
                    message
                    if isinstance(message, str) and message
                    else NotifyTaskade.http_response_code_lookup(
                        r.status_code, TASKADE_HTTP_ERROR_MAP
                    )
                )

                self.logger.warning(
                    "Failed to send Taskade notification to project %s: "
                    "%s%serror=%s.",
                    project_id,
                    status_str,
                    ", " if status_str else "",
                    r.status_code,
                )
                self.logger.debug(
                    "Response Details:\r\n%r", (r.content or b"")[:2000]
                )
                return (False, content)

        except requests.RequestException as e:
            self.logger.warning(
                "A Connection error occurred sending Taskade notification"
                " to project %s.",
                project_id,
            )
            self.logger.debug("Socket Exception: %s", str(e))
            return (False, {})

        # We were successful
        return (True, content)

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
        return (self.secure_protocol, self.token)

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # Our URL parameters
        params = self.url_parameters(privacy=privacy, *args, **kwargs)

        return "{schema}://{token}/{targets}/?{params}".format(
            schema=self.secure_protocol,
            token=self.pprint(self.token, privacy, safe=""),
            targets="/".join(
                NotifyTaskade.quote(x, safe="")
                for x in self.targets + self.invalid_targets
            ),
            params=NotifyTaskade.urlencode(params),
        )

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Our projects are in the path
        results["targets"] = NotifyTaskade.split_path(results["fullpath"])

        if results["qsd"].get("token"):
            # The token was given with ?token=, so what sits in the host
            # spot is a project
            results["token"] = NotifyTaskade.unquote(results["qsd"]["token"])
            if results["host"]:
                results["targets"].insert(
                    0, NotifyTaskade.unquote(results["host"])
                )

        else:
            # Our token is the host
            results["token"] = NotifyTaskade.unquote(results["host"])

        # Support ?to= for more projects
        if results["qsd"].get("to"):
            results["targets"] += NotifyTaskade.parse_list(
                results["qsd"]["to"]
            )

        return results
