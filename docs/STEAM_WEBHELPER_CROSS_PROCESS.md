# Steam WebHelper Cross-Process Presentation Audit

Date: 2026-12-02

## Scope

This investigation tested Windows Steam inside a disposable Port86-owned
Wine prefix with Gcenx Wine 11.21 and local D3DMetal-x86 v135. It did not
touch `/Applications/CrossOver.app`, a formal Steam bottle, `DailyApps`, or an
external Steam library. GravityMark and the blacklisted L2 tests were not run.

## Root-Cause Evidence

Gcenx Wine 11.21's `winemac.so` contains:

```text
Cross-process child window Metal swapchains are not implemented
```

The local D3DMetal v135 bridge resolves a process-local HWND/Metal view, but a
Steam CEF surface is hosted by `steam.exe` while rendering occurs in
`steamwebhelper_real.exe`. Wine's process-local `get_win_data()` lookup cannot
resolve that foreign root window.

## Wrapper Verification

The MinGW wrapper was verified to preserve argv, environment, working
directory, inherited handles, and child exit status. It appends switches only
to browser invocations, repairs state after Steam updates, and atomically
updates its sidecar manifest when the mode changes.

Live process inspection confirmed the wrapper was active:

```text
steamwebhelper_real.exe ... --in-process-gpu
steamwebhelper_real.exe ... --disable-gpu --disable-gpu-compositing
steamwebhelper_real.exe ... --disable-gpu --single-process
```

## CEF Ladder

Each test used a finite 300-second launch budget in
`/tmp/p86_steam_e2e`.

| Mode | Process observation | Window result |
|---|---|---|
| `--in-process-gpu` | No GPU child process | 700x440 `Sign in to Steam`, captured surface all zero |
| `--disable-gpu --disable-gpu-compositing` | SwiftShader GPU child present | 700x440, captured surface all zero |
| `--disable-gpu --single-process` | No GPU child process | 700x440, captured surface all zero |
| Single-process helper plus `-no-cef-sandbox -cef-single-process` | Main flags reached the real helper | 700x440, captured surface all zero |
| WineD3D whole-process fallback | WineD3D path active | 700x440, captured surface all zero |
| D3DMetal virtual desktop | Explorer-owned desktop topology | Win32 capture helper found no visible surface |

Successful Windows-side captures reported:

```text
min=0
max=0
mean=0.0
std=0.0
non_black_fraction=0.0
unique_colors=1
```

macOS Screen Recording permission is unavailable to the harness, so
`screencapture` and `CGWindowListCreateImage` could not be used. The Windows
`PrintWindow` path has the known limitation that it may not read GPU-backed
surfaces. The capture result is therefore not used alone; it agrees with the
independently observed foreign-child Metal FIXME.

## Result

The approved CEF flag ladder did not fix Steam rendering on this Wine and
D3DMetal combination. `--single-process` does not remove the cross-process
window-ownership boundary because `steam.exe` still owns the parent HWND.

The next technically sound path is a Wine `winemac.drv` remote-child
`CAMetalLayer`/`CALayerHost` bridge, or an equivalent Wine capability used by
the D3DMetal swapchain. That requires changing a Wine runtime or the Metal
bridge and was outside this task's source/hardware redlines.

This work is therefore not reported as a completed black-screen fix.
