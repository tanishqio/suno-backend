"""
Pydantic models for request/response validation.
"""
from pydantic import BaseModel, Field
from typing import Optional, Union


class HearingTestRequest(BaseModel):
    """
    Single request Bolna sends for every step of the test.
    First call: only language. Every later call: test_id and user_answer.
    """
    test_id: Optional[str] = Field(None, description="Test identifier from the previous response; omit to start a test")
    user_answer: Optional[Union[str, int]] = Field(None, description="Digits the user pressed, e.g. '695' or '6 9 5'")
    language: Optional[str] = Field(None, description="'hindi' or 'english' (also accepts 'hi', 'en', 'Hindi'); random if unknown")
    phone: Optional[str] = Field(None, description="Caller phone number, stored for reference")
    call_id: Optional[str] = Field(None, description="Bolna call id, stored for reference")


class HearingTestResponse(BaseModel):
    """State of the test after this call."""
    test_id: str
    is_finished: bool = Field(..., description="True once the test is over; stop calling the tool")
    message: str = Field(..., description="What to tell the user next")
    audio_url: Optional[str] = Field(None, description="Absolute URL of the triplet audio to play; null when finished")
    trial: int = Field(..., description="Trial number of audio_url, or of the last trial when finished")
    min_trials: int
    max_trials: int
    trials_completed: int
    correct_trials: int
    last_answer_correct: Optional[bool] = Field(None, description="Whether the most recent answer was correct")
    language: str
    hearing_score: Optional[float] = Field(None, description="Percentage of trials correct, set when finished")
    interpretation: Optional[str] = Field(None, description="'good', 'mild_difficulty' or 'needs_doctor', set when finished")
    recommendation: Optional[str] = Field(None, description="Recommendation text, set when finished")
