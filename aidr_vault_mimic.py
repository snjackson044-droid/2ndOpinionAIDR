# ============================================================================
# 2ndOpinionAIDR — Build 002 — Python mimic of the C++ vault (aidr_vault.cpp)
#
# This is a line-for-line behavioral mimic of the C++ Build 002 vault:
# the same menu text, prompts, banners, audit events, error strings,
# binary serialization format (SOA2, version 2), and exit codes.
# Python 3, standard library only.
#
# ENCRYPTION — DPAPI vs. the Linux fallback:
#   * The C++ program encrypts the serialized database with Windows DPAPI
#     (CryptProtectData, description "2ndOpinionAIDR Build 002",
#     CurrentUser scope, UI forbidden).
#   * On Windows, this mimic calls the same DPAPI functions through ctypes
#     (crypt32.CryptProtectData / CryptUnprotectData, same description),
#     so vaults written by this mimic load in the C++ program on Windows,
#     and vaults written by the C++ program load here.
#   * On non-Windows systems (this Linux VM) DPAPI does not exist, so the
#     mimic writes the raw SOA2 serialized bytes to the .vault file as a
#     documented fallback. On load, a file starting with b"SOA2" is treated
#     as such a plaintext fallback vault and deserialized directly;
#     anything else goes through DPAPI-decrypt (which on Linux raises
#     "DPAPI decryption failed.").
#   * A Linux-saved fallback vault will NOT load in the C++ program on
#     Windows: the C++ program always DPAPI-decrypts the file, and the
#     raw SOA2 bytes are not a valid DPAPI blob, so decryption fails and
#     the C++ program locks with a critical vault error. Do not copy a
#     Linux-saved .vault file to a Windows machine expecting it to open.
#   * The status line still reads "Encryption: Windows DPAPI", exactly as
#     the C++ program prints it.
#
# Known platform differences (behavior is otherwise identical):
#   * Atomic save uses os.replace (atomic rename) instead of
#     MoveFileExW(MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH);
#     there is no explicit write-through flush.
#   * stdin/stdout/stderr are reconfigured to UTF-8 with surrogateescape
#     so arbitrary input bytes round-trip, mirroring the C++ program's
#     UTF-8 console code page on Windows.
#   * On EOF, readMenuChoice returns -1 and the main loop keeps printing
#     the menu and "Invalid selection." forever, exactly like the C++
#     program (its >> extraction fails forever on a dead stream). Feed
#     scripted stdin ending with option 0.
#
# The system does NOT diagnose or prescribe. It organizes information
# for clinician review. No medical content is ever written to the audit log.
# ============================================================================

import os
import re
import struct
import sys
from datetime import datetime

# ---------------------------------------------------------------------------
# Constants (match aidr_vault.cpp exactly)
# ---------------------------------------------------------------------------

APP_NAME = "2ndOpinionAIDR"
VAULT_VERSION = 2
MAX_CASES = 10000
MAX_FIELD_SIZE = 1024 * 1024            # 1 MB per field
MAX_VAULT_SIZE = 64 * 1024 * 1024       # 64 MB total vault

ROOT = "2ndOpinionAIDR_Data"
CASE_DIR = os.path.join(ROOT, "Cases")
VAULT_FILE = os.path.join(ROOT, "2ndOpinionAIDR.vault")
TEMP_FILE = os.path.join(ROOT, "2ndOpinionAIDR.tmp")
AUDIT_FILE = os.path.join(ROOT, "2ndOpinionAIDR_Audit.log")

_DPAPI_DESCRIPTION = "2ndOpinionAIDR Build 002"
_INT32_MIN = -2147483648
_INT32_MAX = 2147483647

# ---------------------------------------------------------------------------
# Output helpers (C++ std::cout / std::cerr equivalents)
# ---------------------------------------------------------------------------

def _out(text):
    sys.stdout.write(text)
    sys.stdout.flush()


def _err(text):
    sys.stderr.write(text)
    sys.stderr.flush()


# ---------------------------------------------------------------------------
# Medical case structure (field order matches the C++ struct)
# ---------------------------------------------------------------------------

