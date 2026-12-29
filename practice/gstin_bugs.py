"""Bug hunt: this GSTIN check has exactly 3 bugs. Find them.

Rules the code should follow (the input is always text):
1. Spaces at the start or end are ignored, and small letters are accepted.
2. A GSTIN has exactly 15 characters:
   2 digits, 5 letters, 4 digits, 1 letter, 1 digit (1-9) or letter,
   the letter Z, then 1 check character (digit or letter).
3. The last character must match the one worked out from the first 14.
4. The answer is always True or False. The program must never crash.

How the check character is worked out:
- Give each character a value: 0-9 are 0 to 9, A-Z are 10 to 35.
- Multiply the values by 1, 2, 1, 2, ... in order.
- For each result, add (result // 36) and (result % 36) to a total.
- The check value is the number, from 0 to 35, that you add to the total
  to reach a multiple of 36. Turn it back into a character.
"""

import re

CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
PATTERN = r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]"


def check_character(first_14):
    total = 0
    for position, char in enumerate(first_14):
        factor = 1 if position % 2 == 0 else 2
        result = CHARS.index(char) * factor
        total += result // 36 + result % 36
    return CHARS[36 - total % 36]


def is_valid_gstin(gstin):
    gstin.strip().upper()
    if not re.match(PATTERN, gstin):
        return False
    return check_character(gstin[:14]) == gstin[14]


if __name__ == "__main__":
    print(is_valid_gstin("27AAPFU0939F1ZV"))  # should be True
    print(is_valid_gstin("27AAPFU0939F1ZA"))  # should be False
    print(is_valid_gstin("HELLO"))            # should be False
