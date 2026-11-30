#include <windows.h>
#include <winhttp.h>

#include <iostream>
#include <string>
#include <sstream>
#include <vector>
#include <iomanip>

#pragma comment(lib, "winhttp.lib")

// ============================================================
// 2ndOpinionAIDR - Build 004
// C++ to Python HTTP integration
//
// Development endpoint:
//   http://127.0.0.1:8765
//
// Uses Windows WinHTTP. No third-party HTTP library required.
// ============================================================

static const wchar_t* SERVER_NAME = L"127.0.0.1";
static const INTERNET_PORT SERVER_PORT = 8765;

class WinHttpHandle {
public:
    explicit WinHttpHandle(HINTERNET handle = nullptr)
        : handle_(handle) {}

    ~WinHttpHandle() {
        if (handle_) {
            WinHttpCloseHandle(handle_);
        }
    }

    WinHttpHandle(const WinHttpHandle&) = delete;
    WinHttpHandle& operator=(const WinHttpHandle&) = delete;

    HINTERNET get() const {
        return handle_;
    }

    bool valid() const {
        return handle_ != nullptr;
    }

private:
    HINTERNET handle_;
};

struct HttpResult {
    bool success = false;
    DWORD statusCode = 0;
    std::string body;
    std::string error;
};

std::string JsonEscape(const std::string& input) {
    std::ostringstream output;

    for (unsigned char c : input) {
        switch (c) {
        case '\"': output << "\\\""; break;
        case '\\': output << "\\\\"; break;
        case '\b': output << "\\b"; break;
        case '\f': output << "\\f"; break;
        case '\n': output << "\\n"; break;
        case '\r': output << "\\r"; break;
        case '\t': output << "\\t"; break;

        default:
            if (c < 0x20) {
                output << "\\u"
                       << std::hex << std::setw(4)
                       << std::setfill('0')
                       << static_cast<int>(c)
                       << std::dec;
            }
            else {
                output << static_cast<char>(c);
            }
        }
    }

    return output.str();
}

std::string JsonString(
    const std::string& key,
    const std::string& value
) {
    return "\"" + key + "\":\"" + JsonEscape(value) + "\"";
}

HttpResult SendRequest(
    const wchar_t* method,
    const wchar_t* endpoint,
    const std::string& requestBody = ""
) {
    HttpResult result;

    WinHttpHandle session(
        WinHttpOpen(
            L"2ndOpinionAIDR-Build004",
            WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY,
            WINHTTP_NO_PROXY_NAME,
            WINHTTP_NO_PROXY_BYPASS,
            0
        )
    );

    if (!session.valid()) {
        result.error = "Could not open WinHTTP session.";
        return result;
    }

    WinHttpSetTimeouts(
        session.get(),
        5000,
        5000,
        10000,
        15000
    );

    WinHttpHandle connection(
        WinHttpConnect(
            session.get(),
            SERVER_NAME,
            SERVER_PORT,
            0
        )
    );

    if (!connection.valid()) {
        result.error = "Could not connect to the Python service.";
        return result;
    }

    WinHttpHandle request(
        WinHttpOpenRequest(
            connection.get(),
            method,
            endpoint,
            nullptr,
            WINHTTP_NO_REFERER,
            WINHTTP_DEFAULT_ACCEPT_TYPES,
            0
        )
    );

    if (!request.valid()) {
        result.error = "Could not create HTTP request.";
        return result;
    }

    LPCWSTR headers = L"Accept: application/json\r\n";

    if (method == std::wstring(L"POST")) {
        headers =
            L"Accept: application/json\r\n"
            L"Content-Type: application/json; charset=utf-8\r\n";
    }

    if (!WinHttpAddRequestHeaders(
        request.get(),
        headers,
        static_cast<DWORD>(-1L),
        WINHTTP_ADDREQ_FLAG_ADD
    )) {
        result.error = "Could not add HTTP headers.";
        return result;
    }

    LPVOID bodyPointer = nullptr;
    DWORD bodyLength = 0;

    if (!requestBody.empty()) {
        bodyPointer = const_cast<char*>(requestBody.data());
        bodyLength = static_cast<DWORD>(requestBody.size());
    }

    if (!WinHttpSendRequest(
        request.get(),
        WINHTTP_NO_ADDITIONAL_HEADERS,
        0,
        bodyPointer,
        bodyLength,
        bodyLength,
        0
    )) {
        result.error =
            "HTTP request failed. Windows error: " +
            std::to_string(GetLastError());
        return result;
    }

    if (!WinHttpReceiveResponse(request.get(), nullptr)) {
        result.error =
            "No HTTP response received. Windows error: " +
            std::to_string(GetLastError());
        return result;
    }

    DWORD statusCode = 0;
    DWORD statusSize = sizeof(statusCode);

    if (WinHttpQueryHeaders(
        request.get(),
        WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
        WINHTTP_HEADER_NAME_BY_INDEX,
        &statusCode,
        &statusSize,
        WINHTTP_NO_HEADER_INDEX
    )) {
        result.statusCode = statusCode;
    }

    while (true) {
        DWORD available = 0;

        if (!WinHttpQueryDataAvailable(
            request.get(),
            &available
        )) {
            result.error =
                "Could not check response data. Windows error: " +
                std::to_string(GetLastError());
            return result;
        }

        if (available == 0) {
            break;
        }

        std::vector<char> buffer(available + 1, '\0');
        DWORD bytesRead = 0;

        if (!WinHttpReadData(
            request.get(),
            buffer.data(),
            available,
            &bytesRead
        )) {
            result.error =
                "Could not read response. Windows error: " +
                std::to_string(GetLastError());
            return result;
        }

        result.body.append(buffer.data(), bytesRead);
    }

    result.success =
        result.statusCode >= 200 &&
        result.statusCode < 300;

    if (!result.success) {
        result.error =
            "Server returned HTTP status " +
            std::to_string(result.statusCode);
    }

    return result;
}

