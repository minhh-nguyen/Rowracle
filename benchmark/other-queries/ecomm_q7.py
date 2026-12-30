"""SemBench E-Commerce Q7 (not in the handout): pairs of products, same type and brand.

Type: text x text semantic self-join after a relational filter.

Original (SemBench/files/ecomm/queries/q7.toml): all pairs of products priced at $5 or
less where both products are of the same category and from the same brand, based on
their descriptions. As in SemBench's gold answer, a product also pairs with itself.

A self-join over 8,095 cheap products is too large, so this runs on a sample: for the
``NUM_BRANDS`` most frequent brands, ``PRODUCTS_PER_TYPE`` products of each of their
``TYPES_PER_BRAND`` most frequent types. Same brand with another type is a hard negative.
"""

from pathlib import Path
from typing import NamedTuple, cast

import pandas as pd

from benchmark.ecomm_q1 import description_of
from rowracle.api.rowracle import Rowracle
from rowracle.benchmark import QueryBenchmark, precision_recall
from rowracle.config import PROJECT_ROOT
from rowracle.llm.client import LLMClient

STYLES_DETAILS: Path = (
    PROJECT_ROOT
    / "SemBench/files/ecomm/data/fashion_product_images/styles_details.parquet"
)
MAX_PRICE: int = 500
NUM_BRANDS: int = 4
TYPES_PER_BRAND: int = 3
PRODUCTS_PER_TYPE: int = 2
SEED: int = 0

INSTRUCTION: str = (
    "These two products are of the same category and from the same brand, based on "
    "their names and descriptions. "
    "Product 1: {name_1}. {description_1} "
    "Product 2: {name_2}. {description_2}"
)


class Q7Metrics(NamedTuple):
    precision: float
    recall: float
    f1: float
    #: F1 without the (product, itself) pairs, which are easy and raise the F1.
    f1_distinct: float


def load_products() -> pd.DataFrame:
    """Return the sampled products with their gold brand and type."""
    products: pd.DataFrame = pd.read_parquet(
        STYLES_DETAILS,
        columns=[
            "id",
            "price",
            "brandName",
            "articleType",
            "productDisplayName",
            "productDescriptors",
        ],
    )
    products = cast(pd.DataFrame, products.loc[products["price"] <= MAX_PRICE])
    products = products.assign(
        name=products["productDisplayName"],
        description=products["productDescriptors"].map(description_of),
        article_type=products["articleType"].str.get("typeName"),
    )
    # One row per (brand, type) with enough products, the largest groups first.
    group_sizes: pd.Series = cast(
        pd.Series, products.groupby(["brandName", "article_type"]).size()
    )
    groups: pd.DataFrame = (
        group_sizes.rename("size")
        .reset_index()
        .query("size >= @PRODUCTS_PER_TYPE")
        .sort_values("size", ascending=False, kind="stable")
    )
    brand_stats: pd.DataFrame = groups.groupby("brandName").agg(
        types=("article_type", "count"), size=("size", "sum")
    )
    brands: list[str] = (
        brand_stats.query("types >= @TYPES_PER_BRAND")
        .sort_values("size", ascending=False, kind="stable")
        .head(NUM_BRANDS)
        .index.tolist()
    )
    samples: list[pd.DataFrame] = []
    for brand in brands:
        of_brand: pd.DataFrame = cast(
            pd.DataFrame, groups.loc[groups["brandName"] == brand]
        )
        for article_type in of_brand.head(TYPES_PER_BRAND)["article_type"]:
            group: pd.DataFrame = cast(
                pd.DataFrame,
                products.loc[
                    (products["brandName"] == brand)
                    & (products["article_type"] == article_type)
                ],
            )
            samples.append(group.sample(PRODUCTS_PER_TYPE, random_state=SEED))
    columns: list[str] = [
        "id",
        "price",
        "name",
        "description",
        "brandName",
        "article_type",
    ]
    return cast(pd.DataFrame, pd.concat(samples)[columns])


def one_side(products: pd.DataFrame, suffix: str, client: LLMClient) -> Rowracle:
    """One input of the self-join: the visible columns, renamed with ``suffix``."""
    visible: pd.DataFrame = cast(
        pd.DataFrame, products[["id", "price", "name", "description"]]
    )
    return Rowracle.from_frame(visible.add_suffix(suffix), client).where(
        f"price{suffix} <= {MAX_PRICE}"
    )


def run_q7(products: pd.DataFrame, client: LLMClient) -> pd.DataFrame:
    """Plan: Filter(price) on both sides -> SemJoin -> Project(id_1, id_2)."""
    return (
        one_side(products, "_1", client)
        .sem_join(one_side(products, "_2", client), INSTRUCTION)
        .project("id_1", "id_2")
        .execute()
    )


def gold_pairs(products: pd.DataFrame) -> set[tuple[str, str]]:
    """Ordered pairs with the same brand and type; computed from the hidden labels."""
    labels: pd.DataFrame = cast(
        pd.DataFrame, products[["id", "brandName", "article_type"]]
    )
    pairs: pd.DataFrame = labels.merge(
        labels, on=["brandName", "article_type"], suffixes=("_1", "_2")
    )
    return set(zip(pairs["id_1"], pairs["id_2"], strict=True))


def f1_score(precision: float, recall: float) -> float:
    total: float = precision + recall
    return 2 * precision * recall / total if total else 0.0


def evaluate(result: pd.DataFrame, products: pd.DataFrame) -> Q7Metrics:
    gold: set[tuple[str, str]] = gold_pairs(products)
    returned: set[tuple[str, str]] = set(
        zip(result["id_1"], result["id_2"], strict=True)
    )
    precision, recall = precision_recall(returned, gold)
    distinct: tuple[float, float] = precision_recall(
        {pair for pair in returned if pair[0] != pair[1]},
        {pair for pair in gold if pair[0] != pair[1]},
    )
    return Q7Metrics(
        precision, recall, f1_score(precision, recall), f1_score(*distinct)
    )


class EcommQ7Benchmark(QueryBenchmark[pd.DataFrame, Q7Metrics]):
    name = "ecomm_q7"
    show_result = False

    def scores(self, metrics: Q7Metrics) -> dict[str, float]:
        return metrics._asdict()

    def load_data(self) -> pd.DataFrame:
        return load_products()

    def run_plan(self, data: pd.DataFrame, client: LLMClient) -> pd.DataFrame:
        return run_q7(data, client)

    def evaluate(self, result: pd.DataFrame, data: pd.DataFrame) -> Q7Metrics:
        return evaluate(result, data)

    def format_metrics(self, metrics: Q7Metrics) -> str:
        return (
            f"precision={metrics.precision:.2f} recall={metrics.recall:.2f} "
            f"f1={metrics.f1:.2f} f1_without_self_pairs={metrics.f1_distinct:.2f}"
        )


def main() -> None:
    EcommQ7Benchmark().run()


if __name__ == "__main__":
    main()
