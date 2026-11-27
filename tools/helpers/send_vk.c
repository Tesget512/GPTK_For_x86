#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    DWORD target_pid;
    const char *title_substr;
    HWND found;
    int list_only;
} FindCtx;

static void safe_get_title(HWND hwnd, char *buf, size_t cap) {
    buf[0] = '\0';
    DWORD_PTR res = 0;
    SendMessageTimeoutA(hwnd, WM_GETTEXT, (WPARAM)cap, (LPARAM)buf,
                        SMTO_ABORTIFHUNG | SMTO_BLOCK, 250, &res);
    buf[cap - 1] = '\0';
}

static BOOL CALLBACK enum_cb(HWND hwnd, LPARAM lparam) {
    FindCtx *ctx = (FindCtx *)lparam;
    DWORD pid = 0;
    GetWindowThreadProcessId(hwnd, &pid);
    BOOL vis = IsWindowVisible(hwnd);
    if (!vis && !ctx->list_only)
        return TRUE;
    char title[256] = {0};
    safe_get_title(hwnd, title, sizeof(title));
    if (ctx->list_only) {
        if (vis || title[0])
            printf("HWND=%p PID=%lu VIS=%d TITLE=%s\n", (void *)hwnd, (unsigned long)pid, vis, title);
        return TRUE;
    }
    if (ctx->target_pid != 0) {
        if (pid == ctx->target_pid && title[0]) {
            ctx->found = hwnd;
            return FALSE;
        }
        return TRUE;
    }
    if (ctx->title_substr && ctx->title_substr[0]) {
        if (strstr(title, ctx->title_substr)) {
            ctx->found = hwnd;
            return FALSE;
        }
        return TRUE;
    }
    if (strstr(title, "Ghostrunner") || strstr(title, "Unreal") || strstr(title, "UE4") ||
        strstr(title, "FSR") || strstr(title, "FidelityFX") || strstr(title, "Cauldron") ||
        strstr(title, "DX12")) {
        ctx->found = hwnd;
        return FALSE;
    }
    return TRUE;
}

int main(int argc, char **argv) {
    FindCtx ctx = {0, NULL, NULL, 0};
    int argi = 1;
    while (argi < argc) {
        if (strcmp(argv[argi], "--title") == 0 && argi + 1 < argc) {
            ctx.title_substr = argv[argi + 1];
            argi += 2;
        } else if (strcmp(argv[argi], "--pid") == 0 && argi + 1 < argc) {
            ctx.target_pid = (DWORD)strtoul(argv[argi + 1], NULL, 0);
            argi += 2;
        } else {
            break;
        }
    }
    if (argi >= argc) {
        fprintf(stderr, "Usage: send_vk.exe [--title <substr>] [--pid <pid>] list | size | close | click <x> <y> | key <vk> | <vk>\n");
        return 2;
    }
    const char *cmd = argv[argi];
    if (strcmp(cmd, "list") == 0) {
        ctx.list_only = 1;
        EnumWindows(enum_cb, (LPARAM)&ctx);
        return 0;
    }
    EnumWindows(enum_cb, (LPARAM)&ctx);
    if (!ctx.found) {
        fprintf(stderr, "NO_WINDOW_FOUND\n");
        return 1;
    }
    char title[256] = {0};
    safe_get_title(ctx.found, title, sizeof(title));
    if (strcmp(cmd, "size") == 0) {
        RECT r = {0};
        GetClientRect(ctx.found, &r);
        printf("CLIENT %ldx%ld title=%s\n", r.right - r.left, r.bottom - r.top, title);
        return 0;
    }
    if (strcmp(cmd, "close") == 0) {
        PostMessageW(ctx.found, WM_CLOSE, 0, 0);
        printf("SENT_CLOSE to hwnd=%p title=%s\n", (void *)ctx.found, title);
        return 0;
    }
    if (strcmp(cmd, "click") == 0 && argi + 2 < argc) {
        int x = atoi(argv[argi + 1]);
        int y = atoi(argv[argi + 2]);
        LPARAM lp = MAKELPARAM(x, y);
        SendMessageTimeoutW(ctx.found, WM_ACTIVATE, WA_ACTIVE, 0, SMTO_ABORTIFHUNG, 500, NULL);
        PostMessageW(ctx.found, WM_MOUSEMOVE, 0, lp);
        Sleep(80);
        PostMessageW(ctx.found, WM_LBUTTONDOWN, MK_LBUTTON, lp);
        Sleep(80);
        PostMessageW(ctx.found, WM_LBUTTONUP, 0, lp);
        printf("SENT_CLICK (%d,%d) to hwnd=%p title=%s\n", x, y, (void *)ctx.found, title);
        return 0;
    }
    const char *vk_str = (strcmp(cmd, "key") == 0 && argi + 1 < argc) ? argv[argi + 1] : cmd;
    UINT vk = (UINT)strtoul(vk_str, NULL, 0);
    UINT scan = MapVirtualKeyW(vk, MAPVK_VK_TO_VSC);
    LPARAM ldown = 1 | ((LPARAM)scan << 16);
    LPARAM lup = 1 | ((LPARAM)scan << 16) | (1u << 30) | (1u << 31);
    SendMessageTimeoutW(ctx.found, WM_ACTIVATE, WA_ACTIVE, 0, SMTO_ABORTIFHUNG, 500, NULL);
    PostMessageW(ctx.found, WM_KEYDOWN, (WPARAM)vk, ldown);
    Sleep(80);
    PostMessageW(ctx.found, WM_KEYUP, (WPARAM)vk, lup);
    printf("SENT_KEY vk=0x%X scan=0x%X to hwnd=%p title=%s\n", vk, scan, (void *)ctx.found, title);
    return 0;
}
