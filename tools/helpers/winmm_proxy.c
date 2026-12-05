#include <windows.h>
#include <string.h>

#define PORT86_CEF_GPU_SWITCH L" --in-process-gpu"
#define PORT86_HOOK_LOG L"C:\\Port86\\steam-winmm-hook.log"

FARPROC port86_ordinal_2_target;
FARPROC port86_ordinal_3_target;
FARPROC port86_ordinal_4_target;
static wchar_t *port86_command_line_w;
static char *port86_command_line_a;
static ULONG_PTR port86_hook_target_w;
static ULONG_PTR port86_hook_target_a;
static ULONG_PTR port86_hook_detour_w;
static ULONG_PTR port86_hook_detour_a;

static void resolve_ordinal_targets(void) {
  HMODULE original = GetModuleHandleW(L"winmm_orig.dll");
  if (original == NULL) {
    return;
  }
  port86_ordinal_2_target =
      GetProcAddress(original, (LPCSTR)(ULONG_PTR)2);
  port86_ordinal_3_target =
      GetProcAddress(original, (LPCSTR)(ULONG_PTR)3);
  port86_ordinal_4_target =
      GetProcAddress(original, (LPCSTR)(ULONG_PTR)4);
}

#if defined(__clang__)
#define PORT86_NAKED __attribute__((naked, noreturn))
#else
#define PORT86_NAKED
#endif

#if defined(_WIN64)
PORT86_NAKED void port86_ordinal_2(void) {
  __asm__("jmp *port86_ordinal_2_target(%rip)");
}
PORT86_NAKED void port86_ordinal_3(void) {
  __asm__("jmp *port86_ordinal_3_target(%rip)");
}
PORT86_NAKED void port86_ordinal_4(void) {
  __asm__("jmp *port86_ordinal_4_target(%rip)");
}
#else
PORT86_NAKED void port86_ordinal_2(void) {
  __asm__("jmp *_port86_ordinal_2_target");
}
PORT86_NAKED void port86_ordinal_3(void) {
  __asm__("jmp *_port86_ordinal_3_target");
}
PORT86_NAKED void port86_ordinal_4(void) {
  __asm__("jmp *_port86_ordinal_4_target");
}
#endif

static BOOL wide_contains(const wchar_t *text, const wchar_t *needle) {
  if (text == NULL || needle == NULL) {
    return FALSE;
  }
  for (; *text != L'\0'; ++text) {
    const wchar_t *left = text;
    const wchar_t *right = needle;
    while (*left != L'\0' && *right != L'\0' &&
           towlower(*left) == towlower(*right)) {
      ++left;
      ++right;
    }
    if (*right == L'\0') {
      return TRUE;
    }
  }
  return FALSE;
}

static BOOL is_steam_webhelper(void) {
  wchar_t path[32768];
  DWORD length = GetModuleFileNameW(NULL, path, ARRAYSIZE(path));
  if (length == 0 || length >= ARRAYSIZE(path)) {
    return FALSE;
  }
  wchar_t *name = NULL;
  for (wchar_t *cursor = path; *cursor != L'\0'; ++cursor) {
    if (*cursor == L'\\' || *cursor == L'/') {
      name = cursor;
    }
  }
  if (name == NULL) {
    name = path;
  } else {
    ++name;
  }
  return _wcsicmp(name, L"steamwebhelper.exe") == 0 &&
         wide_contains(path, L"\\Steam\\bin\\cef\\cef.win");
}

static size_t wide_length(const wchar_t *text) {
  size_t length = 0;
  while (text != NULL && text[length] != L'\0') {
    ++length;
  }
  return length;
}

static void copy_wide(wchar_t *destination, const wchar_t *source,
                      size_t length) {
  for (size_t index = 0; index < length; ++index) {
    destination[index] = source[index];
  }
}