class MedicalCase:
    def __init__(self, case_id="", patient_reference="", age=0, symptoms="",
                 onset="", frequency="", medical_history="", medications="",
                 allergies="", previous_tests="", patient_questions=""):
        self.case_id = case_id
        self.patient_reference = patient_reference
        self.age = age
        self.symptoms = symptoms
        self.onset = onset
        self.frequency = frequency
        self.medical_history = medical_history
        self.medications = medications
        self.allergies = allergies
        self.previous_tests = previous_tests
        self.patient_questions = patient_questions


# ---------------------------------------------------------------------------
# Global database (matches the C++ globals)
# ---------------------------------------------------------------------------

cases = []
database_loaded = False
database_corrupt = False


# ---------------------------------------------------------------------------
# Time and audit utilities
# ---------------------------------------------------------------------------

def current_time():
    # Local time, same format as the C++ currentTime().
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def audit(event):
    # Deliberately excludes medical information.
    try:
        with open(AUDIT_FILE, "a", encoding="utf-8") as f:
            f.write(current_time() + " | " + event + "\n")
    except OSError:
        _err("\nWARNING: Audit log unavailable.\n")


# ---------------------------------------------------------------------------
# Input utilities — a small C++ iostream-faithful reader.
#
# std::cin >> int skips leading whitespace (including newlines, so it reads
# across lines), accepts an optional sign plus digits ("12abc" -> 12, the
# rest of the line is then discarded by ignore()), and fails on anything
# else. std::getline reads one line. This class reproduces that over
# sys.stdin, including the C++ failure modes: on EOF, extraction fails
# forever and getline returns "".
# ---------------------------------------------------------------------------

class Cin:
    _WS = " \t\n\v\f\r"
    _INT_RE = re.compile(r"[+-]?\d+")

    def __init__(self):
        self._pending = ""
        self._eof = False

    def _fill(self):
        if self._eof:
            return
        line = sys.stdin.readline()
        if line == "":
            self._eof = True
        else:
            self._pending += line

    def getline(self):
        while True:
            idx = self._pending.find("\n")
            if idx >= 0:
                line = self._pending[:idx]
                self._pending = self._pending[idx + 1:]
                return line
            if self._eof:
                line = self._pending
                self._pending = ""
                return line
            self._fill()

    def extract_int(self):
        """Mimic `cin >> int`. Returns (True, value) or (False, None)."""
        while True:
            if not self._pending and not self._eof:
                self._fill()
            if not self._pending:
                return (False, None)
            if self._pending[0] in self._WS:
                self._pending = self._pending[1:]
                continue
            break
        m = self._INT_RE.match(self._pending)
        if m is None:
            # C++ consumes a leading sign, then fails with no digits.
            if self._pending[:1] in ("+", "-"):
                self._pending = self._pending[1:]
            return (False, None)
        text = m.group(0)
        self._pending = self._pending[len(text):]
        value = int(text)
        if value < _INT32_MIN or value > _INT32_MAX:
            # C++11: out-of-range extraction sets failbit.
            return (False, None)
        return (True, value)

    def ignore_to_eol(self):
        """Mimic cin.ignore(max, '\\n')."""
        while True:
            idx = self._pending.find("\n")
            if idx >= 0:
                self._pending = self._pending[idx + 1:]
                return
            if self._eof:
                self._pending = ""
                return
            self._pending = ""
            self._fill()


CIN = Cin()


def read_text(prompt):
    _out(prompt)
    return CIN.getline()


def read_integer(prompt):
    while True:
        _out(prompt)
        ok, value = CIN.extract_int()
        if ok:
            CIN.ignore_to_eol()
            if 0 <= value <= 130:
                return value
        else:
            CIN.ignore_to_eol()
        _out("Enter a valid number from 0 to 130.\n")


def read_menu_choice():
    ok, value = CIN.extract_int()
    if ok:
        CIN.ignore_to_eol()
        return value
    CIN.ignore_to_eol()
    return -1


# ---------------------------------------------------------------------------
# Filesystem initialization
# ---------------------------------------------------------------------------

def initialize_directories():
    os.makedirs(ROOT, exist_ok=True)
    os.makedirs(CASE_DIR, exist_ok=True)


