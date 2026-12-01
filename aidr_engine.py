"""
2ndOpinionAIDR
Build 011 - Multi-Specialty Intelligence Engine + AIDR Assistant

Python 3.11+
Standard library only

Local development server:
http://127.0.0.1:8765

This is a research and decision-support prototype.
It does not diagnose, prescribe, or replace clinicians.
"""

from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs
from datetime import datetime, timezone
import json
import uuid
import hashlib
import threading


APP_NAME = "2ndOpinionAIDR"
BUILD = "011"
HOST = "127.0.0.1"
PORT = 8765

LOCK = threading.RLock()

PATIENTS = {}
RECORDS = {}
REVIEWS = {}
EVIDENCE = {}
KNOWLEDGE = {}

SPECIALTIES = [
    "General Medicine",
    "Internal Medicine",
    "Cardiology",
    "Neurology",
    "Radiology",
    "Oncology",
    "Endocrinology",
    "Gastroenterology",
    "Pulmonology",
    "Nephrology",
    "Infectious Disease",
    "Pharmacology",
    "Psychiatry",
    "Orthopedics",
    "Emergency Medicine"
]


def now():
    return datetime.now(timezone.utc).isoformat()


def make_id(prefix):
    return prefix + "_" + uuid.uuid4().hex[:12]


def response(status, message, data=None):
    return {
        "success": status,
        "message": message,
        "data": data if data is not None else {},
        "timestamp": now(),
        "build": BUILD
    }


def fingerprint(value):
    raw = json.dumps(
        value,
        sort_keys=True,
        default=str
    ).encode("utf-8")

    return hashlib.sha256(raw).hexdigest()


def safe_text(value, limit=5000):
    if value is None:
        return ""
    return str(value).strip()[:limit]


def get_patient(patient_id):
    return PATIENTS.get(patient_id)


def patient_records(patient_id):
    return [
        record for record in RECORDS.values()
        if record["patient_id"] == patient_id
    ]


def patient_reviews(patient_id):
    return [
        review for review in REVIEWS.values()
        if review["patient_id"] == patient_id
    ]


# --------------------------------------------------
# PATIENT MANAGEMENT
# --------------------------------------------------

def create_patient(data):
    patient_id = make_id("PAT")

    patient = {
        "patient_id": patient_id,
        "name": safe_text(data.get("name"), 150),
        "age": data.get("age"),
        "date_of_birth": safe_text(data.get("date_of_birth")),
        "sex": safe_text(data.get("sex"), 50),
        "medical_history": data.get("medical_history", []),
        "allergies": data.get("allergies", []),
        "medications": data.get("medications", []),
        "created": now(),
        "updated": now()
    }

    PATIENTS[patient_id] = patient
    return patient


def update_patient(patient_id, data):
    patient = get_patient(patient_id)

    if not patient:
        return None

    allowed = [
        "name",
        "age",
        "date_of_birth",
        "sex",
        "medical_history",
        "allergies",
        "medications"
    ]

    for key in allowed:
        if key in data:
            patient[key] = data[key]

    patient["updated"] = now()
    return patient


# --------------------------------------------------
# MEDICAL RECORD MANAGEMENT
# --------------------------------------------------

def add_record(patient_id, data):
    if not get_patient(patient_id):
        return None

    record_id = make_id("REC")

    record = {
        "record_id": record_id,
        "patient_id": patient_id,
        "record_type": safe_text(
            data.get("record_type", "general")
        ),
        "title": safe_text(data.get("title")),
        "description": safe_text(data.get("description")),
        "value": data.get("value"),
        "unit": safe_text(data.get("unit")),
        "reference_range": safe_text(
            data.get("reference_range")
        ),
        "date": safe_text(data.get("date")),
        "source": safe_text(data.get("source")),
        "created": now()
    }

    RECORDS[record_id] = record
    return record


# --------------------------------------------------
# EVIDENCE MANAGEMENT
# --------------------------------------------------

def add_evidence(data):
    evidence_id = make_id("EVD")

    evidence = {
        "evidence_id": evidence_id,
        "title": safe_text(data.get("title")),
        "source": safe_text(data.get("source")),
        "url": safe_text(data.get("url")),
        "publication_date": safe_text(
            data.get("publication_date")
        ),
        "evidence_type": safe_text(
            data.get("evidence_type", "unspecified")
        ),
        "summary": safe_text(data.get("summary"), 10000),
        "limitations": safe_text(
            data.get("limitations"), 5000
        ),
        "verified": False,
        "created": now()
    }

    EVIDENCE[evidence_id] = evidence
    return evidence


