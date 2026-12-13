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

from base64 import b64encode
from datetime import datetime, timedelta, timezone
import hashlib
import os
from typing import TYPE_CHECKING, Any, Optional

from ..apprise_attachment import AppriseAttachment
from ..asset import AppriseAsset
from ..common import ContentLocation
from ..exception import AppriseImproperlyConfigured, ApprisePluginException
from ..logger import logger
from ..utils.cwe312 import cwe312_loggable

if TYPE_CHECKING:
    from .wkd import AppriseWKDController


def _ensure_imghdr_shim():
    """Install a minimal imghdr shim when the module is absent.

    PGPy 0.6.0 still imports this module after Python 3.13 removed it.
    Apprise does not use PGPy's image detection, so a minimal fallback is
    sufficient.
    """
    try:
        import imghdr  # noqa: F401

    except ImportError:
        import sys
        import types

        # Build a minimal stand-in with the single function pgpy calls
        shim = types.ModuleType("imghdr")
        shim.what = lambda file=None, h=None: None
        sys.modules["imghdr"] = shim


# Install shim before pgpy attempts its top-level import of imghdr
_ensure_imghdr_shim()

try:
    import pgpy

    # Pretty Good Privacy (PGP) Support enabled
    PGP_SUPPORT = True

except ImportError:
    # Pretty Good Privacy (PGP) Support disabled
    PGP_SUPPORT = False


class ApprisePGPException(ApprisePluginException):
    """Raised when PGP processing fails."""

    def __init__(self, message, error_code=602):
        super().__init__(message, error_code=error_code)


