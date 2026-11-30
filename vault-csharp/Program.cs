// ============================================================
// 2ndOpinionAIDR — C# mimic of the C++ vault (Build 002)
// ============================================================
//
// This program reproduces the observable behaviour of
// aidr_vault.cpp (C++17 / Windows 11) as a .NET 8 console
// program: same menu text, same prompts, same binary
// serialization (SOA2), same audit events, same exit codes.
//
// ENCRYPTION — READ THIS FIRST
// ----------------------------
// The C++ program encrypts the serialized database with
// Windows DPAPI (CryptProtectData, description
// "2ndOpinionAIDR Build 002", CurrentUser scope) and stores
// only the encrypted blob in 2ndOpinionAIDR.vault.
//
// This mimic uses the same DPAPI on Windows through
// System.Security.Cryptography.ProtectedData (CurrentUser
// scope). A DPAPI blob written by either program can be
// decrypted by the other: the description string is metadata
// only and does not affect decryption. (ProtectedData does
// not take a description argument, so this mimic does not
// store one; the C++ program ignores the description when
// decrypting.)
//
// On non-Windows systems DPAPI is unavailable. The fallback
// is to write the raw SOA2 serialized bytes to the .vault
// file. On load, a file that starts with the bytes "SOA2"
// is treated as such a plaintext fallback vault and is
// deserialized directly; anything else is passed to DPAPI.
//
// CONSEQUENCE: a vault saved by this mimic on Linux will
// NOT load in the C++ program on Windows — CryptUnprotectData
// fails on the raw SOA2 bytes, so the C++ program reports a
// critical vault error and locks. A vault saved by this
// mimic on Windows (real DPAPI) loads in the C++ program,
// and vice versa.
//
// OTHER NOTES
// -----------
// - Newlines: output uses "\n" exactly as the C++ program
//   does. On Windows the C++ runtime translates "\n" to
//   "\r\n" in text mode; this mimic writes "\n" as-is.
// - Input: the C++ program reads integers with operator>>
//   (skip whitespace, optional sign, digits, stop at the
//   first non-digit). The Cin reader below replicates that,
//   including the ignore-to-end-of-line after every integer
//   read and the "loop forever on EOF" behaviour.
// - All numbers and timestamps are formatted with
//   CultureInfo.InvariantCulture; timestamps use local time.

using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Security.Cryptography;
using System.Text;

internal static class Program
{
    // --------------------------------------------------------
    // Constants (identical to the C++ program)
    // --------------------------------------------------------
    private const string AppName = "2ndOpinionAIDR";
    private const uint VaultVersion = 2;
    private const int MaxCases = 10000;
    private const int MaxFieldSize = 1024 * 1024;
    private const long MaxVaultSize = 64L * 1024 * 1024;

    // Relative paths, identical to the C++ program.
    private const string Root = "2ndOpinionAIDR_Data";
    private static readonly string CaseDir = Path.Combine(Root, "Cases");
    private static readonly string VaultFile = Path.Combine(Root, "2ndOpinionAIDR.vault");
    private static readonly string TempFile = Path.Combine(Root, "2ndOpinionAIDR.tmp");
    private static readonly string AuditFile = Path.Combine(Root, "2ndOpinionAIDR_Audit.log");

    private static readonly Encoding Utf8NoBom = new UTF8Encoding(false);
    private static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

    // --------------------------------------------------------
    // Global database state
    // --------------------------------------------------------
    private static readonly List<MedicalCase> Cases = new List<MedicalCase>();
    private static bool DatabaseLoaded;
    private static bool DatabaseCorrupt;

    // The console input reader, captured after the input
    // encoding is set in Main (setting Console.InputEncoding
    // recreates Console.In).
    private static TextReader Cin;

    private sealed class MedicalCase
    {
        public string CaseID = "";
        public string PatientReference = "";
        public int Age;
        public string Symptoms = "";
        public string Onset = "";
        public string Frequency = "";
        public string MedicalHistory = "";
        public string Medications = "";
        public string Allergies = "";
        public string PreviousTests = "";
        public string PatientQuestions = "";
    }

