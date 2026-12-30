"""The code on an item's label.

A tag such as CAM-014 is only unique within one company. A label is scanned by phones that
don't know which company they're looking at, so its code is unique everywhere. It's also
random, so nobody can guess the code of the next item.
"""

import secrets

# Without 0 and O, 1, I and L, or U and V, so people can also read it out and type it in.
ALPHABET = "23456789ABCDEFGHJKMNPQRSTWXYZ"
LENGTH = 10


def new_label_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
