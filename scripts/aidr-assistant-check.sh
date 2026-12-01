#!/bin/sh
# Local check for 2ndOpinionAIDR Build 011: the AIDR Assistant plus a
# regression pass over the Build 010 patient/review/report flow.
# Usage: sh scripts/aidr-assistant-check.sh
# Runs the engine in a temp directory (so aidr_memory.json stays out
# of the repo) on the normal port 8765. Exits non-zero on failure.
set -eu

cd "$(dirname "$0")/.."

RUN_DIR=$(mktemp -d /tmp/aidr_assistant_check.XXXXXX)
trap 'kill $SERVER_PID 2>/dev/null; rm -rf "$RUN_DIR"' EXIT INT TERM
cp aidr_engine.py "$RUN_DIR/"
cd "$RUN_DIR"

python3 aidr_engine.py > server.log 2>&1 &
SERVER_PID=$!
sleep 2

PASS=0
check() {
    # check <name> <grep-pattern> <file>
    if grep -q "$2" "$3"; then
        PASS=$((PASS + 1))
        echo "ok: $1"
    else
        echo "FAIL: $1"
        echo "--- server log ---"
        cat server.log
        exit 1
    fi
}

BASE=http://127.0.0.1:8765
ask() { curl -s -X POST "$BASE/v1/ask" -H 'Content-Type: application/json' -d "$1"; }

echo "== 1. Server up, Build 011 =="
curl -s "$BASE/" > root.json
check "build 011" '"build": "011"' root.json
check "assistant advertised" 'POST /v1/ask' root.json

echo "== 2. Assistant: bundled knowledge =="
ask '{"question":"What specialties do you support?"}' > a1.json
check "specialties answer" 'Cardiology' a1.json
check "specialties source" 'bundled knowledge' a1.json

ask '{"question":"Tell me about the three-leg hub"}' > a2.json
check "ecosystem answer" '71 of 71' a2.json

ask '{"question":"Which project is the best?"}' > a3.json
check "opinion answer" 'FoxMail' a3.json

echo "== 3. Assistant: no-guess fallback =="
ask '{"question":"What is the airspeed velocity of an unladen swallow?"}' > a4.json
check "no-guess fallback" 'I do not know that yet. I will not guess.' a4.json

echo "== 4. Assistant: medical guard =="
ask '{"question":"What do I have? Diagnose me."}' > a5.json
check "diagnosis refused" 'I do not diagnose' a5.json

ask '{"question":"Should I take penicillin?"}' > a6.json
check "prescription refused" 'I do not diagnose' a6.json

echo "== 5. Assistant: memory persists across sessions =="
ask '{"question":"remember my favourite colour is blue"}' > a7.json
check "remember stored" 'Remembered: my favourite colour is blue' a7.json
ask '{"question":"what do you remember"}' > a8.json
check "recall returns fact" 'my favourite colour is blue' a8.json
curl -s "$BASE/v1/memory" > mem.json
check "memory file served" 'my favourite colour is blue' mem.json
test -f aidr_memory.json && echo "ok: aidr_memory.json written on disk"

echo "== 6. Assistant: live weather (honest either way) =="
ask '{"question":"What is the weather in Flint?"}' > a9.json
if grep -q 'Live weather for Flint' a9.json; then
    echo "ok: live weather fetched"
    PASS=$((PASS + 1))
elif grep -q 'could not reach the live weather source' a9.json; then
    echo "ok: weather source unreachable, honest fallback given"
    PASS=$((PASS + 1))
else
    echo "FAIL: weather answer was neither live nor honest"
    cat a9.json
    exit 1
fi

echo "== 7. Assistant: news is honestly unavailable =="
ask '{"question":"What is in the news today?"}' > a10.json
check "news honesty" 'no live news feed' a10.json

echo "== 8. Regression: patient + review + report flow =="
curl -s -X POST "$BASE/v1/patients" -H 'Content-Type: application/json' \
  -d '{"name":"Test Patient","age":45,"medical_history":["hypertension"],"allergies":["penicillin"],"medications":["lisinopril"]}' > p.json
PATIENT_ID=$(python3 -c "import json; print(json.load(open('p.json'))['data']['patient_id'])")
check "patient created" 'Test Patient' p.json

curl -s -X POST "$BASE/v1/patients/$PATIENT_ID/reviews" -H 'Content-Type: application/json' \
  -d '{"specialty":"Cardiology","reviewer":"Dr Test","findings":["elevated blood pressure"],"questions":[],"assessment":"for clinician review","limitations":"none"}' > r.json
check "review submitted" 'Cardiology' r.json

curl -s "$BASE/v1/patients/$PATIENT_ID/report" > rep.json
check "report generated" 'Second-opinion report' rep.json
check "report integrity hash" 'integrity_hash' rep.json

echo "== 9. Assistant: patient summary (organized, not diagnosed) =="
ask "{\"question\":\"Summarize this patient for me\",\"patient_id\":\"$PATIENT_ID\"}" > a11.json
check "patient summary" 'Organized summary for Test Patient' a11.json
check "summary has no diagnosis" 'not a diagnosis' a11.json

echo ""
echo "ALL AIDR ASSISTANT CHECKS PASSED ($PASS checks)"
