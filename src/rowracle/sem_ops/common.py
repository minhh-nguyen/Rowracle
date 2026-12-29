import base64
import json
import logging
import math
import mimetypes
import re
from collections.abc import Callable, Hashable
from pathlib import Path
from typing import Any, Literal, TypedDict

import cv2
import numpy as np
import pandas as pd

from rowracle.llm.client import LLMClient, Message
from rowracle.llm.type import ReasoningEffort

#: Column references in an instruction, e.g. "{reviewText}" or "{ImagePath:image}".
#: The optional ":image" suffix is not captured, so findall still returns bare names.
COLUMN_PATTERN: re.Pattern[str] = re.compile(r"\{(\w+)(?::image)?\}")
#: Some batch answers copy the item label into the key: "Item 1" instead of "1".
ITEM_KEY_PATTERN: re.Pattern[str] = re.compile(r'"Item (\d+)"\s*:')
#: Column references marked as images, e.g. "{ImagePath:image}"; the name is captured.
IMAGE_COLUMN_PATTERN: re.Pattern[str] = re.compile(r"\{(\w+):image\}")
#: A whole answer wrapped in a Markdown code fence, with or without "json".
CODE_FENCE_PATTERN: re.Pattern[str] = re.compile(
    r"```(?:json)?\s*(.*?)\s*```", re.DOTALL
)

IMAGE_SUFFIXES: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp"})
#: Longest side, in pixels, of an image sent to the model. 960 kept accuracy on a 40-row
#: benchmark and ran about 55% faster than full size. Images are never enlarged.
IMAGE_MAX_SIDE: int = 960


class ImageData(TypedDict):
    url: str


class ImageContent(TypedDict):
    type: Literal["image_url"]
    image_url: ImageData


def downscale(image: np.ndarray, max_side: int) -> np.ndarray:
    """Shrink ``image`` so its longest side is at most ``max_side``; never enlarge it."""
    height, width = image.shape[:2]
    scale: float = min(1.0, max_side / max(height, width))
    if scale == 1.0:
        return image
    return cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)


def encode_image(path: Path, max_side: int = IMAGE_MAX_SIDE) -> ImageContent:
    """Downscale an image file and encode it as an ``image_url`` content part (JPEG)."""
    mime_type: str | None = mimetypes.guess_type(path.name)[0]
    if mime_type is None or not mime_type.startswith("image/"):
        raise ValueError(f"not an image file: {path.name!r} (type {mime_type})")

    image: np.ndarray | None = cv2.imread(str(path))
    if image is None:
        raise ValueError(f"cannot decode image file: {path.name!r}")
    ok, buffer = cv2.imencode(
        ".jpg", downscale(image, max_side), [cv2.IMWRITE_JPEG_QUALITY, 90]
    )
    if not ok:
        raise ValueError(f"cannot encode image file: {path.name!r}")

    data: str = base64.b64encode(buffer.tobytes()).decode("ascii")
    return {
        "type": "image_url",
        "image_url": {"url": f"data:image/jpeg;base64,{data}"},
    }


def parse_columns(instruction: str, df: pd.DataFrame) -> list[str]:
    """Return the columns in the `df` named in ``instruction``, in order, without repeats."""
    # dict.fromkeys drops repeats but keeps the first-seen order.
    columns: list[str] = list(dict.fromkeys(COLUMN_PATTERN.findall(instruction)))
    if not columns:
        raise ValueError(
            f"instruction names no column; write one in braces, e.g. {{reviewText}}: {instruction!r}"
        )
    missing: list[str] = [column for column in columns if column not in df.columns]
    if missing:
        raise ValueError(
            f"columns {missing} not in DataFrame columns {list(df.columns)}"
        )
    return columns


def parse_claim(instruction: str) -> tuple[str, frozenset[str]]:
    """Return the sentence sent to the model and the columns marked ``{name:image}``.

    Not str.format: it treats every {} as a placeholder, so a literal example such as
    {"stars": 5} raises KeyError. The name of an image column must not reach the
    sentence. A single image placeholder vanishes; several become "image 1",
    "image 2", ..., so the model can tell which image the sentence means.
    """
    image_columns: frozenset[str] = frozenset(IMAGE_COLUMN_PATTERN.findall(instruction))
    # The order of parse_columns, which is also the order of the attached images.
    ordered_image_columns: list[str] = [
        column
        for column in dict.fromkeys(COLUMN_PATTERN.findall(instruction))
        if column in image_columns
    ]
    image_names: dict[str, str] = {
        column: f"image {number}" if len(ordered_image_columns) > 1 else ""
        for number, column in enumerate(ordered_image_columns, start=1)
    }
    claim: str = COLUMN_PATTERN.sub(
        lambda match: image_names.get(match[1], match[1]), instruction
    )
    return claim, image_columns


