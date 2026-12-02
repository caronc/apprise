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

# CUPS is the print system used by Linux, macOS and the BSDs.  This plugin
# prints to printers by the name CUPS knows them by:
#
#  1. List the printers set up on a computer:
#        lpstat -p
#  2. Print to a printer set up on this computer (local mode):
#        cups://HL-L8360CDW
#  3. Print to a printer on a CUPS server elsewhere (remote mode):
#        cups://printserver.lan/HL-L8360CDW
#        cupss://user:password@printserver.lan/HL-L8360CDW
#  4. Add more printer names to print on each of them:
#        cups://Office/Upstairs
#
# The mode is worked out from the URL unless ?mode= is given.  A port, a
# user or password, cupss:// or a server name holding a dot (or an IP
# address, or localhost) means remote.  Anything else is local.
#
# Local mode talks to CUPS through its socket, the same way the lp command
# does.  Remote mode talks to the CUPS server over IPP on port 631.  The
# message is sent as UTF-8 text, which CUPS lays out with fonts for every
# language and the printer's own paper size.
#
# Resources:
# - https://openprinting.github.io/cups/doc/man-lpstat.html
# - https://openprinting.github.io/cups/doc/network.html
# - https://www.rfc-editor.org/rfc/rfc8011

from __future__ import annotations

import http.client
import os
import socket
from typing import Any, Optional

from ..exception import AppriseImproperlyConfigured
from ..locale import gettext_lazy as _
from ..utils.parse import is_ipaddr, parse_list
from .base import NotifyBase
from .ipp import NotifyIPP


class CUPSMode:
    """Tracks the mode of operation for the CUPS plugin."""

    # Printers set up on this computer, reached through the CUPS socket
    LOCAL = "local"

    # Printers on a CUPS server elsewhere, reached over the network
    REMOTE = "remote"


# Define our CUPS Modes
CUPS_MODES = (
    CUPSMode.LOCAL,
    CUPSMode.REMOTE,
)