    private static void Out(string text)
    {
        Console.Out.Write(text);
    }

    private static void Err(string text)
    {
        Console.Error.Write(text);
    }

    // --------------------------------------------------------
    // Time and audit utilities
    // --------------------------------------------------------
    private static string CurrentTime()
    {
        return DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", Inv);
    }

    private static void Audit(string evt)
    {
        try
        {
            File.AppendAllText(AuditFile, CurrentTime() + " | " + evt + "\n", Utf8NoBom);
        }
        catch (Exception)
        {
            Err("\nWARNING: Audit log unavailable.\n");
        }
    }

    // --------------------------------------------------------
    // Input utilities — replicate C++ iostream behaviour
    // --------------------------------------------------------
    private static bool IsSpaceChar(int ch)
    {
        return ch == ' ' || ch == '\t' || ch == '\n' || ch == '\v' || ch == '\f' || ch == '\r';
    }

    private static bool IsAsciiDigit(int ch)
    {
        return ch >= '0' && ch <= '9';
    }

    // Discards input up to and including the next newline,
    // given a character that has already been consumed.
    // Mirrors cin.ignore(max, '\n') after an integer read.
    private static void IgnoreToEol(int alreadyRead)
    {
        if (alreadyRead == -1 || alreadyRead == '\n')
            return;
        int ch;
        while ((ch = Cin.Read()) != -1 && ch != '\n')
        {
        }
    }

    // Replicates: cin >> int (skip whitespace, optional sign,
    // digits; stops at the first non-digit). Always consumes
    // through the end of the line afterwards, exactly like the
    // C++ code's ignore() call. Returns false on parse failure
    // (including EOF and overflow), like a failed operator>>.
    private static bool TryReadInt(out int value)
    {
        value = 0;
        int ch;
        do
        {
            ch = Cin.Read();
        } while (ch != -1 && IsSpaceChar(ch));

        if (ch == -1)
            return false;

        bool negative = false;
        if (ch == '+' || ch == '-')
        {
            negative = ch == '-';
            ch = Cin.Read();
        }

        if (ch == -1 || !IsAsciiDigit(ch))
        {
            IgnoreToEol(ch);
            return false;
        }

        long result = 0;
        bool overflow = false;
        while (ch != -1 && IsAsciiDigit(ch))
        {
            if (!overflow)
            {
                result = result * 10 + (ch - '0');
                if (result > 2147483648L)
                    overflow = true;
            }
            ch = Cin.Read();
        }

        IgnoreToEol(ch);

        if (overflow)
            return false;

        long signed = negative ? -result : result;
        if (signed > int.MaxValue || signed < int.MinValue)
            return false;

        value = (int)signed;
        return true;
    }

    private static string ReadText(string prompt)
    {
        Out(prompt);
        Console.Out.Flush();
        var sb = new StringBuilder();
        int ch;
        while ((ch = Cin.Read()) != -1 && ch != '\n')
        {
            sb.Append((char)ch);
        }
        return sb.ToString();
    }

    private static int ReadInteger(string prompt)
    {
        while (true)
        {
            Out(prompt);
            Console.Out.Flush();
            int value;
            if (TryReadInt(out value) && value >= 0 && value <= 130)
                return value;
            Out("Enter a valid number from 0 to 130.\n");
        }
    }

    private static int ReadMenuChoice()
    {
        Console.Out.Flush();
        int value;
        if (TryReadInt(out value))
            return value;
        return -1;
    }

    // --------------------------------------------------------
    // Filesystem initialization
    // --------------------------------------------------------
    private static void InitializeDirectories()
    {
        Directory.CreateDirectory(Root);
        Directory.CreateDirectory(CaseDir);
    }

    // --------------------------------------------------------
    // Binary serialization (format v2, identical to C++)
    // --------------------------------------------------------
    private static void WriteUInt32(List<byte> output, uint value)
    {
        for (int i = 0; i < 4; ++i)
        {
            output.Add((byte)((value >> (i * 8)) & 0xFF));
        }
    }

