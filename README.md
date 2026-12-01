# 2ndOpinionAIDR

Local medical-intelligence orchestration service. It organizes a patient's
medical information into a structured second-opinion report — it does **not**
diagnose, prescribe, or replace professional medical care.

## Build 011 — AIDR Assistant (v0.11.0)

The conversational side of the engine. Ask it anything:

- `POST /v1/ask` — `{"question": "...", "patient_id": "..."}` (patient_id
  optional). Returns the answer, where it came from
  (`bundled knowledge`, `memory`, `patient summary`,
  `live weather (Open-Meteo)`, or `no-guess fallback`), and the safety
  notice. `GET /` now advertises it.
- It answers from a bundled knowledge base: what this system does, the
  15 specialties, what a second opinion is, how to prepare for a
  clinician visit, reports, evidence, disagreement detection, and
  Saul's ecosystem (FoxMail, CALL-VARS, the three-leg hub at 71 of 71,
  Call_VarsAI14, GeoFenceAI, WebsiteEngineeringSite, Ascension Engine,
  New Jerusalem AI, OmniWeaver, BlackLawAI). It has opinions — ask it
  which project is the best showcase.
- It remembers: ask it `remember ...` and it stores the fact in
  `aidr_memory.json` (user facts only — patient health data is never
  written there and still lives in memory only). Ask `what do you
  remember` to recall, or read `GET /v1/memory`.
- It never diagnoses or prescribes: any such question gets the guard
  answer, not a guess. Anything it does not know gets
  "I do not know that yet. I will not guess."
- Live weather for Flint, Michigan comes from Open-Meteo (keyless, no
  account, 4-second timeout). If the fetch fails it says so plainly.
  There is no live news feed in this build — it says that honestly
  instead of inventing headlines.
- With a `patient_id`, "summarize this patient" returns an organized
  summary (record and review counts, specialties involved, allergies
  and medications on file) — never a diagnosis.

Check it with `sh scripts/aidr-assistant-check.sh` (20 checks: the
assistant paths plus a patient/review/report regression).

## Build 010 — Multi-Specialty Intelligence Engine (v0.10.0)

Python 3.11+, standard library only — no dependencies to install.

## Run it

```bash
python3 aidr_engine.py
```

The service starts on `http://127.0.0.1:8765` (localhost only).

**Storage is in-memory only.** All patients, records, reviews, evidence,
and knowledge items disappear when the server stops. Use synthetic
demonstration data only.

All responses use the envelope
`{"success": true/false, "message": "...", "data": ..., "timestamp": ...,
"build": "010"}`.

## Endpoints

### Overview

- `GET /` — server info: build, status, and the 15 supported specialties.
- `GET /v1/specialties` — the 15 supported specialties (General Medicine,
  Internal Medicine, Cardiology, Neurology, Radiology, Oncology,
  Endocrinology, Gastroenterology, Pulmonology, Nephrology, Infectious
  Disease, Pharmacology, Psychiatry, Orthopedics, Emergency Medicine).

### Patients

- `POST /v1/patients` — create a patient: `name`, `age`, `date_of_birth`,
  `sex`, `medical_history`, `allergies`, `medications`. Returns 201.
- `GET /v1/patients` — list all patients.
- `GET /v1/patients/{id}` — one patient profile.
- `POST /v1/patients/{id}` — update a patient (name, age, date of birth,
  sex, medical history, allergies, medications).

```bash
curl -X POST http://127.0.0.1:8765/v1/patients \
  -H 'Content-Type: application/json' \
  -d '{"name":"Test Patient","age":45,"medical_history":["hypertension"],
       "allergies":["penicillin"],"medications":["lisinopril"]}'
```

### Medical records

- `POST /v1/patients/{id}/records` — add a record: `record_type`,
  `title`, `description`, `value`, `unit`, `reference_range`, `date`,
  `source`. Returns 201. Records are generic — no per-type validation.
- `GET /v1/patients/{id}/records` — all records for the patient.

### Specialist reviews

- `POST /v1/patients/{id}/reviews` — submit a specialist review:
  `specialty` (must be one of the 15), `reviewer`, `findings` (list of
  strings or `{"finding": ...}` objects), `questions`, `assessment`,
  `limitations`, `evidence_ids` (only ids that exist are kept). Returns
  201. Confidence is always "Not assessed" and status is "Submitted".
  An unsupported specialty returns 400 with the available list.
- `GET /v1/patients/{id}/reviews` — all reviews for the patient.

### Multi-specialty comparison and disagreement detection

