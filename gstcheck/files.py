"""Checks uploaded files and turns them into page images. (Phase 2)"""

from dataclasses import dataclass


class BadFileError(Exception):
    """The file cannot be used. The message is shown to the user."""


@dataclass(frozen=True)
class PageImage:
    number: int       # starts at 1
    jpeg: bytes
    width: int
    height: int


def to_pages(content: bytes) -> list[PageImage]:
    """Turn a PDF, JPG or PNG into page images.

    Look at the real file type, not the name. Raise BadFileError if the file is
    too big, has too many pages, is password-protected or cannot be read.
    """
    raise NotImplementedError("Phase 2")