std::string ReadField(const std::string& prompt) {
    std::string value;

    std::cout << prompt;
    std::getline(std::cin, value);

    return value;
}

void CheckService() {
    std::cout << "\nChecking Python service...\n";

    HttpResult response = SendRequest(
        L"GET",
        L"/health"
    );

    if (response.success) {
        std::cout << "\nSERVICE ONLINE\n";
        std::cout << response.body << "\n";
    }
    else {
        std::cout << "\nSERVICE NOT AVAILABLE\n";
        std::cout << response.error << "\n";
        std::cout
            << "Start aidr_engine.py before submitting a case.\n";
    }
}

void SubmitSyntheticCase() {
    std::cout << "\n====================================\n";
    std::cout << "  2ndOpinionAIDR CASE SUBMISSION\n";
    std::cout << "====================================\n";

    std::cout
        << "Development testing only. Use fictional information.\n\n";

    std::string caseId =
        ReadField("Case ID [TEST-004]: ");

    if (caseId.empty()) {
        caseId = "TEST-004";
    }

    std::string patientReference =
        ReadField("Patient reference [Synthetic Patient]: ");

    if (patientReference.empty()) {
        patientReference = "Synthetic Patient";
    }

    std::string ageText = ReadField("Age [leave blank if unknown]: ");
    std::string ageJson = "null";

    if (!ageText.empty()) {
        try {
            size_t used = 0;
            int age = std::stoi(ageText, &used);

            if (used != ageText.size() || age < 0 || age > 120) {
                std::cout << "Invalid age. Age will be left unknown.\n";
            }
            else {
                ageJson = std::to_string(age);
            }
        }
        catch (...) {
            std::cout << "Invalid age. Age will be left unknown.\n";
        }
    }

    std::string symptoms =
        ReadField("Symptoms: ");

    std::string onset =
        ReadField("When did symptoms begin? ");

    std::string frequency =
        ReadField("How often do they occur? ");

    std::string medicalHistory =
        ReadField("Medical history: ");

    std::string medications =
        ReadField("Medications: ");

    std::string allergies =
        ReadField("Allergies: ");

    std::string previousTests =
        ReadField("Previous tests: ");

    std::string patientQuestions =
        ReadField("Questions for the review: ");

    std::ostringstream json;

    json << "{";

    json << JsonString("case_id", caseId) << ",";
    json << JsonString("patient_reference", patientReference) << ",";
    json << "\"age\":" << ageJson << ",";

    json << JsonString("symptoms", symptoms) << ",";
    json << JsonString("onset", onset) << ",";
    json << JsonString("frequency", frequency) << ",";
    json << JsonString("medical_history", medicalHistory) << ",";
    json << JsonString("medications", medications) << ",";
    json << JsonString("allergies", allergies) << ",";
    json << JsonString("previous_tests", previousTests) << ",";
    json << JsonString("patient_questions", patientQuestions) << ",";

    json
        << "\"requested_specialties\":["
        << "\"Gastroenterology\","
        << "\"Internal Medicine\""
        << "]";

    json << "}";

    std::cout << "\nSubmitting case to Python service...\n";

    HttpResult response = SendRequest(
        L"POST",
        L"/v1/review",
        json.str()
    );

    if (!response.success) {
        std::cout << "\nSUBMISSION FAILED\n";
        std::cout << response.error << "\n";

        if (!response.body.empty()) {
            std::cout << response.body << "\n";
        }

        return;
    }

    std::cout << "\n====================================\n";
    std::cout << "  SERVER RESPONSE RECEIVED\n";
    std::cout << "====================================\n";

    std::cout << response.body << "\n";

    std::cout << "\nCase submission completed.\n";
    std::cout
        << "This response is an organizational review framework, "
        << "not a medical diagnosis.\n";
}

int main() {
    SetConsoleOutputCP(CP_UTF8);
    SetConsoleCP(CP_UTF8);

    std::cout << "====================================\n";
    std::cout << "       2ndOpinionAIDR\n";
    std::cout << "       BUILD 004\n";
    std::cout << "====================================\n";

    std::cout << "C++ / Python Integration Connector\n";
    std::cout << "Server: 127.0.0.1:8765\n";

    while (true) {
        std::cout << "\n";
        std::cout << "1. Check Python service\n";
        std::cout << "2. Submit a synthetic medical case\n";
        std::cout << "3. Exit\n";
        std::cout << "\nSelect: ";

        std::string choice;
        std::getline(std::cin, choice);

        if (choice == "1") {
            CheckService();
        }
        else if (choice == "2") {
            SubmitSyntheticCase();
        }
        else if (choice == "3") {
            std::cout << "\n2ndOpinionAIDR shutting down.\n";
            break;
        }
        else {
            std::cout << "\nInvalid selection.\n";
        }
    }

    return 0;
}
