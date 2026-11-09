#!/bin/bash
# Walks through one Digits-in-Noise test with curl against the single /hearing-test endpoint. Needs jq.
# Usage: BASE_URL=https://your-app.onrender.com ./curl_examples.sh

BASE_URL=${BASE_URL:-http://localhost:8000}

echo "### First call: start the test"
RESPONSE=$(curl -s -X POST "$BASE_URL/hearing-test" -H "Content-Type: application/json" -d '{"language": "hindi"}')
echo "$RESPONSE" | jq .
TEST_ID=$(echo "$RESPONSE" | jq -r '.test_id')

while [ "$(echo "$RESPONSE" | jq -r '.is_finished')" != "true" ]; do
  # A real caller types what they hear; here we cheat and read the answer from the debug endpoint.
  DIGITS=$(curl -s "$BASE_URL/test-status/$TEST_ID" | jq -r '.trials[-1].digits')
  echo "### Answer $DIGITS"
  RESPONSE=$(curl -s -X POST "$BASE_URL/hearing-test" -H "Content-Type: application/json" \
    -d "{\"test_id\": \"$TEST_ID\", \"user_answer\": \"$DIGITS\"}")
  echo "$RESPONSE" | jq .
done
