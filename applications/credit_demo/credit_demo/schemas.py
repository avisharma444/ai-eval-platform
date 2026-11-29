from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# All accepted integers are exactly representable by the forest's float32 input.
PositiveInteger = Annotated[int, Field(gt=0, le=2**24)]
ModelId = Literal["logistic", "forest"]


class CreditFeatures(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    checking_status: Literal["A11", "A12", "A13", "A14"]
    duration_months: PositiveInteger
    credit_history: Literal["A30", "A31", "A32", "A33", "A34"]
    purpose: Literal["A40", "A41", "A42", "A43", "A44", "A45", "A46", "A47", "A48", "A49", "A410"]
    credit_amount: PositiveInteger
    savings_status: Literal["A61", "A62", "A63", "A64", "A65"]
    employment_since: Literal["A71", "A72", "A73", "A74", "A75"]
    installment_rate: PositiveInteger
    other_debtors: Literal["A101", "A102", "A103"]
    residence_since: PositiveInteger
    property: Literal["A121", "A122", "A123", "A124"]
    other_installment_plans: Literal["A141", "A142", "A143"]
    housing: Literal["A151", "A152", "A153"]
    existing_credits: PositiveInteger
    job: Literal["A171", "A172", "A173", "A174"]
    dependents: PositiveInteger
    telephone: Literal["A191", "A192"]
    foreign_worker: Literal["A201", "A202"]


class PredictionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    features: CreditFeatures


class PredictionResponse(BaseModel):
    score: float = Field(ge=0, le=1)
    model_id: ModelId
    model_version: str