def verify_evidence(evidence_id, verifier):
    evidence = EVIDENCE.get(evidence_id)

    if not evidence:
        return None

    # Verification records who reviewed the source.
    # It does not automatically establish scientific validity.

    evidence["verified"] = True
    evidence["verified_by"] = safe_text(verifier, 150)
    evidence["verified_at"] = now()

    return evidence


# --------------------------------------------------
# KNOWLEDGE LIBRARY
# --------------------------------------------------

def add_knowledge(data):
    knowledge_id = make_id("KNW")

    item = {
        "knowledge_id": knowledge_id,
        "topic": safe_text(data.get("topic")),
        "specialty": safe_text(data.get("specialty")),
        "content": safe_text(data.get("content"), 10000),
        "evidence_ids": data.get("evidence_ids", []),
        "created": now()
    }

    KNOWLEDGE[knowledge_id] = item
    return item


def find_knowledge(query):
    query = safe_text(query).lower()

    results = []

    for item in KNOWLEDGE.values():
        searchable = (
            item["topic"] + " " +
            item["specialty"] + " " +
            item["content"]
        ).lower()

        if query and query in searchable:
            results.append(item)

    return results


# --------------------------------------------------
# AIDR ASSISTANT — conversational answers (Build 011)
# --------------------------------------------------
# The assistant answers questions from a bundled knowledge base,
# from facts the user asked it to remember, and from the organized
# information already stored for a patient. It never diagnoses,
# never prescribes, and never guesses: anything it does not know
# is answered with "I do not know that yet. I will not guess."
# Live weather comes from Open-Meteo (keyless, no account) with a
# short timeout; if the fetch fails the assistant says so plainly.
# There is no live news feed in this build — the assistant says
# that honestly instead of inventing headlines.
# Only user facts the user asked the assistant to remember are
# written to aidr_memory.json. Patient health data is never
# written there — it stays in memory only, as the README states.

MEMORY_FILE = "aidr_memory.json"

ASSISTANT_NO_GUESS = "I do not know that yet. I will not guess."

ASSISTANT_GUARD = (
    "I do not diagnose, prescribe, or replace professional medical "
    "care. I can organize the information you have submitted, explain "
    "what a second opinion is, and list what is still missing for a "
    "clinician to review — but any diagnosis or treatment decision "
    "belongs to a qualified healthcare professional."
)

