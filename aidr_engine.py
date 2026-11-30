"""
2ndOpinionAIDR
Build 010 - Multi-Specialty Intelligence Engine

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
BUILD = "010"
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
                        "specialties": SPECIALTIES
                    })
                )

            if path == "/v1/specialties":
                return self.send_json(
                    200,
                    response(True, "Available specialties", SPECIALTIES)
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
    print("=" * 55)

    try:
        server.serve_forever()

    except KeyboardInterrupt:
        print("\nShutting down AIDR...")

    finally:
        server.server_close()


if __name__ == "__main__":
    start_server()
