"""Image columns: the ``{column:image}`` marker decides, values are validated."""

from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from rowracle.sem_ops.sem_filter import sem_filter
from tests.support.fake_clients import FakeClient, user_text
from tests.support.images import data_url, write_png

INSTRUCTION: str = "Is there a zebra in {photo:image}?"


def user_content(client: FakeClient) -> Any:
    """The content of the user message of the first recorded request."""
    return client.requests[0][1]["content"]


# What is sent to the model


def test_marked_png_is_sent_as_image_part(tmp_path: Path, client: FakeClient) -> None:
    image: Path = write_png(tmp_path / "zebra.png")
    df: pd.DataFrame = pd.DataFrame({"photo": [str(image)]})

    sem_filter(df, INSTRUCTION, client)

    content: Any = user_content(client)
    assert isinstance(content, list)
    assert content[0]["type"] == "text"
    parts: list[dict[str, Any]] = [p for p in content if p["type"] == "image_url"]
    assert len(parts) == 1
    assert parts[0]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_unmarked_text_column_stays_a_str(client: FakeClient) -> None:
    df: pd.DataFrame = pd.DataFrame({"review": ["Great film"]})

    sem_filter(df, "Is {review} positive?", client)

    assert isinstance(user_content(client), str)


def test_two_marked_columns_give_two_parts_in_order(
    tmp_path: Path, client: FakeClient
) -> None:
    first: Path = write_png(tmp_path / "first.png", 8, 8)
    second: Path = write_png(tmp_path / "second.png", 9, 9)
    df: pd.DataFrame = pd.DataFrame({"left": [str(first)], "right": [str(second)]})

    sem_filter(df, "Do {left:image} and {right:image} show the same animal?", client)

    content: Any = user_content(client)
    urls: list[str] = [
        p["image_url"]["url"] for p in content if p["type"] == "image_url"
    ]
    assert len(urls) == 2
    assert urls[0] != urls[1]
    # The text lists the columns in the same order as the attached images.
    assert content[0]["text"].index("[left]") < content[0]["text"].index("[right]")


def test_image_column_name_is_not_in_claim_text(tmp_path: Path) -> None:
    image: Path = write_png(tmp_path / "zebra.png")
    df: pd.DataFrame = pd.DataFrame({"ImagePath": [str(image)], "name": ["Alice"]})
    client: FakeClient = FakeClient(answer="False")

    sem_filter(df, "Does this image contain a zebra? {ImagePath:image} {name}", client)

    text: str = user_text(client.requests[0])
    # The Context block legitimately labels the image row, so only the claim is checked.
    claim: str = text.split("Claim: ", 1)[1]
    assert "ImagePath" not in claim
    assert "Claim: Does this image contain a zebra?" in text


def test_two_image_columns_are_numbered_in_the_claim(
    tmp_path: Path, client: FakeClient
) -> None:
    first: Path = write_png(tmp_path / "first.png", 8, 8)
    second: Path = write_png(tmp_path / "second.png", 9, 9)
    df: pd.DataFrame = pd.DataFrame({"a": [str(first)], "b": [str(second)]})

    # b comes first in the instruction, so b is image 1.
    sem_filter(df, "{b:image} is larger than {a:image}", client)

    text: str = user_text(client.requests[0])
    assert "[b]: (attached image 1)\n[a]: (attached image 2)" in text
    assert "Claim: image 1 is larger than image 2" in text
    images: list[dict[str, Any]] = [
        part for part in user_content(client) if part["type"] == "image_url"
    ]
    assert [part["image_url"]["url"] for part in images] == [
        data_url(second),
        data_url(first),
    ]


def test_a_batch_labels_the_images_of_each_item(tmp_path: Path) -> None:
    first: str = str(write_png(tmp_path / "first.png", 8, 8))
    second: str = str(write_png(tmp_path / "second.png", 9, 9))
    df: pd.DataFrame = pd.DataFrame({"a": [first, second], "b": [second, first]})
    client: FakeClient = FakeClient(answer='{"1": true, "2": false}')

    result: pd.DataFrame = sem_filter(
        df, "{a:image} is larger than {b:image}", client, batch_size=2
    )

    assert len(result) == 1
    assert [
        part["text"].strip() if part["type"] == "text" else "<image>"
        for part in user_content(client)
    ] == [
        "Claim: image 1 is larger than image 2",
        *["Item 1:", "image 1:", "<image>", "image 2:", "<image>"],
        *["Item 2:", "image 1:", "<image>", "image 2:", "<image>"],
    ]


# Rejected values


def test_marked_missing_file_raises(tmp_path: Path, client: FakeClient) -> None:
    df: pd.DataFrame = pd.DataFrame({"photo": [str(tmp_path / "gone.png")]})

    with pytest.raises(FileNotFoundError, match="photo"):
        sem_filter(df, INSTRUCTION, client)
    assert client.requests == []


def test_marked_text_file_raises(tmp_path: Path, client: FakeClient) -> None:
    notes: Path = tmp_path / "notes.txt"
    notes.write_text("hello")
    df: pd.DataFrame = pd.DataFrame({"photo": [str(notes)]})

    with pytest.raises(ValueError, match="photo"):
        sem_filter(df, INSTRUCTION, client)


def test_marked_unknown_extension_raises(tmp_path: Path, client: FakeClient) -> None:
    blob: Path = write_png(tmp_path / "picture.zzzunknown")
    df: pd.DataFrame = pd.DataFrame({"photo": [str(blob)]})

    with pytest.raises(ValueError, match="photo"):
        sem_filter(df, INSTRUCTION, client)


@pytest.mark.parametrize("missing", [None, float("nan"), ""])
def test_marked_missing_value_raises(missing: object, client: FakeClient) -> None:
    df: pd.DataFrame = pd.DataFrame({"photo": [missing]}, dtype=object)

    with pytest.raises(ValueError, match="photo"):
        sem_filter(df, INSTRUCTION, client)


def test_unmarked_image_path_raises_with_hint(
    tmp_path: Path, client: FakeClient
) -> None:
    image: Path = write_png(tmp_path / "zebra.png")
    df: pd.DataFrame = pd.DataFrame({"photo": [str(image)]})

    with pytest.raises(ValueError, match=":image"):
        sem_filter(df, "Is there a zebra in {photo}?", client)
