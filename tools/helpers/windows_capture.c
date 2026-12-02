#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>

typedef struct CaptureContext {
  int index;
  int saved;
  const wchar_t *directory;
} CaptureContext;

static BOOL write_bmp(const wchar_t *path, HBITMAP bitmap, HDC source_dc,
                      int width, int height) {
  BITMAPFILEHEADER file_header;
  BITMAPINFOHEADER info;
  ZeroMemory(&file_header, sizeof(file_header));
  ZeroMemory(&info, sizeof(info));
  info.biSize = sizeof(info);
  info.biWidth = width;
  info.biHeight = height;
  info.biPlanes = 1;
  info.biBitCount = 32;
  info.biCompression = BI_RGB;

  DWORD image_size = (DWORD)(width * height * 4);
  BYTE *pixels = (BYTE *)malloc(image_size);
  if (!pixels) {
    return FALSE;
  }
  BITMAPINFO dib;
  ZeroMemory(&dib, sizeof(dib));
  dib.bmiHeader = info;
  HDC dc = CreateCompatibleDC(source_dc);
  HGDIOBJ previous = SelectObject(dc, bitmap);
  int lines = GetDIBits(dc, bitmap, 0, (UINT)height, pixels, &dib,
                        DIB_RGB_COLORS);
  SelectObject(dc, previous);
  DeleteDC(dc);
  if (lines != height) {
    free(pixels);
    return FALSE;
  }

  file_header.bfType = 0x4D42;
  file_header.bfOffBits = sizeof(BITMAPFILEHEADER) + sizeof(BITMAPINFOHEADER);
  file_header.bfSize = file_header.bfOffBits + image_size;
  FILE *stream = _wfopen(path, L"wb");
  if (!stream) {
    free(pixels);
    return FALSE;
  }
  fwrite(&file_header, sizeof(file_header), 1, stream);
  fwrite(&info, sizeof(info), 1, stream);
  fwrite(pixels, image_size, 1, stream);
  fclose(stream);
  free(pixels);
  return TRUE;
}

static BOOL CALLBACK capture_window(HWND window, LPARAM raw_context) {
  CaptureContext *context = (CaptureContext *)raw_context;
  if (!IsWindowVisible(window)) {
    return TRUE;
  }
  RECT rect;
  if (!GetWindowRect(window, &rect)) {
    return TRUE;
  }
  int width = rect.right - rect.left;
  int height = rect.bottom - rect.top;
  if (width < 200 || height < 150) {
    return TRUE;
  }

  wchar_t class_name[256] = {0};
  wchar_t title[512] = {0};
  GetClassNameW(window, class_name, ARRAYSIZE(class_name));
  GetWindowTextW(window, title, ARRAYSIZE(title));
  DWORD pid = 0;
  GetWindowThreadProcessId(window, &pid);

  HDC screen = GetDC(NULL);
  HDC memory = CreateCompatibleDC(screen);
  HBITMAP print_bitmap = CreateCompatibleBitmap(screen, width, height);
  HGDIOBJ previous = SelectObject(memory, print_bitmap);
  BOOL rendered = PrintWindow(window, memory, 0x00000002);
  SelectObject(memory, previous);

  HBITMAP screen_bitmap = CreateCompatibleBitmap(screen, width, height);
  previous = SelectObject(memory, screen_bitmap);
  HDC window_dc = GetWindowDC(window);
  BOOL blitted =
      BitBlt(memory, 0, 0, width, height, window_dc, 0, 0, SRCCOPY | CAPTUREBLT);
  if (!blitted) {
    blitted = BitBlt(memory, 0, 0, width, height, screen, rect.left, rect.top,
                     SRCCOPY | CAPTUREBLT);
  }
  SelectObject(memory, previous);
  ReleaseDC(window, window_dc);
  DeleteDC(memory);

  wchar_t print_path[MAX_PATH];
  wchar_t screen_path[MAX_PATH];
  swprintf(print_path, ARRAYSIZE(print_path), L"%ls\\capture_%02d_%lu_print.bmp",
           context->directory, context->index, (unsigned long)(ULONG_PTR)window);
  swprintf(screen_path, ARRAYSIZE(screen_path),
           L"%ls\\capture_%02d_%lu_screen.bmp", context->directory,
           context->index, (unsigned long)(ULONG_PTR)window);
  BOOL print_saved =
      rendered && write_bmp(print_path, print_bitmap, screen, width, height);
  BOOL screen_saved =
      blitted && write_bmp(screen_path, screen_bitmap, screen, width, height);
  ReleaseDC(NULL, screen);
  DeleteObject(print_bitmap);
  DeleteObject(screen_bitmap);
  wprintf(L"WINDOW index=%d hwnd=%lu pid=%lu class=%ls title=%ls "
          L"width=%d height=%d print=%d/%d screen=%d/%d print_path=%ls "
          L"screen_path=%ls\n",
          context->index, (unsigned long)(ULONG_PTR)window, (unsigned long)pid,
          class_name, title, width, height, rendered ? 1 : 0,
          print_saved ? 1 : 0, blitted ? 1 : 0, screen_saved ? 1 : 0,
          print_path, screen_path);
  context->index++;
  context->saved += (print_saved || screen_saved) ? 1 : 0;
  return TRUE;
}

int wmain(int argc, wchar_t **argv) {
  if (argc != 2) {
    fwprintf(stderr, L"usage: windows_capture.exe C:\\output-directory\n");
    return 64;
  }
  CreateDirectoryW(argv[1], NULL);
  CaptureContext context = {0, 0, argv[1]};
  EnumWindows(capture_window, (LPARAM)&context);
  wprintf(L"CAPTURED=%d\n", context.saved);
  return context.saved > 0 ? 0 : 1;
}
