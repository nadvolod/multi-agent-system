"""Encrypt every Payload before it leaves this process, and decrypt it on the way back."""

import dataclasses
import os
from typing import Iterable, List

import temporalio.converter
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from temporalio.api.common.v1 import Payload
from temporalio.converter import PayloadCodec

# Demo key only. In production, load keys from a KMS or secrets manager.
DEMO_KEY = b"demo-key-demo-key-demo-key-demo!"
DEMO_KEY_ID = "demo-key-1"


class EncryptionCodec(PayloadCodec):
    """Seals each Payload with AES-256-GCM and tags it binary/encrypted."""

    def __init__(self, key_id: str = DEMO_KEY_ID, key: bytes = DEMO_KEY) -> None:
        super().__init__()
        self.key_id = key_id
        self.encryptor = AESGCM(key)

    async def encode(self, payloads: Iterable[Payload]) -> List[Payload]:
        return [
            Payload(
                metadata={
                    "encoding": b"binary/encrypted",
                    "encryption-key-id": self.key_id.encode(),
                },
                data=self.encrypt(p.SerializeToString()),
            )
            for p in payloads
        ]

    async def decode(self, payloads: Iterable[Payload]) -> List[Payload]:
        decoded: List[Payload] = []
        for p in payloads:
            # Leave anything this codec didn't seal as it is.
            if p.metadata.get("encoding", b"").decode() != "binary/encrypted":
                decoded.append(p)
                continue
            key_id = p.metadata.get("encryption-key-id", b"").decode()
            if key_id != self.key_id:
                raise ValueError(f"Unrecognized key ID {key_id}. Current key ID is {self.key_id}.")
            decoded.append(Payload.FromString(self.decrypt(p.data)))
        return decoded

    def encrypt(self, data: bytes) -> bytes:
        """AES-GCM with a fresh 12-byte nonce, stored in front of the ciphertext."""
        nonce = os.urandom(12)
        return nonce + self.encryptor.encrypt(nonce, data, None)

    def decrypt(self, data: bytes) -> bytes:
        """The reverse of encrypt: split off the nonce, then decrypt the rest."""
        return self.encryptor.decrypt(data[:12], data[12:], None)


def data_converter() -> temporalio.converter.DataConverter:
    """The Data Converter the Worker and the game both connect with."""
    # TODO 6 start
    # Return the default Data Converter with EncryptionCodec() as its payload_codec.
    return dataclasses.replace(temporalio.converter.default(), payload_codec=EncryptionCodec())
    # TODO 6 end
