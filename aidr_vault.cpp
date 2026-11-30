#define NOMINMAX
#include <windows.h>
#include <dpapi.h>

#include <iostream>
#include <string>
#include <vector>
#include <fstream>
#include <sstream>
#include <iomanip>
#include <filesystem>
#include <chrono>
#include <ctime>
#include <limits>
#include <cstdint>
#include <algorithm>
#include <stdexcept>

#pragma comment(lib, "Crypt32.lib")

namespace fs = std::filesystem;

// ============================================================
// 2ndOpinionAIDR
// Build 002
// Persistent Encrypted Medical Case Management
// C++17 / Windows 11 / Visual Studio 2022 / x64
// ============================================================

static const std::string APP_NAME = "2ndOpinionAIDR";
static const uint32_t VAULT_VERSION = 2;
static const size_t MAX_CASES = 10000;
static const size_t MAX_FIELD_SIZE = 1024 * 1024;
static const size_t MAX_VAULT_SIZE = 64 * 1024 * 1024;

static const fs::path ROOT = "2ndOpinionAIDR_Data";
static const fs::path CASE_DIR = ROOT / "Cases";
static const fs::path VAULT_FILE = ROOT / "2ndOpinionAIDR.vault";
static const fs::path TEMP_FILE = ROOT / "2ndOpinionAIDR.tmp";
static const fs::path AUDIT_FILE = ROOT / "2ndOpinionAIDR_Audit.log";

// ============================================================
// MEDICAL CASE STRUCTURE
// ============================================================

struct MedicalCase {
    std::string caseID;
    std::string patientReference;

    int age = 0;

    std::string symptoms;
    std::string onset;
    std::string frequency;

    std::string medicalHistory;
    std::string medications;
    std::string allergies;
    std::string previousTests;
    std::string patientQuestions;
};

// ============================================================
// GLOBAL DATABASE
// ============================================================

std::vector<MedicalCase> cases;

bool databaseLoaded = false;
bool databaseCorrupt = false;

// ============================================================
// TIME AND AUDIT UTILITIES
// ============================================================

std::string currentTime() {
    auto now = std::chrono::system_clock::now();
    std::time_t t = std::chrono::system_clock::to_time_t(now);

    std::tm tm{};

    localtime_s(&tm, &t);

    std::ostringstream out;

    out << std::put_time(&tm, "%Y-%m-%d %H:%M:%S");

    return out.str();
}

void audit(const std::string& event) {

    std::ofstream file(
        AUDIT_FILE,
        std::ios::app
    );

    if (!file) {
        std::cerr << "\nWARNING: Audit log unavailable.\n";
        return;
    }

    // Deliberately excludes medical information.

    file << currentTime()
         << " | "
         << event
         << "\n";
}

// ============================================================
// INPUT UTILITIES
// ============================================================

std::string readText(const std::string& prompt) {

    std::string value;

    std::cout << prompt;
    std::getline(std::cin, value);

    return value;
}

int readInteger(const std::string& prompt) {

    while (true) {

        std::cout << prompt;

        int value;

        if (std::cin >> value) {

            std::cin.ignore(
                std::numeric_limits<std::streamsize>::max(),
                '\n'
            );

            if (value >= 0 && value <= 130)
                return value;
        }
        else {

            std::cin.clear();

            std::cin.ignore(
                std::numeric_limits<std::streamsize>::max(),
                '\n'
            );
        }

        std::cout << "Enter a valid number from 0 to 130.\n";
    }
}

int readMenuChoice() {

    int choice;

    if (std::cin >> choice) {

        std::cin.ignore(
            std::numeric_limits<std::streamsize>::max(),
            '\n'
        );

        return choice;
    }

    std::cin.clear();

    std::cin.ignore(
        std::numeric_limits<std::streamsize>::max(),
        '\n'
    );

    return -1;
}

// ============================================================
// FILESYSTEM INITIALIZATION
// ============================================================

void initializeDirectories() {

    fs::create_directories(ROOT);
    fs::create_directories(CASE_DIR);
}

// ============================================================
// BINARY SERIALIZATION
// ============================================================

void writeUInt32(
    std::vector<BYTE>& output,
    uint32_t value
) {

    for (int i = 0; i < 4; ++i) {

        output.push_back(
            static_cast<BYTE>((value >> (i * 8)) & 0xFF)
        );
    }
}