def marked_image_part(column: str, value: object) -> ImageContent:
    """Encode the file named by a column marked ``{column:image}``, or raise.

    A marked column must never fall back to text: a path sent as text makes the
    model answer without seeing the image, and nothing reports it.
    """
    if value is None or (isinstance(value, float) and math.isnan(value)):
        raise ValueError(f"image column {column!r} has a missing value ({value!r})")
    if not isinstance(value, (str, Path)):
        raise TypeError(f"image column {column!r} holds {value!r}, not a file path")
    if isinstance(value, str) and not value.strip():
        raise ValueError(f"image column {column!r} has an empty path")
    path: Path = Path(value)
    if not path.is_file():
        raise FileNotFoundError(f"image column {column!r}: file not found: {path}")
    try:
        return encode_image(path)
    except ValueError as error:
        raise ValueError(f"image column {column!r}: {path}: {error}") from error


def validate_image_columns(df: pd.DataFrame, image_columns: frozenset[str]) -> None:
    """Validate every marked image cell in ``df`` before any LLM call; raise on the first bad one."""
    for column in image_columns:
        for row_number, value in enumerate(df[column]):
            try:
                marked_image_part(column, value)
            except ValueError as error:
                raise ValueError(f"row {row_number}: {error}") from error
            except FileNotFoundError as error:
                raise FileNotFoundError(f"row {row_number}: {error}") from error


def reject_image_path(column: str, value: object) -> None:
    """Raise if a text column holds an image file: the model would not see the image."""
    if (
        isinstance(value, str)
        and Path(value).suffix.lower() in IMAGE_SUFFIXES
        and Path(value).is_file()
    ):
        raise ValueError(
            f"column {column!r} holds the image file {value!r}; "
            f"mark it in the instruction as {{{column}:image}}"
        )


def text_line(column: str, value: object) -> str:
    """Return the prompt line of one text cell, the same for one row and for a batch."""
    reject_image_path(column, value)
    return f"[{column}]: «{value}»\n"


def text_part(text: str) -> dict[str, Any]:
    """Return ``text`` as one part of a message that also holds images."""
    return {"type": "text", "text": text}


def chat_messages(system_prompt: str, content: str | list[Any]) -> list[Message]:
    """Return a conversation of one system and one user message."""
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": content},
    ]


def build_messages(
    row: dict[Hashable, Any],
    columns: list[str],
    claim: str,
    system_prompt: str,
    *,
    image_columns: frozenset[str] = frozenset(),
) -> list[Message]:
    """Build the chat messages for one row.

    Columns in ``image_columns`` (marked ``{name:image}`` in the instruction) are
    attached as images; every other column is sent as text.
    """
    context: str = ""
    images: list[ImageContent] = []
    for column in columns:
        if column in image_columns:
            images.append(marked_image_part(column, row[column]))
            context += f"[{column}]: (attached image {len(images)})\n"
        else:
            context += text_line(column, row[column])
    text: str = f"Context:\n{context}\nClaim: {claim}"
    return chat_messages(system_prompt, [text_part(text), *images] if images else text)


def build_batch_messages(
    rows: list[dict[Hashable, Any]],
    columns: list[str],
    claim: str,
    system_prompt: str,
    *,
    image_columns: frozenset[str] = frozenset(),
) -> list[Message]:
    """Build one request that applies the same claim to several numbered rows.

    Without image columns the user message is one string. With them it is a list of
    parts, and every image directly follows the label of its item, so the model can
    tell the images apart. Items with several images also label each one "image 1",
    "image 2", ..., the names that the claim uses.
    """
    items: list[str] = []
    parts: list[Any] = [text_part(f"Claim: {claim}")]
    for item_number, row in enumerate(rows, start=1):
        context: str = "".join(
            text_line(column, row[column])
            for column in columns
            if column not in image_columns
        )
        items.append(f"Item {item_number}:\n{context}")
        parts.append(text_part(items[-1]))
        images: list[ImageContent] = [
            marked_image_part(column, row[column])
            for column in columns
            if column in image_columns
        ]
        for image_number, image in enumerate(images, start=1):
            if len(images) > 1:
                parts.append(text_part(f"image {image_number}:"))
            parts.append(image)
    if image_columns:
        return chat_messages(system_prompt, parts)
    return chat_messages(system_prompt, f"Claim: {claim}\n\n" + "\n".join(items))