    private static uint ReadUInt32(byte[] input, ref int position)
    {
        if (position + 4 > input.Length)
            throw new Exception("Invalid binary data.");

        uint value = 0;
        for (int i = 0; i < 4; ++i)
        {
            value |= (uint)input[position++] << (i * 8);
        }
        return value;
    }

    private static void WriteString(List<byte> output, string value)
    {
        byte[] bytes = Utf8NoBom.GetBytes(value);
        if (bytes.Length > MaxFieldSize)
            throw new Exception("Field too large.");

        WriteUInt32(output, (uint)bytes.Length);
        output.AddRange(bytes);
    }

    private static string ReadString(byte[] input, ref int position)
    {
        uint length = ReadUInt32(input, ref position);

        if (length > MaxFieldSize)
            throw new Exception("Invalid field length.");

        if (position + length > input.Length)
            throw new Exception("Truncated record.");

        string value = Utf8NoBom.GetString(input, position, (int)length);
        position += (int)length;
        return value;
    }

    private static byte[] SerializeDatabase()
    {
        var output = new List<byte>();

        // File signature: SOA2
        output.Add((byte)'S');
        output.Add((byte)'O');
        output.Add((byte)'A');
        output.Add((byte)'2');

        WriteUInt32(output, VaultVersion);
        WriteUInt32(output, (uint)Cases.Count);

        foreach (MedicalCase c in Cases)
        {
            WriteString(output, c.CaseID);
            WriteString(output, c.PatientReference);
            WriteUInt32(output, (uint)c.Age);
            WriteString(output, c.Symptoms);
            WriteString(output, c.Onset);
            WriteString(output, c.Frequency);
            WriteString(output, c.MedicalHistory);
            WriteString(output, c.Medications);
            WriteString(output, c.Allergies);
            WriteString(output, c.PreviousTests);
            WriteString(output, c.PatientQuestions);

            if (output.Count > MaxVaultSize)
                throw new Exception("Database too large.");
        }

        return output.ToArray();
    }

    private static List<MedicalCase> DeserializeDatabase(byte[] input)
    {
        if (input.Length < 12 || input.Length > MaxVaultSize)
            throw new Exception("Invalid database size.");

        int position = 0;

        if (input[position++] != (byte)'S' ||
            input[position++] != (byte)'O' ||
            input[position++] != (byte)'A' ||
            input[position++] != (byte)'2')
        {
            throw new Exception("Invalid vault signature.");
        }

        uint version = ReadUInt32(input, ref position);

        if (version != VaultVersion)
            throw new Exception("Unsupported vault version.");

        uint count = ReadUInt32(input, ref position);

        if (count > MaxCases)
            throw new Exception("Invalid case count.");

        var loaded = new List<MedicalCase>((int)count);

        for (uint i = 0; i < count; ++i)
        {
            var c = new MedicalCase();

            c.CaseID = ReadString(input, ref position);
            c.PatientReference = ReadString(input, ref position);

            uint age = ReadUInt32(input, ref position);

            if (age > 130)
                throw new Exception("Invalid patient age.");

            c.Age = (int)age;

            c.Symptoms = ReadString(input, ref position);
            c.Onset = ReadString(input, ref position);
            c.Frequency = ReadString(input, ref position);

            c.MedicalHistory = ReadString(input, ref position);
            c.Medications = ReadString(input, ref position);
            c.Allergies = ReadString(input, ref position);
            c.PreviousTests = ReadString(input, ref position);
            c.PatientQuestions = ReadString(input, ref position);

            if (c.CaseID.Length == 0)
                throw new Exception("Missing case identifier.");

            loaded.Add(c);
        }

        if (position != input.Length)
            throw new Exception("Unexpected trailing database data.");

        return loaded;
    }

    // --------------------------------------------------------
    // DPAPI encryption (Windows) / raw fallback (other OSes)
    // --------------------------------------------------------
    private static byte[] EncryptDatabase(byte[] plaintext)
    {
        if (OperatingSystem.IsWindows())
        {
            try
            {
                return ProtectedData.Protect(plaintext, null, DataProtectionScope.CurrentUser);
            }
            catch (Exception)
            {
                throw new Exception("Windows DPAPI encryption failed.");
            }
        }

        // Non-Windows fallback: store the raw SOA2 bytes.
        // See the header comment.
        return plaintext;
    }

