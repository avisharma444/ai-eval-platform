from hashlib import sha256
from importlib.resources import files

from fastapi import APIRouter

from credit_demo.inference import ArtifactParser, CreditArtifact
from credit_demo.schemas import ModelId, PredictionRequest, PredictionResponse

router = APIRouter()


def _load_model(model_id: ModelId) -> tuple[CreditArtifact, str]:
    raw = files("credit_demo").joinpath("models", f"{model_id}.json").read_bytes()
    model = ArtifactParser.validate_json(raw)
    if model.model_id != model_id:
        raise ValueError(f"Packaged model does not match the {model_id} route")
    return model, f"sha256:{sha256(raw).hexdigest()}"


_logistic, _logistic_version = _load_model("logistic")
_forest, _forest_version = _load_model("forest")
MODEL_VERSIONS = {"logistic": _logistic_version, "forest": _forest_version}


@router.post("/predict/logistic")
def predict_logistic(request: PredictionRequest) -> PredictionResponse:
    return PredictionResponse(
        score=_logistic.score(request.features),
        model_id="logistic",
        model_version=_logistic_version,
    )


@router.post("/predict/forest")
def predict_forest(request: PredictionRequest) -> PredictionResponse:
    return PredictionResponse(
        score=_forest.score(request.features),
        model_id="forest",
        model_version=_forest_version,
    )
