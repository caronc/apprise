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

import base64
import json
import logging
import os
from unittest import mock

import pytest

from apprise import (
    Apprise,
    AppriseAsset,
    PersistentStoreMode,
    utils,
)
from apprise.attachment.file import AttachFile
from apprise.utils.base64 import base64_urlencode
from apprise.utils.pem import PEM_SUPPORT

# Disable logging for a cleaner testing output
logging.disable(logging.CRITICAL)

# Attachment Directory
TEST_VAR_DIR = os.path.join(os.path.dirname(__file__), "var")


@pytest.mark.skipif(not PEM_SUPPORT, reason="Requires cryptography")
def test_utils_pem_general(tmpdir):
    """Utils:PEM."""

    # string to manipulate/work with
    unencrypted_str = "message"

    tmpdir0 = tmpdir.mkdir("tmp00")

    # Currently no files here
    assert os.listdir(str(tmpdir0)) == []

    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.MEMORY,
        storage_path=str(tmpdir0),
        pem_autogen=False,
    )

    # Create a PEM Controller
    pem_c = utils.pem.ApprisePEMController(path=None, asset=asset)

    # Nothing to lookup
    assert pem_c.public_keyfile() is None
    assert pem_c.public_key() is None
    assert pem_c.x962_str == ""
    assert pem_c.decrypt(b"data") is None
    assert pem_c.encrypt(unencrypted_str) is None
    # Keys can not be generated in memory mode
    assert pem_c.keygen() is False
    assert pem_c.sign(b"data") is None

    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir0),
        pem_autogen=False,
    )

    # No new files
    assert os.listdir(str(tmpdir0)) == []

    # Our asset is now write mode, so we will be able to generate a key
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir0), asset=asset)
    # Nothing to lookup
    assert pem_c.public_keyfile() is None
    assert pem_c.public_key() is None
    assert pem_c.x962_str == ""
    assert pem_c.encrypt(unencrypted_str) is None

    # Generate our keys
    assert bool(pem_c) is False
    assert pem_c.keygen() is True
    assert bool(pem_c) is True

    # We have 2 new key files generated
    pub_keyfile = os.path.join(str(tmpdir0), "public_key.pem")
    prv_keyfile = os.path.join(str(tmpdir0), "private_key.pem")
    assert os.path.isfile(pub_keyfile)
    assert os.path.isfile(prv_keyfile)
    assert pem_c.public_keyfile() is not None
    assert pem_c.decrypt("garbage") is None
    assert pem_c.public_key() is not None

    # Keys used later on as ref
    pubkey_ref = pem_c.public_key()
    prvkey_ref = pem_c.private_key()

    assert isinstance(pem_c.x962_str, str)
    assert len(pem_c.x962_str) > 20
    content = pem_c.encrypt(unencrypted_str)
    assert pem_c.decrypt(
        pem_c.encrypt(unencrypted_str.encode("utf-8"))
    ) == pem_c.decrypt(pem_c.encrypt(unencrypted_str))
    assert pem_c.decrypt(
        pem_c.encrypt(unencrypted_str, public_key=pem_c.public_key())
    ) == pem_c.decrypt(pem_c.encrypt(unencrypted_str))
    assert pem_c.decrypt(content) == unencrypted_str
    assert isinstance(content, str)
    assert pem_c.decrypt(content) == unencrypted_str
    # support str as well
    assert pem_c.decrypt(content) == unencrypted_str
    assert pem_c.decrypt(content.encode("utf-8")) == unencrypted_str
    # Sign test
    assert isinstance(pem_c.sign(content.encode("utf-8")), bytes)

    # Web Push handling
    webpush_content = pem_c.encrypt_webpush(
        unencrypted_str, public_key=pem_c.public_key(), auth_secret=b"secret"
    )
    assert isinstance(webpush_content, bytes)

    webpush_content = pem_c.encrypt_webpush(
        unencrypted_str.encode("utf-8"),
        public_key=pem_c.public_key(),
        auth_secret=b"secret",
    )
    assert isinstance(webpush_content, bytes)

    # Non Bytes (garbage basically)
    with pytest.raises(TypeError):
        assert pem_c.decrypt(None) is None

    with pytest.raises(TypeError):
        assert pem_c.decrypt(5) is None

    with pytest.raises(TypeError):
        assert pem_c.decrypt(False) is None

    with pytest.raises(TypeError):
        assert pem_c.decrypt(object) is None

    # Test our initialization
    pem_c = utils.pem.ApprisePEMController(
        path=None, prv_keyfile="invalid", asset=asset
    )
    assert pem_c.private_keyfile() is False
    assert pem_c.public_keyfile() is None
    assert pem_c.prv_keyfile is False
    assert pem_c.pub_keyfile is None
    assert pem_c.private_key() is None
    assert pem_c.public_key() is None
    assert pem_c.decrypt(content) is None

    pem_c = utils.pem.ApprisePEMController(
        path=None, pub_keyfile="invalid", asset=asset
    )
    assert pem_c.private_keyfile() is None
    assert pem_c.public_keyfile() is False
    assert pem_c.prv_keyfile is None
    assert pem_c.pub_keyfile is False
    assert pem_c.private_key() is None
    assert pem_c.public_key() is None
    assert pem_c.decrypt(content) is None

    pem_c = utils.pem.ApprisePEMController(
        path=None, prv_keyfile=prv_keyfile, asset=asset
    )
    assert pem_c.private_keyfile() == prv_keyfile
    assert pem_c.public_keyfile() is None
    assert pem_c.private_key() is not None
    assert pem_c.prv_keyfile == prv_keyfile
    assert pem_c.pub_keyfile is None
    assert pem_c.public_key() is not None
    assert pem_c.decrypt(content) == unencrypted_str

    pem_c = utils.pem.ApprisePEMController(
        path=None, pub_keyfile=pub_keyfile, asset=asset
    )
    assert pem_c.private_keyfile() is None
    assert pem_c.public_keyfile() == pub_keyfile
    assert pem_c.prv_keyfile is None
    assert pem_c.pub_keyfile == pub_keyfile
    assert pem_c.private_key() is None
    assert pem_c.public_key() is not None
    assert pem_c.decrypt(content) is None

    # Test our path references
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir0), asset=asset)
    assert pem_c.load_private_key(path=None) is True
    assert pem_c.private_keyfile() == prv_keyfile
    assert pem_c.prv_keyfile is None
    assert pem_c.pub_keyfile is None
    assert pem_c.decrypt(content) == unencrypted_str

    # Generate a new key referencing another location
    pem_c = utils.pem.ApprisePEMController(
        name="keygen-tests", path=str(tmpdir0), asset=asset
    )

    # generate ourselves some keys
    assert pem_c.keygen() is True
    keygen_prv_file = pem_c.prv_keyfile
    keygen_pub_file = pem_c.pub_keyfile

    # Remove 1 (but not both)
    os.unlink(keygen_pub_file)

    pem_c = utils.pem.ApprisePEMController(
        name="keygen-tests", path=str(tmpdir0), asset=asset
    )
    # Private key was found, so this does not work
    assert pem_c.keygen() is False
    os.unlink(keygen_prv_file)

    pem_c = utils.pem.ApprisePEMController(
        name="keygen-tests", path=str(tmpdir0), asset=asset
    )
    # It works now
    assert pem_c.keygen() is True

    # Tests public_key generation failure only
    with mock.patch("builtins.open", side_effect=OSError()):
        assert pem_c.keygen(force=True) is False
        with mock.patch("os.unlink", side_effect=OSError()):
            assert pem_c.keygen(force=True) is False
        with mock.patch("os.unlink", return_value=True):
            assert pem_c.keygen(force=True) is False

    # Tests private key generation
    side_effect = [mock.mock_open(read_data="file contents").return_value] + [
        OSError() for _ in range(10)
    ]
    with mock.patch("builtins.open", side_effect=side_effect):
        assert pem_c.keygen(force=True) is False
    with (
        mock.patch("builtins.open", side_effect=side_effect),
        mock.patch("os.unlink", side_effect=OSError()),
    ):
        assert pem_c.keygen(force=True) is False
    with (
        mock.patch("builtins.open", side_effect=side_effect),
        mock.patch("os.unlink", return_value=True),
    ):
        assert pem_c.keygen(force=True) is False

    # Generate a new key referencing another location
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir0), asset=asset)
    # We can't re-generate keys if ones already exist
    assert pem_c.keygen() is False
    # the keygen is the big difference here
    assert pem_c.keygen(name="test") is True
    # under the hood, a key is not regenerated (as one already exists)
    assert pem_c.keygen(name="test") is False
    # Generate it a second time by force
    assert pem_c.keygen(name="test", force=True) is True

    assert pem_c.private_keyfile() == os.path.join(
        str(tmpdir0), "test-private_key.pem"
    )
    assert pem_c.public_keyfile() == os.path.join(
        str(tmpdir0), "test-public_key.pem"
    )
    assert pem_c.private_key() is not None
    assert pem_c.public_key() is not None
    assert pem_c.prv_keyfile == os.path.join(
        str(tmpdir0), "test-private_key.pem"
    )
    assert pem_c.pub_keyfile == os.path.join(
        str(tmpdir0), "test-public_key.pem"
    )
    # 'content' was generated using a different key and can not be
    # decrypted
    assert pem_c.decrypt(content) is None

    # Test Decryption files
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir0), asset=asset)
    # Calling decrypt triggers underlining code to auto-load
    assert pem_c.decrypt(content) == unencrypted_str
    # Using a private key by path
    assert (
        pem_c.decrypt(content, private_key=pem_c.private_key())
        == unencrypted_str
    )

    # Test different edge cases of load_private_key()
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir0), asset=asset)
    assert pem_c.load_private_key() is True
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir0), asset=asset)
    assert pem_c.load_private_key(path=prv_keyfile) is True
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir0), asset=asset)
    with mock.patch("builtins.open", side_effect=TypeError()):
        assert pem_c.load_private_key(path=prv_keyfile) is False
    with mock.patch("builtins.open", side_effect=OSError()):
        assert pem_c.load_private_key(path=prv_keyfile) is False
    with mock.patch("builtins.open", side_effect=FileNotFoundError()):
        assert pem_c.load_private_key(path=prv_keyfile) is False

    # Test different edge cases of load_public_key()
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir0), asset=asset)
    assert pem_c.load_public_key() is True
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir0), asset=asset)
    assert pem_c.load_public_key(path=pub_keyfile) is True
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir0), asset=asset)
    with mock.patch("builtins.open", side_effect=TypeError()):
        assert pem_c.load_public_key(path=pub_keyfile) is False
    with mock.patch("builtins.open", side_effect=OSError()):
        assert pem_c.load_public_key(path=pub_keyfile) is False
    with mock.patch("builtins.open", side_effect=FileNotFoundError()):
        assert pem_c.load_public_key(path=pub_keyfile) is False

    # Keys named by URL are read from the copy the attachment fetched
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir0), asset=asset)
    assert pem_c.load_private_key(path=f"file://{prv_keyfile}") is True
    assert pem_c.load_public_key(path=f"file://{pub_keyfile}") is True

    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir0), asset=asset)
    assert pem_c.public_keyfile("test1", "test2") == pub_keyfile
    assert pem_c.private_keyfile("test1", "test2") == prv_keyfile

    pem_c = utils.pem.ApprisePEMController(
        path=str(tmpdir0), name="pub1", asset=asset
    )
    assert pem_c.public_key(autogen=True)

    pem_c = utils.pem.ApprisePEMController(
        path=str(tmpdir0), name="pub2", asset=asset
    )
    assert pem_c.private_key(autogen=True)

    #
    # Auto key generation turned on
    #
    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.MEMORY,
        storage_path=str(tmpdir0),
        pem_autogen=True,
    )
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir0), asset=asset)
    assert pem_c.load_public_key(path=pub_keyfile) is True
    pem_c = utils.pem.ApprisePEMController(path=None, asset=asset)
    assert pem_c.load_public_key(path=pub_keyfile) is True

    tmpdir1 = tmpdir.mkdir("tmp01")

    # Currently no files here
    assert os.listdir(str(tmpdir1)) == []

    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.MEMORY,
        storage_path=str(tmpdir1),
        pem_autogen=False,
    )

    # Auto-Gen is turned off, so weare not successful here
    pem_c = utils.pem.ApprisePEMController(path=None, asset=asset)
    assert pem_c.public_key() is None
    assert pem_c.private_key() is None
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir1), asset=asset)
    assert pem_c.public_key() is None
    assert pem_c.private_key() is None

    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir1),
        pem_autogen=True,
    )
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir1), asset=asset)
    # Generate ourselves a private key
    assert pem_c.public_key() is not None
    assert pem_c.private_key() is not None
    pub_keyfile = os.path.join(str(tmpdir1), "public_key.pem")
    prv_keyfile = os.path.join(str(tmpdir1), "private_key.pem")
    assert os.path.isfile(pub_keyfile)
    assert os.path.isfile(prv_keyfile)

    with open(pub_keyfile, "w") as f:
        f.write("garbage")

    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir1), asset=asset)
    # we can still load our data as the public key is generated
    # from the private
    assert pem_c.public_key() is not None
    assert pem_c.private_key() is not None

    tmpdir2 = tmpdir.mkdir("tmp02")
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir2), asset=asset)
    pub_keyfile = os.path.join(str(tmpdir2), "public_key.pem")
    prv_keyfile = os.path.join(str(tmpdir2), "private_key.pem")
    assert not os.path.isfile(pub_keyfile)
    assert not os.path.isfile(prv_keyfile)

    #
    # Public Key Edge Case Tests
    #
    with (
        mock.patch.object(
            pem_c, "public_keyfile", side_effect=[None, pub_keyfile]
        ) as mock_keyfile,
        mock.patch.object(
            pem_c,
            "keygen",
            side_effect=lambda *_, **__: (
                setattr(pem_c, "_ApprisePEMController__public_key", pubkey_ref)
                or True
            ),
        ) as mock_keygen,
        mock.patch.object(pem_c, "load_public_key", return_value=True),
    ):
        result = pem_c.public_key()
        assert result is pubkey_ref
        assert mock_keyfile.call_count == 2
        mock_keygen.assert_called_once()

    # - First call: None -> triggers keygen
    # - Second call (recursive): None -> causes fallback
    public_keyfile_side_effect = [None, None]

    with (
        mock.patch.object(
            pem_c, "public_keyfile", side_effect=public_keyfile_side_effect
        ) as mock_keyfile,
        mock.patch.object(pem_c, "keygen", return_value=True) as mock_keygen,
        mock.patch.object(
            pem_c, "load_public_key", return_value=False
        ) as mock_load,
    ):
        # Ensure no key is preset initially
        pem_c._ApprisePEMController__public_key = None

        result = pem_c.public_key()
        assert result is None
        # Once in outer call, once in recursive
        assert mock_keyfile.call_count == 2
        mock_keygen.assert_called_once()
        mock_load.assert_not_called()

    #
    # Private Key Edge Case Tests
    #
    with (
        mock.patch.object(
            pem_c, "private_keyfile", side_effect=[None, prv_keyfile]
        ) as mock_keyfile,
        mock.patch.object(
            pem_c,
            "keygen",
            side_effect=lambda *_, **__: (
                setattr(
                    pem_c, "_ApprisePEMController__private_key", prvkey_ref
                )
                or True
            ),
        ) as mock_keygen,
        mock.patch.object(pem_c, "load_private_key", return_value=True),
    ):
        result = pem_c.private_key()
        assert result is prvkey_ref
        assert mock_keyfile.call_count == 2
        mock_keygen.assert_called_once()

    # - First call: None -> triggers keygen
    # - Second call (recursive): None -> causes fallback
    private_keyfile_side_effect = [None, None]

    with (
        mock.patch.object(
            pem_c, "private_keyfile", side_effect=private_keyfile_side_effect
        ) as mock_keyfile,
        mock.patch.object(pem_c, "keygen", return_value=True) as mock_keygen,
        mock.patch.object(
            pem_c, "load_private_key", return_value=False
        ) as mock_load,
    ):
        # Ensure no key is preset initially
        pem_c._ApprisePEMController__private_key = None

        result = pem_c.private_key()
        assert result is None
        # Once in outer call, once in recursive
        assert mock_keyfile.call_count == 2
        mock_keygen.assert_called_once()
        mock_load.assert_not_called()


