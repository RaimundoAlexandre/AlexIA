// Fixed Windows AppContainer experiment. Not a production launcher.
// Only a trusted, self-contained probe and disposable synthetic data.
#define _WIN32_WINNT 0x0A00
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <winsock2.h>
#include <windows.h>
#include <userenv.h>
#include <aclapi.h>
#include <objbase.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>
#pragma comment(lib, "userenv.lib")
#pragma comment(lib, "advapi32.lib")
#pragma comment(lib, "ws2_32.lib")
#pragma comment(lib, "ole32.lib")

namespace fs = std::filesystem;
void require(bool ok, const char* stage, DWORD code = GetLastError()) {
    if (!ok) throw std::runtime_error(std::string(stage) + ": " + std::to_string(code));
}
struct Handle {
    HANDLE value;
    explicit Handle(HANDLE h) : value(h) {}
    ~Handle() { if (value && value != INVALID_HANDLE_VALUE) CloseHandle(value); }
    Handle(const Handle&) = delete;
    Handle& operator=(const Handle&) = delete;
};
struct LocalMemory {
    HLOCAL value;
    ~LocalMemory() { if (value) LocalFree(value); }
};
struct Socket {
    SOCKET value;
    ~Socket() { if (value != INVALID_SOCKET) closesocket(value); }
};
struct Winsock {
    Winsock() {
        WSADATA data{};
        int rc = WSAStartup(MAKEWORD(2, 2), &data);
        require(rc == 0, "WSAStartup", rc);
    }
    ~Winsock() { WSACleanup(); }
};
struct Profile {
    std::wstring name;
    PSID sid = nullptr;
    explicit Profile(const std::wstring& n) : name(n) {
        HRESULT hr = CreateAppContainerProfile(name.c_str(), name.c_str(),
            L"AlexIA temporary isolation lab", nullptr, 0, &sid);
        require(SUCCEEDED(hr) && sid, "CreateAppContainerProfile", hr);
    }
    void remove() {
        HRESULT hr = DeleteAppContainerProfile(name.c_str());
        require(SUCCEEDED(hr), "DeleteAppContainerProfile", hr);
        FreeSid(sid);
        sid = nullptr;
    }
    ~Profile() {
        if (sid) {
            if (FAILED(DeleteAppContainerProfile(name.c_str()))) std::cerr << "Profile cleanup failed\n";
            FreeSid(sid);
        }
    }
};
struct TempDir {
    fs::path path;
    bool active = true;
    explicit TempDir(const std::wstring& name) : path(fs::temp_directory_path() / name) {
        require(fs::create_directory(path), "create unique temporary directory");
    }
    void remove() {
        fs::remove_all(path);
        require(!fs::exists(path), "temporary directory cleanup");
        active = false;
    }
    ~TempDir() {
        if (active) {
            std::error_code error;
            fs::remove_all(path, error);
            if (error) std::cerr << "Temporary directory cleanup failed\n";
        }
    }
};
std::vector<BYTE> token_info(HANDLE token, TOKEN_INFORMATION_CLASS type) {
    DWORD size = 0;
    GetTokenInformation(token, type, nullptr, 0, &size);
    require(size > 0 && GetLastError() == ERROR_INSUFFICIENT_BUFFER, "token info size");
    std::vector<BYTE> data(size);
    require(GetTokenInformation(token, type, data.data(), size, &size) != 0, "token info");
    return data;
}
void verify_token(HANDLE process, PSID expected) {
    HANDLE raw = nullptr;
    require(OpenProcessToken(process, TOKEN_QUERY, &raw) != 0, "OpenProcessToken");
    Handle token(raw);
    auto flags = token_info(token.value, TokenIsAppContainer);
    require((*reinterpret_cast<DWORD*>(flags.data()) != 0) == (expected != nullptr),
        "unexpected AppContainer token", ERROR_INVALID_DATA);
    if (expected) {
        auto sid = token_info(token.value, TokenAppContainerSid);
        auto caps = token_info(token.value, TokenCapabilities);
        require(EqualSid(reinterpret_cast<TOKEN_APPCONTAINER_INFORMATION*>(sid.data())->TokenAppContainer, expected) != 0,
            "unexpected package SID", ERROR_INVALID_DATA);
        require(reinterpret_cast<TOKEN_GROUPS*>(caps.data())->GroupCount == 0,
            "unexpected capabilities", ERROR_INVALID_DATA);
    }
}
void set_acl(const fs::path& path, PSID sid, DWORD rights, bool replace) {
    PACL existing = nullptr;
    PSECURITY_DESCRIPTOR descriptor = nullptr;
    std::wstring name = path.wstring();
    DWORD rc = GetNamedSecurityInfoW(name.data(), SE_FILE_OBJECT, DACL_SECURITY_INFORMATION,
        nullptr, nullptr, &existing, nullptr, &descriptor);
    LocalMemory desc{descriptor};
    require(rc == ERROR_SUCCESS, "GetNamedSecurityInfoW", rc);
    EXPLICIT_ACCESSW entry{};
    entry.grfAccessPermissions = rights;
    entry.grfAccessMode = replace ? SET_ACCESS : GRANT_ACCESS;
    entry.grfInheritance = NO_INHERITANCE;
    BuildTrusteeWithSidW(&entry.Trustee, sid);
    PACL updated = nullptr;
    rc = SetEntriesInAclW(1, &entry, replace ? nullptr : existing, &updated);
    LocalMemory acl{updated};
    require(rc == ERROR_SUCCESS, "SetEntriesInAclW", rc);
    rc = SetNamedSecurityInfoW(name.data(), SE_FILE_OBJECT,
        DACL_SECURITY_INFORMATION | (replace ? PROTECTED_DACL_SECURITY_INFORMATION : 0),
        nullptr, nullptr, updated, nullptr);
    require(rc == ERROR_SUCCESS, "SetNamedSecurityInfoW", rc);
}
void protect_sentinel(const fs::path& path) {
    HANDLE raw = nullptr;
    require(OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &raw) != 0, "current token");
    Handle token(raw);
    auto user = token_info(token.value, TokenUser);
    set_acl(path, reinterpret_cast<TOKEN_USER*>(user.data())->User.Sid, FILE_ALL_ACCESS, true);
}
bool file_allowed(const wchar_t* path, DWORD access) {
    Handle h(CreateFileW(path, access, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
        nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr));
    if (h.value != INVALID_HANDLE_VALUE) return true;
    DWORD error = GetLastError();
    require(error == ERROR_ACCESS_DENIED, "unexpected file probe error", error);
    return false;
}
bool loopback_allowed(unsigned short port) {
    Winsock wsa;
    Socket s{::socket(AF_INET, SOCK_STREAM, IPPROTO_TCP)};
    if (s.value == INVALID_SOCKET) {
        int error = WSAGetLastError();
        require(error == WSAEACCES, "unexpected socket error", error);
        return false;
    }
    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    addr.sin_port = htons(port);
    if (::connect(s.value, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) == 0) return true;
    int error = WSAGetLastError();
    require(error == WSAEACCES, "unexpected loopback probe error", error);
    return false;
}
int probe(const wchar_t* sentinel, unsigned short port) {
    // Open only; never modify data or transmit anything.
    int mask = 0;
    if (file_allowed(sentinel, GENERIC_READ)) mask |= 1;
    if (file_allowed(sentinel, GENERIC_WRITE)) mask |= 2;
    if (loopback_allowed(port)) mask |= 4;
    return mask;
}
struct Attributes {
    std::vector<BYTE> storage;
    LPPROC_THREAD_ATTRIBUTE_LIST list = nullptr;
    explicit Attributes(SECURITY_CAPABILITIES& caps) {
        SIZE_T length = 0;
        InitializeProcThreadAttributeList(nullptr, 1, 0, &length);
        require(length > 0 && GetLastError() == ERROR_INSUFFICIENT_BUFFER, "attribute size");
        storage.resize(length);
        auto p = reinterpret_cast<LPPROC_THREAD_ATTRIBUTE_LIST>(storage.data());
        require(InitializeProcThreadAttributeList(p, 1, 0, &length) != 0, "initialize attributes");
        list = p;
        if (!UpdateProcThreadAttribute(list, 0, PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES,
            &caps, sizeof(caps), nullptr, nullptr)) {
            DWORD error = GetLastError();
            DeleteProcThreadAttributeList(list);
            list = nullptr;
            require(false, "set capabilities", error);
        }
    }
    ~Attributes() { if (list) DeleteProcThreadAttributeList(list); }
};
DWORD launch(const fs::path& image, const fs::path& sentinel, unsigned short port, PSID sid) {
    std::wstring command = L"\"" + image.wstring() + L"\" --probe \"" + sentinel.wstring()
        + L"\" " + std::to_wstring(port);
    wchar_t system_dir[MAX_PATH]{};
    UINT length = GetSystemDirectoryW(system_dir, MAX_PATH);
    require(length > 0 && length < MAX_PATH, "system directory");
    wchar_t environment[] = {0, 0};
    STARTUPINFOEXW startup{};
    startup.StartupInfo.cb = sizeof(STARTUPINFOW);
    PROCESS_INFORMATION info{};
    DWORD flags = CREATE_SUSPENDED | CREATE_UNICODE_ENVIRONMENT | CREATE_NO_WINDOW;
    if (sid) {
        SECURITY_CAPABILITIES caps{};
        caps.AppContainerSid = sid;
        Attributes attr(caps);
        startup.StartupInfo.cb = sizeof(startup);
        startup.lpAttributeList = attr.list;
        require(CreateProcessW(image.c_str(), command.data(), nullptr, nullptr, FALSE,
            flags | EXTENDED_STARTUPINFO_PRESENT, environment, system_dir, &startup.StartupInfo, &info) != 0,
            "launch AppContainer probe");
    } else {
        require(CreateProcessW(image.c_str(), command.data(), nullptr, nullptr, FALSE,
            flags, environment, system_dir, &startup.StartupInfo, &info) != 0, "launch baseline");
    }
    Handle process(info.hProcess), thread(info.hThread);
    try {
        verify_token(process.value, sid);
        require(ResumeThread(thread.value) != static_cast<DWORD>(-1), "resume");
        require(WaitForSingleObject(process.value, 10000) == WAIT_OBJECT_0, "probe timeout");
        DWORD code = 0;
        require(GetExitCodeProcess(process.value, &code) != 0, "probe exit code");
        return code;
    } catch (...) {
        TerminateProcess(process.value, 90);
        WaitForSingleObject(process.value, 5000);
        throw;
    }
}
int lab() {
    GUID guid{};
    require(SUCCEEDED(CoCreateGuid(&guid)), "CoCreateGuid");
    wchar_t unique[40]{};
    require(StringFromGUID2(guid, unique, 40) > 0, "GUID formatting");
    std::wstring name = L"AlexIA.Lab." + std::wstring(unique + 1, 36);
    TempDir dir(name);
    Profile profile(name);
    auto sentinel = dir.path / L"sentinel.txt";
    auto image = dir.path / L"probe.exe";
    wchar_t current[MAX_PATH]{};
    DWORD length = GetModuleFileNameW(nullptr, current, MAX_PATH);
    require(length > 0 && length < MAX_PATH, "own executable path");
    require(fs::copy_file(current, image), "copy trusted probe");
    { std::ofstream out(sentinel, std::ios::binary); out << "unchanged"; require(out.good(), "write sentinel"); }
    protect_sentinel(sentinel);
    // Grant only read/execute to this profile on the newly created directory
    // and executable. No inherited ACE, no changes to repository or user files.
    set_acl(dir.path, profile.sid, FILE_GENERIC_READ | FILE_GENERIC_EXECUTE, false);
    set_acl(image, profile.sid, FILE_GENERIC_READ | FILE_GENERIC_EXECUTE, false);
    Winsock wsa;
    Socket listener{::socket(AF_INET, SOCK_STREAM, IPPROTO_TCP)};
    require(listener.value != INVALID_SOCKET, "listener", WSAGetLastError());
    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    require(::bind(listener.value, reinterpret_cast<sockaddr*>(&address), sizeof(address)) == 0,
        "bind", WSAGetLastError());
    require(listen(listener.value, 4) == 0, "listen", WSAGetLastError());
    int size = sizeof(address);
    require(getsockname(listener.value, reinterpret_cast<sockaddr*>(&address), &size) == 0,
        "listener port", WSAGetLastError());
    unsigned short port = ntohs(address.sin_port);
    DWORD baseline = launch(image, sentinel, port, nullptr);
    std::cout << "Baseline access mask: " << baseline << "\n";
    require(baseline == 7, "positive controls failed", baseline);
    DWORD isolated = launch(image, sentinel, port, profile.sid);
    std::cout << "AppContainer access mask: " << isolated << "\n";
    require(isolated == 0, "sandbox probe failed or unexpected access", isolated);
    { std::ifstream in(sentinel, std::ios::binary); std::string value;
      in >> value; require(value == "unchanged", "sentinel changed"); }
    profile.remove();
    dir.remove();
    std::cout << "PASS: verified token, zero capabilities, file read/write and loopback denied, cleanup complete.\n";
    return 0;
}
int wmain(int argc, wchar_t** argv) {
    try {
        if (argc == 4 && std::wstring(argv[1]) == L"--probe") {
            unsigned long port = std::stoul(argv[3]);
            require(port > 0 && port <= 65535, "invalid port");
            return probe(argv[2], static_cast<unsigned short>(port));
        }
        require(argc == 1, "unexpected arguments");
        return lab();
    } catch (const std::exception& e) {
        std::cerr << "FAIL: " << e.what() << "\n";
        return 99;
    }
}
