// Harness for the instrumented fixed-frame sample. Never treats a timeout as success.
#include <windows.h>
#include <cstdio>
#include <cwchar>
#include <string>

int wmain(int argc, wchar_t** argv)
{
    if (argc < 2 || argc > 3 || (argc == 3 && std::wcscmp(argv[2], L"-warp") != 0))
        return 2;
    SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX);
    std::wstring command = L"\"" + std::wstring(argv[1]) + L"\"";
    if (argc == 3)
        command += L" -warp";
    STARTUPINFOW si{};
    si.cb = sizeof(si);
    PROCESS_INFORMATION pi{};
    if (!CreateProcessW(argv[1], &command[0], nullptr, nullptr, FALSE, 0, nullptr, nullptr, &si, &pi))
    {
        std::printf("L1_CREATE_PROCESS_ERROR %lu\n", GetLastError());
        return 3;
    }
    CloseHandle(pi.hThread);
    const DWORD wait = WaitForSingleObject(pi.hProcess, 35000);
    if (wait != WAIT_OBJECT_0)
    {
        TerminateProcess(pi.hProcess, 124);
        WaitForSingleObject(pi.hProcess, 2000);
        CloseHandle(pi.hProcess);
        std::printf("L1_WAIT_FAILED 0x%08lX\n", wait);
        return 124;
    }
    DWORD code = 1;
    const BOOL ok = GetExitCodeProcess(pi.hProcess, &code);
    CloseHandle(pi.hProcess);
    if (!ok)
        return 4;
    std::printf("L1_CHILD_EXIT %lu (0x%08lX)\n", code, code);
    return code != 0;
}