@pytest.mark.skipif(
    PEM_SUPPORT,
    reason="Requires that cryptography NOT be installed",
)
def test_utils_pem_without_cryptography(tmpdir):
    """Verify PEM operations fail cleanly without cryptography."""

    tmpdir0 = tmpdir.mkdir("tmp00")

    # Currently no files here
    assert os.listdir(str(tmpdir0)) == []

    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.MEMORY,
        storage_path=str(tmpdir0),
        pem_autogen=False,
    )

    # Create a PEM Controller
    pem_c = utils.pem.ApprisePEMController(path=None, asset=asset)

    # PEM operations require the cryptography library
    with pytest.raises(utils.pem.ApprisePEMException):
        pem_c.public_keyfile()

    with pytest.raises(utils.pem.ApprisePEMException):
        pem_c.public_key()

    with pytest.raises(utils.pem.ApprisePEMException):
        _ = pem_c.x962_str

    with pytest.raises(utils.pem.ApprisePEMException):
        pem_c.encrypt("message")

    with pytest.raises(utils.pem.ApprisePEMException):
        pem_c.keygen()

    with pytest.raises(utils.pem.ApprisePEMException):
        pem_c.load_private_key_raw(
            "HJNObkqMh-n5bGg8XM5Qz05Rvgp9MDYhyzCr-V4uOvQ"
        )

    asset = AppriseAsset(
        storage_mode=PersistentStoreMode.FLUSH,
        storage_path=str(tmpdir0),
        pem_autogen=False,
    )

    # No new files
    assert os.listdir(str(tmpdir0)) == []

    # Our asset is now write mode, so we will be able to generate a key
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir0), asset=asset)
    # Nothing to lookup
    with pytest.raises(utils.pem.ApprisePEMException):
        pem_c.private_keyfile()

    with pytest.raises(utils.pem.ApprisePEMException):
        pem_c.private_key()

    with pytest.raises(utils.pem.ApprisePEMException):
        _ = pem_c.x962_str

    with pytest.raises(utils.pem.ApprisePEMException):
        pem_c.encrypt("message")

    # Keys can not be generated in memory mode
    with pytest.raises(utils.pem.ApprisePEMException):
        pem_c.keygen()

    # No files loaded
    assert os.listdir(str(tmpdir0)) == []

    with pytest.raises(utils.pem.ApprisePEMException):
        pem_c.public_keyfile()

    with pytest.raises(utils.pem.ApprisePEMException):
        pem_c.public_key()

    with pytest.raises(utils.pem.ApprisePEMException):
        _ = pem_c.x962_str

    with pytest.raises(utils.pem.ApprisePEMException):
        pem_c.encrypt("message")

    with pytest.raises(utils.pem.ApprisePEMException):
        pem_c.decrypt("abcd==")


