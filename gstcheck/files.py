"""Checks uploaded files and turns them into page images."""

import io
from dataclasses import dataclass

import pypdfium2 as pdfium
from PIL import Image, ImageOps

from gstcheck.config import MAX_FILE_BYTES, MAX_PAGES

LONG_EDGE = 1800          # pixels: clear enough to read small print
MAX_PIXELS = 60_000_000   # refuse images that would fill the memory


class BadFileError(Exception):
    """The file cannot be used. The message is shown to the user."""


@dataclass(frozen=True)
class PageImage:
    number: int       # starts at 1
    jpeg: bytes
    width: int
    height: int


def to_pages(content: bytes) -> list[PageImage]:
    """Turn a PDF, JPG or PNG into page images, going by its content, not its name."""
    if len(content) > MAX_FILE_BYTES:
        raise BadFileError(f"The file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    if content.startswith(b"%PDF-"):
        images = _pdf_images(content)
    elif content.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
        images = [_photo(content)]
    else:
        raise BadFileError("Only PDF, JPG and PNG files can be read.")
    return [_page(number, image) for number, image in enumerate(images, start=1)]


def top_closeup(page: PageImage) -> bytes:
    """An enlarged JPEG of the top 30% of a page, where GSTINs are usually printed."""
    image = Image.open(io.BytesIO(page.jpeg))
    top = image.crop((0, 0, image.width, max(1, image.height * 3 // 10)))
    top = top.resize((top.width * 3 // 2, top.height * 3 // 2), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    top.save(buffer, "JPEG", quality=92)
    return buffer.getvalue()


def _pdf_images(content: bytes) -> list[Image.Image]:
    try:
        document = pdfium.PdfDocument(content)
    except pdfium.PdfiumError as error:
        if "password" in str(error).lower():
            raise BadFileError("The PDF is password-protected. Remove the password and try again.") from error
        raise BadFileError("The PDF is damaged and cannot be opened.") from error
    try:
        if not 1 <= len(document) <= MAX_PAGES:
            raise BadFileError(f"The PDF has {len(document)} pages. The limit is {MAX_PAGES}.")
        images = []
        for page in document:
            width, height = page.get_size()
            images.append(page.render(scale=LONG_EDGE / max(width, height, 1)).to_pil())
        return images
    except pdfium.PdfiumError as error:
        raise BadFileError("The PDF is damaged and cannot be read.") from error
    finally:
        document.close()


def _photo(content: bytes) -> Image.Image:
    try:
        image = Image.open(io.BytesIO(content), formats=("JPEG", "PNG"))
        if image.width * image.height > MAX_PIXELS:
            raise BadFileError("The image is too large. Use a smaller one.")
        return ImageOps.exif_transpose(image)
    except BadFileError:
        raise
    except Exception as error:  # Pillow raises many kinds of error for damaged files
        raise BadFileError("The image is damaged and cannot be opened.") from error


def _page(number: int, image: Image.Image) -> PageImage:
    if image.mode in ("RGBA", "LA", "P"):  # put see-through images on white paper
        layer = image.convert("RGBA")
        image = Image.alpha_composite(Image.new("RGBA", layer.size, "white"), layer)
    image = image.convert("RGB")
    image.thumbnail((LONG_EDGE, LONG_EDGE), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=90)
    return PageImage(number, buffer.getvalue(), image.width, image.height)