# ---------------------------------------------------------------------------
# Binary serialization (format v2, identical to the C++ code)
# ---------------------------------------------------------------------------

def _write_u32(buf, value):
    buf += struct.pack("<I", value & 0xFFFFFFFF)


def _read_u32(data, pos):
    if pos + 4 > len(data):
        raise RuntimeError("Invalid binary data.")
    return struct.unpack_from("<I", data, pos)[0], pos + 4


def _write_string(buf, value):
    data = value.encode("utf-8", "surrogateescape")
    if len(data) > MAX_FIELD_SIZE:
        raise RuntimeError("Field too large.")
    _write_u32(buf, len(data))
    buf += data


def _read_string(data, pos):
    length, pos = _read_u32(data, pos)
    if length > MAX_FIELD_SIZE:
        raise RuntimeError("Invalid field length.")
    if pos + length > len(data):
        raise RuntimeError("Truncated record.")
    raw = data[pos:pos + length]
    return raw.decode("utf-8", "surrogateescape"), pos + length


def serialize_database():
    output = bytearray()
    # File signature: SOA2
    output += b"SOA2"
    _write_u32(output, VAULT_VERSION)
    _write_u32(output, len(cases))
    for c in cases:
        _write_string(output, c.case_id)
        _write_string(output, c.patient_reference)
        _write_u32(output, c.age)
        _write_string(output, c.symptoms)
        _write_string(output, c.onset)
        _write_string(output, c.frequency)
        _write_string(output, c.medical_history)
        _write_string(output, c.medications)
        _write_string(output, c.allergies)
        _write_string(output, c.previous_tests)
        _write_string(output, c.patient_questions)
        if len(output) > MAX_VAULT_SIZE:
            raise RuntimeError("Database too large.")
    return bytes(output)


def deserialize_database(data):
    if len(data) < 12 or len(data) > MAX_VAULT_SIZE:
        raise RuntimeError("Invalid database size.")
    if data[0:4] != b"SOA2":
        raise RuntimeError("Invalid vault signature.")
    pos = 4
    version, pos = _read_u32(data, pos)
    if version != VAULT_VERSION:
        raise RuntimeError("Unsupported vault version.")
    count, pos = _read_u32(data, pos)
    if count > MAX_CASES:
        raise RuntimeError("Invalid case count.")
    loaded = []
    for _ in range(count):
        case_id, pos = _read_string(data, pos)
        patient_reference, pos = _read_string(data, pos)
        age, pos = _read_u32(data, pos)
        if age > 130:
            raise RuntimeError("Invalid patient age.")
        symptoms, pos = _read_string(data, pos)
        onset, pos = _read_string(data, pos)
        frequency, pos = _read_string(data, pos)
        medical_history, pos = _read_string(data, pos)
        medications, pos = _read_string(data, pos)
        allergies, pos = _read_string(data, pos)
        previous_tests, pos = _read_string(data, pos)
        patient_questions, pos = _read_string(data, pos)
        if not case_id:
            raise RuntimeError("Missing case identifier.")
        loaded.append(MedicalCase(
            case_id=case_id,
            patient_reference=patient_reference,
            age=age,
            symptoms=symptoms,
            onset=onset,
            frequency=frequency,
            medical_history=medical_history,
            medications=medications,
            allergies=allergies,
            previous_tests=previous_tests,
            patient_questions=patient_questions,
        ))
    if pos != len(data):
        raise RuntimeError("Unexpected trailing database data.")
    return loaded