    private static bool StartsWithSoa2(byte[] data)
    {
        return data.Length >= 4 &&
            data[0] == (byte)'S' &&
            data[1] == (byte)'O' &&
            data[2] == (byte)'A' &&
            data[3] == (byte)'2';
    }

    private static byte[] DecryptDatabase(byte[] encrypted)
    {
        // Plaintext fallback vault written on a non-Windows
        // system: deserialize it directly.
        if (StartsWithSoa2(encrypted))
            return encrypted;

        if (OperatingSystem.IsWindows())
        {
            try
            {
                return ProtectedData.Unprotect(encrypted, null, DataProtectionScope.CurrentUser);
            }
            catch (Exception)
            {
                throw new Exception("DPAPI decryption failed.");
            }
        }

        throw new Exception("DPAPI decryption failed.");
    }

    // --------------------------------------------------------
    // Safe file writing / reading
    // --------------------------------------------------------
    private static void WriteBinaryFile(string path, byte[] data)
    {
        try
        {
            File.WriteAllBytes(path, data);
        }
        catch (Exception)
        {
            throw new Exception("Cannot create vault file.");
        }
    }

    private static byte[] ReadBinaryFile(string path)
    {
        if (!File.Exists(path))
            throw new Exception("Cannot open vault.");

        long size = new FileInfo(path).Length;

        if (size <= 0 || size > MaxVaultSize)
            throw new Exception("Invalid vault file size.");

        try
        {
            return File.ReadAllBytes(path);
        }
        catch (Exception)
        {
            throw new Exception("Vault read failed.");
        }
    }

    // --------------------------------------------------------
    // Save / load database
    // --------------------------------------------------------
    private static bool SaveDatabase()
    {
        try
        {
            if (!DatabaseLoaded || DatabaseCorrupt)
                return false;

            byte[] serialized = SerializeDatabase();
            byte[] encrypted = EncryptDatabase(serialized);

            // Write encrypted temporary file first.
            WriteBinaryFile(TempFile, encrypted);

            // Replace existing vault atomically.
            try
            {
                File.Move(TempFile, VaultFile, true);
            }
            catch (Exception)
            {
                try { File.Delete(TempFile); } catch (Exception) { }
                throw new Exception("Atomic vault replacement failed.");
            }

            return true;
        }
        catch (Exception e)
        {
            Err("\nSAVE ERROR: " + e.Message + "\n");
            return false;
        }
    }

    private static bool LoadDatabase()
    {
        if (!File.Exists(VaultFile))
        {
            Cases.Clear();
            DatabaseLoaded = true;
            return true;
        }

        try
        {
            byte[] encrypted = ReadBinaryFile(VaultFile);
            byte[] plaintext = DecryptDatabase(encrypted);
            List<MedicalCase> loaded = DeserializeDatabase(plaintext);

            // Commit only after complete validation.
            Cases.Clear();
            Cases.AddRange(loaded);

            DatabaseLoaded = true;
            return true;
        }
        catch (Exception e)
        {
            DatabaseCorrupt = true;
            DatabaseLoaded = false;
            Cases.Clear();

            Err("\nCRITICAL VAULT ERROR: " + e.Message + "\n");
            Err("The existing vault was NOT overwritten.\n");
            return false;
        }
    }

    // --------------------------------------------------------
    // Case identifier
    // --------------------------------------------------------
    private static string GenerateCaseID()
    {
        string id = "SOA-"
            + DateTime.Now.ToString("yyyyMMdd-HHmmss", Inv)
            + "-"
            + (Cases.Count + 1).ToString("D3", Inv);

        while (Cases.Exists(c => c.CaseID == id))
        {
            id += "X";
        }

        return id;
    }

