#include <windows.h>
#include <mmsystem.h>
#include <stdio.h>

int wmain(int argc, wchar_t **argv) {
  if (argc != 3) {
    fwprintf(stderr, L"usage: winmm_proxy_probe.exe OUTPUT_FILE ARG\n");
    return 64;
  }
  DWORD tick = timeGetTime();
  FILE *output = _wfopen(argv[1], L"w, ccs=UTF-8");
  if (output == NULL) {
    return 65;
  }
  fwprintf(output, L"tick=%lu\ncommand_line=%ls\n", (unsigned long)tick,
           GetCommandLineW());
  fclose(output);
  return 0;
}