@pytest.mark.skipif(not PEM_SUPPORT, reason="Requires cryptography")
def test_utils_pem_decrypt_corrupt(tmpdir):
    """A corrupt payload decrypts to None instead of raising."""
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir))
    assert pem_c.keygen()

    # A payload that decrypts, used as the base of each corrupt one
    content = pem_c.encrypt("message")
    assert pem_c.decrypt(content) == "message"
    raw = base64.b64decode(content)
    payload = json.loads(raw)

    def decrypt_fields(fields):
        # Pack the fields the way encrypt() does, then decrypt them
        return pem_c.decrypt(base64.b64encode(json.dumps(fields).encode()))

    # The helper itself builds a payload that decrypts
    assert decrypt_fields(payload) == "message"

    # Text that can not be written as UTF-8
    assert pem_c.decrypt("\ud800") is None

    # The payload as a whole can not be read
    for entry in (
        # Empty
        b"",
        # Cut short
        raw[:-20],
        # Not JSON
        b"plain text",
        # Not UTF-8
        b"\xff\xfe",
        # Nested too deeply
        b"[" * 200000,
        # Not a dictionary
        b"null",
        b"5",
        b'"text"',
        b'["not", "a", "dict"]',
    ):
        assert pem_c.decrypt(base64.b64encode(entry)) is None, entry[:20]

    for field in payload:
        # The field is missing
        entry = {k: v for k, v in payload.items() if k != field}
        assert decrypt_fields(entry) is None, field

        # The field is not text, not base64, empty, or the wrong length
        for value in (None, 123, [], {}, "a", "\u00e9", "", "AA", "A" * 400):
            entry = {**payload, field: value}
            assert decrypt_fields(entry) is None, (field, value)


