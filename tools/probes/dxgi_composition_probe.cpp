// Compare D3D12 HWND and DirectComposition presentation entry points.
// No DComp emulation: the composition branch must use the real factory entry.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d12.h>
#include <dxgi1_4.h>
#include <wrl/client.h>
#include <cstdio>
#include <cstring>

using Microsoft::WRL::ComPtr;

static bool step(const char *stage, HRESULT result) {
    std::printf("%s=0x%08lx\n", stage, static_cast<unsigned long>(result));
    return SUCCEEDED(result);
}

static bool inspect(IDXGISwapChain1 *chain, const DXGI_SWAP_CHAIN_DESC1 &request) {
    if (!chain) return false;
    DXGI_SWAP_CHAIN_DESC1 desc{};
    if (!step("GetDesc1", chain->GetDesc1(&desc))) return false;
    const bool match = desc.Width == request.Width && desc.Height == request.Height &&
        desc.Format == request.Format && desc.BufferCount == request.BufferCount &&
        desc.BufferUsage == request.BufferUsage && desc.SwapEffect == request.SwapEffect &&
        desc.SampleDesc.Count == 1 && desc.Scaling == request.Scaling && desc.AlphaMode == request.AlphaMode;
    std::printf("descriptor_match=%d\n", match);
    ComPtr<ID3D12Resource> buffer;
    return step("GetBuffer0", chain->GetBuffer(0, IID_PPV_ARGS(&buffer))) && match && buffer;
}

int main(int argc, char **argv) {
    const bool warp = argc == 2 && std::strcmp(argv[1], "--warp") == 0;
    if (argc != 1 && !warp) return 64;
    std::setvbuf(stdout, nullptr, _IONBF, 0);

    ComPtr<IDXGIFactory4> factory;
    if (!step("CreateDXGIFactory2", CreateDXGIFactory2(0, IID_PPV_ARGS(&factory)))) return 1;
    ComPtr<IDXGIAdapter1> adapter;
    const HRESULT enumerated = warp ? factory->EnumWarpAdapter(IID_PPV_ARGS(&adapter)) : factory->EnumAdapters1(0, &adapter);
    if (!step(warp ? "EnumWarpAdapter" : "EnumAdapters1", enumerated)) return 2;
    DXGI_ADAPTER_DESC1 identity{};
    if (!step("GetAdapterDesc1", adapter->GetDesc1(&identity))) return 3;
    std::printf("adapter=%04x:%04x software=%d name=%ls\n", identity.VendorId, identity.DeviceId,
                (identity.Flags & DXGI_ADAPTER_FLAG_SOFTWARE) != 0, identity.Description);

    ComPtr<ID3D12Device> device;
    if (!step("D3D12CreateDevice", D3D12CreateDevice(adapter.Get(), D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS(&device)))) return 4;
    D3D12_COMMAND_QUEUE_DESC queue_desc{};
    queue_desc.Type = D3D12_COMMAND_LIST_TYPE_DIRECT;
    ComPtr<ID3D12CommandQueue> queue;
    if (!step("CreateCommandQueue", device->CreateCommandQueue(&queue_desc, IID_PPV_ARGS(&queue)))) return 5;

    const HINSTANCE instance = GetModuleHandleW(nullptr);
    const wchar_t *name = L"MullionDxgiCompositionProbe";
    WNDCLASSW type{};
    type.hInstance = instance;
    type.lpfnWndProc = DefWindowProcW;
    type.lpszClassName = name;
    if (!RegisterClassW(&type)) {
        std::printf("RegisterClassW_error=%lu\n", GetLastError());
        return 6;
    }
    const HWND window = CreateWindowExW(0, name, name, WS_OVERLAPPEDWINDOW,
        CW_USEDEFAULT, CW_USEDEFAULT, 640, 480, nullptr, nullptr, instance, nullptr);
    if (!window) {
        std::printf("CreateWindowExW_error=%lu\n", GetLastError());
        return 7;
    }

    DXGI_SWAP_CHAIN_DESC1 desc{};
    desc.Width = 640;
    desc.Height = 480;
    desc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
    desc.SampleDesc.Count = 1;
    desc.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
    desc.BufferCount = 2;
    desc.Scaling = DXGI_SCALING_STRETCH;
    desc.SwapEffect = DXGI_SWAP_EFFECT_FLIP_DISCARD;
    desc.AlphaMode = DXGI_ALPHA_MODE_IGNORE;

    ComPtr<IDXGISwapChain1> hwnd_chain;
    const bool hwnd_ok = step("CreateSwapChainForHwnd", factory->CreateSwapChainForHwnd(
        queue.Get(), window, &desc, nullptr, nullptr, &hwnd_chain)) && inspect(hwnd_chain.Get(), desc);
    hwnd_chain.Reset();
    DestroyWindow(window);
    UnregisterClassW(name, instance);

    // Match Godot's non-layered path first. Also test the documented
    // FLIP_SEQUENTIAL form to distinguish an unsupported entry point from
    // a rejection specific to the swap effect.
    ComPtr<IDXGISwapChain1> composition;
    const bool discard_ok = step("CreateSwapChainForComposition_FLIP_DISCARD", factory->CreateSwapChainForComposition(
        queue.Get(), &desc, nullptr, &composition)) && inspect(composition.Get(), desc);
    composition.Reset();
    desc.SwapEffect = DXGI_SWAP_EFFECT_FLIP_SEQUENTIAL;
    const bool sequential_ok = step("CreateSwapChainForComposition_FLIP_SEQUENTIAL", factory->CreateSwapChainForComposition(
        queue.Get(), &desc, nullptr, &composition)) && inspect(composition.Get(), desc);
    std::printf("DXGI_PROBE hwnd=%d composition_discard=%d composition_sequential=%d\n", hwnd_ok, discard_ok, sequential_ok);
    return !hwnd_ok ? 8 : !sequential_ok ? 9 : !discard_ok ? 10 : 0;
}
