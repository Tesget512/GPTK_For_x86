#include <windows.h>
#include <winternl.h>

#define PORT86_CEF_GPU_SWITCH L" --in-process-gpu"

FARPROC port86_ordinal_2_target;
FARPROC port86_ordinal_3_target;
FARPROC port86_ordinal_4_target;
static wchar_t *port86_command_line_w;
static char *port86_command_line_a;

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

static BOOL ascii_equal(const char *left, const char *right) {
  while (*left != '\0' && *right != '\0') {
    char a = *left++;
    char b = *right++;
    if (a >= 'A' && a <= 'Z') {
      a = (char)(a - 'A' + 'a');
    }
    if (b >= 'A' && b <= 'Z') {
      b = (char)(b - 'A' + 'a');
    }
    if (a != b) {
      return FALSE;
    }
  }
  return *left == '\0' && *right == '\0';
}

static void patch_module_command_line_imports(HMODULE module) {
  if (module == NULL) {
    return;
  }
  BYTE *base = (BYTE *)module;
  IMAGE_DOS_HEADER *dos = (IMAGE_DOS_HEADER *)base;
  if (dos->e_magic != IMAGE_DOS_SIGNATURE) {
    return;
  }
  IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(base + dos->e_lfanew);
  if (nt->Signature != IMAGE_NT_SIGNATURE) {
    return;
  }
  IMAGE_DATA_DIRECTORY directory =
      nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
  if (directory.VirtualAddress == 0 || directory.Size == 0) {
    return;
  }

  IMAGE_IMPORT_DESCRIPTOR *descriptor =
      (IMAGE_IMPORT_DESCRIPTOR *)(base + directory.VirtualAddress);
  for (; descriptor->Name != 0; ++descriptor) {
    IMAGE_THUNK_DATA *name_thunk =
        (IMAGE_THUNK_DATA *)(base + (descriptor->OriginalFirstThunk != 0
                                         ? descriptor->OriginalFirstThunk
                                         : descriptor->FirstThunk));
    IMAGE_THUNK_DATA *address_thunk =
        (IMAGE_THUNK_DATA *)(base + descriptor->FirstThunk);
    for (; name_thunk->u1.AddressOfData != 0;
         ++name_thunk, ++address_thunk) {
      if (IMAGE_SNAP_BY_ORDINAL(name_thunk->u1.Ordinal)) {
        continue;
      }
      IMAGE_IMPORT_BY_NAME *import_name =
          (IMAGE_IMPORT_BY_NAME *)(base + name_thunk->u1.AddressOfData);
      void *replacement = NULL;
      if (ascii_equal((const char *)import_name->Name, "GetCommandLineW")) {
        replacement = (void *)proxy_get_command_line_w;
      } else if (ascii_equal((const char *)import_name->Name,
                             "GetCommandLineA")) {
        replacement = (void *)proxy_get_command_line_a;
      }
      if (replacement == NULL) {
        continue;
      }
      DWORD old_protect = 0;
      if (VirtualProtect(&address_thunk->u1.Function,
                         sizeof(address_thunk->u1.Function),
                         PAGE_EXECUTE_READWRITE, &old_protect)) {
        address_thunk->u1.Function = (ULONG_PTR)replacement;
        VirtualProtect(&address_thunk->u1.Function,
                       sizeof(address_thunk->u1.Function), old_protect,
                       &old_protect);
      }
    }
  }
}

static void patch_loaded_modules(void) {
  PEB *peb = (PEB *)NtCurrentTeb()->ProcessEnvironmentBlock;
  if (peb == NULL || peb->Ldr == NULL) {
    return;
  }
  LIST_ENTRY *head = &peb->Ldr->InMemoryOrderModuleList;
  for (LIST_ENTRY *entry = head->Flink; entry != head; entry = entry->Flink) {
    LDR_DATA_TABLE_ENTRY *module =
        CONTAINING_RECORD(entry, LDR_DATA_TABLE_ENTRY, InMemoryOrderLinks);
    patch_module_command_line_imports((HMODULE)module->DllBase);
  }
}

BOOL WINAPI DllMain(HINSTANCE instance, DWORD reason, LPVOID reserved) {
  (void)instance;
  (void)reserved;
  if (reason == DLL_PROCESS_ATTACH) {
    resolve_ordinal_targets();
    if (is_steam_webhelper()) {
      build_expanded_command_lines();
      if (port86_command_line_w != NULL) {
        patch_loaded_modules();
      }
    }
  }
  return TRUE;
}
