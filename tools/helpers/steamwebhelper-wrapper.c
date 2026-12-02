#include <windows.h>
#include <shellapi.h>
#include <stdlib.h>
#include <wchar.h>

#define PORT86_EXIT_REAL_MISSING 126
#define PORT86_EXIT_CREATE_FAILED 127

static BOOL has_flag(int argc, wchar_t **argv, const wchar_t *flag) {
  size_t length = wcslen(flag);
  for (int index = 1; index < argc; ++index) {
    if (wcsncmp(argv[index], flag, length) == 0 &&
        (argv[index][length] == L'\0' || argv[index][length] == L'=')) {
      return TRUE;
    }
  }
  return FALSE;
}

static BOOL is_child_process(int argc, wchar_t **argv) {
  return has_flag(argc, argv, L"--type");
}

static void append_mode_flag(int argc, wchar_t **argv, const wchar_t *flag,
                             wchar_t *mode, size_t mode_length,
                             wchar_t *line, size_t line_capacity,
                             size_t *used) {
  if (has_flag(argc, argv, flag) || *used >= line_capacity) {
    return;
  }
  int written = swprintf(line + *used, line_capacity - *used, L" %ls", flag);
  if (written > 0) {
    *used += (size_t)written;
  }
  (void)mode;
  (void)mode_length;
}

static BOOL needs_quotes(const wchar_t *argument) {
  if (!argument || !*argument) {
    return TRUE;
  }
  for (const wchar_t *cursor = argument; *cursor; ++cursor) {
    if (*cursor == L' ' || *cursor == L'\t' || *cursor == L'"') {
      return TRUE;
    }
  }
  return FALSE;
}

static size_t quoted_argument_length(const wchar_t *argument) {
  if (!needs_quotes(argument)) {
    return wcslen(argument);
  }
  size_t length = 2;
  size_t backslashes = 0;
  for (const wchar_t *cursor = argument; *cursor; ++cursor) {
    if (*cursor == L'\\') {
      ++backslashes;
      ++length;
      continue;
    }
    if (*cursor == L'"') {
      length += backslashes + 2;
      backslashes = 0;
      ++length;
      continue;
    }
    backslashes = 0;
    ++length;
  }
  length += backslashes;
  return length;
}

static void append_quoted_argument(wchar_t *destination, size_t *used,
                                   const wchar_t *argument) {
  if (*used) {
    destination[(*used)++] = L' ';
  }
  if (!needs_quotes(argument)) {
    size_t length = wcslen(argument);
    memcpy(destination + *used, argument, length * sizeof(wchar_t));
    *used += length;
    return;
  }
  destination[(*used)++] = L'"';
  size_t backslashes = 0;
  for (const wchar_t *cursor = argument; *cursor; ++cursor) {
    if (*cursor == L'\\') {
      destination[(*used)++] = L'\\';
      ++backslashes;
      continue;
    }
    if (*cursor == L'"') {
      for (size_t index = 0; index < backslashes + 1; ++index) {
        destination[(*used)++] = L'\\';
      }
      destination[(*used)++] = L'"';
      backslashes = 0;
      continue;
    }
    destination[(*used)++] = *cursor;
    backslashes = 0;
  }
  for (size_t index = 0; index < backslashes; ++index) {
    destination[(*used)++] = L'\\';
  }
  destination[(*used)++] = L'"';
}