# ---------------------------------------------------------------------------
# Windows DPAPI encryption (real DPAPI on Windows via ctypes; raw SOA2
# fallback bytes elsewhere — see the header comment).
# ---------------------------------------------------------------------------

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _crypt32 = ctypes.windll.crypt32
    _kernel32 = ctypes.windll.kernel32

    class _DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD),
                    ("pbData", ctypes.POINTER(ctypes.c_ubyte))]

    _CRYPTPROTECT_UI_FORBIDDEN = 0x01

    _crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB), wintypes.LPCWSTR,
        wintypes.LPVOID, wintypes.LPVOID, wintypes.LPVOID,
        wintypes.DWORD, ctypes.POINTER(_DATA_BLOB)]
    _crypt32.CryptProtectData.restype = wintypes.BOOL
    _crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB), ctypes.POINTER(wintypes.LPWSTR),
        wintypes.LPVOID, wintypes.LPVOID, wintypes.LPVOID,
        wintypes.DWORD, ctypes.POINTER(_DATA_BLOB)]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL
    _kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    _kernel32.LocalFree.restype = wintypes.HLOCAL

    def _dpapi_encrypt(plaintext):
        in_blob = _DATA_BLOB(
            len(plaintext),
            (ctypes.c_ubyte * len(plaintext)).from_buffer_copy(plaintext))
        out_blob = _DATA_BLOB()
        ok = _crypt32.CryptProtectData(
            ctypes.byref(in_blob), _DPAPI_DESCRIPTION,
            None, None, None,
            _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out_blob))
        if not ok:
            raise RuntimeError("Windows DPAPI encryption failed.")
        try:
            addr = ctypes.cast(out_blob.pbData, ctypes.c_void_p).value
            return bytes(ctypes.string_at(addr, out_blob.cbData))
        finally:
            _kernel32.LocalFree(out_blob.pbData)

    def _dpapi_decrypt(blob):
        in_blob = _DATA_BLOB(
            len(blob),
            (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob))
        out_blob = _DATA_BLOB()
        ok = _crypt32.CryptUnprotectData(
            ctypes.byref(in_blob), None,
            None, None, None,
            _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out_blob))
        if not ok:
            raise RuntimeError("DPAPI decryption failed.")
        try:
            addr = ctypes.cast(out_blob.pbData, ctypes.c_void_p).value
            return bytes(ctypes.string_at(addr, out_blob.cbData))
        finally:
            _kernel32.LocalFree(out_blob.pbData)


def encrypt_database(plaintext):
    if sys.platform == "win32":
        return _dpapi_encrypt(plaintext)
    # No DPAPI here: store the raw SOA2 bytes (documented fallback).
    return plaintext


def decrypt_database(blob):
    if blob[:4] == b"SOA2":
        # Plaintext fallback vault (written on a system without DPAPI).
        return blob
    if sys.platform == "win32":
        return _dpapi_decrypt(blob)
    raise RuntimeError("DPAPI decryption failed.")


# ---------------------------------------------------------------------------
# Safe file writing / reading
# ---------------------------------------------------------------------------

def _write_binary_file(path, data):
    try:
        f = open(path, "wb")
    except OSError:
        raise RuntimeError("Cannot create vault file.")
    try:
        f.write(data)
        f.flush()
    except OSError:
        try:
            f.close()
        except OSError:
            pass
        raise RuntimeError("Vault write failed.")
    try:
        f.close()
    except OSError:
        raise RuntimeError("Vault close failed.")


def _read_binary_file(path):
    try:
        f = open(path, "rb")
    except OSError:
        raise RuntimeError("Cannot open vault.")
    try:
        f.seek(0, 2)
        size = f.tell()
        if size <= 0 or size > MAX_VAULT_SIZE:
            raise RuntimeError("Invalid vault file size.")
        f.seek(0)
        data = f.read(size)
        if len(data) != size:
            raise RuntimeError("Vault read failed.")
        return data
    finally:
        f.close()


# ---------------------------------------------------------------------------
# Save / load database
# ---------------------------------------------------------------------------

def save_database():
    try:
        if not database_loaded or database_corrupt:
            return False
        serialized = serialize_database()
        encrypted = encrypt_database(serialized)
        # Write encrypted temporary file first.
        _write_binary_file(TEMP_FILE, encrypted)
        # Replace existing vault atomically (os.replace == rename over).
        try:
            os.replace(TEMP_FILE, VAULT_FILE)
        except OSError:
            try:
                os.remove(TEMP_FILE)
            except OSError:
                pass
            raise RuntimeError("Atomic vault replacement failed.")
        return True
    except Exception as e:
        _err("\nSAVE ERROR: " + str(e) + "\n")
        return False


