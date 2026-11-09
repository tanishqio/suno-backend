import io
import os
import tempfile

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ["PUBLIC_BASE_URL"] = "https://suno-test.onrender.com"

from fastapi.testclient import TestClient
from pydub import AudioSegment

from main import app

client = TestClient(app)


def call(**body):
    response = client.post("/hearing-test", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def expected_digits(test_id):
    return client.get(f"/test-status/{test_id}").json()["trials"][-1]["digits"]


def fetch_audio(url):
    assert url.startswith("https://suno-test.onrender.com/audio/")
    response = client.get(url.removeprefix("https://suno-test.onrender.com"))
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/mpeg"
    return AudioSegment.from_file(io.BytesIO(response.content), format="mp3")


def run_test(answers, language="Hindi"):
    """Play a test answering right/wrong per trial; returns every response."""
    response = call(language=language)
    responses = [response]
    for answer in answers:
        assert not response["is_finished"]
        digits = expected_digits(response["test_id"])
        pressed = {"right": digits, "spaced": " ".join(digits), "wrong": digits[::-1]}[answer]
        response = call(test_id=response["test_id"], user_answer=pressed)
        responses.append(response)
    return responses


def test_first_call_returns_audio_without_answer():
    first = call(language="Hindi")
    assert first["trial"] == 1 and not first["is_finished"]
    assert first["language"] == "hindi"
    assert "expected_digits" not in first
    assert first["last_answer_correct"] is None
    assert len(fetch_audio(first["audio_url"])) > 1000
    digits = expected_digits(first["test_id"])
    assert len(digits) == 3 and len(set(digits)) == 3 and "0" not in digits


def test_stops_after_three_when_all_correct():
    responses = run_test(["right", "spaced", "right"])
    final = responses[-1]
    assert final["is_finished"] and final["audio_url"] is None
    assert final["message"] == "The process is complete."
    assert final["trials_completed"] == 3 and final["hearing_score"] == 100.0
    assert final["interpretation"] == "good" and final["recommendation"]


def test_continues_to_five_when_not_clearly_good():
    responses = run_test(["right", "wrong", "right", "right", "wrong"])
    assert [r["trial"] for r in responses[:-1]] == [1, 2, 3, 4, 5]
    assert [r["last_answer_correct"] for r in responses[1:]] == [True, False, True, True, False]
    for response in responses[:-1]:
        fetch_audio(response["audio_url"])
    final = responses[-1]
    assert final["is_finished"] and final["trials_completed"] == 5
    assert final["hearing_score"] == 60.0 and final["interpretation"] == "mild_difficulty"

    trials = client.get(f"/test-status/{final['test_id']}").json()["trials"]
    files = [path for trial in trials for path in trial["files"]]
    assert len(files) == len(set(files))
    assert all(path.lower().startswith(f"{trial['digits'][i]}_hindi") for trial in trials for i, path in enumerate(trial["files"]))


def test_poor_score_needs_doctor():
    final = run_test(["wrong"] * 5, language="english")[-1]
    assert final["is_finished"] and final["hearing_score"] == 0.0
    assert final["interpretation"] == "needs_doctor" and final["language"] == "english"


def test_call_without_answer_replays_current_trial_and_finished_test_is_stable():
    first = call(language="en")
    again = call(test_id=first["test_id"])
    assert again["trial"] == 1 and again["audio_url"] == first["audio_url"]

    final = run_test(["right"] * 3)[-1]
    assert call(test_id=final["test_id"], user_answer="123") == final


def test_numeric_answer_and_unknown_test():
    first = call(language="hindi")
    digits = expected_digits(first["test_id"])
    assert call(test_id=first["test_id"], user_answer=int(digits))["last_answer_correct"] is True
    assert client.post("/hearing-test", json={"test_id": "missing", "user_answer": "123"}).status_code == 404
    assert client.get("/audio/missing/1.mp3").status_code == 404
