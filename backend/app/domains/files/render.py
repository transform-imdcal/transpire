"""Render uploaded files to images, in a short-lived child process.

``preview``: the first page as a small WebP for the attachment badge.
``page``: one full page, with the viewer's name and the time burned in, for the
view-only document viewer. Originals are never sent to the browser.

Runs in its own process (``python -m app.domains.files.render``) so a malformed or
hostile file can only crash or exhaust this child, never the API.
Prints ``{"page_count": n}`` on success.
"""

import json
import sys

PREVIEW_EDGE = 640  # 2x the 320px badge
PAGE_EDGE = 1800  # sharp enough to read a dense page, small enough to load quickly


def _pdf(source: str, target: str) -> int:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(source)
    try:
        pages = len(document)
        if pages < 1:
            raise ValueError("PDF has no pages")
        page = document[0]
        width, height = page.get_size()
        scale = min(PREVIEW_EDGE / max(width, height, 1), 4.0)
        image = page.render(scale=scale).to_pil()
        image.convert("RGB").save(target, "WEBP", quality=80)
        return pages
    finally:
        document.close()


def _image(source: str, target: str) -> int:
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = 60_000_000  # refuse decompression bombs
    with Image.open(source) as probe:
        probe.verify()
    with Image.open(source) as image:
        image = ImageOps.exif_transpose(image)
        image.thumbnail((PREVIEW_EDGE, PREVIEW_EDGE))
        if image.mode not in ("RGB", "RGBA"):
            image = image.convert("RGBA" if "transparency" in image.info else "RGB")
        image.save(target, "WEBP", quality=80)
    return 1


def _page_image(kind: str, source: str, index: int):
    """The requested page as an RGB image, and the document's page count."""
    if kind == "pdf":
        import pypdfium2 as pdfium

        document = pdfium.PdfDocument(source)
        try:
            pages = len(document)
            if not 0 <= index < pages:
                raise IndexError("No such page")
            page = document[index]
            width, height = page.get_size()
            scale = min(PAGE_EDGE / max(width, height, 1), 4.0)
            return page.render(scale=scale).to_pil().convert("RGB"), pages
        finally:
            document.close()
    from PIL import Image, ImageOps

    if index != 0:
        raise IndexError("No such page")
    Image.MAX_IMAGE_PIXELS = 60_000_000
    with Image.open(source) as image:
        image = ImageOps.exif_transpose(image)
        image.thumbnail((PAGE_EDGE, PAGE_EDGE))
        if image.mode in ("RGBA", "LA", "P"):
            flat = Image.new("RGB", image.size, (255, 255, 255))
            flat.paste(image.convert("RGBA"), mask=image.convert("RGBA").split()[-1])
            return flat, 1
        return image.convert("RGB"), 1


def watermark(image, viewer: str, stamp: str):
    """Tile "viewer · time" diagonally across the page and print it along the foot.

    Light enough to read through, dense enough that any crop or screenshot carries it.
    """
    from PIL import Image, ImageDraw, ImageFont

    width, height = image.size
    size = max(14, round(min(width, height) / 38))
    font = ImageFont.load_default(size=size)
    text = f"{viewer}  ·  {stamp}"
    probe = ImageDraw.Draw(image)
    left, top, right, bottom = probe.textbbox((0, 0), text, font=font)
    text_w, text_h = right - left, bottom - top

    tile = Image.new("RGBA", (text_w + size * 4, text_h + size * 5), (0, 0, 0, 0))
    ImageDraw.Draw(tile).text((size * 2, size * 2), text, font=font, fill=(30, 50, 90, 58))
    tile = tile.rotate(28, expand=True, resample=Image.Resampling.BICUBIC)

    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    step_x, step_y = tile.width, max(1, round(tile.height * 0.75))
    for row, y in enumerate(range(-tile.height, height + tile.height, step_y)):
        offset = (step_x // 2) * (row % 2)
        for x in range(-tile.width + offset, width + tile.width, step_x):
            layer.alpha_composite(tile, (x, y))

    # A solid strip along the foot keeps the name legible even on busy photos.
    foot_h = text_h + size
    draw = ImageDraw.Draw(layer)
    draw.rectangle((0, height - foot_h, width, height), fill=(255, 255, 255, 215))
    draw.text(
        (size // 2, height - foot_h + size // 2 - top),
        f"View only · {text}",
        font=font,
        fill=(30, 50, 90, 235),
    )

    return Image.alpha_composite(image.convert("RGBA"), layer).convert("RGB")


def main() -> None:
    mode = sys.argv[1]
    if mode == "page":
        kind, source, target, index, viewer, stamp = sys.argv[2:8]
        image, pages = _page_image(kind, source, int(index))
        watermark(image, viewer, stamp).save(target, "JPEG", quality=82, optimize=True)
        print(json.dumps({"page_count": pages}))
        return
    kind, source, target = sys.argv[1:4] if mode != "preview" else sys.argv[2:5]
    pages = _pdf(source, target) if kind == "pdf" else _image(source, target)
    print(json.dumps({"page_count": pages}))


if __name__ == "__main__":
    main()