    // --------------------------------------------------------
    // Create case
    // --------------------------------------------------------
    private static void CreateCase()
    {
        if (!DatabaseLoaded || DatabaseCorrupt)
            return;

        if (Cases.Count >= MaxCases)
        {
            Out("\nMaximum case limit reached.\n");
            return;
        }

        var c = new MedicalCase();

        Out("\n====================================\n");
        Out("       CREATE MEDICAL CASE\n");
        Out("====================================\n");

        c.CaseID = GenerateCaseID();

        Out("\nCase ID: " + c.CaseID + "\n");

        c.PatientReference = ReadText("Patient reference (avoid unnecessary identifiers): ");
        c.Age = ReadInteger("Patient age: ");
        c.Symptoms = ReadText("Symptoms: ");
        c.Onset = ReadText("When did symptoms begin? ");
        c.Frequency = ReadText("Frequency or pattern: ");
        c.MedicalHistory = ReadText("Relevant medical history: ");
        c.Medications = ReadText("Current medications: ");
        c.Allergies = ReadText("Known allergies: ");
        c.PreviousTests = ReadText("Previous tests or results: ");
        c.PatientQuestions = ReadText("Questions for the medical team: ");

        Cases.Add(c);

        try
        {
            Directory.CreateDirectory(Path.Combine(CaseDir, c.CaseID));
        }
        catch (Exception)
        {
            Cases.RemoveAt(Cases.Count - 1);
            Out("\nCould not create case directory.\n");
            return;
        }

        if (!SaveDatabase())
        {
            Cases.RemoveAt(Cases.Count - 1);
            try { Directory.Delete(Path.Combine(CaseDir, c.CaseID)); } catch (Exception) { }
            Out("\nCase was not committed to the vault.\n");
            return;
        }

        Audit("CASE_CREATED");

        Out("\nCASE CREATED SUCCESSFULLY.\n");
        Out("Case ID: " + c.CaseID + "\n");
    }

    // --------------------------------------------------------
    // List cases
    // --------------------------------------------------------
    private static void ListCases()
    {
        if (!DatabaseLoaded)
            return;

        Out("\n====================================\n");
        Out("          CASE DIRECTORY\n");
        Out("====================================\n");

        if (Cases.Count == 0)
        {
            Out("\nNo medical cases found.\n");
            return;
        }

        for (int i = 0; i < Cases.Count; ++i)
        {
            Out("\n[" + (i + 1).ToString(Inv) + "] " + Cases[i].CaseID + "\n");
            Out("Patient reference: " + Cases[i].PatientReference + "\n");
            Out("Age: " + Cases[i].Age.ToString(Inv) + "\n");
        }

        Out("\nTotal cases: " + Cases.Count.ToString(Inv) + "\n");
    }

    // --------------------------------------------------------
    // Structured medical report
    // --------------------------------------------------------
    private static void GenerateReport(MedicalCase c)
    {
        Out("\n");
        Out("============================================\n");
        Out("       2ndOpinionAIDR MEDICAL REPORT\n");
        Out("============================================\n");

        Out("\nCASE INFORMATION\n");
        Out("Case ID: " + c.CaseID + "\n");
        Out("Patient reference: " + c.PatientReference + "\n");
        Out("Age: " + c.Age.ToString(Inv) + "\n");

        Out("\n1. REPORTED SYMPTOMS\n" + c.Symptoms + "\n");
        Out("\n2. SYMPTOM ONSET\n" + c.Onset + "\n");
        Out("\n3. FREQUENCY / PATTERN\n" + c.Frequency + "\n");
        Out("\n4. MEDICAL HISTORY\n" + c.MedicalHistory + "\n");
        Out("\n5. CURRENT MEDICATIONS\n" + c.Medications + "\n");
        Out("\n6. KNOWN ALLERGIES\n" + c.Allergies + "\n");
        Out("\n7. PREVIOUS TESTS\n" + c.PreviousTests + "\n");
        Out("\n8. PATIENT QUESTIONS\n" + c.PatientQuestions + "\n");

        Out("\n============================================\n");
        Out("IMPORTANT CLINICAL NOTICE\n"
            + "This is a patient-reported information summary.\n"
            + "It is not a diagnosis or a clinical second opinion.\n"
            + "A qualified healthcare professional must review\n"
            + "the information before medical decisions are made.\n");
        Out("============================================\n");
    }