static void build_expanded_command_lines(void) {
  const wchar_t *command_line = GetCommandLineW();
  if (command_line == NULL ||
      wide_contains(command_line, L"--type=") ||
      wide_contains(command_line, L"--in-process-gpu")) {
    return;
  }

  size_t original_length = wide_length(command_line);
  size_t switch_length = wide_length(PORT86_CEF_GPU_SWITCH);
  SIZE_T bytes = (original_length + switch_length + 1) * sizeof(wchar_t);
  port86_command_line_w =
      (wchar_t *)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, bytes);
  if (port86_command_line_w == NULL) {
    return;
  }
  copy_wide(port86_command_line_w, command_line, original_length);
  copy_wide(port86_command_line_w + original_length, PORT86_CEF_GPU_SWITCH,
            switch_length);
  port86_command_line_w[original_length + switch_length] = L'\0';

  int ansi_length =
      WideCharToMultiByte(CP_ACP, 0, port86_command_line_w, -1, NULL, 0, NULL,
                          NULL);
  if (ansi_length > 0) {
    port86_command_line_a =
        (char *)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY,
                          (SIZE_T)ansi_length);
    if (port86_command_line_a != NULL) {
      WideCharToMultiByte(CP_ACP, 0, port86_command_line_w, -1,
                          port86_command_line_a, ansi_length, NULL, NULL);
    }
  }
}

static LPWSTR WINAPI proxy_get_command_line_w(void) {
  return port86_command_line_w != NULL ? port86_command_line_w
                                       : (LPWSTR)L"";
}

static LPSTR WINAPI proxy_get_command_line_a(void) {
  return port86_command_line_a != NULL ? port86_command_line_a : (LPSTR)"";
}

static void append_log_text(HANDLE log, const wchar_t *text) {
  if (log == INVALID_HANDLE_VALUE || text == NULL) {
    return;
  }
  DWORD length = (DWORD)(wide_length(text) * sizeof(wchar_t));
  DWORD written = 0;
  WriteFile(log, text, length, &written, NULL);
}

static HANDLE open_hook_log(void) {
  return CreateFileW(PORT86_HOOK_LOG, FILE_APPEND_DATA,
                     FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_ALWAYS,
                     FILE_ATTRIBUTE_NORMAL, NULL);
}

static void append_log_value(HANDLE log, const wchar_t *label,
                             ULONG_PTR value) {
  static const wchar_t digits[] = L"0123456789ABCDEF";
  wchar_t buffer[2 * sizeof(ULONG_PTR) + 1];
  for (size_t index = 0; index < sizeof(ULONG_PTR) * 2; ++index) {
    size_t shift = (sizeof(ULONG_PTR) * 2 - index - 1) * 4;
    buffer[index] = digits[(value >> shift) & 0xF];
  }
  buffer[sizeof(ULONG_PTR) * 2] = L'\0';
  append_log_text(log, label);
  append_log_text(log, L"0x");
  append_log_text(log, buffer);
  append_log_text(log, L"\r\n");
}

static BOOL install_inline_hook(HMODULE kernelbase, const char *name,
                                const void *detour, BOOL wide,
                                const wchar_t **failure) {
  *failure = L"target-missing";
  FARPROC target = GetProcAddress(kernelbase, name);
  if (target == NULL || detour == NULL) {
    return FALSE;
  }
  if (wide) {
    port86_hook_target_w = (ULONG_PTR)target;
    port86_hook_detour_w = (ULONG_PTR)detour;
  } else {
    port86_hook_target_a = (ULONG_PTR)target;
    port86_hook_detour_a = (ULONG_PTR)detour;
  }

#if defined(_WIN64)
  const BYTE expected_prefix[] = {0x48, 0x8B, 0x05};
  const SIZE_T patch_size = 14;
  const SIZE_T inspect_size = 14;
  BYTE patch[14] = {0xFF, 0x25, 0x00, 0x00, 0x00, 0x00};
  memcpy(patch + 6, &detour, sizeof(detour));
#else
  const BYTE expected_prefix[] = {0x66, 0x90, 0x55, 0x89, 0xE5, 0xA1};
  const SIZE_T patch_size = 5;
  const SIZE_T inspect_size = 12;
  INT64 relative = (INT64)(ULONG_PTR)detour -
                   (INT64)((ULONG_PTR)target + patch_size);
  if (relative < -2147483648LL || relative > 2147483647LL) {
    *failure = L"relative-range";
    return FALSE;
  }
  INT32 relative32 = (INT32)relative;
  BYTE patch[5] = {0xE9, 0x00, 0x00, 0x00, 0x00};
  memcpy(patch + 1, &relative32, sizeof(relative32));
#endif

  BYTE current[14] = {0};
  memcpy(current, target, inspect_size);
  if (memcmp(current, expected_prefix, sizeof(expected_prefix)) != 0) {
    *failure = L"prefix-mismatch";
    return FALSE;
  }
#if defined(_WIN64)
  if (current[7] != 0xC3) {
    *failure = L"return-mismatch";
    return FALSE;
  }
  for (SIZE_T index = 8; index < patch_size; ++index) {
    if (current[index] != 0xCC && current[index] != 0x90) {
      *failure = L"padding-mismatch";
      return FALSE;
    }
  }
#else
  if (current[10] != 0x5D || current[11] != 0xC3) {
    *failure = L"return-mismatch";
    return FALSE;
  }
#endif

  DWORD old_protect = 0;
  if (!VirtualProtect(target, patch_size, PAGE_EXECUTE_READWRITE,
                      &old_protect)) {
    *failure = L"protect-mismatch";
    return FALSE;
  }
  memcpy(target, patch, patch_size);
  FlushInstructionCache(GetCurrentProcess(), target, patch_size);
  DWORD ignored = 0;
  VirtualProtect(target, patch_size, old_protect, &ignored);
  *failure = L"none";
  return TRUE;
}