@pytest.mark.skipif(not PEM_SUPPORT, reason="Requires cryptography")
def test_utils_pem_decrypt_not_text(tmpdir):
    """Encrypted bytes that are not UTF-8 text decrypt to None."""
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir))
    assert pem_c.keygen()

    assert pem_c.decrypt(pem_c.encrypt("\u00e9".encode())) == "\u00e9"
    assert pem_c.decrypt(pem_c.encrypt(b"\xff\xfe")) is None


@pytest.mark.skipif(not PEM_SUPPORT, reason="Requires cryptography")
def test_utils_pem_decrypt_wrong_key_type(tmpdir):
    """A private key that is not P-256 decrypts to None."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec, rsa

    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir))
    assert pem_c.keygen()
    content = pem_c.encrypt("message")

    for name, key in (
        ("p384", ec.generate_private_key(ec.SECP384R1())),
        ("rsa", rsa.generate_private_key(65537, 2048)),
    ):
        # Given directly
        assert pem_c.decrypt(content, private_key=key) is None, name

        # Loaded from a file
        keyfile = tmpdir.join(f"{name}.pem")
        keyfile.write_binary(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )
        other = utils.pem.ApprisePEMController(
            path=None, prv_keyfile=str(keyfile)
        )
        assert other.private_key() is not None, name
        assert other.decrypt(content) is None, name


@pytest.mark.skipif(not PEM_SUPPORT, reason="Requires cryptography")
def test_utils_pem_unsupported_key(tmpdir):
    """A key that cryptography does not support fails to load."""
    from cryptography.exceptions import UnsupportedAlgorithm

    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir))
    assert pem_c.keygen()
    private_key = str(tmpdir.join("private_key.pem"))
    public_key = str(tmpdir.join("public_key.pem"))

    # Both files load on their own
    assert pem_c.load_private_key(private_key) is True
    assert pem_c.load_public_key(public_key) is True

    with mock.patch.object(
        utils.pem.serialization,
        "load_pem_private_key",
        side_effect=UnsupportedAlgorithm("unsupported"),
    ) as mock_load:
        assert pem_c.load_private_key(private_key) is False
        mock_load.assert_called_once()

    with mock.patch.object(
        utils.pem.serialization,
        "load_pem_public_key",
        side_effect=UnsupportedAlgorithm("unsupported"),
    ) as mock_load:
        assert pem_c.load_public_key(public_key) is False
        mock_load.assert_called_once()


@pytest.mark.skipif(not PEM_SUPPORT, reason="Requires cryptography")
def test_utils_pem_raw_private_key(tmpdir):
    """A private key given as base64url text loads, with its public key."""
    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir))

    assert pem_c.load_private_key_raw(
        "HJNObkqMh-n5bGg8XM5Qz05Rvgp9MDYhyzCr-V4uOvQ"
    )
    assert pem_c.private_key(autodetect=False) is not None
    assert pem_c.x962_str == (
        "BN0sW1ymanrp8rY_Rg0jGPhXRpj7b7Yz9Mv5IL5BGdHPn33tK_2QI7O0fN-s00J3"
        "-y6LS08gbufYBE7ERKBhzDA"
    )

    # Padding and surrounding spaces are fine
    assert pem_c.load_private_key_raw(
        " HJNObkqMh-n5bGg8XM5Qz05Rvgp9MDYhyzCr-V4uOvQ= "
    )

    # Not text, not base64, not 32 bytes, or a number the curve refuses
    for value in (None, 42, "", "!!!!", "abcde", "abcd", "A" * 43, "_" * 43):
        assert pem_c.load_private_key_raw(value) is False
        assert pem_c.private_key(autodetect=False) is None

    # The last valid scalar loads, and the curve order and above do not.
    order = int(
        "ffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551", 16
    )
    assert pem_c.load_private_key_raw(
        base64_urlencode((order - 1).to_bytes(32, "big"))
    )
    for scalar in (order, order + 1):
        assert not pem_c.load_private_key_raw(
            base64_urlencode(scalar.to_bytes(32, "big"))
        )
        assert pem_c.private_key(autodetect=False) is None

    # A valid key with characters the decoder would quietly skip, or in
    # standard base64 (+ and /) in place of base64url
    key = "HJNObkqMh-n5bGg8XM5Qz05Rvgp9MDYhyzCr-V4uOvQ"
    for value in (
        f"{key}!!!!",
        f"{key[:20]} {key[20:]}",
        f"{key[:20]}\n{key[20:]}",
        key.replace("-", "+"),
        key.replace("-", "/"),
        # Non-ASCII letters that match a-z when case is ignored
        f"{key[:-1]}\u212a",
        f"{key[:-1]}\u017f",
    ):
        assert pem_c.load_private_key_raw(value) is False
        assert pem_c.private_key(autodetect=False) is None


@pytest.mark.skipif(not PEM_SUPPORT, reason="Requires cryptography")
def test_utils_pem_webpush_matches_rfc8291_example(tmpdir):
    """Web Push encryption gives the exact bytes of the RFC 8291 example.

    - The random sender key and salt are pinned to the RFC's values.
    - See https://www.rfc-editor.org/rfc/rfc8291#appendix-A
    """
    from cryptography.hazmat.primitives.asymmetric import ec

    def decode(value):
        # The RFC writes every value as base64url without padding
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))

    # The sender's (application server's) key pair for this one message
    sender_key = ec.derive_private_key(
        int.from_bytes(
            decode("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"
        ),
        ec.SECP256R1(),
    )

    # The browser's public key (p256dh) and auth secret
    receiver = ec.EllipticCurvePublicKey.from_encoded_point(
        ec.SECP256R1(),
        decode(
            "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bj"
            "yPjs7Vd8pZGH6SRpkNtoIAiw4"
        ),
    )
    auth_secret = decode("BTBZMqHH6r4Tts7J_aSIgg")
    salt = decode("DGv6ra1nlYgDCS1FRnbzlw")

    expected = decode(
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27ml"
        "mlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPT"
        "pK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
    )

    pem_c = utils.pem.ApprisePEMController(path=str(tmpdir))
    with (
        mock.patch.object(
            utils.pem.ec, "generate_private_key", return_value=sender_key
        ),
        mock.patch.object(utils.pem.os, "urandom", return_value=salt),
    ):
        assert (
            pem_c.encrypt_webpush(
                "When I grow up, I want to be a watermelon",
                public_key=receiver,
                auth_secret=auth_secret,
            )
            == expected
        )


@pytest.mark.skipif(not PEM_SUPPORT, reason="Requires cryptography")
def test_utils_pem_keyfile_location(tmpdir):
    """A key file given to us follows the path rules; our own do not."""
    store = tmpdir.mkdir("store")
    assert utils.pem.ApprisePEMController(path=str(store)).keygen()
    prv = str(store.join("private_key.pem"))
    pub = str(store.join("public_key.pem"))

    # A local key file is refused when no folder is allowed
    pem_c = utils.pem.ApprisePEMController(
        path=str(tmpdir.mkdir("other")),
        asset=AppriseAsset(allow_path=""),
    )
    assert pem_c.load_private_key(prv) is False
    assert pem_c.load_public_key(pub) is False

    # ... unless it is handed over as a file object, as Apprise does with
    # its own keys
    assert pem_c.load_private_key(AttachFile(prv)) is True
    assert pem_c.load_public_key(AttachFile(pub)) is True

    # Keys stored in our own path always load
    pem_c = utils.pem.ApprisePEMController(
        path=str(store),
        asset=AppriseAsset(allow_path=""),
    )
    assert pem_c.private_key(autogen=False) is not None
    assert pem_c.public_key(autogen=False) is not None

    # Vapid's asset carries the restriction to its key file; the key is only
    # read when the first notification is sent
    url = f"vapid://user@example.com/?keyfile={prv}"
    obj = Apprise.instantiate(url)
    obj.notify("test")
    assert obj.pem.private_key(autodetect=False) is not None

    obj = Apprise.instantiate(url, asset=AppriseAsset(allow_path=""))
    assert obj.pem.asset.path_filter.allow_rules == ()
    assert obj.notify("test") is False
    assert obj.pem.private_key(autodetect=False) is None