static BOOL sibling_real_helper(wchar_t *real_path, size_t capacity) {
  DWORD length = GetModuleFileNameW(NULL, real_path, (DWORD)capacity);
  if (length == 0 || length >= capacity) {
    return FALSE;
  }
  wchar_t *slash = wcsrchr(real_path, L'\\');
  if (!slash) {
    slash = wcsrchr(real_path, L'/');
  }
  if (!slash) {
    return FALSE;
  }
  slash[1] = L'\0';
  if (wcslen(real_path) + wcslen(L"steamwebhelper_real.exe") + 1 > capacity) {
    return FALSE;
  }
  wcscat(real_path, L"steamwebhelper_real.exe");
  return GetFileAttributesW(real_path) != INVALID_FILE_ATTRIBUTES;
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command_line,
                    int show_command) {
  (void)instance;
  (void)previous;
  (void)command_line;
  (void)show_command;

  wchar_t real_path[32768];
  if (!sibling_real_helper(real_path, ARRAYSIZE(real_path))) {
    return PORT86_EXIT_REAL_MISSING;
  }

  int argc = 0;
  wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
  if (!argv || argc < 1) {
    if (argv) {
      LocalFree(argv);
    }
    return PORT86_EXIT_CREATE_FAILED;
  }

  wchar_t mode[64] = L"in-process-disable-gpu";
  DWORD mode_length = GetEnvironmentVariableW(
      L"PORT86_CEF_MODE", mode, (DWORD)ARRAYSIZE(mode));
  if (mode_length == 0 || mode_length >= ARRAYSIZE(mode)) {
    wcscpy(mode, L"in-process-disable-gpu");
  }

  size_t capacity = quoted_argument_length(real_path) + 1;
  for (int index = 1; index < argc; ++index) {
    capacity += quoted_argument_length(argv[index]) + 1;
  }
  capacity += 128;
  wchar_t *new_command_line = (wchar_t *)calloc(capacity, sizeof(wchar_t));
  if (!new_command_line) {
    LocalFree(argv);
    return PORT86_EXIT_CREATE_FAILED;
  }
  size_t used = 0;
  append_quoted_argument(new_command_line, &used, real_path);
  for (int index = 1; index < argc; ++index) {
    append_quoted_argument(new_command_line, &used, argv[index]);
  }

  if (!is_child_process(argc, argv)) {
    if (_wcsicmp(mode, L"single-process") == 0) {
      append_mode_flag(argc, argv, L"--disable-gpu", mode,
                       ARRAYSIZE(mode), new_command_line, capacity, &used);
      append_mode_flag(argc, argv, L"--single-process", mode,
                       ARRAYSIZE(mode), new_command_line, capacity, &used);
    } else if (_wcsicmp(mode, L"in-process-disable-gpu") == 0) {
      append_mode_flag(argc, argv, L"--in-process-gpu", mode,
                       ARRAYSIZE(mode), new_command_line, capacity, &used);
      append_mode_flag(argc, argv, L"--disable-gpu", mode,
                       ARRAYSIZE(mode), new_command_line, capacity, &used);
      append_mode_flag(argc, argv, L"--disable-gpu-compositing", mode,
                       ARRAYSIZE(mode), new_command_line, capacity, &used);
    } else if (_wcsicmp(mode, L"disable-gpu-compositing") == 0) {
      append_mode_flag(argc, argv, L"--disable-gpu", mode,
                       ARRAYSIZE(mode), new_command_line, capacity, &used);
      append_mode_flag(argc, argv, L"--disable-gpu-compositing", mode,
                       ARRAYSIZE(mode), new_command_line, capacity, &used);
    } else {
      append_mode_flag(argc, argv, L"--in-process-gpu", mode,
                       ARRAYSIZE(mode), new_command_line, capacity, &used);
    }
  }
  LocalFree(argv);

  wchar_t current_directory[32768];
  DWORD current_length = GetCurrentDirectoryW(
      (DWORD)ARRAYSIZE(current_directory), current_directory);
  const wchar_t *working_directory =
      current_length > 0 && current_length < ARRAYSIZE(current_directory)
          ? current_directory
          : NULL;

  STARTUPINFOW startup_info;
  PROCESS_INFORMATION process_info;
  ZeroMemory(&startup_info, sizeof(startup_info));
  ZeroMemory(&process_info, sizeof(process_info));
  startup_info.cb = sizeof(startup_info);
  GetStartupInfoW(&startup_info);

  BOOL created = CreateProcessW(
      real_path, new_command_line, NULL, NULL, TRUE,
      CREATE_UNICODE_ENVIRONMENT, NULL, working_directory,
      &startup_info, &process_info);
  free(new_command_line);
  if (!created) {
    return PORT86_EXIT_CREATE_FAILED;
  }
  WaitForSingleObject(process_info.hProcess, INFINITE);
  DWORD exit_code = PORT86_EXIT_CREATE_FAILED;
  GetExitCodeProcess(process_info.hProcess, &exit_code);
  CloseHandle(process_info.hThread);
  CloseHandle(process_info.hProcess);
  return (int)exit_code;
}