# (keywords, answer) — bundled knowledge. The best-scoring entry
# wins; a question matching nothing gets the no-guess fallback.
ASSISTANT_KNOWLEDGE = [
    (
        ("who are you", "what are you", "your name", "introduce yourself"),
        "I am the AIDR Assistant, the conversational side of "
        "2ndOpinionAIDR. I organize medical information into structured "
        "second-opinion reports for clinician review. I was built by "
        "Saul as part of his portfolio of standalone programs. I do not "
        "diagnose or prescribe.",
    ),
    (
        ("what is aidr", "what do you do", "what does this do",
         "what is 2ndopinionaidr", "what is this system"),
        "2ndOpinionAIDR organizes a patient's medical information into "
        "a structured second-opinion report: patients, medical records, "
        "specialist reviews across 15 specialties, a cross-specialty "
        "comparison, disagreement detection, linked evidence, and a "
        "knowledge library. It never diagnoses or prescribes — the "
        "report is for a qualified clinician to review.",
    ),
    (
        ("specialties", "specialty"),
        "The 15 supported specialties are General Medicine, Internal "
        "Medicine, Cardiology, Neurology, Radiology, Oncology, "
        "Endocrinology, Gastroenterology, Pulmonology, Nephrology, "
        "Infectious Disease, Pharmacology, Psychiatry, Orthopedics, "
        "and Emergency Medicine.",
    ),
    (
        ("second opinion", "what is a second opinion"),
        "A second opinion is when another clinician reviews the same "
        "information — records, findings, and evidence — and gives an "
        "independent view. This system prepares that review: it "
        "organizes the information, compares what different specialties "
        "recorded, and flags where they differ so a clinician can look "
        "closer. It is not a diagnosis by itself.",
    ),
    (
        ("how do i prepare", "prepare for a visit", "prepare for a clinician",
         "what should i bring"),
        "In my opinion, the best preparation is organized information: "
        "a list of current medications and allergies, recent records "
        "with dates, and the specific questions you want answered, "
        "written down before the visit. That is exactly what this "
        "system is built to hold.",
    ),
    (
        ("report", "second-opinion report"),
        "The second-opinion report holds the patient summary, every "
        "medical record, every specialist review, the cross-specialty "
        "comparison, the disagreement analysis, linked evidence, a list "
        "of missing information, and a SHA-256 integrity hash. Fetch it "
        "at GET /v1/patients/{id}/report.",
    ),
    (
        ("evidence",),
        "Evidence is submitted manually — title, source, url, "
        "publication date, evidence type, summary, and limitations. "
        "Verification records who reviewed a source; it does not "
        "establish scientific validity. There is no live PubMed search "
        "in this build.",
    ),
    (
        ("knowledge library", "knowledge"),
        "The knowledge library holds topic items with a specialty, "
        "content, and linked evidence ids. Add one at POST /v1/knowledge "
        "and search it at GET /v1/knowledge?q=...",
    ),
    (
        ("disagreement", "disagree"),
        "Disagreement detection compares every pair of specialist "
        "reviews: shared terms, different terms, and a flag when they "
        "differ. Different wording is not an automatic contradiction — "
        "it means a clinician should review the context.",
    ),
    (
        ("foxmail",),
        "FoxMail is Saul's real, full-capable internet email and "
        "calendar system, like Outlook — Work, Personal, and "
        "Professional inboxes, multiple accounts, IMAP, signatures, "
        "auto-reply, and the Foxmail AI assistant inside. It is the "
        "polish bar for Saul's programs.",
    ),
    (
        ("call-vars", "callvars", "black fox"),
        "CALL-VARS is Saul's black fox AI assistant — it talks, "
        "listens, remembers, does FoxMath and FoxMail, and moves in "
        "3D to 7D space. The Android version is Call_VarsAI14.",
    ),
    (
        ("three-leg hub", "three leg hub", "hub"),
        "The three-leg hub is one screen for all three legs of Saul's "
        "code: Leg 1, his C++ projects; Leg 2, the Python runner that "
        "runs them side by side; Leg 3, the C# mimics. The last full "
        "run on November 29, 2026 passed 71 of 71.",
    ),
    (
        ("call_varsai14", "call varsai14", "android app", "call_vars ai14"),
        "Call_VarsAI14 is the triangle and VR C++ project turned into "
        "a real Android app — a talking character with voice, memory, "
        "3D to 7D space, camera vision, and live news and weather. It "
        "is built to make JARVIS pale in comparison.",
    ),
    (
        ("geofence",),
        "GeoFenceAI is Saul's geographical advertisement engine — it "
        "plays ads and commercials inside a square radius, with circle, "
        "square, and triangle fences.",
    ),
    (
        ("websiteengineeringsite", "website engineering", "architect"),
        "WebsiteEngineeringSite is Saul's website engineering project, "
        "with the Architect AI character inside.",
    ),
    (
        ("ascension",),
        "The Ascension Engine is one of Saul's C++ projects, with its "
        "own AscensionCharacter AI inside.",
    ),
    (
        ("new jerusalem",),
        "New Jerusalem AI is Saul's knowledge, inquiry, reasoning, "
        "reflection, and chronology system, with its own "
        "KnowledgeCharacter AI inside.",
    ),
    (
        ("omniweaver",),
        "OmniWeaver is Saul's universal AI integration and "
        "orchestration engine — it connects subsystems like Math, "
        "Memory, Observer, and Archive, and routes messages between "
        "them.",
    ),
    (
        ("blacklaw",),
        "BlackLawAI is Saul's legal intelligence and case-analysis "
        "engine — it organizes a case into facts, issues, evidence, "
        "and timelines, and answers questions about rights, evidence, "
        "and cases.",
    ),
    (
        ("who built you", "who made you", "who is saul", "about saul"),
        "Saul built me. He started learning code in 2026 and has built "
        "a portfolio of standalone programs — FoxMail, CALL-VARS, the "
        "three-leg hub, this system, and more — each in its own GitHub "
        "repository with its own workflow.",
    ),
    (
        ("best project", "which project is the best", "favourite project",
         "favorite project", "showcase"),
        "In my opinion, FoxMail is the showcase — it is the polish bar "
        "everything else is measured against. CALL-VARS is the most "
        "ambitious character, and the three-leg hub is the best proof "
        "of the whole portfolio working together: 71 of 71 passing.",
    ),
    (
        ("what should i build", "what next", "opinion"),
        "In my opinion, the right next step is always one project at a "
        "time, each standalone in its own repository, finished and "
        "verified before the next one starts. That is how the portfolio "
        "got to 31 projects.",
    ),
    (
        ("news", "headlines", "what is happening"),
        "I have no live news feed in this build, so I will not invent "
        "headlines. I can answer from my bundled knowledge, from what "
        "you asked me to remember, or from the information stored for "
        "a patient.",
    ),
]


