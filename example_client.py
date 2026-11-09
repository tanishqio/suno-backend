"""
Simulates Bolna running one Digits-in-Noise test against the single /hearing-test endpoint.

Usage: python example_client.py [base_url]
"""
import random
import sys

import requests

BASE_URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"


def main():
    response = requests.post(f"{BASE_URL}/hearing-test", json={"language": "hindi"}).json()
    test_id = response["test_id"]
    print(f"Test {test_id} in {response['language']}")

    while not response["is_finished"]:
        size = len(requests.get(response["audio_url"]).content)
        expected = requests.get(f"{BASE_URL}/test-status/{test_id}").json()["trials"][-1]["digits"]
        pressed = expected if random.random() < 0.7 else "".join(random.sample("123456789", 3))
        print(f"Trial {response['trial']}: played {size} bytes, pressed {pressed}")
        response = requests.post(f"{BASE_URL}/hearing-test", json={"test_id": test_id, "user_answer": pressed}).json()
        print(f"  correct={response['last_answer_correct']}")

    print(f"{response['message']} Score {response['hearing_score']}% after {response['trials_completed']} trials "
          f"-> {response['interpretation']}: {response['recommendation']}")


if __name__ == "__main__":
    main()