- `GET /v1/patients/{id}/comparison` — groups reviews by specialty and
  splits findings into shared (named by more than one specialty) and
  single-specialty findings. Shared wording is explicitly not clinical
  agreement.
- `GET /v1/patients/{id}/disagreements` — every pair of reviews compared:
  shared terms, different terms, and `requires_human_review` when they
  differ. Different wording is explicitly not an automatic contradiction.

### The second-opinion report

- `GET /v1/patients/{id}/report` — the full report: patient summary,
  record count and records, specialist review count and reviews, the
  cross-specialty comparison, the disagreement analysis, linked evidence,
  missing information, clinical status, safety notice, and a SHA-256
  `integrity_hash` of the report.

### Timeline and FHIR-style export

- `GET /v1/patients/{id}/timeline` — records and reviews as events,
  oldest first.
- `GET /v1/patients/{id}/fhir` — a simplified FHIR-style Bundle: a
  Patient resource plus one DocumentReference per record. A prototype,
  not a claim of full HL7 FHIR conformance.

### Evidence library

- `POST /v1/evidence` — submit evidence manually: `title`, `source`,
  `url`, `publication_date`, `evidence_type`, `summary`, `limitations`.
  Returns 201 with `verified: false`.
- `GET /v1/evidence` — list all evidence.
- `POST /v1/evidence/{id}/verify` — record a review of a source:
  `{"verifier": "name"}` sets `verified: true` with who and when. This
  records who reviewed the source; it does not establish scientific
  validity.

There is **no live PubMed search in this build** — evidence is submitted
manually. The search/analyze/quality endpoints from Builds 005–009 are
gone.

### Knowledge library

- `POST /v1/knowledge` — add an item: `topic`, `specialty`, `content`,
  `evidence_ids`. Returns 201.
- `GET /v1/knowledge?q=...` — substring search across topic, specialty,
  and content.

The demonstration knowledge graph from Builds 008–009 is gone; the
knowledge library replaces it.

## What the report contains

- Patient summary (name, age, history, allergies, medications)
- Record count and the medical records
- Specialist review count and the reviews
- Cross-specialty comparison (shared vs single-specialty findings)
- Disagreement analysis (pairwise shared/different terms)
- Linked evidence (title, source, url, verified flag)
- Missing information (records, reviews, or evidence not yet submitted)
- Clinical status: requires review by qualified healthcare professionals
- Safety notice: organizes submitted information; no diagnosis, treatment
  plan, or medical recommendation
- SHA-256 integrity hash of the report

## Compatibility notes

- **No `/health` endpoint and no `/v1/review` endpoint in this build.**
  The Build 004 C++ connector cannot work against Build 010 at all — it
  relied on both. It needs a rewrite for the new patient/review routes.
- The patient model changed again: Build 009 used profile fields
  (first/last name, date of birth, emergency contact) and typed records;
  Build 010 uses a single `name`, `age`, and generic records under
  `/v1/patients/{id}/records`.
- The response envelope changed again: `{"success", "message", "data",
  "timestamp", "build"}` instead of Build 009's `{"ok", ...}`.

## Build 002 — C++ encrypted vault (`aidr_vault.cpp`)

Windows C++17 console app (Visual Studio 2022 / x64) for persistent,
encrypted medical case management. Menu:

1. Create Medical Case
2. List All Cases
3. Review Medical Case
4. Generate Structured Report
5. System Status
6. Save Database
0. Exit

Cases are stored in a binary format (signature `SOA2`, version 2, up to
10,000 cases) and encrypted with Windows DPAPI (`CryptProtectData`) into
`2ndOpinionAIDR_Data/2ndOpinionAIDR.vault`. Saves go through a temporary
file first and replace the vault atomically (`MoveFileExW`), so a failed
save never corrupts the existing vault. A corrupt vault locks the system
rather than overwriting anything. The audit log
(`2ndOpinionAIDR_Audit.log`) records events only — it deliberately
excludes medical information. Case IDs look like `SOA-20261130-120000-001`.

Build it on Windows (MSVC or MinGW):

```bash
x86_64-w64-mingw32-g++ -std=c++17 -O2 -static -o aidr_vault.exe aidr_vault.cpp -lcrypt32
```

Verified 2026-11-30: cross-compiles clean to a Windows exe (2.9 MB), and
the serialization round-trip was tested on Linux (two cases, including one
with empty fields, serialize and deserialize back identical; bad
signature, truncated data, and trailing data are all rejected). The exe
itself has not run on Windows yet — DPAPI encryption only works on a real
Windows machine, so the first run on Saul's laptop is still the live test.