logger: logging.Logger = logging.getLogger(__name__)
MAX_RETRIES: int = 5  # when a query failed, I retry it recursively (max 5 times)
#: Sent back to the model when its answer is not exactly True or False.
BOOL_FORMAT_REMINDER: str = "Answer with exactly one word: True or False."


def parse_bool_answer(answer: str) -> bool | None:
    """Return the verdict for a clean "True" or "False" answer, or None for anything else."""
    # Accepts "True", "true.", " TRUE\n"; "not true" and prose are None, not False.
    word: str = answer.strip().lower().rstrip(".")
    if word == "true":
        return True
    if word == "false":
        return False
    return None


def strip_code_fence(answer: str) -> str:
    """Return the text inside a Markdown code fence, or the answer unchanged."""
    match: re.Match[str] | None = CODE_FENCE_PATTERN.fullmatch(answer.strip())
    return match.group(1) if match else answer


def select_keys(value: object, keys: list[str]) -> dict[str, Any] | None:
    """Return the requested keys of a JSON object, or None if one is missing."""
    if not isinstance(value, dict) or not all(key in value for key in keys):
        return None
    return {key: value[key] for key in keys}


def parse_json_object(answer: str, keys: list[str]) -> dict[str, Any] | None:
    """Return the requested keys of a JSON answer, or None if it is unusable."""
    try:
        parsed: object = json.loads(strip_code_fence(answer))
    except json.JSONDecodeError:
        return None
    return select_keys(parsed, keys)


def item_keys(row_count: int) -> list[str]:
    """Return the JSON keys of a batch answer: "1", "2", ..."""
    return [str(item_number) for item_number in range(1, row_count + 1)]


def parse_items[Result](
    answer: str, row_count: int, parse_item: Callable[[Any], Result | None]
) -> list[Result] | None:
    """Return one result per item, in item order, or None if any item is unusable.

    ``parse_item`` checks the JSON value of one item and returns None to reject it.
    """
    items: dict[str, Any] | None = parse_json_object(
        ITEM_KEY_PATTERN.sub(r'"\1":', answer), item_keys(row_count)
    )
    if items is None:
        return None
    results: list[Result] = []
    for value in items.values():
        result: Result | None = parse_item(value)
        if result is None:
            return None
        results.append(result)
    return results


def parse_batch_answer(answer: str, row_count: int) -> list[bool] | None:
    """Return one verdict per item, in item order, or None if the answer is unusable."""
    return parse_items(
        answer, row_count, lambda value: value if isinstance(value, bool) else None
    )


def complete_with_retry[Answer](
    client: LLMClient,
    messages: list[Message],
    parse: Callable[[str], Answer | None],
    reminder: str,
    answer_kind: str,
    reasoning_effort: ReasoningEffort | None = None,
) -> Answer | None:
    """Ask until ``parse`` accepts the answer; None after MAX_RETRIES failed retries.

    Each retry adds the bad answer and ``reminder``, so it is a new request and not a
    hit in the response cache. ``answer_kind`` only names the answer in the log.
    """
    conversation: list[Message] = messages
    for attempt in range(1 + MAX_RETRIES):
        answer: str = client.complete(
            conversation, reasoning_effort=reasoning_effort
        ).strip()
        parsed: Answer | None = parse(answer)
        if parsed is not None:
            return parsed
        logger.warning(
            "Unusable %s answer (attempt %d): %r", answer_kind, attempt + 1, answer
        )
        # A new list, not +=: the client may keep the one it was given.
        conversation = [
            *conversation,
            {"role": "assistant", "content": answer},
            {"role": "user", "content": reminder},
        ]
    return None


def complete_json(
    client: LLMClient, messages: list[Message], keys: list[str]
) -> dict[str, Any]:
    """Ask for a JSON object; after MAX_RETRIES failed retries every key is None."""
    result: dict[str, Any] | None = complete_with_retry(
        client,
        messages,
        lambda answer: parse_json_object(answer, keys),
        f"Return only a JSON object with the keys {keys}.",
        "JSON",
    )
    return dict.fromkeys(keys) if result is None else result


def complete_bool(client: LLMClient, messages: list[Message]) -> bool:
    """Ask for True or False; retry a malformed answer, then drop the row (False) with a warning."""
    verdict: bool | None = complete_with_retry(
        client, messages, parse_bool_answer, BOOL_FORMAT_REMINDER, "filter"
    )
    if verdict is None:
        logger.warning(
            "No usable filter answer after %d attempts; row dropped", 1 + MAX_RETRIES
        )
        return False
    return verdict
