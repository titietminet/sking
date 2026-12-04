import asyncio
import contextlib
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from .engine import RecommendationEngine, POLICY_VERSION
from .learning import PreferenceLearner

learner = PreferenceLearner(os.environ.get('SKING_STATE_DIR', Path(__file__).resolve().parents[1] / 'var'))
engine = RecommendationEngine(learner=learner)


@asynccontextmanager
async def lifespan(app):
    async def training_loop():
        while True:
            await asyncio.to_thread(learner.maybe_train)
            await asyncio.sleep(3600)
    task = asyncio.create_task(training_loop()) if os.environ.get('SKING_LEARN_FROM_FEEDBACK') == '1' else None
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(title='Sking Catalogue Recommendations', version='2.0.0', lifespan=lifespan)


class SkiProfile(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra='forbid')
    adulte: Literal[True] = True
    taille_cm: float = Field(ge=140, le=210)
    poids_kg: float = Field(ge=40, le=150)
    niveau: int = Field(ge=1, le=4)
    discipline: Literal['alpin', 'randonnee', 'snowboard'] = 'alpin'
    style: Literal['piste', 'all_mountain', 'freeride', 'freestyle']
    budget: float | None = Field(default=None, ge=100, le=10000)
    mode: Literal['duo', 'ski_only'] = 'duo'
    rythme: Literal['tranquille', 'equilibre', 'sportif'] = 'equilibre'
    priorite: Literal['equilibre', 'virages_courts', 'grandes_courbes', 'piste',
                      'neige_souple', 'neige_variable', 'neige_profonde'] = 'equilibre'
    norme_semelle: Literal['unknown', 'alpine', 'gripwalk', 'touring'] = 'unknown'
    semelle_mm: float | None = Field(default=None, ge=200, le=400)
    din: float | None = Field(default=None, ge=.5, le=20)
    priorite_rando: Literal['montee', 'equilibre', 'descente'] = 'equilibre'
    pointure_eu: float | None = Field(default=None, ge=34, le=52)
    inserts_tech: Literal['unknown', 'yes', 'no'] = 'unknown'
    inclure_chaussures: bool = False


class Feedback(BaseModel):
    model_config = ConfigDict(extra='forbid')
    token: str = Field(min_length=50, max_length=4096)
    rating: Literal[0, 1]
    consent: Literal[True]


@app.get('/health')
def health():
    return {'status': 'ok', 'policy_version': POLICY_VERSION, 'catalogue_products': len(engine.products()),
            'learning_active': engine.learning_enabled and learner.active}


@app.post('/recommendations')
def recommendations(profile: SkiProfile):
    if profile.style == 'freestyle' and profile.discipline != 'snowboard':
        raise HTTPException(status_code=422, detail='Le terrain freestyle est proposé pour le snowboard.')
    return engine.recommend(profile.model_dump())


@app.post('/feedback')
def feedback(event: Feedback):
    try:
        status = learner.feedback(event.token, event.rating)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {'saved': True, 'learning': status}