uint32_t readUInt32(
    const std::vector<BYTE>& input,
    size_t& position
) {

    if (position + 4 > input.size())
        throw std::runtime_error("Invalid binary data.");

    uint32_t value = 0;

    for (int i = 0; i < 4; ++i) {

        value |=
            static_cast<uint32_t>(input[position++])
            << (i * 8);
    }

    return value;
}

void writeString(
    std::vector<BYTE>& output,
    const std::string& value
) {

    if (value.size() > MAX_FIELD_SIZE)
        throw std::runtime_error("Field too large.");

    writeUInt32(
        output,
        static_cast<uint32_t>(value.size())
    );

    output.insert(
        output.end(),
        value.begin(),
        value.end()
    );
}

std::string readString(
    const std::vector<BYTE>& input,
    size_t& position
) {

    uint32_t length = readUInt32(input, position);

    if (length > MAX_FIELD_SIZE)
        throw std::runtime_error("Invalid field length.");

    if (position + length > input.size())
        throw std::runtime_error("Truncated record.");

    std::string value(
        input.begin() + position,
        input.begin() + position + length
    );

    position += length;

    return value;
}

// ============================================================
// SERIALIZE MEDICAL DATABASE
// ============================================================

std::vector<BYTE> serializeDatabase() {

    std::vector<BYTE> output;

    // File signature: SOA2

    output.push_back('S');
    output.push_back('O');
    output.push_back('A');
    output.push_back('2');

    writeUInt32(output, VAULT_VERSION);

    writeUInt32(
        output,
        static_cast<uint32_t>(cases.size())
    );

    for (const auto& c : cases) {

        writeString(output, c.caseID);
        writeString(output, c.patientReference);

        writeUInt32(
            output,
            static_cast<uint32_t>(c.age)
        );

        writeString(output, c.symptoms);
        writeString(output, c.onset);
        writeString(output, c.frequency);

        writeString(output, c.medicalHistory);
        writeString(output, c.medications);
        writeString(output, c.allergies);
        writeString(output, c.previousTests);
        writeString(output, c.patientQuestions);

        if (output.size() > MAX_VAULT_SIZE)
            throw std::runtime_error("Database too large.");
    }

    return output;
}

// ============================================================
// DESERIALIZE MEDICAL DATABASE
// ============================================================

std::vector<MedicalCase> deserializeDatabase(
    const std::vector<BYTE>& input
) {

    if (input.size() < 12 || input.size() > MAX_VAULT_SIZE)
        throw std::runtime_error("Invalid database size.");

    size_t position = 0;

    if (input[position++] != 'S' ||
        input[position++] != 'O' ||
        input[position++] != 'A' ||
        input[position++] != '2') {

        throw std::runtime_error("Invalid vault signature.");
    }

    uint32_t version = readUInt32(input, position);

    if (version != VAULT_VERSION)
        throw std::runtime_error("Unsupported vault version.");

    uint32_t count = readUInt32(input, position);

    if (count > MAX_CASES)
        throw std::runtime_error("Invalid case count.");

    std::vector<MedicalCase> loaded;

    loaded.reserve(count);

    for (uint32_t i = 0; i < count; ++i) {

        MedicalCase c;

        c.caseID = readString(input, position);
        c.patientReference = readString(input, position);

        uint32_t age = readUInt32(input, position);

        if (age > 130)
            throw std::runtime_error("Invalid patient age.");

        c.age = static_cast<int>(age);

        c.symptoms = readString(input, position);
        c.onset = readString(input, position);
        c.frequency = readString(input, position);

        c.medicalHistory = readString(input, position);
        c.medications = readString(input, position);
        c.allergies = readString(input, position);
        c.previousTests = readString(input, position);
        c.patientQuestions = readString(input, position);

        if (c.caseID.empty())
            throw std::runtime_error("Missing case identifier.");

        loaded.push_back(std::move(c));
    }

    if (position != input.size())
        throw std::runtime_error("Unexpected trailing database data.");

    return loaded;
}


// ============================================================
// WINDOWS DPAPI ENCRYPTION
// ============================================================

std::vector<BYTE> encryptDatabase(
    const std::vector<BYTE>& plaintext
) {

    DATA_BLOB input{};

    input.pbData = const_cast<BYTE*>(plaintext.data());

    input.cbData = static_cast<DWORD>(plaintext.size());

    DATA_BLOB encrypted{};

    if (!CryptProtectData(
        &input,
        L"2ndOpinionAIDR Build 002",
        nullptr,
        nullptr,
        nullptr,
        CRYPTPROTECT_UI_FORBIDDEN,
        &encrypted
    )) {

        throw std::runtime_error(
            "Windows DPAPI encryption failed."
        );
    }

    std::vector<BYTE> result(
        encrypted.pbData,
        encrypted.pbData + encrypted.cbData
    );

    SecureZeroMemory(
        encrypted.pbData,
        encrypted.cbData
    );

    LocalFree(encrypted.pbData);

    return result;
}