    // --------------------------------------------------------
    // Review case
    // --------------------------------------------------------
    private static void ReviewCase()
    {
        if (!DatabaseLoaded || Cases.Count == 0)
        {
            Out("\nNo cases available.\n");
            return;
        }

        string id = ReadText("\nEnter Case ID to review: ");

        MedicalCase found = null;
        foreach (MedicalCase c in Cases)
        {
            if (c.CaseID == id)
            {
                found = c;
                break;
            }
        }

        if (found == null)
        {
            Out("\nCase not found.\n");
            return;
        }

        Audit("CASE_ACCESSED");
        GenerateReport(found);
    }

    // --------------------------------------------------------
    // System status
    // --------------------------------------------------------
    private static void ShowStatus()
    {
        Out("\n====================================\n");
        Out("         SYSTEM STATUS\n");
        Out("====================================\n");

        Out("Application: " + AppName + "\n");
        Out("Build: 002\n");
        Out("Database: " + (DatabaseLoaded ? "LOADED" : "UNAVAILABLE") + "\n");
        Out("Encryption: Windows DPAPI\n");
        Out("Vault: " + (File.Exists(VaultFile) ? "EXISTS" : "NEW") + "\n");
        Out("Cases: " + Cases.Count.ToString(Inv) + "\n");
        Out("Audit logging: ENABLED\n");
        Out("AI diagnostic engine: NOT CONNECTED\n");
        Out("Medical knowledge engine: NOT CONNECTED\n");

        Out("====================================\n");
    }

    // --------------------------------------------------------
    // Main menu
    // --------------------------------------------------------
    private static void ShowMenu()
    {
        Out("\n");
        Out("============================================\n");
        Out("             2ndOpinionAIDR\n");
        Out("                 BUILD 002\n");
        Out("============================================\n");

        Out("\n1. Create Medical Case\n");
        Out("\n2. List All Cases\n");
        Out("\n3. Review Medical Case\n");
        Out("\n4. Generate Structured Report\n");
        Out("\n5. System Status\n");
        Out("\n6. Save Database\n");
        Out("\n0. Exit\n");

        Out("\nSelect Option: ");
    }

    // --------------------------------------------------------
    // Main application
    // --------------------------------------------------------
    private static int Main()
    {
        Console.OutputEncoding = Utf8NoBom;
        Console.InputEncoding = Utf8NoBom;
        Cin = Console.In;

        try
        {
            InitializeDirectories();
        }
        catch (Exception e)
        {
            Err("\nDIRECTORY INITIALIZATION FAILED: " + e.Message + "\n");
            return 1;
        }

        Out("\nStarting 2ndOpinionAIDR...\n");

        if (!LoadDatabase())
        {
            Err("\nSYSTEM LOCKED.\nResolve the vault issue before proceeding.\n");
            return 2;
        }

        Audit("SYSTEM_STARTED");

        Out("\nBuild 002 initialized successfully.\n");
        Out("Recovered cases: " + Cases.Count.ToString(Inv) + "\n");

        bool running = true;

        while (running)
        {
            ShowMenu();

            int choice = ReadMenuChoice();

            switch (choice)
            {
                case 1:
                    CreateCase();
                    break;

                case 2:
                    ListCases();
                    break;

                case 3:
                    ReviewCase();
                    break;

                case 4:
                    // QUIRK (same as the C++ program): option 4
                    // calls the same reviewCase() as option 3.
                    ReviewCase();
                    break;

                case 5:
                    ShowStatus();
                    break;

                case 6:
                    if (SaveDatabase())
                        Out("\nDatabase saved successfully.\n");
                    else
                        Out("\nDatabase save failed.\n");
                    break;

                case 0:
                    if (SaveDatabase())
                    {
                        Audit("SYSTEM_SHUTDOWN");
                        Out("\nDatabase saved.\n");
                        Out("2ndOpinionAIDR shutting down.\n");
                        running = false;
                    }
                    else
                    {
                        Out("\nShutdown save failed. The application remains open.\n");
                    }
                    break;

                default:
                    Out("\nInvalid selection.\n");
                    break;
            }
        }

        return 0;
    }
}