The vault is standalone: it does not talk to the Python engine. The
Python engine (Build 010) keeps its own in-memory records.

## Vault mimics — Python and C# (`aidr_vault_mimic.py`, `vault-csharp/`)

The C++ vault (Build 002) reproduced in two more languages: same menu,
same case storage, same `SOA2` vault format, same audit events. Both
were verified 2026-11-30: each creates, lists, and reloads cases; each
loads a vault written by the other; a corrupt vault locks the system
(exit 2) in both.

- Python: `python3 aidr_vault_mimic.py` — standard library only. On
  Windows it calls real DPAPI via ctypes, so its vaults open in the C++
  program and vice versa. On Linux it stores the raw `SOA2` bytes as a
  documented fallback; a Linux-saved vault will not open in the C++
  program on Windows.
- C#: `dotnet run --project vault-csharp` — .NET 8 console app. Uses
  real DPAPI (`ProtectedData`) on Windows, with the same Linux fallback
  as the Python mimic. Note: `ProtectedData` takes no description, so
  the C# program's Windows vaults carry no DPAPI description, unlike
  the C++ ones — decryption works either way.

Neither mimic has run on Windows yet — the DPAPI round-trip with the C++
program is still the live test for Saul's laptop.

## Build 004 — C++ to Python connector (`aidr_connector.cpp`)

Windows C++ client (WinHTTP, no third-party libraries) built for the
Build 003–008 engine. It talks to `GET /health` and `POST /v1/review`,
neither of which exists in Build 010. **It is currently incompatible**
and needs a rewrite for the new routes before the C++ → Python round
trip works again.

Build it on Windows (MSVC or MinGW):

```bash
x86_64-w64-mingw32-g++ -std=c++17 -O2 -static -o aidr_connector.exe aidr_connector.cpp -lwinhttp
```

## Safety

This system organizes medical information. It does not diagnose, prescribe,
or replace professional medical care. Specialist assignments are requests,
not completed reviews. No AI models are connected. Evidence is submitted
manually and verification records only who looked at a source, not whether
it is valid. Shared findings across specialties are shared wording, not
clinical agreement, and differing findings are not automatic contradictions.
Records live only in memory and are gone when the server stops.

## Builds so far

- Build 002 — C++ vault with Windows DPAPI encrypted local storage
  (`aidr_vault.cpp`, `2ndOpinionAIDR.vault`) — complete. Verified
  2026-11-30: cross-compiles clean (2.9 MB exe), serialization
  round-trip tested, corruption rejected. Never run on Windows yet.
- Build 003 — Python engine v0.3.0 (kept locally as
  `aidr_engine_build003.py`; superseded).
- Build 004 — C++ to Python connector (WinHTTP; incompatible with
  Builds 009–010 — see above).
- Build 005 — Python engine v0.5.0 with PubMed evidence search (kept
  locally as `aidr_engine_build005.py`; superseded).
- Build 006 — Python engine v0.6.0 with claim matching (kept locally as
  `aidr_engine_build006.py`; superseded).
- Build 007 — Python engine v0.7.0 with evidence quality and conflict
  screening (kept locally as `aidr_engine_build007.py`; superseded).
- Build 008 — Python engine v0.8.0 with the demonstration knowledge
  graph and multi-specialty correlation (kept locally as
  `aidr_engine_build008.py`; superseded).
- Build 009 — Python engine v0.9.0 with patient profiles, medical
  records, FHIR-style export, and plain-language explanations (kept
  locally as `aidr_engine_build009.py`; superseded).
- Build 011 — Python engine v0.11.0, AIDR Assistant: conversational
  answers from bundled knowledge, remembered user facts in
  `aidr_memory.json`, live Flint weather via Open-Meteo, patient
  summaries, diagnosis/prescription guard, and the no-guess fallback
  (current).
- Build 010 — Python engine v0.10.0, multi-specialty intelligence engine:
  patients, records, specialist reviews, comparison, disagreement
  detection, evidence library with verification, knowledge library,
  integrity-hashed reports.
- Vault mimics — the Build 002 vault reproduced in Python
  (`aidr_vault_mimic.py`, stdlib only) and C# (`vault-csharp/`, .NET 8).
  Both verified 2026-11-30: create/list/reload, cross-load each other's
  vaults, corrupt vault locks the system. DPAPI on Windows; documented
  plaintext fallback on Linux. Never run on Windows yet.
