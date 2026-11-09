"""
FastAPI backend for the Suno Care Digits-in-Noise hearing screening test, driven by Bolna.
"""
import logging
from typing import Annotated

from fastapi import FastAPI, Depends, HTTPException, BackgroundTasks, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from sqlalchemy.orm import Session

from models import get_db
from schemas import HearingTestRequest, HearingTestResponse
from services import HearingTestService
from config import TEST_EXPIRY_MINUTES, PUBLIC_BASE_URL, MIN_TRIALS, MAX_TRIALS, INSTRUCTION_TEXT, FINISHED_TEXT

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Suno Care Digits-in-Noise API",
    description="Backend for the Digits-in-Noise hearing screening test over Bolna voice calls",
    version="3.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["Health"])
async def health_check():
    return {"status": "healthy", "service": "Suno Care Digits-in-Noise API"}


@app.post("/hearing-test", response_model=HearingTestResponse, tags=["Hearing Test"])
@app.post("/hearing_test", response_model=HearingTestResponse, include_in_schema=False)
def hearing_test(
    body: HearingTestRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    background_tasks: BackgroundTasks
):
    """
    The only endpoint Bolna calls.

    - First call: `{"language": "hindi"}` starts a test and returns the first audio_url.
    - Every next call: `{"test_id": "...", "user_answer": "695"}` scores the answer and returns
      the next audio_url, or, once the test is over, is_finished=true with hearing_score and recommendation.

    The test runs at least 3 and at most 5 trials, stopping after 3 when the score is already good.
    """
    logger.info(f"hearing_test call: test_id={body.test_id}, user_answer={body.user_answer}, language={body.language}")
    try:
        test = HearingTestService.handle(
            db, body.test_id, body.user_answer, body.language, body.phone, body.call_id
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    background_tasks.add_task(HearingTestService.cleanup_expired_tests, TEST_EXPIRY_MINUTES)

    current = test.trials[-1]
    answered = [trial for trial in test.trials if trial["correct"] is not None]
    base_url = (PUBLIC_BASE_URL or str(request.base_url)).rstrip("/")
    return HearingTestResponse(
        test_id=test.id,
        is_finished=test.is_finished,
        message=FINISHED_TEXT if test.is_finished else INSTRUCTION_TEXT,
        audio_url=None if test.is_finished else f"{base_url}/audio/{test.id}/{current['trial']}.mp3",
        trial=current["trial"],
        min_trials=MIN_TRIALS,
        max_trials=MAX_TRIALS,
        trials_completed=len(answered),
        correct_trials=test.correct_trials,
        last_answer_correct=answered[-1]["correct"] if answered else None,
        language=test.language,
        hearing_score=test.final_score,
        interpretation=test.interpretation,
        recommendation=test.recommendation
    )


@app.api_route("/audio/{test_id}/{trial}.mp3", methods=["GET", "HEAD"], tags=["Audio"])
def get_trial_audio(test_id: str, trial: int, db: Annotated[Session, Depends(get_db)]):
    """Merged triplet audio for one trial of a test."""
    try:
        mp3 = HearingTestService.get_trial_audio(db, test_id, trial)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return Response(content=mp3, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=600"})


@app.get("/test-status/{test_id}", tags=["Debug"])
def get_test_status(test_id: str, db: Annotated[Session, Depends(get_db)]):
    """Full state of a test, including the expected digits of every trial. For debugging only."""
    try:
        test = HearingTestService.get_test(db, test_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))

    return {
        "test_id": test.id,
        "phone": test.phone,
        "call_id": test.call_id,
        "language": test.language,
        "correct_trials": test.correct_trials,
        "is_finished": test.is_finished,
        "hearing_score": test.final_score,
        "interpretation": test.interpretation,
        "recommendation": test.recommendation,
        "trials": test.trials,
        "created_at": test.created_at.isoformat(),
        "updated_at": test.updated_at.isoformat()
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")
