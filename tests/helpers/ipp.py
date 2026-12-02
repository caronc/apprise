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

"""Shared pieces for testing the IPP and CUPS printer plugins."""

# IPP replies: version 1.1, a status code, request id 1, end of attributes
IPP_OK = b"\x01\x01\x00\x00\x00\x00\x00\x01\x03"
IPP_NOT_FOUND = b"\x01\x01\x04\x06\x00\x00\x00\x01\x03"


def ipp_decode(payload):
    """Return the operation attributes and document from an IPP request."""
    attributes = {}

    # Skip the version, operation, request id and group tag
    pos = 9
    while payload[pos] != 0x03:
        size = int.from_bytes(payload[pos + 1 : pos + 3], "big")
        name = payload[pos + 3 : pos + 3 + size].decode()
        pos += 3 + size

        size = int.from_bytes(payload[pos : pos + 2], "big")
        attributes[name] = payload[pos + 2 : pos + 2 + size].decode()
        pos += 2 + size

    return attributes, payload[pos + 1 :]
