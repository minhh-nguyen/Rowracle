"""SemBench E-Commerce Q6 (not in the handout): classify products from their image.

Type: semantic classification on images, written as a ``sem_map``.

Original (SemBench/files/ecomm/queries/q6.toml):
    SELECT id, SEM_CLASSIFY(<instruction>, image, [<five categories>]) AS category
    FROM images

The full table has 20,397 rows, so this runs on up to ``ROWS_PER_CATEGORY`` random
products of each category. Metric: adjusted rand index, as in SemBench.
"""

from pathlib import Path
from typing import cast

import pandas as pd

from benchmark.ecomm_q3 import adjusted_rand_index
from rowracle.api.rowracle import Rowracle
from rowracle.benchmark import QueryBenchmark
from rowracle.config import PROJECT_ROOT
from rowracle.llm.client import LLMClient

DATA: Path = PROJECT_ROOT / "SemBench/files/ecomm/data/fashion_product_images"
ROWS_PER_CATEGORY: int = 10
SEED: int = 0

INSTRUCTION: str = (
    "Based solely on the image of the product, classify the product into one category. "
    "Dress: a one-piece outer garment that is worn on the torso and hangs down over "
    "the legs. "
    "Bottomwear: clothing worn on the lower part of the body, such as trousers, jeans, "
    "skirts, shorts and leggings. "
    "Socks: clothing worn on the feet. "
    "Topwear: clothing worn on the upper part of the body, such as shirts, blouses, "
    "t-shirts and jackets. "
    "Innerwear: clothing worn beneath outer garments, such as underwear, bras and "
    "undershirts. "
    "Image: {image:image}"
)
CATEGORIES: str = "one of Dress, Bottomwear, Socks, Topwear, Innerwear"


def load_products() -> pd.DataFrame:
    """Return the sample with the columns id, image (path) and gold category."""
    products: pd.DataFrame = pd.read_parquet(
        DATA / "styles_details.parquet",
        columns=["id", "masterCategory", "subCategory"],
    )
    master: pd.Series = cast(pd.Series, products["masterCategory"].str.get("typeName"))
    sub: pd.Series = cast(pd.Series, products["subCategory"].str.get("typeName"))
    products = products.assign(gold=sub)
    is_apparel: pd.Series = (master == "Apparel") & ~sub.isin(
        ["Saree", "Apparel Set", "Loungewear and Nightwear"]
    )
    images: list[str] = [
        str(DATA / "images" / f"{product_id}.jpg") for product_id in products["id"]
    ]
    products = products.assign(image=images)
    # Some products have no image file.
    has_image: pd.Series = cast(
        pd.Series, products["image"].map(lambda path: Path(path).is_file())
    )
    apparel: pd.DataFrame = cast(pd.DataFrame, products.loc[is_apparel & has_image])
    sample: pd.DataFrame = apparel.sample(frac=1, random_state=SEED)
    balanced: pd.DataFrame = sample.groupby("gold").head(ROWS_PER_CATEGORY)
    return cast(pd.DataFrame, balanced[["id", "image", "gold"]])


def run_q6(products: pd.DataFrame, client: LLMClient) -> pd.DataFrame:
    """Plan: TableScan -> SemMap -> Project(id, category)."""
    return (
        # The gold column never enters the plan.
        Rowracle.from_frame(cast(pd.DataFrame, products[["id", "image"]]), client)
        .sem_map(INSTRUCTION, {"category": CATEGORIES})
        .project("id", "category")
        .execute()
    )


def evaluate(result: pd.DataFrame, products: pd.DataFrame) -> tuple[float, float]:
    """Return (adjusted rand index, share of rows with the right category)."""
    joined: pd.DataFrame = result.merge(products[["id", "gold"]], on="id")
    predicted: pd.Series = (
        joined["category"].fillna("unknown").astype(str).str.strip().str.lower()
    )
    gold: pd.Series = joined["gold"].str.lower()
    return adjusted_rand_index(gold, predicted), float((gold == predicted).mean())


class EcommQ6Benchmark(QueryBenchmark[pd.DataFrame, tuple[float, float]]):
    name = "ecomm_q6"

    def scores(self, metrics: tuple[float, float]) -> dict[str, float]:
        ari, accuracy = metrics
        return {"ari": ari, "accuracy": accuracy}

    def load_data(self) -> pd.DataFrame:
        return load_products()

    def run_plan(self, data: pd.DataFrame, client: LLMClient) -> pd.DataFrame:
        return run_q6(data, client)

    def evaluate(self, result: pd.DataFrame, data: pd.DataFrame) -> tuple[float, float]:
        return evaluate(result, data)

    def format_metrics(self, metrics: tuple[float, float]) -> str:
        ari, accuracy = metrics
        return f"ari={ari:.2f} accuracy={accuracy:.2f}"


def main() -> None:
    EcommQ6Benchmark().run()


if __name__ == "__main__":
    main()
