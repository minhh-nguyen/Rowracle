"""Four text x image joins that were not used to write the selector prompt.

They cross the two things a join selector has to recognise: what a label is (a name or
an attribute) and how many images match one label (few or many).

    watch_brand     name       few matches, most images match no label
    backpack_brand  name       many matches
    rare_type       attribute  few matches, most images match no label
    category        attribute  many matches, without a negation

The labels come from the product table. The images are a random draw that never looks at
which pairs match, and no image was used by the joins of ``benchmark/join_grid.py``.

Each run has its own API cache folder, so runs are independent and a run that stops can be
continued without paying twice.

Run (needs VPN, spends budget), once per run number:
    uv run --env-file .env python -m benchmark.join_unseen --run 1
"""

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import duckdb
import pandas as pd

import rowracle.utils.how_to_use_api_proxy as proxy
from benchmark.join_grid import (
    PRODUCTS,
    SEED,
    JoinCase,
    load_cases,
    run_grid,
)
from rowracle.benchmark import RUNS_DIR
from rowracle.config import Config, load_config, setup_logging
from rowracle.llm.client import LLMClient

RESULTS_CSV: Path = RUNS_DIR / "join_unseen.csv"
IMAGE_COUNT: int = 80

# fmt: off
#: Watch brands with 30 to 200 products. The more frequent brands stay out, so that most
#: images match no label. Adidas is out because "ADIDAS Originals" is a separate brand.
WATCH_BRANDS: tuple[str, ...] = (
    "Titan", "Fossil", "Timex", "ESPRIT", "Puma", "GIORDANO", "Citizen", "GUESS",
    "Police", "DKNY", "Helix", "Ed Hardy",
)
#: The six most frequent backpack brands.
BACKPACK_BRANDS: tuple[str, ...] = (
    "Wildcraft", "Nike", "ADIDAS", "Puma", "AMERICAN TOURISTER", "Fastrack",
)
CATEGORIES: tuple[str, ...] = ("Apparel", "Accessories", "Footwear", "Personal Care")
#: Product types that are easy to tell apart, outside the 20 most frequent ones (those
#: were used by ``product_type``).
RARE_TYPES: tuple[str, ...] = (
    "Ties", "Caps", "Cufflinks", "Earrings", "Bra", "Nail Polish", "Lipstick",
    "Deodorant", "Skirts", "Jackets",
)
# fmt: on


def load_products() -> pd.DataFrame:
    """Return the products with a local image that the grid joins did not use."""
    products: pd.DataFrame = (
        duckdb.connect()
        .execute(
            f"""
        SELECT id, brandName AS brand, articleType.typeName AS product_type,
               masterCategory.typeName AS category
        FROM read_parquet('{PRODUCTS / "styles_details.parquet"}')
        ORDER BY id
        """
        )
        .df()
    )
    products["image"] = [
        str(PRODUCTS / "images" / f"{product_id}.jpg") for product_id in products["id"]
    ]
    used: set[str] = {
        path for case in load_cases() for path in case.images.iloc[:, 0].tolist()
    }
    is_free: list[bool] = [
        path not in used and Path(path).is_file() for path in products["image"]
    ]
    return products.loc[is_free]


def make_unseen_case(
    name: str,
    candidates: pd.DataFrame,
    label_column: str,
    labels: tuple[str, ...],
    condition: str,
) -> JoinCase:
    """Draw the images from all ``candidates``, also those that match no label."""
    sample: pd.DataFrame = candidates.sample(n=IMAGE_COUNT, random_state=SEED)
    matching: pd.DataFrame = sample.loc[sample[label_column].isin(labels)]
    return JoinCase(
        name=name,
        left=pd.DataFrame({label_column: list(labels)}),
        # Only the image path: the true label must never reach the engine.
        images=pd.DataFrame({"image": sample["image"].tolist()}),
        condition=condition,
        key_column=label_column,
        gold=frozenset(
            (label, Path(path).name)
            for label, path in zip(
                matching[label_column], matching["image"], strict=True
            )
        ),
        run_nested=False,
    )


def load_unseen_cases() -> list[JoinCase]:
    products: pd.DataFrame = load_products()
    product_type: pd.Series = pd.Series(products["product_type"])
    is_backpack: pd.Series = (product_type == "Backpacks") & products["brand"].isin(
        BACKPACK_BRANDS
    )
    frequent_types: tuple[str, ...] = tuple(product_type.value_counts().head(20).index)
    brand_condition: str = (
        "Does the image show a product of the brand {brand}? {image:image}"
    )
    return [
        make_unseen_case(
            "watch_brand",
            products.loc[product_type == "Watches"],
            "brand",
            WATCH_BRANDS,
            brand_condition,
        ),
        make_unseen_case(
            "backpack_brand",
            products.loc[is_backpack],
            "brand",
            BACKPACK_BRANDS,
            brand_condition,
        ),
        make_unseen_case(
            "rare_type",
            products.loc[~product_type.isin(frequent_types)],
            "product_type",
            RARE_TYPES,
            "Does the image show a product of the type {product_type}? {image:image}",
        ),
        make_unseen_case(
            "category",
            products.loc[products["category"].isin(CATEGORIES)],
            "category",
            CATEGORIES,
            "Does the product in the image belong to the category {category}? "
            "{image:image}",
        ),
    ]


@contextmanager
def run_cache(run: int) -> Iterator[None]:
    """Give one run its own folder inside the project's API cache."""
    project_cache: Path = proxy.CACHE_PATH
    proxy.CACHE_PATH = project_cache / f"join_unseen_run_{run}"
    try:
        yield
    finally:
        proxy.CACHE_PATH = project_cache


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=int, required=True)
    run: int = parser.parse_args().run
    config: Config = load_config()
    setup_logging(config)
    with run_cache(run):
        run_grid(load_unseen_cases(), LLMClient(config), RESULTS_CSV, run=run)


if __name__ == "__main__":
    main()
