# Suno Care Digits-in-Noise API

FastAPI backend for the Suno Care Digits-in-Noise hearing screening test. Bolna calls **one endpoint**, `POST /hearing-test`, for every step. The backend plays three noisy spoken digits per trial, scores the digits the caller types on the keypad, and decides when the test is over.

## The `hearing_test` endpoint

`POST /hearing-test` (also reachable as `/hearing_test`)

| Call | Body | Backend does |
|---|---|---|
| First | `{"language": "hindi"}` | Creates a test, picks 3 different random digits (1–9) with one random noisy recording each, and returns `test_id` and `audio_url` |
| Every next | `{"test_id": "…", "user_answer": "695"}` | Scores the answer against the stored triplet, then returns the next `audio_url` or the final result |

- `language` accepts `hindi`/`english` and variants like `Hindi`, `hi`, `en-IN`; anything else picks one at random. The whole test uses one language.
- `user_answer` accepts `"695"`, `"6 9 5"`, `"6,9,5"` or the number `695`. A trial is correct only when all three digits match in order.
- A call with a `test_id` but no digits returns the current trial again (same `audio_url`) without scoring. A call on a finished test returns the final result again.
- The correct digits never leave the server in this response, so the voice agent can't read them out.

### Trial rule

At least **3** and at most **5** trials. After trial 3 (and 4), the test stops early when the score so far is at or above **80%**. That only happens when every trial was correct. Otherwise it keeps going to 5 to confirm the result. Change `MIN_TRIALS`, `MAX_TRIALS` and `EARLY_STOP_SCORE` in `config.py`, or the rule itself in `HearingTestService.should_continue` (`services.py`).

### Response

```json
{
  "test_id": "8c0e…",
  "is_finished": false,
  "message": "Listen to the three numbers and press them on your phone keypad in the same order.",
  "audio_url": "https://your-app.onrender.com/audio/8c0e…/2.mp3",
  "trial": 2,
  "min_trials": 3,
  "max_trials": 5,
  "trials_completed": 1,
  "correct_trials": 1,
  "last_answer_correct": true,
  "language": "hindi",
  "hearing_score": null,
  "interpretation": null,
  "recommendation": null
}
```

When the test ends: `is_finished` is `true`, `audio_url` is `null`, `message` is `"The process is complete."`, and `hearing_score` (percent of trials correct), `interpretation` and `recommendation` are set:

| Score | `interpretation` |
|---|---|
| ≥ 80% | `good` |
| 50–79% | `mild_difficulty` |
| < 50% | `needs_doctor` |

The score is calculated only on the server; Bolna just forwards the keypresses.

### Other endpoints

- `GET /audio/{test_id}/{trial}.mp3` returns the merged trial audio that `audio_url` points to.
- `GET /test-status/{test_id}` returns full state, **including the correct digits**. It's for debugging; don't give it to the voice agent.
- `GET /health` is a health check. Interactive docs are at `/docs`.

## Bolna setup

Create a custom tool named `hearing_test` that sends `POST https://<your-app>/hearing-test` with JSON parameters `language`, `test_id` and `user_answer`. Map the final response's `hearing_score` and `recommendation` into `{{hearing_score}}` and `{{recommendation}}`.

## Audio

Recordings live in `noisy_audio(1to10)/{digit}_{Hindi|IndianEnglish}/{Female|Male|Unspecified}/*.wav`. At startup the backend indexes digits 1–9 for both languages, and startup fails if any digit has no files. Folders for 10 are ignored, because 10 can't be typed as one keypress. No recording is reused within a test.

For each trial, every clip is converted to mono, trimmed of leading and trailing silence, and normalized to the same loudness. The clips are joined with short gaps into a 64 kbps MP3 of about 3–7 seconds. It's built once when the trial starts and stored in the database. The few recordings in the dataset that can't be decoded are skipped, and another recording of the same digit is used.

## Configuration

Settings are in `config.py`. Environment variables:

| Variable | Purpose |
|---|---|
| `PUBLIC_BASE_URL` | Base for the absolute audio URLs, e.g. `https://your-app.onrender.com`. On Render it falls back to `RENDER_EXTERNAL_URL`, which Render sets automatically. Otherwise the request's host is used. |
| `DATABASE_URL` | SQLAlchemy URL, default `sqlite:///./hearing_tests.db`. Point it at Postgres to keep results across restarts. |

Unfinished tests idle for more than 10 minutes, and audio older than that, are deleted automatically.

## Running locally

Requires ffmpeg and ffprobe on PATH (`winget install Gyan.FFmpeg`, `brew install ffmpeg`, or `apt install ffmpeg`).

```bash
pip install -r requirements-dev.txt
uvicorn main:app --reload
pytest
python example_client.py            # simulated Bolna session
```

## Deploying to Render

The repo includes a `Dockerfile` that installs ffmpeg, plus a `render.yaml` blueprint. Create a **Web Service** from the repo with the Docker runtime and the Free instance type. No build or start command is needed. Render sets `PORT` and `RENDER_EXTERNAL_URL`, so audio URLs come out as `https://<service>.onrender.com/audio/...`.

On the free plan the service sleeps after about 15 minutes without traffic, and the first request then takes 30–60 seconds. Point a free UptimeRobot monitor at `/health` every 5 minutes to keep it awake for Bolna. Render's disk is temporary, so with SQLite, results are lost on each deploy or restart. Set `DATABASE_URL` to a Postgres database to keep them.
