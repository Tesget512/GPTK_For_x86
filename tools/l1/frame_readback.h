// Test-only observer of the original swap-chain back buffer. The caller owns its state barriers.
#pragma once
#include <cstdio>
#include "DXSampleHelper.h"

struct FrameReadback
{
    Microsoft::WRL::ComPtr<ID3D12Resource> buffer;
    D3D12_PLACED_SUBRESOURCE_FOOTPRINT footprint{};
    UINT64 size = 0;
    UINT width = 0;
    UINT height = 0;

    void Copy(ID3D12Device* device, ID3D12GraphicsCommandList* list, ID3D12Resource* target)
    {
        const auto desc = target->GetDesc();
        if (desc.Width != 1280 || desc.Height != 720 || desc.Format != DXGI_FORMAT_R8G8B8A8_UNORM)
            throw std::runtime_error("Unexpected render target");
        width = static_cast<UINT>(desc.Width);
        height = desc.Height;
        UINT rows = 0;
        UINT64 rowSize = 0;
        device->GetCopyableFootprints(&desc, 0, 1, 0, &footprint, &rows, &rowSize, &size);
        if (rowSize != width * 4ull || rows != height || footprint.Footprint.RowPitch < rowSize ||
            footprint.Offset + (rows - 1ull) * footprint.Footprint.RowPitch + rowSize > size)
            throw std::runtime_error("Unexpected footprint");
        const auto heap = CD3DX12_HEAP_PROPERTIES(D3D12_HEAP_TYPE_READBACK);
        const auto descBuffer = CD3DX12_RESOURCE_DESC::Buffer(size);
        ThrowIfFailed(device->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &descBuffer,
            D3D12_RESOURCE_STATE_COPY_DEST, nullptr, IID_PPV_ARGS(&buffer)));
        const CD3DX12_TEXTURE_COPY_LOCATION src(target, 0u);
        const CD3DX12_TEXTURE_COPY_LOCATION dst(buffer.Get(), footprint);
        list->CopyTextureRegion(&dst, 0, 0, 0, &src, nullptr);
    }

    void Save(FILE* log, ID3D12Device* device, ID3D12Fence* fence, UINT64 value, HANDLE event)
    {
        ThrowIfFailed(fence->SetEventOnCompletion(value, event));
        if (WaitForSingleObject(event, 15000) != WAIT_OBJECT_0)
            throw std::runtime_error("Frame fence wait failed");
        ThrowIfFailed(device->GetDeviceRemovedReason());
        void* mapped = nullptr;
        const D3D12_RANGE read = { 0, static_cast<SIZE_T>(size) };
        ThrowIfFailed(buffer->Map(0, &read, &mapped));
        FILE* out = nullptr;
        const size_t rowSize = width * 4ull;
        bool ok = fopen_s(&out, "frame-1280x720.rgba", "wb") == 0;
        if (ok)
        {
            const auto* src = static_cast<const unsigned char*>(mapped) + footprint.Offset;
            for (UINT y = 0; y < height && ok; ++y)
                ok = fwrite(src + static_cast<size_t>(y) * footprint.Footprint.RowPitch, 1, rowSize, out) == rowSize;
            if (fclose(out) != 0)
                ok = false;
        }
        const D3D12_RANGE written = { 0, 0 };
        buffer->Unmap(0, &written);
        if (!ok)
            throw std::runtime_error("Frame write failed");
        fprintf(log, "L1_READBACK_OK frame=1 width=%u height=%u row_pitch=%u\n", width, height, footprint.Footprint.RowPitch);
    }
};

inline void LogAdapter(FILE* log, IDXGIFactory4* factory, ID3D12Device* device)
{
    Microsoft::WRL::ComPtr<IDXGIAdapter1> adapter;
    DXGI_ADAPTER_DESC1 desc{};
    if (SUCCEEDED(factory->EnumAdapterByLuid(device->GetAdapterLuid(), IID_PPV_ARGS(&adapter))) &&
        SUCCEEDED(adapter->GetDesc1(&desc)))
        fprintf(log, "L1_ADAPTER %ls vendor=%04x device=%04x software=%d\n", desc.Description,
            desc.VendorId, desc.DeviceId, !!(desc.Flags & DXGI_ADAPTER_FLAG_SOFTWARE));
    for (const auto* name : { L"d3d12.dll", L"d3d12core.dll", L"dxgi.dll" })
    {
        if (HMODULE module = GetModuleHandleW(name))
        {
            wchar_t path[1024] = {};
            const DWORD len = GetModuleFileNameW(module, path, _countof(path));
            if (len && len < _countof(path))
                fprintf(log, "L1_MODULE %ls\n", path);
        }
    }
}