static BOOL install_kernelbase_hooks(BOOL *hook_w, BOOL *hook_a,
                                     const wchar_t **failure_w,
                                     const wchar_t **failure_a) {
  HMODULE kernelbase = GetModuleHandleW(L"kernelbase.dll");
  if (kernelbase == NULL) {
    *hook_w = FALSE;
    *hook_a = FALSE;
    *failure_w = L"kernelbase-missing";
    *failure_a = L"kernelbase-missing";
    return FALSE;
  }
  *hook_w = install_inline_hook(kernelbase, "GetCommandLineW",
                                (const void *)proxy_get_command_line_w,
                                TRUE, failure_w);
  *hook_a = install_inline_hook(kernelbase, "GetCommandLineA",
                                (const void *)proxy_get_command_line_a,
                                FALSE, failure_a);
  return *hook_w && *hook_a;
}

BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, LPVOID reserved) {
  (void)instance;
  (void)reserved;
  if (reason == DLL_PROCESS_ATTACH) {
    resolve_ordinal_targets();
    if (is_steam_webhelper()) {
      build_expanded_command_lines();
      if (port86_command_line_w != NULL) {
        BOOL hook_w = FALSE;
        BOOL hook_a = FALSE;
        const wchar_t *failure_w = L"not-attempted";
        const wchar_t *failure_a = L"not-attempted";
        BOOL installed = install_kernelbase_hooks(
            &hook_w, &hook_a, &failure_w, &failure_a);
        HANDLE log = open_hook_log();
#if defined(_WIN64)
        append_log_text(log, L"arch=64\r\n");
#else
        append_log_text(log, L"arch=32\r\n");
#endif
        append_log_text(log, installed ? L"hooks=installed\r\n"
                                      : L"hooks=failed\r\n");
        append_log_text(log, hook_w ? L"hook_w=installed\r\n"
                                    : L"hook_w=failed\r\n");
        append_log_text(log, L"hook_w_failure=");
        append_log_text(log, failure_w);
        append_log_text(log, L"\r\n");
        append_log_value(log, L"hook_w_target=", port86_hook_target_w);
        append_log_value(log, L"hook_w_detour=", port86_hook_detour_w);
        append_log_text(log, hook_a ? L"hook_a=installed\r\n"
                                    : L"hook_a=failed\r\n");
        append_log_text(log, L"hook_a_failure=");
        append_log_text(log, failure_a);
        append_log_text(log, L"\r\n");
        append_log_value(log, L"hook_a_target=", port86_hook_target_a);
        append_log_value(log, L"hook_a_detour=", port86_hook_detour_a);
        append_log_text(log, L"command_line=");
        append_log_text(log, port86_command_line_w);
        append_log_text(log, L"\r\n");
        if (log != INVALID_HANDLE_VALUE) {
          CloseHandle(log);
        }
      }
    }
  }
  return TRUE;
}
