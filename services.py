"""
Business logic for hearing test management.
"""
import uuid
import random
from datetime import datetime, timedelta
from typing import Optional
import logging

from sqlalchemy.orm import Session
from models import HearingTest, TrialAudio, SessionLocal
from audio import build_trial_audio
from config import (
    DIGITS, DIGITS_PER_TRIAL, LANGUAGES, MIN_TRIALS, MAX_TRIALS,
    EARLY_STOP_SCORE, SCORE_BANDS
)

logger = logging.getLogger(__name__)


class HearingTestService:
    """Service for managing hearing tests."""

    @staticmethod
    def handle(db: Session, test_id: Optional[str], user_answer: Optional[str], language: Optional[str],
               phone: Optional[str], call_id: Optional[str]) -> HearingTest:
        """
        One step of the test for the single Bolna endpoint:
        no test_id starts a test, a test_id with an answer scores the current trial and moves on,
        and a test_id without digits (or a finished test) returns the current state unchanged.
        """
        if not test_id:
            return HearingTestService.create_test(db, language, phone, call_id)

        test = HearingTestService.get_test(db, test_id)
        pressed = "".join(char for char in str(user_answer or "") if char.isdigit())
        if test.is_finished or not pressed:
            return test
        return HearingTestService.submit_answer(db, test, pressed)

    @staticmethod
    def create_test(db: Session, language: Optional[str], phone: Optional[str], call_id: Optional[str]) -> HearingTest:
        """Create a new hearing test with its first trial ready."""
        test = HearingTest(
            id=str(uuid.uuid4()),
            phone=phone,
            call_id=call_id,
            language=HearingTestService.normalize_language(language),
            total_trials=MAX_TRIALS,
            correct_trials=0,
            trials=[]
        )
        db.add(test)
        HearingTestService._start_trial(db, test)
        db.commit()
        logger.info(f"Created hearing test {test.id} ({test.language}) for phone {phone}, call {call_id}")
        return test

    @staticmethod
    def normalize_language(value: Optional[str]) -> str:
        """Map whatever Bolna passes ('Hindi', 'hi', 'en-IN', 'English') to a recorded language."""
        value = (value or "").strip().lower()
        if value.startswith("hi") or "hindi" in value:
            return "hindi"
        if value.startswith("en") or "english" in value:
            return "english"
        return random.choice(LANGUAGES)

    @staticmethod
    def _start_trial(db: Session, test: HearingTest) -> None:
        """Pick a fresh random triplet and variants, and store its answer and merged audio."""
        digits = random.sample(DIGITS, DIGITS_PER_TRIAL)
        used = {path for trial in test.trials for path in trial["files"]}
        files, mp3 = build_trial_audio(test.language, digits, used)
        number = len(test.trials) + 1
        test.trials = [*test.trials, {
            "trial": number,
            "digits": "".join(str(digit) for digit in digits),
            "files": files,
            "pressed": None,
            "correct": None,
            "answered_at": None
        }]
        db.add(TrialAudio(test_id=test.id, trial=number, mp3=mp3))

    @staticmethod
    def should_continue(test: HearingTest) -> bool:
        """
        At least MIN_TRIALS, at most MAX_TRIALS. After the minimum, stop early once the
        score is at or above EARLY_STOP_SCORE; otherwise keep going to confirm the result.
        """
        answered = len(test.trials)
        if answered < MIN_TRIALS:
            return True
        if answered >= MAX_TRIALS:
            return False
        return test.correct_trials / answered * 100 < EARLY_STOP_SCORE

    @staticmethod
    def submit_answer(db: Session, test: HearingTest, pressed: str) -> HearingTest:
        """Score the current trial, then start the next one or finish the test."""
        current = test.trials[-1]
        is_correct = pressed == current["digits"]
        test.trials = [*test.trials[:-1], {
            **current,
            "pressed": pressed,
            "correct": is_correct,
            "answered_at": datetime.utcnow().isoformat()
        }]
        if is_correct:
            test.correct_trials += 1

        logger.info(f"Test {test.id} trial {current['trial']}: expected={current['digits']}, "
                    f"pressed={pressed}, correct={is_correct}")

        if HearingTestService.should_continue(test):
            HearingTestService._start_trial(db, test)
        else:
            test.final_score = round(test.correct_trials / len(test.trials) * 100, 1)
            _, test.interpretation, test.recommendation = next(
                band for band in SCORE_BANDS if test.final_score >= band[0]
            )
            test.is_finished = True
            logger.info(f"Test {test.id} finished. Score: {test.final_score}, Interpretation: {test.interpretation}")

        db.commit()
        return test

    @staticmethod
    def get_test(db: Session, test_id: str) -> HearingTest:
        test = db.query(HearingTest).filter(HearingTest.id == test_id).first()
        if not test:
            raise LookupError(f"Test {test_id} not found")
        return test

    @staticmethod
    def get_trial_audio(db: Session, test_id: str, trial: int) -> bytes:
        audio = db.query(TrialAudio).filter(TrialAudio.test_id == test_id, TrialAudio.trial == trial).first()
        if not audio:
            raise LookupError(f"No audio for test {test_id} trial {trial}")
        return audio.mp3

    @staticmethod
    def cleanup_expired_tests(expiry_minutes: int) -> None:
        """Delete unfinished tests idle for longer than expiry_minutes, and audio older than that."""
        cutoff = datetime.utcnow() - timedelta(minutes=expiry_minutes)
        db = SessionLocal()
        try:
            expired = db.query(HearingTest).filter(
                HearingTest.updated_at < cutoff,
                HearingTest.is_finished == False
            ).all()
            for test in expired:
                db.delete(test)
                logger.info(f"Deleted expired test {test.id}")
            db.query(TrialAudio).filter(TrialAudio.created_at < cutoff).delete()
            db.commit()
        finally:
            db.close()