// ============================================================
// WINDOWS DPAPI DECRYPTION
// ============================================================

std::vector<BYTE> decryptDatabase(
    const std::vector<BYTE>& encrypted
) {

    DATA_BLOB input{};

    input.pbData = const_cast<BYTE*>(encrypted.data());

    input.cbData = static_cast<DWORD>(encrypted.size());

    DATA_BLOB plaintext{};

    if (!CryptUnprotectData(
        &input,
        nullptr,
        nullptr,
        nullptr,
        nullptr,
        CRYPTPROTECT_UI_FORBIDDEN,
        &plaintext
    )) {

        throw std::runtime_error(
            "DPAPI decryption failed."
        );
    }

    std::vector<BYTE> result(
        plaintext.pbData,
        plaintext.pbData + plaintext.cbData
    );

    SecureZeroMemory(
        plaintext.pbData,
        plaintext.cbData
    );

    LocalFree(plaintext.pbData);

    return result;
}

// ============================================================
// SAFE FILE WRITING
// ============================================================

void writeBinaryFile(
    const fs::path& path,
    const std::vector<BYTE>& data
) {

    std::ofstream file(
        path,
        std::ios::binary | std::ios::trunc
    );

    if (!file)
        throw std::runtime_error("Cannot create vault file.");

    file.write(
        reinterpret_cast<const char*>(data.data()),
        static_cast<std::streamsize>(data.size())
    );

    file.flush();

    if (!file)
        throw std::runtime_error("Vault write failed.");

    file.close();

    if (!file)
        throw std::runtime_error("Vault close failed.");
}

// ============================================================
// SAFE FILE READING
// ============================================================

std::vector<BYTE> readBinaryFile(
    const fs::path& path
) {

    std::ifstream file(
        path,
        std::ios::binary | std::ios::ate
    );

    if (!file)
        throw std::runtime_error("Cannot open vault.");

    std::streamoff size = file.tellg();

    if (size <= 0 ||
        static_cast<uint64_t>(size) > MAX_VAULT_SIZE) {

        throw std::runtime_error("Invalid vault file size.");
    }

    file.seekg(0, std::ios::beg);

    std::vector<BYTE> data(
        static_cast<size_t>(size)
    );

    file.read(
        reinterpret_cast<char*>(data.data()),
        size
    );

    if (!file)
        throw std::runtime_error("Vault read failed.");

    return data;
}

// ============================================================
// SAVE DATABASE
// ============================================================

bool saveDatabase() {

    try {

        if (!databaseLoaded || databaseCorrupt)
            return false;

        auto serialized = serializeDatabase();

        auto encrypted = encryptDatabase(serialized);

        // Write encrypted temporary file first.

        writeBinaryFile(TEMP_FILE, encrypted);

        // Replace existing vault atomically.

        if (!MoveFileExW(
            TEMP_FILE.c_str(),
            VAULT_FILE.c_str(),
            MOVEFILE_REPLACE_EXISTING |
            MOVEFILE_WRITE_THROUGH
        )) {

            DeleteFileW(TEMP_FILE.c_str());

            throw std::runtime_error(
                "Atomic vault replacement failed."
            );
        }

        return true;
    }
    catch (const std::exception& e) {

        std::cerr << "\nSAVE ERROR: "
                  << e.what()
                  << "\n";

        return false;
    }
}

// ============================================================
// LOAD DATABASE
// ============================================================

bool loadDatabase() {

    if (!fs::exists(VAULT_FILE)) {

        cases.clear();

        databaseLoaded = true;

        return true;
    }

    try {

        auto encrypted = readBinaryFile(VAULT_FILE);

        auto plaintext = decryptDatabase(encrypted);

        auto loaded = deserializeDatabase(plaintext);

        // Commit only after complete validation.

        cases = std::move(loaded);

        SecureZeroMemory(
            plaintext.data(),
            plaintext.size()
        );

        databaseLoaded = true;

        return true;
    }
    catch (const std::exception& e) {

        databaseCorrupt = true;
        databaseLoaded = false;

        cases.clear();

        std::cerr
            << "\nCRITICAL VAULT ERROR: "
            << e.what()
            << "\n";

        std::cerr
            << "The existing vault was NOT overwritten.\n";

        return false;
    }
}