class NotifyCUPS(NotifyIPP):
    """A wrapper for CUPS Printer Notifications."""

    # The default descriptive name associated with the Notification
    service_name = _("CUPS Printer")

    # The services URL
    service_url = "https://openprinting.github.io/cups/"

    # The default protocol
    protocol = "cups"

    # The default secure protocol
    secure_protocol = "cupss"

    # A URL that takes you to the setup/help of the specific protocol
    setup_url = "https://appriseit.com/services/cups/"

    # Where CUPS keeps its socket, checked in this order
    socket_paths = (
        # Current Linux distributions
        "/run/cups/cups.sock",
        # Older Linux distributions and the BSDs
        "/var/run/cups/cups.sock",
        # macOS
        "/private/var/run/cupsd",
    )

    # Define object templates
    templates = (
        # Local mode
        "{schema}://{targets}",
        # Remote mode
        "{schema}://{host}/{targets}",
        "{schema}://{host}:{port}/{targets}",
        "{schema}://{user}@{host}/{targets}",
        "{schema}://{user}@{host}:{port}/{targets}",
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
            "targets": {
                "name": _("Printers"),
                "type": "list:string",
                "required": True,
            },
        },
    )

    # Define our template arguments
    template_args = dict(
        NotifyBase.template_args,
        **{
            "mode": {
                "name": _("Mode"),
                "type": "choice:string",
                "values": CUPS_MODES,
                # mode is auto-detected if not specified
            },
            "to": {
                "alias_of": "targets",
            },
        },
    )

    def __init__(
        self,
        targets: Optional[list[str]] = None,
        mode: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        """Initialize CUPS Printer Object."""
        super().__init__(**kwargs)

        if not isinstance(kwargs.get("secure"), bool):
            # Only cupss:// is encrypted, even though cups also ends with
            # an s
            self.secure = self.schema == self.secure_protocol

        if mode:
            # An explicit mode may be shortened, such as r for remote
            self.mode = next(
                (
                    m
                    for m in CUPS_MODES
                    if isinstance(mode, str) and m.startswith(mode.lower())
                ),
                None,
            )
            if not self.mode:
                msg = f"The CUPS mode specified ({mode}) is invalid."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

        else:
            # A server given means the printers live there
            self.mode = CUPSMode.REMOTE if self.host else CUPSMode.LOCAL

        # The printer names as CUPS knows them.  Each name in a list is kept
        # whole, since CUPS allows commas and semicolons in a name.
        self.targets = (
            parse_list(targets, sort=False)
            if isinstance(targets, str)
            else [x for x in targets or [] if x]
        )

        # CUPS keeps each printer under /printers/
        self.printers = [f"/printers/{x}" for x in self.targets]

        # The CUPS socket, which only local mode uses
        self.socket_path = None

        if self.mode == CUPSMode.REMOTE:
            if not self.host:
                msg = "A CUPS server must be given in remote mode."
                self.logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            # Everything else comes from the URL, just like ipp://
            return

        # CUPS runs on this computer, so print jobs name it as localhost.
        # The socket needs no port, login or encryption.
        self.host = "localhost"
        self.port = None
        self.user = None
        self.password = None
        self.secure = False

        # Use the first socket we may write to, the way macOS finds its
        # notifier
        self.socket_path = next(
            (p for p in self.socket_paths if os.access(p, os.W_OK)), None
        )

    @property
    def url_identifier(self) -> tuple[Any, ...]:
        """Returns all of the identifiers that make this URL unique from
        another simliar one.

        Targets or end points should never be identified here.
        """
        if self.mode == CUPSMode.LOCAL:
            # There is only one CUPS server on this computer
            return (self.protocol, self.mode)

        # A remote CUPS server is its own host, port and login
        return (
            self.secure_protocol if self.secure else self.protocol,
            self.mode,
            self.user,
            self.password,
            self.host,
            self.port if self.port else self.default_port,
        )

    def url(self, privacy: bool = False, *args: Any, **kwargs: Any) -> str:
        """Returns the URL built dynamically based on specified arguments."""

        # The mode is always written so a reload never has to guess it
        params = {"mode": self.mode}

        # Extend our parameters
        params.update(self.url_parameters(privacy=privacy, *args, **kwargs))

        # Each printer is its own path entry
        targets = "".join(
            NotifyCUPS.quote(x, safe="") + "/" for x in self.targets
        )

        if self.mode == CUPSMode.LOCAL:
            return "{schema}://{targets}?{params}".format(
                schema=self.protocol,
                targets=targets,
                params=NotifyCUPS.urlencode(params),
            )

        return "{schema}://{auth}{hostname}{port}/{targets}?{params}".format(
            schema=self.secure_protocol if self.secure else self.protocol,
            auth=self.url_auth(privacy),
            # never encode hostname since we're expecting it to be a valid one
            hostname=self.host,
            port=(
                ""
                if self.port is None or self.port == self.default_port
                else f":{self.port}"
            ),
            targets=targets,
            params=NotifyCUPS.urlencode(params),
        )

    def __len__(self) -> int:
        """Returns the number of targets associated with this notification."""
        # Always return at least 1 so the framework counts this instance
        return len(self.targets) if self.targets else 1

    def send(self, *args: Any, **kwargs: Any) -> bool:
        """Perform CUPS Printer Notification."""

        # CUPS may have been started, stopped or moved since we were
        # loaded, so look for its socket again when ours is not usable
        if self.mode == CUPSMode.LOCAL and not (
            self.socket_path and os.access(self.socket_path, os.W_OK)
        ):
            self.socket_path = next(
                (p for p in self.socket_paths if os.access(p, os.W_OK)), None
            )

        if self.mode == CUPSMode.LOCAL and not self.socket_path:
            self.logger.warning(
                "Local CUPS Printer Notifications require write access to"
                " one of the following: '%s'.",
                "', '".join(self.socket_paths),
            )
            return False

        return super().send(*args, **kwargs)

    def _document(self, title: str, body: str) -> tuple[bytes, str]:
        """Return the message as UTF-8 text for CUPS to lay out."""
        # CUPS turns text into pages using fonts for every language and the
        # printer's own paper size.  Text that is not valid unicode
        # becomes ? rather than stopping the job.
        text = f"{title}\n\n{body}" if title else body
        return (text.encode("utf-8", "replace"), "text/plain")

    def _post(
        self, path: str, payload: bytes, headers: dict[str, str]
    ) -> Optional[tuple[int, bytes]]:
        """Post ``payload`` to ``path`` over the network or the CUPS socket.

        ``None`` is returned when CUPS could not be reached.
        """
        if self.mode == CUPSMode.REMOTE:
            # A remote server is reached the same way as ipp://
            return super()._post(path, payload, headers)

        self.logger.debug("CUPS POST: %s (%s)", path, self.socket_path)

        try:
            # http.client is told to use our socket instead of a network
            # one.  The socket is closed whether or not the request worked.
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                # Wait no longer than the connect timeout to reach CUPS,
                # then switch to the read timeout for its reply
                sock.settimeout(self.socket_connect_timeout)
                sock.connect(str(self.socket_path))
                sock.settimeout(self.socket_read_timeout)

                conn = http.client.HTTPConnection("localhost")
                conn.sock = sock
                conn.request("POST", path, body=payload, headers=headers)

                # Read the whole reply before the socket is closed
                r = conn.getresponse()
                return (r.status, r.read())

        except (OSError, http.client.HTTPException) as e:
            # This includes a socket that could not even be created
            self.logger.warning(
                "A Connection error occurred sending CUPS print job to %s.",
                self.socket_path,
            )
            self.logger.debug("Socket Exception: %s", str(e))

            # Return; we're done
            return None

    @staticmethod
    def parse_url(url: str) -> Optional[dict[str, Any]]:
        """Parses the URL and returns enough arguments that can allow us to re-
        instantiate this object."""
        results = NotifyBase.parse_url(url, verify_host=False)
        if not results:
            # We're done early as we couldn't load the results
            return results

        # Only cupss:// is encrypted, even though cups also ends with an s
        results["secure"] = results["schema"] == NotifyCUPS.secure_protocol

        # The path holds printer names
        targets = NotifyCUPS.split_path(results["fullpath"])

        # Support the ?to= argument too.  Its printers keep their order and
        # any repeats, just like the ones in the path.
        if "to" in results["qsd"] and results["qsd"]["to"]:
            targets += parse_list(results["qsd"]["to"], sort=False)

        host = results["host"] or ""
        if "mode" in results["qsd"] and results["qsd"]["mode"]:
            # An explicit mode wins
            mode = NotifyCUPS.unquote(results["qsd"]["mode"]).lower()

        else:
            # A dot, an IP address or localhost means the host is a server
            # rather than a printer, and so does anything only a server
            # would need
            mode = (
                CUPSMode.REMOTE
                if results["secure"]
                or results["port"]
                or results["user"]
                or results["password"]
                or "." in host
                or is_ipaddr(host)
                or host.lower() == "localhost"
                else CUPSMode.LOCAL
            )

        results["mode"] = mode
        if CUPSMode.LOCAL.startswith(mode):
            # The host is the first printer on this computer.  The socket
            # needs no port or login, so none is kept.
            targets = ([NotifyCUPS.unquote(host)] if host else []) + targets
            results["host"] = None
            results["port"] = None
            results["user"] = None
            results["password"] = None

        results["targets"] = targets
        results["fullpath"] = None
        return results