class ApprisePGPController:
    """Manage PGP keys, signing, encryption, and discovery."""

    # Keep public-key attachment reads bounded.
    max_pgp_public_key_size = 8000

    # Allow larger private keys while keeping attachment reads bounded.
    max_pgp_private_key_size = 32000

    def __init__(
        self,
        path: Optional[str],
        pub_keyfile: Optional[str] = None,
        prv_keyfile: Optional[str] = None,
        email: Optional[str] = None,
        asset: Optional[AppriseAsset] = None,
        wkd: Optional["AppriseWKDController"] = None,
        location: Optional[ContentLocation] = None,
        **kwargs: Any,
    ) -> None:
        """Configure PGP key storage and discovery.

        ``path`` stores generated keys. Explicit key files and a WKD
        controller may provide keys from other sources. ``location`` limits
        where those explicit key files may come from.
        """

        # PGP hash
        self.__key_lookup = {}

        # Directory we can work with
        self.path = path

        # Our email
        self.email = email

        # Optional WKD controller for automatic key discovery
        self.wkd = wkd

        # Prepare our Asset Object
        self.asset = (
            asset if isinstance(asset, AppriseAsset) else AppriseAsset()
        )

        if pub_keyfile:
            # Create ourselves an Attachment to work with; this grants us the
            # ability to pull this key from a remote site or anything else
            # supported by the Attachment object
            self._pub_keyfile = AppriseAttachment(
                asset=self.asset, location=location
            )

            # Add our definition to our pgp_key reference
            if not self._pub_keyfile.add(pub_keyfile):
                # A key that can't be loaded (such as an unsupported scheme,
                # or a local file where only web addresses are allowed)
                # leaves nothing to read. Where it points is left out, since
                # a remote one may hold a login
                msg = "An invalid PGP public key was specified."
                logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            # Enforce maximum file size
            self._pub_keyfile[0].max_file_size = self.max_pgp_public_key_size

        else:
            self._pub_keyfile = None

        if prv_keyfile:
            # Create an Attachment for the private key as well so that remote
            # paths and other Apprise-supported sources are supported
            self._prv_keyfile = AppriseAttachment(
                asset=self.asset, location=location
            )

            # Add our definition to our pgp_key reference
            if not self._prv_keyfile.add(prv_keyfile):
                # The same as the public key above
                msg = "An invalid PGP private key was specified."
                logger.warning(msg)
                raise AppriseImproperlyConfigured(msg)

            # Private keys may contain extra identities and subkeys.
            self._prv_keyfile[0].max_file_size = self.max_pgp_private_key_size

        else:
            self._prv_keyfile = None

    def keygen(self, email=None, name=None, force=False):
        """Generates a set of keys based on email configured."""

        if self._pub_keyfile is not None or not self.path:
            logger.trace(
                "PGP keygen disabled, reason=%s",
                (
                    "keyfile-defined"
                    if self._pub_keyfile is not None
                    else "no-write-path"
                ),
            )
            return False

        try:
            # Autocrypt uses a signing primary key and a separate encryption
            # subkey, which is attached below.
            key = pgpy.PGPKey.new(
                pgpy.constants.PubKeyAlgorithm.RSAEncryptOrSign, 2048
            )
            subkey = pgpy.PGPKey.new(
                pgpy.constants.PubKeyAlgorithm.RSAEncryptOrSign, 2048
            )

        except NameError:
            # PGPy not installed
            logger.debug("PGPy not installed; keygen disabled")
            return False

        if not name:
            name = self.asset.app_id

        if not email:
            email = self.email

        # Prepare our UID
        uid = pgpy.PGPUID.new(name, email=email)

        # Filenames
        file_prefix = email.split("@")[0].lower()

        pub_path = os.path.join(self.path, f"{file_prefix}-pub.asc")
        prv_path = os.path.join(self.path, f"{file_prefix}-prv.asc")

        if os.path.isfile(pub_path) and not force:
            logger.debug(
                "PGP generation skipped; Public Key already exists: %s",
                pub_path,
            )
            return True

        # Persistent Storage Key
        lookup_key = hashlib.sha1(
            os.path.abspath(pub_path).encode("utf-8")
        ).hexdigest()
        if lookup_key in self.__key_lookup:
            # Ensure our key no longer exists
            del self.__key_lookup[lookup_key]

        # Add a signing and certification identity to the primary key.
        key.add_uid(
            uid,
            usage={
                pgpy.constants.KeyFlags.Sign,
                pgpy.constants.KeyFlags.Certify,
            },
            hashes=[pgpy.constants.HashAlgorithm.SHA256],
            ciphers=[pgpy.constants.SymmetricKeyAlgorithm.AES256],
            compression=[pgpy.constants.CompressionAlgorithm.ZLIB],
        )

        # Bind the encryption-capable subkey to the primary key
        key.add_subkey(
            subkey,
            usage={
                pgpy.constants.KeyFlags.EncryptCommunications,
                pgpy.constants.KeyFlags.EncryptStorage,
            },
        )

        try:
            # Write our keys to disk
            with open(pub_path, "w") as f:
                f.write(str(key.pubkey))

        except OSError as e:
            logger.warning("Error writing PGP file %s", pub_path)
            logger.debug(f"I/O Exception: {e}")

            # Cleanup
            try:
                os.unlink(pub_path)
                logger.trace("Removed %s", pub_path)

            except OSError:
                pass

        try:
            with open(prv_path, "w") as f:
                f.write(str(key))

        except OSError as e:
            logger.warning("Error writing PGP file %s", prv_path)
            logger.debug(f"I/O Exception: {e}")

            try:
                os.unlink(pub_path)
                logger.trace("Removed %s", pub_path)

            except OSError:
                pass

            try:
                os.unlink(prv_path)
                logger.trace("Removed %s", prv_path)

            except OSError:
                pass

            return False

        logger.info(
            "Wrote PGP Keys for %s/%s",
            os.path.dirname(pub_path),
            os.path.basename(pub_path),
        )
        return True

    def _pub_key_candidates(self, *emails):
        """Return public-key filenames in search order."""

        # Base candidates, lowest priority first
        fnames = [
            "pgp-public.asc",
            "pgp-pub.asc",
            "public.asc",
            "pub.asc",
        ]

        # Use the sender only when no recipient address was supplied.
        all_emails = (
            list(emails) if emails else ([self.email] if self.email else [])
        )
        for em in all_emails:
            # Prefer the full address over its local-part shorthand.
            fnames.insert(0, f"{em.split('@')[0].lower()}-pub.asc")
            fnames.insert(0, f"{em.lower()}-pub.asc")

        return fnames

    def _prv_key_candidates(self):
        """Returns the ordered list of candidate private-key filenames to
        search, highest priority first.

        Shared by private_keyfile() and the diagnostic warning in private_key()
        so both always reflect exactly the same search order.
        """

        # Base candidates, lowest priority first
        fnames = [
            "pgp-private.asc",
            "pgp-prv.asc",
            "private.asc",
            "prv.asc",
        ]

        # Prefer keys named after the sender's email address when known
        if self.email:
            # Localpart shorthand (e.g. "chris-prv.asc")
            fnames.insert(0, f"{self.email.split('@')[0].lower()}-prv.asc")
            # Full lowercase email (e.g. "chris@nuxref.com-prv.asc")
            fnames.insert(0, f"{self.email.lower()}-prv.asc")

        return fnames

    def public_keyfile(self, *emails):
        """Return the first usable public-key path for these addresses."""

        if not PGP_SUPPORT:
            msg = "PGP Support unavailable; install PGPy library"
            logger.warning(msg)
            raise ApprisePGPException(msg)

        if self._pub_keyfile is not None:
            # If our code reaches here, then we fetch our public key
            pgp_key = self._pub_keyfile[0]
            if not pgp_key:
                # We could not access the attachment
                logger.error(
                    "Could not access PGP Public Key"
                    f" {pgp_key.url(privacy=True)}."
                )
                return False

            return pgp_key.path

        elif not self.path:
            # No path
            return None

        # Use shared candidate list so the search order is always consistent
        # with any diagnostic messages that reference the same list
        fnames = self._pub_key_candidates(*emails)

        return next(
            (
                os.path.join(self.path, fname)
                for fname in fnames
                if os.path.isfile(os.path.join(self.path, fname))
            ),
            None,
        )

    def private_keyfile(self):
        """Return the selected private-key path.

        An inaccessible explicit key returns ``False``. A missing discovered
        key returns ``None``.
        """

        if self._prv_keyfile is not None:
            # Use the explicitly-provided private key attachment
            pgp_key = self._prv_keyfile[0]
            if not pgp_key:
                # We could not access the attachment
                logger.error(
                    "Could not access PGP Private Key"
                    f" {pgp_key.url(privacy=True)}."
                )
                return False

            return pgp_key.path

        elif not self.path:
            # No storage path; cannot search for auto-generated keys
            return None

        # Use shared candidate list so the search order is always consistent
        # with any diagnostic messages that reference the same list
        fnames = self._prv_key_candidates()

        return next(
            (
                os.path.join(self.path, fname)
                for fname in fnames
                if os.path.isfile(os.path.join(self.path, fname))
            ),
            None,
        )

    def private_key(self):
        """Load an explicit or stored PGP private key.

        Returns ``None`` for missing, unusable, or passphrase-protected keys.
        """

        # Locate the private key file
        path = self.private_keyfile()
        if not path:
            if path is False:
                # An explicit pgpprv= file was given but could not be accessed;
                # keep as WARNING because the user made an explicit choice that
                # failed. This is actionable regardless of the plugin.
                logger.warning("PGP Private Key could not be accessed")

            elif self.path:
                # path is None: storage was searched but nothing matched.
                # Show only the namespace hash and filename.
                ns = os.path.basename(self.path)
                candidates = self._prv_key_candidates()
                shown = ", ".join(f"'{ns}/{fn}'" for fn in candidates[:4])
                extra = ", ..." if len(candidates) > 4 else ""
                logger.debug(
                    "No PGP private key found; searched: %s%s",
                    shown,
                    extra,
                )

            else:
                # No storage path was available to search.
                logger.debug("No PGP private key found")

            return None

        # Build a cache key distinct from public-key entries for the same path
        cache_key = hashlib.sha1(
            ("prv:" + os.path.abspath(path)).encode("utf-8")
        ).hexdigest()

        # Return the cached key when it is still valid
        if cache_key in self.__key_lookup:
            entry = self.__key_lookup[cache_key]
            if entry["expires"] > datetime.now(timezone.utc):
                return entry["private_key"]

            # Remove expired entries before reloading.
            del self.__key_lookup[cache_key]

        try:
            with open(path) as key_file:
                private_key, _ = pgpy.PGPKey.from_blob(key_file.read())

        except NameError:
            # PGPy not installed
            logger.debug(
                "PGPy not installed; skipping PGP signing: %s",
                cwe312_loggable(path, self.asset.secure_logging),
            )
            return None

        except FileNotFoundError:
            # File was found but disappeared before we could open it
            logger.debug(
                "PGP Private Key file not found: %s",
                cwe312_loggable(path, self.asset.secure_logging),
            )
            return None

        except OSError as e:
            logger.warning(
                "Error accessing PGP Private Key file %s",
                cwe312_loggable(path, self.asset.secure_logging),
            )
            logger.debug(f"I/O Exception: {e}")
            return None

        except Exception:
            # Malformed or non-PGP file content
            logger.warning(
                "PGP Private Key file could not be parsed: %s",
                cwe312_loggable(path, self.asset.secure_logging),
            )
            return None

        if private_key.is_protected:
            # Apprise does not support passphrase-protected private keys
            # because it runs unattended; a protected key would block sending
            logger.warning(
                "PGP Private Key is passphrase-protected; "
                "Apprise does not support passphrase-protected keys"
            )
            return None

        if private_key.is_public:
            # Reject a public-only file supplied through pgpprv=.
            logger.warning(
                "PGP Private Key file does not contain secret key "
                "material: %s",
                path,
            )
            return None

        # Cache the successfully loaded key
        self.__key_lookup[cache_key] = {
            "private_key": private_key,
            "expires": datetime.now(timezone.utc) + timedelta(seconds=86400),
        }

        return private_key

    def sign(self, message):
        """Create a detached PGP signature.

        Returns the armored signature and MIME hash label, or ``None`` when
        signing is unavailable.
        """

        # Load our private key
        private_key = self.private_key()
        if not private_key:
            logger.debug("PGP signing skipped: no usable private key")
            return None

        try:
            # Create a detached signature over the message text
            sig = private_key.sign(message)

            # Map the hash algorithm to the MIME micalg label
            micalg = "pgp-" + sig.hash_algorithm.name.lower()

            return (str(sig), micalg)

        except NameError:
            # PGPy not installed; must come before pgpy.errors.PGPError so
            # that evaluating that except clause doesn't itself raise NameError
            logger.debug("PGPy not installed; skipping PGP signing")

        except pgpy.errors.PGPError:
            # Key may lack the Sign capability or be otherwise incompatible
            logger.debug("PGP signing failed; key may lack Sign capability")

        return None

    def _fetch_wkd_key(self, *emails):
        """Attempt a Web Key Directory lookup for each email in turn.

        Returns a pgpy.PGPKey on the first successful fetch, or None if
        WKD is not configured, no emails are provided, or all lookups
        fail.
        """

        if self.wkd is None:
            # No WKD controller configured
            return None

        # Use only the supplied recipient emails when provided. Fall back
        # to self.email only when no recipient emails were supplied
        # (for example, an explicit self-send). Otherwise a missed
        # recipient WKD lookup could incorrectly encrypt to the sender's
        # key, leaving the intended recipient unable to decrypt.
        candidates = (
            list(emails) if emails else ([self.email] if self.email else [])
        )

        for email in candidates:
            if not email:
                continue

            # Derive a stable cache key from the email address
            cache_key = hashlib.sha1(
                ("wkd:" + email.lower()).encode("utf-8")
            ).hexdigest()

            # Return the previously parsed key when still valid
            if cache_key in self.__key_lookup:
                entry = self.__key_lookup[cache_key]
                if entry["expires"] > datetime.now(timezone.utc):
                    return entry["public_key"]
                # Expired; remove so we re-fetch below
                del self.__key_lookup[cache_key]

            # Fetch raw binary key material from WKD
            key_bytes = self.wkd.fetch(email)
            if not key_bytes:
                continue

            try:
                public_key, _ = pgpy.PGPKey.from_blob(key_bytes)

            except NameError:
                # pgpy not installed
                logger.debug(
                    "PGPy not installed; skipping WKD key for %s",
                    email,
                )
                continue

            except Exception:
                # Malformed or unsupported key data from WKD
                logger.debug("WKD key parse failed for %s; skipping", email)
                continue

            # Cache the successfully parsed key
            self.__key_lookup[cache_key] = {
                "public_key": public_key,
                "expires": datetime.now(timezone.utc)
                + timedelta(seconds=86400),
            }

            logger.debug("Loaded PGP public key via WKD for %s", email)
            return public_key

        return None

    def public_key(self, *emails, autogen=None):
        """Load the public key used to encrypt a message."""
        path = self.public_keyfile(*emails)
        if not path:
            # Try Web Key Directory before falling back to autogen
            wkd_key = self._fetch_wkd_key(*emails)
            if wkd_key is not None:
                return wkd_key

            if (
                autogen if autogen is not None else self.asset.pgp_autogen
            ) and self.keygen(*emails):
                path = self.public_keyfile(*emails)
                if path:
                    # We should get a hit now
                    return self.public_key(*emails)

            # Keep discovery details at DEBUG and avoid exposing full paths.
            if self.path:
                ns = os.path.basename(self.path)
                candidates = self._pub_key_candidates(*emails)
                shown = ", ".join(f"'{ns}/{fn}'" for fn in candidates[:4])
                extra = ", ..." if len(candidates) > 4 else ""
                logger.debug(
                    "No PGP public key found; searched: %s%s",
                    shown,
                    extra,
                )
            else:
                logger.debug("No PGP public key found")

            return None

        # Persistent Storage Key
        key = hashlib.sha1(os.path.abspath(path).encode("utf-8")).hexdigest()
        if key in self.__key_lookup:
            # Take an early exit
            return self.__key_lookup[key]["public_key"]

        try:
            with open(path) as key_file:
                public_key, _ = pgpy.PGPKey.from_blob(key_file.read())

        except NameError:
            # PGPy not installed
            logger.debug(
                "PGPy not installed; skipping PGP support: %s",
                cwe312_loggable(path, self.asset.secure_logging),
            )
            return None

        except FileNotFoundError:
            # Generate keys
            logger.debug(
                "PGP Public Key file not found: %s",
                cwe312_loggable(path, self.asset.secure_logging),
            )
            return None

        except OSError as e:
            logger.warning(
                "Error accessing PGP Public Key file %s",
                cwe312_loggable(path, self.asset.secure_logging),
            )
            logger.debug(f"I/O Exception: {e}")
            return None

        except Exception:
            # Malformed or non-PGP file content (e.g. pgpy.errors.PGPError)
            logger.warning(
                "PGP Public Key file could not be parsed: %s",
                cwe312_loggable(path, self.asset.secure_logging),
            )
            return None

        self.__key_lookup[key] = {
            "public_key": public_key,
            "expires": datetime.now(timezone.utc) + timedelta(seconds=86400),
        }
        return public_key

    # Autocrypt Level 1 specification:
    # https://docs.autocrypt.org/level1.html
    # Autocrypt limits the complete encoded header to 10 KiB.
    max_autocrypt_header_size = 10 * 1024

    # Add whitespace every 76 characters so long keydata can be folded safely.
    autocrypt_fold_width = 76

    @staticmethod
    def _has_encryption_subkey(key):
        """Check the exported key's UID and encryption-subkey shape.

        It requires one self-signed UID, no user attributes, and one usable
        encryption subkey. Pass a key parsed from the bytes being advertised.
        """
        if key.userattributes:
            return False

        # Revocations are separate from the signatures checked below.
        if list(key.revocation_signatures):
            return False

        if len(key.userids) != 1 or len(key.subkeys) != 1:
            return False

        uid = key.userids[0]

        # PGPy selects signatures that identify the primary key as issuer.
        if uid.selfsig is None:
            return False

        # PGPy has no public signature-count accessor. Fail safely if its
        # private collection changes in a future release.
        try:
            uid_signature_count = len(uid._signatures)
        except AttributeError:
            logger.debug(
                "PGPy internals changed; cannot verify UID signature "
                "count for Autocrypt compliance"
            )
            return False

        if uid_signature_count != 1:
            return False

        subkey = next(iter(key.subkeys.values()))
        if list(subkey.revocation_signatures):
            return False

        # PGPy filters non-expired bindings by their identified issuer.
        subkey_sigs = list(subkey.self_signatures)
        if len(subkey_sigs) != 1:
            return False

        encrypt_flags = {
            pgpy.constants.KeyFlags.EncryptCommunications,
            pgpy.constants.KeyFlags.EncryptStorage,
        }
        return bool(subkey_sigs[0].key_flags & encrypt_flags)

    def autocrypt_header(self):
        """Build an Autocrypt header advertising our public key.

        Returns ``None`` when the sender address or a usable sender private
        key is missing, or when the result exceeds Autocrypt's size limit.
        """
        if not self.email:
            return None

        # Advertise only a key we can decrypt with. Generate a sender pair
        # when allowed; public-only files and WKD results are not eligible.
        private_key = self.private_key()
        if not private_key and self.asset.pgp_autogen and self.keygen():
            private_key = self.private_key()

        if not private_key:
            return None

        # Re-parse the exported bytes so validation matches the advertised key.
        exported = bytes(private_key.pubkey)
        try:
            exported_key, _ = pgpy.PGPKey.from_blob(exported)
        except Exception:
            logger.debug("Unable to re-parse our own exported PGP key")
            return None

        if not self._has_encryption_subkey(exported_key):
            logger.debug(
                "PGP private key lacks an Autocrypt-compatible encryption "
                "subkey; omitting Autocrypt header"
            )
            return None

        # Autocrypt uses the base64-encoded raw public key, without armor.
        keydata = b64encode(exported).decode("ascii")

        # Fold only keydata; Base64 decoders ignore the added whitespace.
        folded_keydata = "\r\n ".join(
            keydata[i : i + self.autocrypt_fold_width]
            for i in range(0, len(keydata), self.autocrypt_fold_width)
        )
        header = (
            f"addr={self.email}; prefer-encrypt=mutual; "
            f"keydata={folded_keydata}"
        )

        # Count folding whitespace when enforcing the complete header limit.
        rendered_size = len(f"Autocrypt: {header}".encode())
        if rendered_size > self.max_autocrypt_header_size:
            logger.debug(
                "Autocrypt header (%d bytes) exceeds the %d byte spec "
                "limit; omitting",
                rendered_size,
                self.max_autocrypt_header_size,
            )
            return None

        return header

    # Encrypt message using the recipient's public key
    def encrypt(self, message, *emails, autogen=None):
        """Encrypt with the selected public key.

        ``autogen=False`` limits lookup to existing keys.
        """

        # Acquire our key; autogen controls whether a missing key is created
        public_key = self.public_key(*emails, autogen=autogen)
        if not public_key:
            # Encryption not possible
            return False

        try:
            message_object = pgpy.PGPMessage.new(message)
            encrypted_message = public_key.encrypt(message_object)
            return str(encrypted_message)

        except pgpy.errors.PGPError:
            # Encryption not Possible
            logger.debug("PGP Public Key Corruption; encryption not possible")

        except NameError:
            # PGPy not installed
            logger.debug("PGPy not installed; Skipping PGP encryption")

        return None

    def prune(self):
        """Prunes old entries from the public_key index."""
        self.__key_lookup = {
            key: value
            for key, value in self.__key_lookup.items()
            if value["expires"] > datetime.now(timezone.utc)
        }

        # Also prune the WKD in-memory cache when a controller is set
        if self.wkd is not None:
            self.wkd.prune()

    @property
    def pub_keyfile(self):
        """Returns the Public Keyfile Path if set otherwise it returns None
        This property returns False if a keyfile was provided, but was
        invalid."""
        return (
            None
            if self._pub_keyfile is None
            else (
                False
                if not self._pub_keyfile[0]
                else self._pub_keyfile[0].path
            )
        )

    @property
    def prv_keyfile(self):
        """Returns the Private Keyfile Path if set, otherwise returns None.
        Returns False when an explicit keyfile was provided but could not
        be accessed."""
        return (
            None
            if self._prv_keyfile is None
            else (
                False
                if not self._prv_keyfile[0]
                else self._prv_keyfile[0].path
            )
        )
