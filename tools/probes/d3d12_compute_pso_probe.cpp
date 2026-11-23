// Replay a compute shader and its serialized root signature. No dispatch or window.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d12.h>
#include <dxgi1_4.h>
#include <wrl/client.h>
#include <cstdio>
#include <cwchar>
#include <fstream>
#include <vector>

using Microsoft::WRL::ComPtr;

static bool load(const wchar_t *path, std::vector<char> &bytes) {
    std::ifstream file(path, std::ios::binary | std::ios::ate);
    if (!file) return false;
    const auto size = file.tellg();
    if (size <= 0 || size > 64 * 1024 * 1024) return false;
    bytes.resize(static_cast<size_t>(size));
    return bool(file.seekg(0).read(bytes.data(), static_cast<std::streamsize>(bytes.size())));
}

static bool report(const char *stage, HRESULT hr) {
    std::printf("%s=0x%08lx\n", stage, static_cast<unsigned long>(hr));
    return SUCCEEDED(hr);
}

int wmain(int argc, wchar_t **argv) {
    if (argc != 3 && argc != 5) {
        std::fprintf(stderr, "usage: d3d12_compute_pso_probe.exe shader rootsig|--uav0 [shader rootsig|--uav0]\n");
        return 64;
    }
    std::setvbuf(stdout, nullptr, _IONBF, 0);
    ComPtr<IDXGIFactory4> factory;
    ComPtr<IDXGIAdapter1> adapter;
    DXGI_ADAPTER_DESC1 desc{};
    if (!report("CreateDXGIFactory2", CreateDXGIFactory2(0, IID_PPV_ARGS(&factory))) ||
        !report("EnumAdapters1", factory->EnumAdapters1(0, &adapter)) ||
        !report("GetDesc1", adapter->GetDesc1(&desc)) || (desc.Flags & DXGI_ADAPTER_FLAG_SOFTWARE)) return 1;
    std::printf("adapter=%04x:%04x name=%ls\n", desc.VendorId, desc.DeviceId, desc.Description);
    ComPtr<ID3D12Device> device;
    if (!report("D3D12CreateDevice", D3D12CreateDevice(adapter.Get(), D3D_FEATURE_LEVEL_12_0, IID_PPV_ARGS(&device)))) return 2;

    // Nonzero means a test failure even if a later control succeeds.
    int result = 0;
    for (int i = 1; i < argc; i += 2) {
        std::vector<char> shader, signature;
        std::printf("shader=%ls root=%ls\n", argv[i], argv[i + 1]);
        if (!load(argv[i], shader)) return 3;
        ComPtr<ID3DBlob> serialized;
        const bool control = std::wcscmp(argv[i + 1], L"--uav0") == 0;
        if (control) {
            D3D12_ROOT_PARAMETER uav{};
            uav.ParameterType = D3D12_ROOT_PARAMETER_TYPE_UAV;
            uav.ShaderVisibility = D3D12_SHADER_VISIBILITY_ALL;
            D3D12_ROOT_SIGNATURE_DESC control_desc{1, &uav, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_NONE};
            if (!report("D3D12SerializeRootSignature", D3D12SerializeRootSignature(
                    &control_desc, D3D_ROOT_SIGNATURE_VERSION_1, &serialized, nullptr))) return 4;
        } else if (!load(argv[i + 1], signature)) {
            return 3;
        }
        const void *root_bytes = control ? serialized->GetBufferPointer() : signature.data();
        const auto root_size = control ? serialized->GetBufferSize() : signature.size();
        ComPtr<ID3D12RootSignature> root;
        if (!report("CreateRootSignature", device->CreateRootSignature(0, root_bytes, root_size, IID_PPV_ARGS(&root)))) return 4;
        D3D12_COMPUTE_PIPELINE_STATE_DESC compute{};
        compute.pRootSignature = root.Get();
        compute.CS = {shader.data(), shader.size()};
        ComPtr<ID3D12PipelineState> pso;
        const bool ok = report("CreateComputePipelineState", device->CreateComputePipelineState(&compute, IID_PPV_ARGS(&pso)));
        std::printf("pso=%s\n", pso ? "non-null" : "null");
        if (!ok || !pso) result = 5;
    }
    return result;
}
