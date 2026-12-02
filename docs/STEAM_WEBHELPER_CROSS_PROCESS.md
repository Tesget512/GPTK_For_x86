# Steam WebHelper First-Run and Cross-Process Resolution

Date: 2026-12-03

## Root Cause

Gcenx Wine 11.21's `winemac.so` does not implement cross-process child-window
Metal swapchains. Steam CEF renders in `steamwebhelper.exe`, while its parent
HWND belongs to `steam.exe`.

The original wrapper strategy fixed later launches but had a first-run hole:
`SteamSetup.exe` does not extract `bin/cef` immediately, so a wrapper cannot be
patched until after Steam's own bootstrap update. Freezing updates via
`Steam.cfg` then became a lifecycle workaround.

## Container-Scoped winmm Proxy

Port86 now installs a native `winmm.dll` proxy into the managed Steam prefix:

```text
system32/winmm.dll      -> 64-bit Port86 proxy
system32/winmm_orig.dll -> preserved Wine x86_64 winmm
syswow64/winmm.dll      -> 32-bit Port86 proxy
syswow64/winmm_orig.dll -> preserved Wine i386 winmm
```

The registry override is scoped only to Steam's WebHelper:

```text
HKCU\Software\Wine\AppDefaults\steamwebhelper.exe\DllOverrides
winmm = native,builtin
```

The proxy forwards all 189 Wine 11.21 winmm exports, including ordinals 2-190.
The three ordinal-only exports use architecture-preserving jump thunks; the
186 named exports use PE forwarders to `winmm_orig.dll`.

## Command-Line Injection

Wine's `GetCommandLineW` caches its command-line pointer. Changing only the PEB
`ProcessParameters->CommandLine` therefore has no observable effect in CEF.

The proxy instead:

1. Loads only when the module path is
   `...\Steam\bin\cef\cef.win*` and the executable is
   `steamwebhelper.exe`.
2. Skips child commands containing `--type=`.
3. Builds a command line with `--in-process-gpu` appended.
4. Patches `GetCommandLineW` and `GetCommandLineA` imports in every already
   loaded module before CEF reads its arguments.

The main `steam.exe` receives:

```text
-cef-disable-gpu
-cef-disable-gpu-compositing
```

Steam propagates the corresponding `--disable-gpu` and
`--disable-gpu-compositing` switches into the WebHelper browser process.

## Lifecycle

`steam install` now:

1. Creates and initializes the managed prefix.
2. Preserves Wine's winmm DLLs and installs the proxies.
3. Imports the scoped AppDefaults override.
4. Runs the official Steam installer.

`steam launch` idempotently repairs the same proxy state before starting.
Neither operation patches Steam files, creates a helper wrapper, or freezes
Steam updates. A future Steam self-update can replace its own CEF files and the
existing AppDefaults override still loads the proxy on the next helper launch.

Legacy `port86-helper.json` wrappers are restored automatically when found.

## Verification

The dedicated `winmm-proxy-probe64.exe` was copied as
`Steam\bin\cef\cef.winprobe\steamwebhelper.exe`. Its own `GetCommandLineW`
returned:

```text
"...\steamwebhelper.exe" C:\port86cap\winmm-probe-result-3.txt
--probe-original --in-process-gpu
```

The clean first-run Steam log records the official helper being launched with
the software-compositing flags and its command-line buffer tail contains the
start of the proxy-appended `--in-p...` switch because Steam truncates that
diagnostic line at its fixed buffer size.

Windows `PrintWindow` can still return a false-negative all-zero bitmap for
CEF GPU surfaces; it is not treated as the visual proof when process, registry,
command-line, and user-visible window evidence agree.
