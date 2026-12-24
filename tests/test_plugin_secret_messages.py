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

"""Checks that plugins never show a secret in a log line or an error.

A real key with a stray space or a typo is refused, but it is still a real
key.  A message may say that it is invalid, but never what it was.

The plugin sources are read instead of run, so a new plugin is checked the
moment it is added.
"""

import ast
import inspect
import logging

import pytest

from apprise import Apprise
from apprise.manager_plugins import NotificationManager

# Disable logging for a cleaner testing output
logging.disable(logging.CRITICAL)

# Grant access to our plugins
N_MGR = NotificationManager()

# Names that always hold a secret, even if a plugin does not mark them private
SECRET_NAMES = {
    "access_token",
    "accesstoken",
    "api_key",
    "apikey",
    "app_token",
    "auth_id",
    "auth_token",
    "password",
    "secret",
    "tok",
    "token",
}

# The variables a message is prepared in
MESSAGE_NAMES = {"err", "message", "msg"}

# The logging calls being looked at
LOG_CALLS = {"critical", "debug", "error", "info", "trace", "warning"}


def _sources():
    """Return the private names of every plugin, by the file it lives in."""
    sources = {}
    for plugin in N_MGR.plugins():
        private = sources.setdefault(
            inspect.getsourcefile(plugin), set(SECRET_NAMES)
        )
        for details in (plugin.template_tokens, plugin.template_args):
            for name, entry in details.items():
                if entry.get("private"):
                    private.update((name, entry.get("map_to", name)))

        # A refused target is named so that the user can correct it
        private.discard("targets")

        # SOGS calls the name of a public room a token
        if plugin.__name__ == "NotifySessionOGS":
            private.discard("token")

    return sources


def _shown(node):
    """Yield the variable names whose value is shown as is."""
    if isinstance(node, ast.Call):
        # Only format() shows its values.  Any other call, such as pprint(),
        # returns something else
        if isinstance(node.func, ast.Attribute) and node.func.attr == "format":
            for arg in (*node.args, *(k.value for k in node.keywords)):
                yield from _shown(arg)

    elif isinstance(node, ast.Name):
        yield node.id

    elif isinstance(node, ast.Attribute):
        yield node.attr

    else:
        for child in ast.iter_child_nodes(node):
            yield from _shown(child)


def _messages(tree):
    """Yield every part of the code that writes a message."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            if any(
                isinstance(target, ast.Name) and target.id in MESSAGE_NAMES
                for target in node.targets
            ):
                yield node.value

        elif isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
            yield from node.exc.args

        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in LOG_CALLS
            and "logger" in ast.unparse(node.func.value)
        ):
            yield from node.args


def _leaks(code, private):
    """Return the line and name of every secret shown in a message."""
    return [
        (message.lineno, name)
        for message in _messages(ast.parse(code))
        for name in _shown(message)
        if name.lstrip("_") in private
    ]


def test_plugin_messages_hide_secrets():
    """No plugin writes a secret into a message."""
    leaks = []
    for path, private in _sources().items():
        with open(path, encoding="utf-8") as f:
            leaks += [
                f"{path}:{line} shows {name}"
                for line, name in _leaks(f.read(), private)
            ]

    assert not leaks, "\n".join(leaks)


@pytest.mark.parametrize(
    "code",
    (
        'msg = f"Invalid ({token})."',
        'msg = "Invalid ({}).".format(token)',
        'msg = f"Invalid ({token if token else self.user})."',
        'self.logger.warning("Invalid (%s).", self.token)',
        'raise ValueError(f"Invalid ({_tok}).")',
    ),
)
def test_plugin_messages_leak_found(code):
    """Every way of showing a secret is noticed."""
    assert _leaks(code, SECRET_NAMES)


@pytest.mark.parametrize(
    "code",
    (
        'msg = "An invalid token was specified."',
        'msg = f"Invalid mode ({mode})."',
        'self.logger.debug("Using %s", self.pprint(self.token, True))',
        "url = f'https://localhost/{token}'",
    ),
)
def test_plugin_messages_safe(code):
    """A message without a secret, or with a masked one, is accepted."""
    assert not _leaks(code, SECRET_NAMES)


@pytest.mark.parametrize(
    "url",
    (
        "hassio://localhost/%20my-secret-value",
        "gotify://localhost/%20my-secret-value",
    ),
)
def test_plugin_refused_secret_not_logged(url, caplog):
    """A key refused for a stray space does not reach the log."""
    logging.disable(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG, logger="apprise"):
            assert Apprise.instantiate(url) is None

    finally:
        logging.disable(logging.CRITICAL)

    # The user is told, without the value being shown
    assert "invalid" in caplog.text.lower()
    assert "my-secret-value" not in caplog.text
