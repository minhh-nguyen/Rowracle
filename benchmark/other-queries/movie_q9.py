"""SemBench Movie Q9 (not in the handout): score the reviews of one movie from 1 to 5.

Type: semantic scoring (ranking). The engine has no ``sem_score``, so this is a
``sem_map`` with a numeric output column.

Original (SemBench/files/movie/query/bigquery/Q9.sql):
    SELECT reviewId, AI.SCORE((<rubrics>, reviewText)) AS reviewScore
    FROM movie.reviews WHERE id = 'ant_man_and_the_wasp_quantumania';

Metric: Spearman rank correlation with the critic's original score (SemBench ranks
this query too). The score is never sent to the model.
"""

from pathlib import Path
from typing import cast

import pandas as pd

from rowracle.api.rowracle import Rowracle
from rowracle.benchmark import QueryBenchmark
from rowracle.config import PROJECT_ROOT
from rowracle.llm.client import LLMClient

REVIEWS_CSV: Path = PROJECT_ROOT / "SemBench/files/movie/data/sf_2000/Reviews.csv"
MOVIE_ID: str = "ant_man_and_the_wasp_quantumania"

INSTRUCTION: str = (
    "Score from 1 to 5 how much did the reviewer like the movie based on the rubrics. "
    "5: Very positive. Strong positive sentiment, indicating high satisfaction. "
    "4: Positive. Noticeably positive sentiment, indicating general satisfaction. "
    "3: Neutral. Expresses no clear positive or negative sentiment. "
    "2: Negative. Noticeably negative sentiment, but without strong anger. "
    "1: Very negative. Strong negative sentiment, indicating high dissatisfaction. "
    "Review: {reviewText}"
)


def run_q9(reviews: pd.DataFrame, client: LLMClient) -> pd.DataFrame:
    """Plan: TableScan -> Filter(movie) -> SemMap -> Project(reviewId, score)."""
    return (
        Rowracle.from_frame(
            cast(pd.DataFrame, reviews[["id", "reviewId", "reviewText"]]), client
        )
        .where(f"id = '{MOVIE_ID}'")
        .sem_map(INSTRUCTION, {"score": "a number from 1 to 5"})
        .project("reviewId", "score")
        .execute()
    )


def gold_scores(reviews: pd.DataFrame) -> pd.DataFrame:
    """reviewId and the number before the slash in originalScore, e.g. "3.5/5"."""
    movie: pd.DataFrame = cast(pd.DataFrame, reviews.loc[reviews["id"] == MOVIE_ID])
    before_slash: pd.Series = movie["originalScore"].astype(str).str.split("/").str[0]
    gold: pd.Series = cast(pd.Series, pd.to_numeric(before_slash, errors="coerce"))
    return pd.DataFrame({"reviewId": movie["reviewId"], "gold": gold}).dropna()


def evaluate(result: pd.DataFrame, reviews: pd.DataFrame) -> tuple[float, int]:
    """Return (Spearman correlation, number of answers that are not a number)."""
    joined: pd.DataFrame = result.merge(gold_scores(reviews), on="reviewId")
    predicted: pd.Series = cast(
        pd.Series, pd.to_numeric(joined["score"], errors="coerce")
    )
    unusable: int = int(predicted.isna().sum())
    # Spearman is the Pearson correlation of the ranks (no scipy needed). An unusable
    # answer gets the neutral score.
    gold_ranks: pd.Series = cast(pd.Series, joined["gold"].rank())
    correlation: float = float(predicted.fillna(3).rank().corr(gold_ranks))
    return correlation, unusable


class MovieQ9Benchmark(QueryBenchmark[pd.DataFrame, tuple[float, int]]):
    name = "movie_q9"
    show_result = False

    def scores(self, metrics: tuple[float, int]) -> dict[str, float]:
        spearman, unusable = metrics
        return {"spearman": spearman, "unusable": unusable}

    def input_rows(self, data: pd.DataFrame) -> int:
        return len(data.loc[data["id"] == MOVIE_ID])

    def load_data(self) -> pd.DataFrame:
        return pd.read_csv(REVIEWS_CSV)

    def run_plan(self, data: pd.DataFrame, client: LLMClient) -> pd.DataFrame:
        return run_q9(data, client)

    def evaluate(self, result: pd.DataFrame, data: pd.DataFrame) -> tuple[float, int]:
        return evaluate(result, data)

    def format_metrics(self, metrics: tuple[float, int]) -> str:
        spearman, unusable = metrics
        return f"spearman={spearman:.2f} unusable_answers={unusable}"


def main() -> None:
    MovieQ9Benchmark().run()


if __name__ == "__main__":
    main()