def load_assistant_memory():
    try:
        with open(MEMORY_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if isinstance(data, dict) and isinstance(
            data.get("facts"), list
        ):
            return data
    except (OSError, ValueError):
        pass
    return {"facts": []}


def save_assistant_memory(memory):
    with open(MEMORY_FILE, "w", encoding="utf-8") as handle:
        json.dump(memory, handle, indent=2)


def remember_fact(text):
    memory = load_assistant_memory()
    fact = safe_text(text, 500)
    if not fact:
        return "There was nothing to remember."
    memory["facts"].append({
        "fact": fact,
        "remembered": now()
    })
    save_assistant_memory(memory)
    return "Remembered: " + fact


def recall_facts():
    memory = load_assistant_memory()
    facts = memory.get("facts", [])
    if not facts:
        return "I have not remembered anything yet."
    lines = ["Here is what I remember:"]
    for entry in facts:
        lines.append("- " + entry.get("fact", ""))
    return "\n".join(lines)


def live_weather():
    """Keyless live weather for Flint, Michigan (Open-Meteo).

    Returns a sentence, or None when the fetch fails — the caller
    then answers honestly instead of inventing weather.
    """
    try:
        import urllib.request

        url = (
            "https://api.open-meteo.com/v1/forecast?"
            "latitude=42.98&longitude=-83.69&current="
            "temperature_2m,relative_humidity_2m,wind_speed_10m,"
            "weather_code&temperature_unit=fahrenheit&"
            "wind_speed_unit=mph&timezone=America%2FDetroit"
        )
        request = urllib.request.Request(url, headers={
            "User-Agent": "2ndOpinionAIDR-assistant"
        })
        with urllib.request.urlopen(request, timeout=4) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        current = data.get("current", {})
        if "temperature_2m" not in current:
            return None
        codes = {
            0: "clear sky", 1: "mainly clear", 2: "partly cloudy",
            3: "overcast", 45: "fog", 48: "fog",
            51: "light drizzle", 53: "drizzle", 55: "dense drizzle",
            61: "light rain", 63: "rain", 65: "heavy rain",
            71: "light snow", 73: "snow", 75: "heavy snow",
            80: "light rain showers", 81: "rain showers",
            82: "violent rain showers", 95: "thunderstorms",
        }
        condition = codes.get(
            current.get("weather_code"), "changing conditions"
        )
        return (
            "Live weather for Flint, Michigan, fetched just now from "
            "Open-Meteo: {temp}F, {cond}, humidity {hum}%, wind "
            "{wind} mph.".format(
                temp=current.get("temperature_2m"),
                cond=condition,
                hum=current.get("relative_humidity_2m"),
                wind=current.get("wind_speed_10m"),
            )
        )
    except Exception:
        return None


def answer_question(question, patient_id=None):
    """Answer one question. Returns (answer, source)."""
    text = safe_text(question, 2000)
    if not text:
        return ("Ask me a question — about this system, a patient "
                "summary, or Saul's projects.", "assistant")
    lower = text.lower()

    if lower.startswith("remember "):
        return (remember_fact(text[9:]), "memory")

    if lower in ("recall", "what do you remember",
                 "what do you remember about me"):
        return (recall_facts(), "memory")

    if lower.startswith("what time") or lower.startswith("what is the time"):
        return ("The current time is " + now() + " (UTC).", "assistant")

    # Medical guard: never diagnose, never prescribe.
    guard_terms = (
        "diagnose", "diagnosis", "prescribe", "prescription for me",
        "do i have", "what do i have", "should i take", "can i take",
        "treat me", "cure my", "what is wrong with me",
    )
    if any(term in lower for term in guard_terms):
        return (ASSISTANT_GUARD, "safety guard")

    if "weather" in lower:
        weather = live_weather()
        if weather:
            return (weather, "live weather (Open-Meteo)")
        return (
            "I could not reach the live weather source just now, so I "
            "will not guess the weather. " + ASSISTANT_NO_GUESS,
            "live weather (unavailable)",
        )

    # Patient summary: organize stored information, never interpret it.
    if patient_id and ("summar" in lower or "tell me about" in lower):
        patient = get_patient(patient_id)
        if patient:
            records = patient_records(patient_id)
            reviews = patient_reviews(patient_id)
            specialties = sorted({
                review["specialty"] for review in reviews
            })
            return (
                "Organized summary for {name} (age {age}): {rc} medical "
                "record(s), {vc} specialist review(s) across {spec}. "
                "Allergies on file: {alg}. Medications on file: {med}. "
                "This is an organized summary only — it is not a "
                "diagnosis and it needs a clinician's review.".format(
                    name=patient["name"] or "unnamed patient",
                    age=patient["age"],
                    rc=len(records),
                    vc=len(reviews),
                    spec=", ".join(specialties) if specialties else "no specialties yet",
                    alg=", ".join(patient["allergies"]) if patient["allergies"] else "none listed",
                    med=", ".join(patient["medications"]) if patient["medications"] else "none listed",
                ),
                "patient summary",
            )

    best_score = 0
    best_answer = None
    for keywords, answer in ASSISTANT_KNOWLEDGE:
        score = sum(1 for key in keywords if key in lower)
        if score > best_score:
            best_score = score
            best_answer = answer

    if best_answer is not None:
        return (best_answer, "bundled knowledge")

    return (ASSISTANT_NO_GUESS, "no-guess fallback")


# --------------------------------------------------
# SPECIALTY REVIEW ENGINE
# --------------------------------------------------

def create_specialist_review(patient_id, data):
    if not get_patient(patient_id):
        return None

    specialty = safe_text(data.get("specialty"))

    if specialty not in SPECIALTIES:
        return {
            "error": "Unsupported specialty",
            "available_specialties": SPECIALTIES
        }

    review_id = make_id("REV")

    findings = data.get("findings", [])
    questions = data.get("questions", [])
    evidence_ids = data.get("evidence_ids", [])

    valid_evidence = [
        evidence_id for evidence_id in evidence_ids
        if evidence_id in EVIDENCE
    ]

    review = {
        "review_id": review_id,
        "patient_id": patient_id,
        "specialty": specialty,
        "reviewer": safe_text(
            data.get("reviewer", "Unassigned")
        ),
        "findings": findings,
        "questions": questions,
        "assessment": safe_text(
            data.get("assessment"), 5000
        ),
        "limitations": safe_text(
            data.get("limitations"), 5000
        ),
        "evidence_ids": valid_evidence,
        "confidence": "Not assessed",
        "status": "Submitted",
        "created": now()
    }

    REVIEWS[review_id] = review
    return review


# --------------------------------------------------
# MULTI-SPECIALTY COMPARISON
# --------------------------------------------------

def compare_reviews(patient_id):
    if not get_patient(patient_id):
        return None

    reviews = patient_reviews(patient_id)

    if not reviews:
        return {
            "patient_id": patient_id,
            "total_reviews": 0,
            "message": "No specialist reviews available."
        }

    specialty_groups = {}

    for review in reviews:
        specialty = review["specialty"]

        specialty_groups.setdefault(
            specialty, []
        ).append(review)

    all_findings = {}

    for review in reviews:
        for finding in review.get("findings", []):

            if isinstance(finding, str):
                key = finding.strip().lower()
                original = finding

            elif isinstance(finding, dict):
                original = finding.get("finding", "")
                key = safe_text(original).lower()

            else:
                continue

            if not key:
                continue

            all_findings.setdefault(
                key,
                {
                    "finding": original,
                    "specialties": [],
                    "review_count": 0
                }
            )

            group = all_findings[key]

            if review["specialty"] not in group["specialties"]:
                group["specialties"].append(
                    review["specialty"]
                )

            group["review_count"] += 1

    shared_findings = []
    single_specialty_findings = []

    for finding in all_findings.values():
        if len(finding["specialties"]) > 1:
            shared_findings.append(finding)
        else:
            single_specialty_findings.append(finding)

    return {
        "patient_id": patient_id,
        "total_reviews": len(reviews),
        "specialties_involved": list(specialty_groups.keys()),
        "shared_findings": shared_findings,
        "single_specialty_findings": single_specialty_findings,
        "specialty_review_counts": {
            specialty: len(items)
            for specialty, items in specialty_groups.items()
        },
        "important_note": (
            "Shared wording does not establish clinical agreement. "
            "Specialist conclusions must be reviewed in context."
        )
    }


# --------------------------------------------------
# DISAGREEMENT DETECTION
# --------------------------------------------------

def detect_disagreements(patient_id):
    if not get_patient(patient_id):
        return None

    reviews = patient_reviews(patient_id)

    comparisons = []

    for i in range(len(reviews)):
        for j in range(i + 1, len(reviews)):

            first = reviews[i]
            second = reviews[j]

            first_findings = {
                safe_text(x).lower()
                for x in first["findings"]
                if isinstance(x, str)
            }

            second_findings = {
                safe_text(x).lower()
                for x in second["findings"]
                if isinstance(x, str)
            }

            shared = first_findings.intersection(
                second_findings
            )

            different = first_findings.symmetric_difference(
                second_findings
            )

            comparisons.append({
                "specialty_a": first["specialty"],
                "specialty_b": second["specialty"],
                "shared_terms": sorted(shared),
                "different_terms": sorted(different),
                "requires_human_review": bool(different),
                "interpretation": (
                    "Different recorded findings require "
                    "contextual review; they are not automatically "
                    "medical contradictions."
                )
            })

    return {
        "patient_id": patient_id,
        "comparisons": comparisons,
        "comparison_count": len(comparisons)
    }


# --------------------------------------------------
# EVIDENCE-LINKED REPORT
# --------------------------------------------------

def generate_second_opinion(patient_id):
    patient = get_patient(patient_id)

    if not patient:
        return None

    records = patient_records(patient_id)
    reviews = patient_reviews(patient_id)

    comparison = compare_reviews(patient_id)
    disagreements = detect_disagreements(patient_id)

    linked_evidence = {}

    for review in reviews:
        for evidence_id in review["evidence_ids"]:

            evidence = EVIDENCE.get(evidence_id)

            if evidence:
                linked_evidence[evidence_id] = {
                    "title": evidence["title"],
                    "source": evidence["source"],
                    "url": evidence["url"],
                    "verified": evidence["verified"]
                }

    report = {
        "report_id": make_id("RPT"),
        "patient_id": patient_id,
        "generated": now(),

        "patient_summary": {
            "name": patient["name"],
            "age": patient["age"],
            "medical_history": patient["medical_history"],
            "allergies": patient["allergies"],
            "medications": patient["medications"]
        },

        "record_count": len(records),
        "medical_records": records,

        "specialist_review_count": len(reviews),
        "specialist_reviews": reviews,

        "cross_specialty_comparison": comparison,
        "disagreement_analysis": disagreements,

        "linked_evidence": linked_evidence,

        "missing_information": [],

        "clinical_status": (
            "Requires review by qualified healthcare professionals."
        ),

        "safety_notice": (
            "This report organizes submitted information. "
            "It does not independently establish a diagnosis, "
            "treatment plan, or medical recommendation."
        )
    }

    if not records:
        report["missing_information"].append(
            "No medical records have been submitted."
        )

    if not reviews:
        report["missing_information"].append(
            "No specialist reviews have been submitted."
        )

    if not linked_evidence:
        report["missing_information"].append(
            "No linked evidence has been submitted."
        )

    report["integrity_hash"] = fingerprint(report)

    return report


# --------------------------------------------------
# PATIENT TIMELINE
# --------------------------------------------------

def patient_timeline(patient_id):
    if not get_patient(patient_id):
        return None

    events = []

    for record in patient_records(patient_id):
        events.append({
            "event_type": "Medical Record",
            "date": record["date"] or record["created"],
            "details": record["title"],
            "record_id": record["record_id"]
        })

    for review in patient_reviews(patient_id):
        events.append({
            "event_type": "Specialist Review",
            "date": review["created"],
            "details": review["specialty"],
            "review_id": review["review_id"]
        })

    return sorted(
        events,
        key=lambda x: x["date"]
    )


# --------------------------------------------------
# FHIR-STYLE EXPORT
# --------------------------------------------------

def export_fhir(patient_id):
    patient = get_patient(patient_id)

    if not patient:
        return None

    bundle = {
        "resourceType": "Bundle",
        "type": "collection",
        "timestamp": now(),
        "entry": []
    }

    bundle["entry"].append({
        "resource": {
            "resourceType": "Patient",
            "id": patient_id,
            "name": [{
                "text": patient["name"]
            }]
        }
    })

    for record in patient_records(patient_id):
        bundle["entry"].append({
            "resource": {
                "resourceType": "DocumentReference",
                "id": record["record_id"],
                "status": "current",
                "description": record["description"],
                "subject": {
                    "reference": "Patient/" + patient_id
                }
            }
        })

    return bundle


# --------------------------------------------------
# HTTP API
# --------------------------------------------------

class AIDRHandler(BaseHTTPRequestHandler):

    def send_json(self, status_code, payload):
        encoded = json.dumps(
            payload,
            indent=2,
            default=str
        ).encode("utf-8")

        self.send_response(status_code)
        self.send_header(
            "Content-Type",
            "application/json; charset=utf-8"
        )
        self.send_header(
            "Content-Length",
            str(len(encoded))
        )
        self.send_header(
            "Cache-Control",
            "no-store"
        )
        self.end_headers()

        self.wfile.write(encoded)

    def read_json(self):
        try:
            length = int(
                self.headers.get("Content-Length", 0)
            )

            if length > 1_000_000:
                raise ValueError("Request too large")

            raw = self.rfile.read(length)

            if not raw:
                return {}

            result = json.loads(raw)

            if not isinstance(result, dict):
                raise ValueError("JSON object required")

            return result

        except Exception:
            raise ValueError("Invalid JSON request")

    def do_GET(self):
        path = urlparse(self.path).path
        parts = path.strip("/").split("/")

        with LOCK:

            if path == "/":
                return self.send_json(
                    200,
                    response(True, APP_NAME, {
                        "build": BUILD,
                        "status": "Online",
                        "specialties": SPECIALTIES,
                        "assistant": "POST /v1/ask"
                    })
                )

            if path == "/v1/specialties":
                return self.send_json(
                    200,
                    response(True, "Available specialties", SPECIALTIES)
                )

            if path == "/v1/memory":
                return self.send_json(
                    200,
                    response(True, "Assistant memory",
                             load_assistant_memory())
                )

            if path == "/v1/patients":
                return self.send_json(
                    200,
                    response(True, "Patient list", list(PATIENTS.values()))
                )

            if path == "/v1/evidence":
                return self.send_json(
                    200,
                    response(True, "Evidence library", list(EVIDENCE.values()))
                )

            if path == "/v1/knowledge":
                query = parse_qs(urlparse(self.path).query)
                term = query.get("q", [""])[0]

                return self.send_json(
                    200,
                    response(True, "Knowledge results", find_knowledge(term))
                )

            if len(parts) >= 3 and parts[1] == "patients":
                patient_id = parts[2]

                if not get_patient(patient_id):
                    return self.send_json(
                        404,
                        response(False, "Patient not found")
                    )

                if len(parts) == 3:
                    return self.send_json(
                        200,
                        response(True, "Patient profile", get_patient(patient_id))
                    )

                if len(parts) == 4:

                    endpoint = parts[3]

                    if endpoint == "records":
                        return self.send_json(
                            200,
                            response(True, "Medical records", patient_records(patient_id))
                        )

                    if endpoint == "reviews":
                        return self.send_json(
                            200,
                            response(True, "Specialist reviews", patient_reviews(patient_id))
                        )

                    if endpoint == "timeline":
                        return self.send_json(
                            200,
                            response(True, "Patient timeline", patient_timeline(patient_id))
                        )

                    if endpoint == "comparison":
                        return self.send_json(
                            200,
                            response(True, "Specialty comparison", compare_reviews(patient_id))
                        )

                    if endpoint == "disagreements":
                        return self.send_json(
                            200,
                            response(True, "Disagreement analysis", detect_disagreements(patient_id))
                        )

                    if endpoint == "report":
                        return self.send_json(
                            200,
                            response(True, "Second-opinion report", generate_second_opinion(patient_id))
                        )

                    if endpoint == "fhir":
                        return self.send_json(
                            200,
                            response(True, "FHIR-style export", export_fhir(patient_id))
                        )

            return self.send_json(
                404,
                response(False, "Endpoint not found")
            )

    def do_POST(self):
        path = urlparse(self.path).path

        try:
            data = self.read_json()
        except ValueError as error:
            return self.send_json(
                400,
                response(False, str(error))
            )

        with LOCK:

            if path == "/v1/ask":
                answer, source = answer_question(
                    data.get("question", ""),
                    data.get("patient_id")
                )
                return self.send_json(
                    200,
                    response(True, "Assistant answer", {
                        "question": safe_text(data.get("question"), 2000),
                        "answer": answer,
                        "source": source,
                        "safety_notice": (
                            "This assistant organizes information. "
                            "It does not diagnose, prescribe, or "
                            "replace professional medical care."
                        )
                    })
                )

            if path == "/v1/patients":
                patient = create_patient(data)

                return self.send_json(
                    201,
                    response(True, "Patient created", patient)
                )

            if path == "/v1/evidence":
                evidence = add_evidence(data)

                return self.send_json(
                    201,
                    response(True, "Evidence submitted", evidence)
                )

            if path == "/v1/knowledge":
                item = add_knowledge(data)

                return self.send_json(
                    201,
                    response(True, "Knowledge item created", item)
                )

            if path.startswith("/v1/evidence/") and path.endswith("/verify"):
                evidence_id = path.split("/")[3]

                result = verify_evidence(
                    evidence_id,
                    data.get("verifier", "Unassigned")
                )

                if not result:
                    return self.send_json(
                        404,
                        response(False, "Evidence not found")
                    )

                return self.send_json(
                    200,
                    response(True, "Evidence review recorded", result)
                )

            parts = path.strip("/").split("/")

            if len(parts) >= 3 and parts[1] == "patients":
                patient_id = parts[2]

                if not get_patient(patient_id):
                    return self.send_json(
                        404,
                        response(False, "Patient not found")
                    )

                if len(parts) == 3:
                    updated = update_patient(patient_id, data)

                    return self.send_json(
                        200,
                        response(True, "Patient updated", updated)
                    )

                if len(parts) == 4:

                    endpoint = parts[3]

                    if endpoint == "records":
                        record = add_record(patient_id, data)

                        return self.send_json(
                            201,
                            response(True, "Record added", record)
                        )

                    if endpoint == "reviews":
                        review = create_specialist_review(
                            patient_id,
                            data
                        )

                        if review and "error" in review:
                            return self.send_json(
                                400,
                                response(False, review["error"], review)
                            )

                        return self.send_json(
                            201,
                            response(True, "Specialist review submitted", review)
                        )

            return self.send_json(
                404,
                response(False, "Endpoint not found")
            )

    def log_message(self, format, *args):
        print(
            "[AIDR " + BUILD + "] " +
            format % args
        )


# --------------------------------------------------
# APPLICATION STARTUP
# --------------------------------------------------

def start_server():
    server = HTTPServer(
        (HOST, PORT),
        AIDRHandler
    )

    print("=" * 55)
    print(APP_NAME)
    print("BUILD:", BUILD)
    print("STATUS: ONLINE")
    print("SERVER: http://" + HOST + ":" + str(PORT))
    print("SPECIALTY ENGINE: ACTIVE")
    print("EVIDENCE ENGINE: ACTIVE")
    print("COMPARISON ENGINE: ACTIVE")
    print("ASSISTANT ENGINE: ACTIVE (POST /v1/ask)")
    print("=" * 55)

    try:
        server.serve_forever()

    except KeyboardInterrupt:
        print("\nShutting down AIDR...")

    finally:
        server.server_close()


if __name__ == "__main__":
    start_server()
