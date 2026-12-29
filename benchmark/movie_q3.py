"""Run SemBench Movie Q3 with the basic engine: count the positive reviews of taken_3.

Plan: TableScan(where id = 'taken_3') -> SemFilter; the script counts the kept rows.
The relational filter runs in DuckDB first, so only taken_3 reviews cost LLM requests.
The kept rows (not only their count) are needed to report precision and recall.

The query runs once per wording in ``INSTRUCTIONS``, to compare them.
Each request judges ``BATCH_SIZE`` reviews.

BigQuery original (SemBench/files/movie/query/bigquery/Q3.sql):
    SELECT COUNT(*) AS positive_review_cnt
    FROM movie.reviews AS r
    WHERE r.id = 'taken_3' AND AI.IF(('Determine if the following movie review is
    clearly positive, review: ', r.reviewText));
"""

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from aidm_semantic_query.api.sem_frame import SemFrame
from aidm_semantic_query.benchmark import (
    QueryBenchmark,
    precision_recall,
    relative_error,
)
from aidm_semantic_query.config import PROJECT_ROOT
from aidm_semantic_query.llm.client import LLMClient

REVIEWS_CSV: Path = PROJECT_ROOT / "SemBench/files/movie/data/sf_2000/Reviews.csv"
#: "clearly_positive" follows the SQL text; "overall_verdict" is closer to the gold label,
#: which is the critic's verdict. It was chosen on joker_2019 and star_wars, not on taken_3.
INSTRUCTIONS: dict[str, str] = {
    "clearly_positive": (
        "Determine if the following movie review is clearly positive. "
        "Review: {reviewText}"
    ),
    "overall_verdict": (
        "Is the critic's overall verdict on the movie positive, even if only mildly "
        "or with reservations? Review: {reviewText}"
    ),
}


#: Reviews judged by one request; 1 sends one request per review.
BATCH_SIZE: int = 10


@dataclass(frozen=True)
class Q3Metrics:
    predicted: int
    gold: int
    relative_error: float
    precision: float
    recall: float


def run_q3(reviews: pd.DataFrame, client: LLMClient, instruction: str) -> pd.DataFrame:
    """Return the taken_3 reviews that satisfy ``instruction``."""

    return (
        SemFrame.from_frame(reviews, client)
        .where("id = 'taken_3'")
        .sem_filter(instruction, batch_size=BATCH_SIZE)
        .execute()
    )


def evaluate(kept_reviews: pd.DataFrame, reviews_df: pd.DataFrame) -> Q3Metrics:
    """Compare the kept reviews with the gold positive reviews of taken_3."""
    # The label scoreSentiment is used only here, never sent to the model.
    gold_positive: pd.DataFrame = reviews_df.loc[
        (reviews_df["id"] == "taken_3") & (reviews_df["scoreSentiment"] == "POSITIVE")
    ]
    precision, recall = precision_recall(
        set(kept_reviews["reviewId"]), set(gold_positive["reviewId"])
    )
    # COUNT(*) counts rows, so the count uses rows and not distinct review ids.
    predicted: int = len(kept_reviews)
    gold: int = len(gold_positive)
    return Q3Metrics(
        predicted, gold, relative_error(predicted, gold), precision, recall
    )


class MovieQ3Benchmark(QueryBenchmark[pd.DataFrame, Q3Metrics]):
    show_result: bool = False
    name = "movie_q3"

    def __init__(self, wording: str) -> None:
        self.wording: str = wording
        # The batch size is part of the variant, so old runs are not mixed with these.
        self.variant = f"{wording}+batch{BATCH_SIZE}"

    def scores(self, metrics: Q3Metrics) -> dict[str, float]:
        return {
            "precision": metrics.precision,
            "recall": metrics.recall,
            "predicted": metrics.predicted,
            "gold": metrics.gold,
            "relative_error": metrics.relative_error,
        }

    def input_rows(self, data: pd.DataFrame) -> int:
        return len(data.loc[data["id"] == "taken_3"])

    def load_data(self) -> pd.DataFrame:
        # All rows are loaded into DuckDB; only the taken_3 rows reach the LLM.
        return pd.read_csv(REVIEWS_CSV)

    def run_plan(self, data: pd.DataFrame, client: LLMClient) -> pd.DataFrame:
        return run_q3(data, client, INSTRUCTIONS[self.wording])

    def evaluate(self, result: pd.DataFrame, data: pd.DataFrame) -> Q3Metrics:
        return evaluate(result, data)

    def format_metrics(self, metrics: Q3Metrics) -> str:
        return (
            f"[{self.wording}] predicted={metrics.predicted} gold={metrics.gold} "
            f"relative_error={metrics.relative_error:.2f} "
            f"precision={metrics.precision:.2f} recall={metrics.recall:.2f}"
        )


def main() -> None:
    for wording in INSTRUCTIONS:
        MovieQ3Benchmark(wording).run()


if __name__ == "__main__":
    main()