def load_database():
    global cases, database_loaded, database_corrupt
    if not os.path.exists(VAULT_FILE):
        cases = []
        database_loaded = True
        return True
    try:
        encrypted = _read_binary_file(VAULT_FILE)
        plaintext = decrypt_database(encrypted)
        loaded = deserialize_database(plaintext)
        # Commit only after complete validation.
        cases = loaded
        database_loaded = True
        return True
    except Exception as e:
        database_corrupt = True
        database_loaded = False
        cases = []
        _err("\nCRITICAL VAULT ERROR: " + str(e) + "\n")
        _err("The existing vault was NOT overwritten.\n")
        return False


# ---------------------------------------------------------------------------
# Case identifier
# ---------------------------------------------------------------------------

def generate_case_id():
    now = datetime.now()
    case_id = ("SOA-" + now.strftime("%Y%m%d-%H%M%S") + "-"
               + "{:03d}".format(len(cases) + 1))
    while any(c.case_id == case_id for c in cases):
        case_id += "X"
    return case_id


# ---------------------------------------------------------------------------
# Create case
# ---------------------------------------------------------------------------

def create_case():
    if not database_loaded or database_corrupt:
        return
    if len(cases) >= MAX_CASES:
        _out("\nMaximum case limit reached.\n")
        return
    c = MedicalCase()
    _out("\n====================================\n")
    _out("       CREATE MEDICAL CASE\n")
    _out("====================================\n")
    c.case_id = generate_case_id()
    _out("\nCase ID: " + c.case_id + "\n")
    c.patient_reference = read_text(
        "Patient reference (avoid unnecessary identifiers): ")
    c.age = read_integer("Patient age: ")
    c.symptoms = read_text("Symptoms: ")
    c.onset = read_text("When did symptoms begin? ")
    c.frequency = read_text("Frequency or pattern: ")
    c.medical_history = read_text("Relevant medical history: ")
    c.medications = read_text("Current medications: ")
    c.allergies = read_text("Known allergies: ")
    c.previous_tests = read_text("Previous tests or results: ")
    c.patient_questions = read_text("Questions for the medical team: ")
    cases.append(c)
    try:
        os.makedirs(os.path.join(CASE_DIR, c.case_id), exist_ok=True)
    except Exception:
        cases.pop()
        _out("\nCould not create case directory.\n")
        return
    if not save_database():
        cases.pop()
        try:
            os.rmdir(os.path.join(CASE_DIR, c.case_id))
        except OSError:
            pass
        _out("\nCase was not committed to the vault.\n")
        return
    audit("CASE_CREATED")
    _out("\nCASE CREATED SUCCESSFULLY.\n")
    _out("Case ID: " + c.case_id + "\n")


# ---------------------------------------------------------------------------
# List cases
# ---------------------------------------------------------------------------

def list_cases():
    if not database_loaded:
        return
    _out("\n====================================\n")
    _out("          CASE DIRECTORY\n")
    _out("====================================\n")
    if not cases:
        _out("\nNo medical cases found.\n")
        return
    for i, c in enumerate(cases):
        _out("\n[" + str(i + 1) + "] " + c.case_id + "\n")
        _out("Patient reference: " + c.patient_reference + "\n")
        _out("Age: " + str(c.age) + "\n")
    _out("\nTotal cases: " + str(len(cases)) + "\n")


# ---------------------------------------------------------------------------
# Structured medical report
# ---------------------------------------------------------------------------

def generate_report(c):
    _out("\n")
    _out("============================================\n")
    _out("       2ndOpinionAIDR MEDICAL REPORT\n")
    _out("============================================\n")
    _out("\nCASE INFORMATION\n")
    _out("Case ID: " + c.case_id + "\n")
    _out("Patient reference: " + c.patient_reference + "\n")
    _out("Age: " + str(c.age) + "\n")
    _out("\n1. REPORTED SYMPTOMS\n" + c.symptoms + "\n")
    _out("\n2. SYMPTOM ONSET\n" + c.onset + "\n")
    _out("\n3. FREQUENCY / PATTERN\n" + c.frequency + "\n")
    _out("\n4. MEDICAL HISTORY\n" + c.medical_history + "\n")
    _out("\n5. CURRENT MEDICATIONS\n" + c.medications + "\n")
    _out("\n6. KNOWN ALLERGIES\n" + c.allergies + "\n")
    _out("\n7. PREVIOUS TESTS\n" + c.previous_tests + "\n")
    _out("\n8. PATIENT QUESTIONS\n" + c.patient_questions + "\n")
    _out("\n============================================\n")
    _out("IMPORTANT CLINICAL NOTICE\n"
         "This is a patient-reported information summary.\n"
         "It is not a diagnosis or a clinical second opinion.\n"
         "A qualified healthcare professional must review\n"
         "the information before medical decisions are made.\n")
    _out("============================================\n")


