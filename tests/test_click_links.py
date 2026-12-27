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

from __future__ import annotations

from urllib.parse import quote

import pytest

from apprise import Apprise
from apprise.manager_plugins import NotificationManager

# Grant access to our Notification Manager Singleton
N_MGR = NotificationManager()

# A link whose percent-encoding matters
LINK = "https://example.com/a%2Fb?q=50%25+off"


@pytest.mark.parametrize(
    "schema, param, key",
    [
        ("bark", "click", "click"),
        ("discord", "href", "href"),
        ("discord", "url", "href"),
        ("dot", "link", "link"),
        ("firehydrant", "click", "click"),
        ("fluxer", "href", "href"),
        ("fluxer", "url", "href"),
        ("hook2push", "click", "click"),
        ("ilert", "click", "click"),
        ("incidentio", "click", "click"),
        ("kakaotalk", "link", "link"),
        ("lauther", "click", "click"),
        ("macosx", "click", "click"),
        ("nowlark", "url", "click"),
        ("ntfy", "click", "click"),
        ("opsimate", "click", "click"),
        ("pagerduty", "click", "click"),
        ("pover", "url", "supplemental_url"),
        ("revolt", "url", "link"),
        ("wirepusher", "action", "action"),
        ("wirepusher", "click", "action"),
        ("wpush", "url", "click_url"),
        ("youlmk", "url", "link"),
    ],
)
def test_click_link_decoded_once(schema, param, key):
    """The link of a notification keeps its own percent-encoding"""
    url = f"{schema}://user:pass@localhost/a/b/?{param}={quote(LINK, safe='')}"
    assert N_MGR[schema].parse_url(url)[key] == LINK


def test_click_link_url_round_trip():
    """The link is the same after the URL was generated and read again"""
    url = f"ntfy://localhost/topic?click={quote(LINK, safe='')}"
    obj = Apprise.instantiate(url)
    assert obj.click == LINK
    assert Apprise.instantiate(obj.url()).click == LINK
