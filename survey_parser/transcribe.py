"""Transcribe the pages of a scanned data sheet with OpenAI."""

import base64
import logging

import pymupdf
from fronds.schema import FrondPage
from openai import OpenAI
from openai.types.responses import Response
from util import MODEL, get_parameter

log = logging.getLogger(__name__)


def render_pages(pdf: bytes) -> list[bytes]:
    """Return each page of a PDF as a PNG image, right side up.

    The lab's scans are stored sideways, so each page is turned 270 degrees
    clockwise. Pages are scaled to 3,300 pixels on the long side, about a
    letter-size page at 300 dpi, to stay within OpenAI's image size limit.
    """
    images: list[bytes] = []
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        for page in document:
            page.set_rotation((page.rotation + 270) % 360)
            zoom = 3300 / max(page.rect.width, page.rect.height)
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
            images.append(pixmap.tobytes("png"))
    return images


def transcribe_page(png: bytes, schema: type[FrondPage]) -> Response:
    """Send one page image to OpenAI and return the whole response.

    The response's output_text is JSON in the shape of schema, unless the
    model refused or ran out of tokens; the caller checks it.
    """
    client = OpenAI(api_key=get_parameter("OPENAI_API_KEY"))
    image = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
    response = client.responses.create(
        model=MODEL,
        input=[
            {
                "role": "user",
                "content": [
                    {"type": "input_text", "text": schema.prompt},
                    {"type": "input_image", "image_url": image, "detail": "original"},
                ],
            }
        ],
        reasoning={"effort": "high"},
        text={
            "verbosity": "high",
            "format": {
                "type": "json_schema",
                "name": "sheet_page",
                "schema": schema.model_json_schema(),
                "strict": True,
            },
        },
    )
    if response.usage is not None:
        log.info(
            f"{response.usage.input_tokens} input,"
            f" {response.usage.output_tokens} output tokens"
        )
    return response