// ============================================================
// CASE IDENTIFIER
// ============================================================

std::string generateCaseID() {

    auto now = std::chrono::system_clock::now();

    auto t = std::chrono::system_clock::to_time_t(now);

    std::tm tm{};

    localtime_s(&tm, &t);

    std::ostringstream out;

    out << "SOA-"
        << std::put_time(&tm, "%Y%m%d-%H%M%S")
        << "-"
        << std::setw(3)
        << std::setfill('0')
        << (cases.size() + 1);

    std::string id = out.str();

    while (std::any_of(
        cases.begin(),
        cases.end(),
        [&](const MedicalCase& c) {
            return c.caseID == id;
        }
    )) {

        id += "X";
    }

    return id;
}

// ============================================================
// CREATE CASE
// ============================================================

void createCase() {

    if (!databaseLoaded || databaseCorrupt)
        return;

    if (cases.size() >= MAX_CASES) {

        std::cout << "\nMaximum case limit reached.\n";

        return;
    }

    MedicalCase c;

    std::cout << "\n====================================\n";
    std::cout << "       CREATE MEDICAL CASE\n";
    std::cout << "====================================\n";

    c.caseID = generateCaseID();

    std::cout << "\nCase ID: " << c.caseID << "\n";

    c.patientReference =
        readText("Patient reference (avoid unnecessary identifiers): ");

    c.age = readInteger("Patient age: ");

    c.symptoms = readText("Symptoms: ");

    c.onset = readText("When did symptoms begin? ");

    c.frequency = readText("Frequency or pattern: ");

    c.medicalHistory = readText("Relevant medical history: ");

    c.medications = readText("Current medications: ");

    c.allergies = readText("Known allergies: ");

    c.previousTests = readText("Previous tests or results: ");

    c.patientQuestions = readText("Questions for the medical team: ");

    cases.push_back(c);

    try {

        fs::create_directories(
            CASE_DIR / c.caseID
        );

    }
    catch (...) {

        cases.pop_back();

        std::cout << "\nCould not create case directory.\n";

        return;
    }

    if (!saveDatabase()) {

        cases.pop_back();

        std::error_code ec;

        fs::remove(
            CASE_DIR / c.caseID,
            ec
        );

        std::cout
            << "\nCase was not committed to the vault.\n";

        return;
    }

    audit("CASE_CREATED");

    std::cout << "\nCASE CREATED SUCCESSFULLY.\n";

    std::cout << "Case ID: " << c.caseID << "\n";
}

// ============================================================
// LIST CASES
// ============================================================

void listCases() {

    if (!databaseLoaded)
        return;

    std::cout << "\n====================================\n";
    std::cout << "          CASE DIRECTORY\n";
    std::cout << "====================================\n";

    if (cases.empty()) {

        std::cout << "\nNo medical cases found.\n";

        return;
    }

    for (size_t i = 0; i < cases.size(); ++i) {

        std::cout
            << "\n[" << i + 1 << "] "
            << cases[i].caseID
            << "\n";

        std::cout
            << "Patient reference: "
            << cases[i].patientReference
            << "\n";

        std::cout
            << "Age: "
            << cases[i].age
            << "\n";
    }

    std::cout << "\nTotal cases: " << cases.size() << "\n";
}

// ============================================================
// STRUCTURED MEDICAL REPORT
// ============================================================

void generateReport(const MedicalCase& c) {

    std::cout << "\n";
    std::cout << "============================================\n";
    std::cout << "       2ndOpinionAIDR MEDICAL REPORT\n";
    std::cout << "============================================\n";

    std::cout << "\nCASE INFORMATION\n";

    std::cout << "Case ID: "
              << c.caseID << "\n";

    std::cout << "Patient reference: "
              << c.patientReference << "\n";

    std::cout << "Age: "
              << c.age << "\n";

    std::cout << "\n1. REPORTED SYMPTOMS\n"
              << c.symptoms << "\n";

    std::cout << "\n2. SYMPTOM ONSET\n"
              << c.onset << "\n";

    std::cout << "\n3. FREQUENCY / PATTERN\n"
              << c.frequency << "\n";

    std::cout << "\n4. MEDICAL HISTORY\n"
              << c.medicalHistory << "\n";

    std::cout << "\n5. CURRENT MEDICATIONS\n"
              << c.medications << "\n";

    std::cout << "\n6. KNOWN ALLERGIES\n"
              << c.allergies << "\n";

    std::cout << "\n7. PREVIOUS TESTS\n"
              << c.previousTests << "\n";

    std::cout << "\n8. PATIENT QUESTIONS\n"
              << c.patientQuestions << "\n";

    std::cout << "\n============================================\n";

    std::cout
        << "IMPORTANT CLINICAL NOTICE\n"
        << "This is a patient-reported information summary.\n"
        << "It is not a diagnosis or a clinical second opinion.\n"
        << "A qualified healthcare professional must review\n"
        << "the information before medical decisions are made.\n";

    std::cout << "============================================\n";
}

