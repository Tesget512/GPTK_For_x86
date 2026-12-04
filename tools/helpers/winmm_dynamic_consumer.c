#include <windows.h>

__declspec(dllexport) const wchar_t *port86_dynamic_command_line(void) {
  return GetCommandLineW();
}
