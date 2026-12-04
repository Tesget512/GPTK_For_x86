# Steam WebHelper First-Run and Cross-Process Resolution

Date: 2026-12-04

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
4. Validates the Wine 11.21 `kernelbase.dll` function layouts and installs
   process-wide inline hooks at `GetCommandLineW` and `GetCommandLineA`.
5. Returns the expanded command line for both APIs, including calls made from
   modules loaded after the proxy, such as the real `libcef.dll`.

The 64-bit `kernelbase` exports are 8-byte leaf functions followed by `0xCC`
padding; the hook uses a 14-byte absolute indirect jump. The 32-bit exports are
12-byte leaf functions followed by `0xCC` padding; the hook uses a 5-byte
`E9 rel32` jump. No hard-coded module base is used. `kernel32.dll` exports are
only jump thunks, so hooking `kernelbase` also covers consumers importing from
`kernel32`.

The proxy writes `C:\Port86\steam-winmm-hook.log` with the detected
architecture, target/detour addresses, hook result, and expanded command line.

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

The dedicated dynamic-consumer test loads `winmm.dll` first, then loads a
second DLL that directly imports `kernelbase!GetCommandLineW`. The 32-bit and
64-bit forms both return the expanded command line:

```text
exe_command_line="...\steamwebhelper.exe" ... --in-process-gpu
dynamic_command_line="...\steamwebhelper.exe" ... --in-process-gpu
```

This test was RED before the inline hook: the executable itself observed the
switch through the existing IAT patch, while the dynamically loaded
`kernelbase` consumer did not.

In the isolated real GUI run, Steam installed through the normal Port86 path
and launched from its ordinary library card. macOS WindowServer reported a
visible `Sign in to Steam` window, later `登录 Steam` after the selected
Port86 language was propagated. The process tree contained:

```text
browser=1  renderer=1  utility=2  gpu-process=0
hook_w=installed  hook_a=installed
command_line includes --in-process-gpu
```

The Chinese screenshot is:

```text
build/suites/steam-e2e/gui-first-run/Screens/steam-signin-zh.png
```

Windows `PrintWindow` can still return a false-negative all-zero bitmap for
CEF GPU surfaces; it is not treated as the visual proof when process, registry,
command-line, and user-visible window evidence agree.

Known UX gap: while the CLI installation runs, the current Port86 window only
disables its Add menu and does not expose the existing streamed install phase.
That is a Stage 2 product-experience issue, not a Steam rendering failure.
