import pytest

from assistant.domain.passwords import Scrypt

# Written by the hashing of step 2.2 (`adapters/passwords.py`, removed by R2.1) for
# "correct-horse-7" at n=16, r=8, p=1, so stores written before stay usable.
OLD_HASH = (
    "scrypt$16$8$1$9b666769016cd24816e64039c5b15f52$388d1ca47bf7a11e35bb1541120ab803f3f5ad916cd76"
    "38fd19450fd21ec5c6fae5a3c4bb030c225b52c61bf6217303663567cb442d74522c5940efd94199cb1"
)


def test_a_hash_written_before_still_verifies() -> None:
    passwords = Scrypt(n=16, p=1)

    assert passwords.verify("correct-horse-7", OLD_HASH)
    assert not passwords.verify("correct-horse-8", OLD_HASH)


def test_the_same_password_and_salt_give_the_hash_written_before() -> None:
    salt = bytes.fromhex("9b666769016cd24816e64039c5b15f52")

    assert Scrypt(n=16, p=1).hash("correct-horse-7", salt) == OLD_HASH


@pytest.mark.parametrize(
    "hashed",
    [
        "",
        "not a hash",
        "scrypt$16$8$1$9b66",
        "bcrypt$16$8$1$9b666769016cd24816e64039c5b15f52$388d",
        "scrypt$x$8$1$9b666769016cd24816e64039c5b15f52$388d",
        "scrypt$15$8$1$9b666769016cd24816e64039c5b15f52$388d",
        "scrypt$16$8$1$not-hex$388d",
        "scrypt$16$8$1$9b666769016cd24816e64039c5b15f52$not-hex",
        f"scrypt${2**80}$8$1$9b666769016cd24816e64039c5b15f52$388d",
    ],
)
def test_a_stored_hash_in_another_form_does_not_verify(hashed: str) -> None:
    assert not Scrypt(n=16, p=1).verify("correct-horse-7", hashed)
