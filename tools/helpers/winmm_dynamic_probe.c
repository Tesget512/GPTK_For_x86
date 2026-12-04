#include <windows.h>
#include <mmsystem.h>
#include <stdio.h>

typedef const wchar_t *(*command_line_fn)(void);

int wmain(int argc, wchar_t **argv) {
  if (argc != 3) {
    fwprintf(stderr,
             L"usage: winmm_dynamic_probe.exe OUTPUT_FILE CONSUMER_DLL\n");
    return 64;
  }

  /* Force the proxy DLL to load before the consumer DLL is resolved. */
  DWORD tick = timeGetTime();
  HMODULE consumer = LoadLibraryW(argv[2]);
  if (consumer == NULL) {
    fwprintf(stderr, L"LoadLibraryW failed: %lu\n", GetLastError());
    return 65;
  }

  command_line_fn dynamic_command_line =
      (command_line_fn)GetProcAddress(consumer, "port86_dynamic_command_line");
  if (dynamic_command_line == NULL) {
    fwprintf(stderr, L"GetProcAddress failed: %lu\n", GetLastError());
    return 66;
  }

  FILE *output = _wfopen(argv[1], L"w, ccs=UTF-8");
  if (output == NULL) {
    return 67;
  }
  fwprintf(output, L"tick=%lu\n", (unsigned long)tick);
  fwprintf(output, L"exe_command_line=%ls\n", GetCommandLineW());
  fwprintf(output, L"dynamic_command_line=%ls\n", dynamic_command_line());
  fclose(output);
  FreeLibrary(consumer);
  return 0;
}
