"""Evaluate the packaged model formats using Python arithmetic."""

from math import exp, fsum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from credit_demo.schemas import CreditFeatures


class ModelArtifact(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    format_version: Literal[1]
    columns: tuple[tuple[str, str | None], ...]

    def encode(self, features: CreditFeatures) -> list[int]:
        values = features.model_dump()
        return [
            values[name] if category is None else int(values[name] == category)
            for name, category in self.columns
        ]


class LogisticArtifact(ModelArtifact):
    model_id: Literal["logistic"]
    weights: tuple[float, ...]
    intercept: float

    def score(self, features: CreditFeatures) -> float:
        encoded = self.encode(features)
        logit = self.intercept + fsum(
            weight * value for weight, value in zip(self.weights, encoded, strict=True)
        )
        exp_neg_abs = exp(-abs(logit))
        if logit >= 0:
            return 1 / (1 + exp_neg_abs)
        return exp_neg_abs / (1 + exp_neg_abs)


# A float leaf stores P(label=1). A branch stores feature index, threshold, and child indices.
TreeNode = Annotated[float, Field(ge=0, le=1)] | tuple[int, float, int, int]


def tree_score(nodes: tuple[TreeNode, ...], encoded: list[int]) -> float:
    node = nodes[0]
    while not isinstance(node, float):
        feature, threshold, left, right = node
        node = nodes[left if encoded[feature] <= threshold else right]
    return node


class ForestArtifact(ModelArtifact):
    model_id: Literal["forest"]
    trees: tuple[tuple[TreeNode, ...], ...] = Field(min_length=1)

    def score(self, features: CreditFeatures) -> float:
        encoded = self.encode(features)
        return fsum(tree_score(tree, encoded) for tree in self.trees) / len(self.trees)


CreditArtifact = LogisticArtifact | ForestArtifact
ArtifactParser = TypeAdapter(Annotated[CreditArtifact, Field(discriminator="model_id")])