# ---------------------------------------------------------------------------
# Review case
# ---------------------------------------------------------------------------

def review_case():
    if not database_loaded or not cases:
        _out("\nNo cases available.\n")
        return
    case_id = read_text("\nEnter Case ID to review: ")
    found = None
    for c in cases:
        if c.case_id == case_id:
            found = c
            break
    if found is None:
        _out("\nCase not found.\n")
        return
    audit("CASE_ACCESSED")
    generate_report(found)


# ---------------------------------------------------------------------------
# System status
# ---------------------------------------------------------------------------

def show_status():
    _out("\n====================================\n")
    _out("         SYSTEM STATUS\n")
    _out("====================================\n")
    _out("Application: " + APP_NAME + "\n")
    _out("Build: 002\n")
    _out("Database: " + ("LOADED" if database_loaded else "UNAVAILABLE") + "\n")
    _out("Encryption: Windows DPAPI\n")
    _out("Vault: " + ("EXISTS" if os.path.exists(VAULT_FILE) else "NEW") + "\n")
    _out("Cases: " + str(len(cases)) + "\n")
    _out("Audit logging: ENABLED\n")
    _out("AI diagnostic engine: NOT CONNECTED\n")
    _out("Medical knowledge engine: NOT CONNECTED\n")
    _out("====================================\n")


# ---------------------------------------------------------------------------
# Main menu
# ---------------------------------------------------------------------------

def show_menu():
    _out("\n")
    _out("============================================\n")
    _out("             2ndOpinionAIDR\n")
    _out("                 BUILD 002\n")
    _out("============================================\n")
    _out("\n1. Create Medical Case\n")
    _out("2. List All Cases\n")
    _out("3. Review Medical Case\n")
    _out("4. Generate Structured Report\n")
    _out("5. System Status\n")
    _out("6. Save Database\n")
    _out("0. Exit\n")
    _out("\nSelect Option: ")


# ---------------------------------------------------------------------------
# Main application
# ---------------------------------------------------------------------------

def _configure_streams():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="surrogateescape")
        except Exception:
            pass


def main():
    _configure_streams()
    try:
        initialize_directories()
    except Exception as e:
        _err("\nDIRECTORY INITIALIZATION FAILED: " + str(e) + "\n")
        return 1
    _out("\nStarting 2ndOpinionAIDR...\n")
    if not load_database():
        _err("\nSYSTEM LOCKED.\nResolve the vault issue before proceeding.\n")
        return 2
    audit("SYSTEM_STARTED")
    _out("\nBuild 002 initialized successfully.\n")
    _out("Recovered cases: " + str(len(cases)) + "\n")
    running = True
    while running:
        show_menu()
        choice = read_menu_choice()
        if choice == 1:
            create_case()
        elif choice == 2:
            list_cases()
        elif choice == 3:
            review_case()
        elif choice == 4:
            # QUIRK (matches the C++): option 4 calls reviewCase(), the
            # same function as option 3 — it does not generate a report
            # directly; it asks for a case ID and reviews that case.
            review_case()
        elif choice == 5:
            show_status()
        elif choice == 6:
            if save_database():
                _out("\nDatabase saved successfully.\n")
            else:
                _out("\nDatabase save failed.\n")
        elif choice == 0:
            if save_database():
                audit("SYSTEM_SHUTDOWN")
                _out("\nDatabase saved.\n")
                _out("2ndOpinionAIDR shutting down.\n")
                running = False
            else:
                _out("\nShutdown save failed. The application remains open.\n")
        else:
            _out("\nInvalid selection.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
