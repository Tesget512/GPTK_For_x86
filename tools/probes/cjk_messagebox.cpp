#include <windows.h>

#include <chrono>
#include <cstdio>
#include <cstring>
#include <string>
#include <thread>

static void PrintResolvedFace(HDC dc, const wchar_t *requested)
{
    LOGFONTW lf{};
    lf.lfHeight = -24;
    lf.lfWeight = FW_NORMAL;
    lf.lfCharSet = DEFAULT_CHARSET;
    lf.lfQuality = CLEARTYPE_QUALITY;
    lf.lfPitchAndFamily = DEFAULT_PITCH | FF_DONTCARE;
    lstrcpynW(lf.lfFaceName, requested, LF_FACESIZE);

    HFONT font = CreateFontIndirectW(&lf);
    if (!font)
    {
        wprintf(L"font=\"%ls\" create=FAILED error=%lu\n", requested, GetLastError());
        return;
    }

    HGDIOBJ previous = SelectObject(dc, font);
    wchar_t resolved[LF_FACESIZE]{};
    const int count = GetTextFaceW(dc, LF_FACESIZE, resolved);
    SelectObject(dc, previous);
    DeleteObject(font);

    if (count > 0)
    {
        wprintf(L"font=\"%ls\" resolved=\"%ls\"\n", requested, resolved);
    }
    else
    {
        wprintf(L"font=\"%ls\" resolve=FAILED error=%lu\n", requested, GetLastError());
    }
}

static bool SaveWindowBitmap(HWND window, const wchar_t *path)
{
    RECT rect{};
    if (!GetWindowRect(window, &rect))
    {
        wprintf(L"window_capture=GetWindowRect FAILED error=%lu\n", GetLastError());
        return false;
    }

    const int width = rect.right - rect.left;
    const int height = rect.bottom - rect.top;
    if (width <= 0 || height <= 0)
    {
        wprintf(L"window_capture=invalid_size %dx%d\n", width, height);
        return false;
    }

    BITMAPINFO info{};
    info.bmiHeader.biSize = sizeof(info.bmiHeader);
    info.bmiHeader.biWidth = width;
    info.bmiHeader.biHeight = -height;
    info.bmiHeader.biPlanes = 1;
    info.bmiHeader.biBitCount = 32;
    info.bmiHeader.biCompression = BI_RGB;

    void *pixels = nullptr;
    HBITMAP bitmap = CreateDIBSection(nullptr, &info, DIB_RGB_COLORS, &pixels, nullptr, 0);
    HDC memory = CreateCompatibleDC(nullptr);
    if (!bitmap || !memory || !pixels)
    {
        if (memory)
        {
            DeleteDC(memory);
        }
        if (bitmap)
        {
            DeleteObject(bitmap);
        }
        wprintf(L"window_capture=CreateDIB FAILED\n");
        return false;
    }

    HGDIOBJ previous = SelectObject(memory, bitmap);
    constexpr UINT kPrintWindowRenderFullContent = 0x00000002;
    BOOL captured = PrintWindow(window, memory, kPrintWindowRenderFullContent);
    if (!captured)
    {
        HDC windowDc = GetWindowDC(window);
        if (windowDc)
        {
            captured = BitBlt(memory, 0, 0, width, height, windowDc, 0, 0, SRCCOPY);
            ReleaseDC(window, windowDc);
        }
    }
    SelectObject(memory, previous);
    DeleteDC(memory);

    if (!captured)
    {
        DeleteObject(bitmap);
        wprintf(L"window_capture=BitBlt FAILED error=%lu\n", GetLastError());
        return false;
    }

    BITMAPFILEHEADER fileHeader{};
    fileHeader.bfType = 0x4d42;
    fileHeader.bfOffBits = sizeof(fileHeader) + sizeof(BITMAPINFOHEADER);
    fileHeader.bfSize = fileHeader.bfOffBits + static_cast<DWORD>(width * height * 4);

    HANDLE file = CreateFileW(
        path,
        GENERIC_WRITE,
        0,
        nullptr,
        CREATE_ALWAYS,
        FILE_ATTRIBUTE_NORMAL,
        nullptr);
    if (file == INVALID_HANDLE_VALUE)
    {
        DeleteObject(bitmap);
        wprintf(L"window_capture=CreateFile FAILED error=%lu path=\"%ls\"\n", GetLastError(), path);
        return false;
    }

    DWORD written = 0;
    bool ok = WriteFile(file, &fileHeader, sizeof(fileHeader), &written, nullptr) &&
              written == sizeof(fileHeader);
    ok = ok && WriteFile(file, &info.bmiHeader, sizeof(info.bmiHeader), &written, nullptr) &&
         written == sizeof(info.bmiHeader);
    const DWORD pixelBytes = static_cast<DWORD>(width * height * 4);
    ok = ok && WriteFile(file, pixels, pixelBytes, &written, nullptr) && written == pixelBytes;
    CloseHandle(file);
    DeleteObject(bitmap);

    wprintf(
        L"window_capture=%ls path=\"%ls\" size=%dx%d\n",
        ok ? L"PASS" : L"FAILED",
        path,
        width,
        height);
    return ok;
}

static void CaptureDialogWhenReady(std::wstring path)
{
    HWND window = nullptr;
    for (int attempt = 0; attempt < 150 && !window; ++attempt)
    {
        window = FindWindowW(L"#32770", L"Port86 CJK Glyph Probe");
        if (!window)
        {
            Sleep(100);
        }
    }

    if (!window)
    {
        wprintf(L"window_capture=window_not_found\n");
        return;
    }

    Sleep(500);
    SaveWindowBitmap(window, path.c_str());

    // Keep the dialog visible briefly after capture, then let the finite probe exit.
    Sleep(1500);
    PostMessageW(window, WM_CLOSE, 0, 0);
}

int main(int argc, char **argv)
{
    std::wstring outputPath = L"Z:\\tmp\\p86_cjk_gui\\cjk-messagebox.bmp";
    if (argc > 1)
    {
        outputPath.assign(argv[1], argv[1] + std::strlen(argv[1]));
    }

    HDC dc = CreateCompatibleDC(nullptr);
    if (dc)
    {
        PrintResolvedFace(dc, L"MS Shell Dlg");
        PrintResolvedFace(dc, L"MS Shell Dlg 2");
        DeleteDC(dc);
    }

    const wchar_t *message =
        L"Simplified: \u7b80\u4f53\u4e2d\u6587\uff0c\u6e05\u6670\u65e0\u65b9\u5757\u3002\n"
        L"Traditional: \u7e41\u9ad4\u4e2d\u6587\uff0c\u6e05\u6670\u7121\u65b9\u584a\u3002\n"
        L"Japanese: \u65e5\u672c\u8a9e\u306e\u8868\u793a\u3092\u78ba\u8a8d\u3057\u307e\u3059\u3002\n"
        L"Korean: \ud55c\uad6d\uc5b4 \ud45c\uc2dc\ub97c \ud655\uc778\ud569\ub2c8\ub2e4.\n"
        L"ASCII: The quick brown fox 0123456789\n\n"
        L"Requested substitutions: MS Shell Dlg / MS Shell Dlg 2";

    std::thread capture(CaptureDialogWhenReady, outputPath);
    const int result = MessageBoxW(
        nullptr,
        message,
        L"Port86 CJK Glyph Probe",
        MB_OK | MB_ICONINFORMATION | MB_SETFOREGROUND | MB_TOPMOST);

    capture.join();
    std::printf("message_box_result=%d\n", result);
    return 0;
}
