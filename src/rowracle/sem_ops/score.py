import pandas as pd

from rowracle.llm.client import LLMClient


def sem_score(
    df: pd.DataFrame,
    instruction: str,
    client: LLMClient,
) -> pd.DataFrame: ...


# TODO
