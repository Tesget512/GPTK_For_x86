#!/usr/bin/env python3
"""Apply the fixed-frame observer to a separate copy of the pinned sample src."""
import argparse
from pathlib import Path


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'Expected exactly one copy of {old!r}')
    return text.replace(old, new, 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('src', type=Path)
    args = parser.parse_args()
    changes = {}

    def edit(name, old, new):
        path = args.src / name
        original, current = changes.get(path, (None, None))
        if original is None:
            original = path.read_bytes()
            current = original.decode('utf-8').replace('\r\n', '\n')
        changes[path] = (original, replace_once(current, old, new))

    edit('D3D12DynamicIndexing.h', '    void LoadPipeline();', '''    // Fixed-frame observer (not used in the production sample).
    ComPtr<ID3D12Resource> m_frameReadback;
    D3D12_PLACED_SUBRESOURCE_FOOTPRINT m_readbackFootprint = {};
    UINT64 m_readbackSize = 0;
    void RecordFrameReadback();
    void SaveFrameReadback();

    void LoadPipeline();''')
    edit('Main.cpp', '#include "D3D12DynamicIndexing.h"', '''#include "D3D12DynamicIndexing.h"
#include <cstdio>

FILE* l1Log = nullptr;''')
    edit('Main.cpp', '''    D3D12DynamicIndexing sample(1280, 720, L"D3D12 Dynamic Indexing Sample");
    return Win32Application::Run(&sample, hInstance, nCmdShow);''', '''    if (fopen_s(&l1Log, "frame-status.txt", "w") != 0)
        return 10;
    setvbuf(l1Log, nullptr, _IONBF, 0);
    int result = 11;
    try
    {
        fputs("L1_START\\n", l1Log);
        D3D12DynamicIndexing sample(1280, 720, L"D3D12 Dynamic Indexing Sample");
        result = Win32Application::Run(&sample, hInstance, nCmdShow);
        fprintf(l1Log, "L1_EXIT %d\\n", result);
    }
    catch (const std::exception& error)
    {
        fprintf(l1Log, "L1_ERROR %s\\n", error.what());
    }
    fclose(l1Log);
    return result;''')
    name = 'D3D12DynamicIndexing.cpp'
    edit(name, '#include "occcity.h"', '''#include "occcity.h"
#include <cstdio>

extern FILE* l1Log;''')
    edit(name, '    LoadPipeline();\n    LoadAssets();', '''    fputs("L1_LOAD_PIPELINE\\n", l1Log);
    LoadPipeline();
    fputs("L1_LOAD_ASSETS\\n", l1Log);
    LoadAssets();
    fputs("L1_INIT_OK\\n", l1Log);''')
    edit(name, '    if (m_useWarpDevice)', '''    fprintf(l1Log, "L1_CREATE_DEVICE warp_requested=%d\\n", m_useWarpDevice);
    if (m_useWarpDevice)''')
    edit(name, '    // Describe and create the command queue.', '''    fputs("L1_CREATE_DEVICE_OK\\n", l1Log);
    ComPtr<IDXGIAdapter1> activeAdapter;
    DXGI_ADAPTER_DESC1 activeDesc = {};
    if (SUCCEEDED(factory->EnumAdapterByLuid(m_device->GetAdapterLuid(), IID_PPV_ARGS(&activeAdapter))) &&
        SUCCEEDED(activeAdapter->GetDesc1(&activeDesc)))
    {
        fprintf(l1Log, "L1_ADAPTER %ls vendor=%04x device=%04x software=%d\\n",
            activeDesc.Description, activeDesc.VendorId, activeDesc.DeviceId,
            !!(activeDesc.Flags & DXGI_ADAPTER_FLAG_SOFTWARE));
    }
    for (const auto* name : { L"d3d12.dll", L"d3d12core.dll", L"dxgi.dll" })
    {
        if (HMODULE module = GetModuleHandleW(name))
        {
            wchar_t path[1024] = {};
            if (GetModuleFileNameW(module, path, _countof(path)) < _countof(path))
                fprintf(l1Log, "L1_MODULE %ls\\n", path);
        }
    }

    // Describe and create the command queue.''')
    edit(name, '    m_camera.Update(static_cast<float>(m_timer.GetElapsedSeconds()));', '''    // Preserve the original initial viewpoint on both devices, independent of time and input.
    m_camera.Update(0.0f);''')
    for method in ('OnKeyDown', 'OnKeyUp'):
        edit(name, f'    m_camera.{method}(key);',
             '    (void)key; // Fixed-frame observer ignores interactive input.')
    edit(name, '''    m_fenceValue++;
}

void D3D12DynamicIndexing::OnDestroy()''', '''    m_fenceValue++;

    SaveFrameReadback();
    PostQuitMessage(0);
}

void D3D12DynamicIndexing::OnDestroy()''')
    edit(name, '''    // Indicate that the back buffer will now be used to present.
    m_commandList->ResourceBarrier(1, &CD3DX12_RESOURCE_BARRIER::Transition(m_renderTargets[m_frameIndex].Get(), D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_PRESENT));''', '''    RecordFrameReadback();''')
    edit(name, '// Update frame-based values.', '''// GPU copy of the actual swap-chain image; do not replace the render target or draw path.
void D3D12DynamicIndexing::RecordFrameReadback()
{
    ID3D12Resource* target = m_renderTargets[m_frameIndex].Get();
    const D3D12_RESOURCE_DESC desc = target->GetDesc();
    if (desc.Format != DXGI_FORMAT_R8G8B8A8_UNORM || desc.Width != m_width || desc.Height != m_height)
        throw std::runtime_error("Unexpected render target");
    UINT rows = 0;
    UINT64 rowSize = 0;
    m_device->GetCopyableFootprints(&desc, 0, 1, 0, &m_readbackFootprint, &rows, &rowSize, &m_readbackSize);
    if (rows != m_height || rowSize != m_width * 4ull || m_readbackFootprint.Footprint.RowPitch < rowSize ||
        m_readbackFootprint.Offset + (rows - 1ull) * m_readbackFootprint.Footprint.RowPitch + rowSize > m_readbackSize)
        throw std::runtime_error("Unexpected copy footprint");
    const auto heap = CD3DX12_HEAP_PROPERTIES(D3D12_HEAP_TYPE_READBACK);
    const auto buffer = CD3DX12_RESOURCE_DESC::Buffer(m_readbackSize);
    ThrowIfFailed(m_device->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &buffer,
        D3D12_RESOURCE_STATE_COPY_DEST, nullptr, IID_PPV_ARGS(&m_frameReadback)));
    const auto toCopy = CD3DX12_RESOURCE_BARRIER::Transition(target,
        D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_COPY_SOURCE);
    const auto toPresent = CD3DX12_RESOURCE_BARRIER::Transition(target,
        D3D12_RESOURCE_STATE_COPY_SOURCE, D3D12_RESOURCE_STATE_PRESENT);
    const CD3DX12_TEXTURE_COPY_LOCATION src(target, 0u);
    const CD3DX12_TEXTURE_COPY_LOCATION dst(m_frameReadback.Get(), m_readbackFootprint);
    m_commandList->ResourceBarrier(1, &toCopy);
    m_commandList->CopyTextureRegion(&dst, 0, 0, 0, &src, nullptr);
    m_commandList->ResourceBarrier(1, &toPresent);
}

void D3D12DynamicIndexing::SaveFrameReadback()
{
    const UINT64 frameFence = m_pCurrentFrameResource->m_fenceValue;
    ThrowIfFailed(m_fence->SetEventOnCompletion(frameFence, m_fenceEvent));
    if (WaitForSingleObject(m_fenceEvent, 15000) != WAIT_OBJECT_0)
        throw std::runtime_error("Frame fence wait failed");
    ThrowIfFailed(m_device->GetDeviceRemovedReason());

    void* mapped = nullptr;
    const D3D12_RANGE read = { 0, static_cast<SIZE_T>(m_readbackSize) };
    ThrowIfFailed(m_frameReadback->Map(0, &read, &mapped));
    FILE* out = nullptr;
    const size_t rowSize = static_cast<size_t>(m_width) * 4;
    bool ok = fopen_s(&out, "frame-1280x720.rgba", "wb") == 0;
    if (ok)
    {
        const auto* start = static_cast<const unsigned char*>(mapped) + m_readbackFootprint.Offset;
        for (UINT y = 0; y < m_height && ok; ++y)
            ok = fwrite(start + static_cast<size_t>(y) * m_readbackFootprint.Footprint.RowPitch, 1, rowSize, out) == rowSize;
        if (fclose(out) != 0)
            ok = false;
    }
    const D3D12_RANGE written = { 0, 0 };
    m_frameReadback->Unmap(0, &written);
    if (!ok)
        throw std::runtime_error("Frame file write failed");
    fprintf(l1Log, "L1_READBACK_OK frame=1 width=%u height=%u row_pitch=%u\\n",
        m_width, m_height, m_readbackFootprint.Footprint.RowPitch);
}

// Update frame-based values.''')
    for path, (original, current) in changes.items():
        if b'\r\n' in original:
            current = current.replace('\n', '\r\n')
        path.write_bytes(current.encode('utf-8'))


if __name__ == '__main__':
    main()