// ============================================================
// REVIEW CASE
// ============================================================

void reviewCase() {

    if (!databaseLoaded || cases.empty()) {

        std::cout << "\nNo cases available.\n";

        return;
    }

    std::string id = readText(
        "\nEnter Case ID to review: "
    );

    auto it = std::find_if(
        cases.begin(),
        cases.end(),
        [&](const MedicalCase& c) {
            return c.caseID == id;
        }
    );

    if (it == cases.end()) {

        std::cout << "\nCase not found.\n";

        return;
    }

    audit("CASE_ACCESSED");

    generateReport(*it);
}

// ============================================================
// SYSTEM STATUS
// ============================================================

void showStatus() {

    std::cout << "\n====================================\n";
    std::cout << "         SYSTEM STATUS\n";
    std::cout << "====================================\n";

    std::cout << "Application: " << APP_NAME << "\n";

    std::cout << "Build: 002\n";

    std::cout << "Database: "
              << (databaseLoaded ? "LOADED" : "UNAVAILABLE")
              << "\n";

    std::cout << "Encryption: Windows DPAPI\n";

    std::cout << "Vault: "
              << (fs::exists(VAULT_FILE) ? "EXISTS" : "NEW")
              << "\n";

    std::cout << "Cases: " << cases.size() << "\n";

    std::cout << "Audit logging: ENABLED\n";

    std::cout << "AI diagnostic engine: NOT CONNECTED\n";

    std::cout << "Medical knowledge engine: NOT CONNECTED\n";

    std::cout << "====================================\n";
}


// ============================================================
// MAIN MENU
// ============================================================

void showMenu() {

    std::cout << "\n";
    std::cout << "============================================\n";
    std::cout << "             2ndOpinionAIDR\n";
    std::cout << "                 BUILD 002\n";
    std::cout << "============================================\n";

    std::cout << "\n1. Create Medical Case\n";

    std::cout << "2. List All Cases\n";

    std::cout << "3. Review Medical Case\n";

    std::cout << "4. Generate Structured Report\n";

    std::cout << "5. System Status\n";

    std::cout << "6. Save Database\n";

    std::cout << "0. Exit\n";

    std::cout << "\nSelect Option: ";
}

// ============================================================
// MAIN APPLICATION
// ============================================================

int main() {

    SetConsoleOutputCP(CP_UTF8);
    SetConsoleCP(CP_UTF8);

    try {

        initializeDirectories();

    }
    catch (const std::exception& e) {

        std::cerr
            << "\nDIRECTORY INITIALIZATION FAILED: "
            << e.what()
            << "\n";

        return 1;
    }

    std::cout << "\nStarting 2ndOpinionAIDR...\n";

    if (!loadDatabase()) {

        std::cerr
            << "\nSYSTEM LOCKED.\n"
            << "Resolve the vault issue before proceeding.\n";

        return 2;
    }

    audit("SYSTEM_STARTED");

    std::cout << "\nBuild 002 initialized successfully.\n";

    std::cout
        << "Recovered cases: "
        << cases.size()
        << "\n";

    bool running = true;

    while (running) {

        showMenu();

        int choice = readMenuChoice();

        switch (choice) {

        case 1:

            createCase();

            break;

        case 2:

            listCases();

            break;

        case 3:

            reviewCase();

            break;

        case 4:

            reviewCase();

            break;

        case 5:

            showStatus();

            break;

        case 6:

            if (saveDatabase())
                std::cout << "\nDatabase saved successfully.\n";
            else
                std::cout << "\nDatabase save failed.\n";

            break;

        case 0:

            if (saveDatabase()) {

                audit("SYSTEM_SHUTDOWN");

                std::cout << "\nDatabase saved.\n";

                std::cout << "2ndOpinionAIDR shutting down.\n";

                running = false;
            }
            else {

                std::cout
                    << "\nShutdown save failed. "
                    << "The application remains open.\n";
            }

            break;

        default:

            std::cout << "\nInvalid selection.\n";

            break;
        }
    }

    return 0;
}
