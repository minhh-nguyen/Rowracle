# Match airlines to images of their logos.
# File: files/mmqa/query/bigquery/q7.sql
#
# SELECT t.Airlines, i.uri
# FROM mmqa.tampa_international_airport t, mmqa.images i
# WHERE AI.IF(
#   STRUCT(
#       "You will be provided with an airline name and an image. ",
#       "Determine if the image shows the logo of the airline. ",
#       "Airline: ", t.Airlines, ", Image: ", i.uri
#   )
# );

import json
from pathlib import Path

import pandas as pd

from aidm_semantic_query.api.dataset import Dataset
from aidm_semantic_query.benchmark import QueryBenchmark, precision_recall
from aidm_semantic_query.config import PROJECT_ROOT
from aidm_semantic_query.llm.client import LLMClient
from aidm_semantic_query.sem_ops import ImagePrefilter
from aidm_semantic_query.sem_ops.common import IMAGE_SUFFIXES
from aidm_semantic_query.sem_ops.prefilter import SiglipPrefilter

DATA: Path = PROJECT_ROOT / "SemBench/files/mmqa/data/sf_100"
TAMPA_AIRPORT: Path = DATA / "tampa_international_airport.csv"
GROUND_TRUTH: Path = PROJECT_ROOT / "SemBench/files/mmqa/query/natural_language/q7.json"


def run_q7(
    airport_df: pd.DataFrame,
    client: LLMClient,
    prefilter: ImagePrefilter | None = None,
) -> pd.DataFrame:
    """Plan: SemJoin(airline, image) -> Project(Airlines, uri).

    The question in q7.json only asks about airlines with destinations in Europe.
    This plan deliberately skips that filter, so non-European airlines with a
    matching logo count as false positives and lower precision.
    """
    images_df: pd.DataFrame = pd.DataFrame(
        {
            "uri": [
                str(path)
                for path in sorted((DATA / "images").iterdir())
                if path.suffix.lower() in IMAGE_SUFFIXES
            ]
        }
    )
    images_ds: Dataset = Dataset.from_frame(images_df, client)
    airlines_ds: Dataset = Dataset.from_frame(airport_df, client)

    return (
        airlines_ds.sem_join(
            join_data=images_ds,
            join_prompt="Determine if the image shows the logo of the airline. "
            "Airline: {Airlines}, Image: {uri:image}",
            verify=True,
            prefilter=prefilter,
        )
        .project("Airlines", "uri")
        .execute()
    )


def evaluate(result: pd.DataFrame) -> tuple[float, float]:
    """Compare (airline, image file name) pairs with the ground truth."""
    gold_rows: list[list[str]] = json.loads(GROUND_TRUTH.read_text())["ground_truth"]
    gold: set[tuple[str, str]] = {(airline, name) for airline, name in gold_rows}
    # The ground truth holds file names only, the result holds full paths.
    returned: set[tuple[str, str]] = {
        (airline, Path(uri).name)
        for airline, uri in zip(result["Airlines"], result["uri"], strict=True)
    }
    return precision_recall(returned, gold)


class MmqaQ7Benchmark(QueryBenchmark[pd.DataFrame, tuple[float, float]]):
    name = "mmqa_q7"
    variant = "siglip_k5"

    def __init__(self) -> None:
        self.prefilter: SiglipPrefilter = SiglipPrefilter(top_k=5)

    def scores(self, metrics: tuple[float, float]) -> dict[str, float]:
        precision, recall = metrics
        return {"precision": precision, "recall": recall}

    def load_data(self) -> pd.DataFrame:
        return pd.read_csv(TAMPA_AIRPORT)

    def run_plan(self, data: pd.DataFrame, client: LLMClient) -> pd.DataFrame:
        return run_q7(data, client, self.prefilter)

    def evaluate(self, result: pd.DataFrame, data: pd.DataFrame) -> tuple[float, float]:
        return evaluate(result)

    def format_metrics(self, metrics: tuple[float, float]) -> str:
        precision, recall = metrics
        return f"precision={precision:.4f} recall={recall:.4f}"


def main() -> None:
    MmqaQ7Benchmark().run()


if __name__ == "__main__":
    main()
