// Test-only helpers for the isolated L1 ModelViewer build.
#pragma once

namespace L1Mini
{
    constexpr uint64_t Frame = 32; // Zero-based index before Present.

    inline FILE* Open(const wchar_t* name, const wchar_t* mode)
    {
        FILE* file = nullptr;
        _wfopen_s(&file, name, mode);
        return file;
    }

    inline void Require(HRESULT hr, const char* step, const wchar_t* name = L"")
    {
        if (SUCCEEDED(hr))
            return;
        if (FILE* file = Open(L"l1-mini-error.txt", L"a"))
        {
            std::fprintf(file, "%s hr=0x%08lX name=%ls\n", step, static_cast<unsigned long>(hr), name);
            std::fclose(file);
        }
        // Do not dereference a failed output or release GPU work still in flight.
        ExitProcess(31);
    }

    inline void Device(ID3D12Device* device)
    {
        using Microsoft::WRL::ComPtr;
        if (!device)
            Require(E_POINTER, "D3D12 device");
        ComPtr<IDXGIFactory4> factory;
        ComPtr<IDXGIAdapter1> adapter;
        const LUID luid = device->GetAdapterLuid();
        DXGI_ADAPTER_DESC1 desc = {};
        const HRESULT factoryHr = CreateDXGIFactory2(0, IID_PPV_ARGS(&factory));
        const HRESULT luidHr = SUCCEEDED(factoryHr) ? factory->EnumAdapterByLuid(luid, IID_PPV_ARGS(&adapter)) : factoryHr;
        HRESULT adapterHr = SUCCEEDED(luidHr) ? adapter->GetDesc1(&desc) : luidHr;
        // Headless WARP need not occur in the normal adapter enumeration.
        if (FAILED(adapterHr) && SUCCEEDED(factoryHr) && SUCCEEDED(factory->EnumWarpAdapter(IID_PPV_ARGS(&adapter))))
        {
            DXGI_ADAPTER_DESC1 warp = {};
            if (SUCCEEDED(adapter->GetDesc1(&warp)) && warp.AdapterLuid.HighPart == luid.HighPart &&
                warp.AdapterLuid.LowPart == luid.LowPart)
            {
                desc = warp;
                adapterHr = S_OK;
            }
        }
        D3D12_FEATURE_DATA_SHADER_MODEL sm = { D3D_SHADER_MODEL_6_2 };
        const D3D_FEATURE_LEVEL levels[] = { D3D_FEATURE_LEVEL_12_2, D3D_FEATURE_LEVEL_12_1,
            D3D_FEATURE_LEVEL_12_0, D3D_FEATURE_LEVEL_11_1, D3D_FEATURE_LEVEL_11_0 };
        D3D12_FEATURE_DATA_FEATURE_LEVELS fl = { _countof(levels), levels, D3D_FEATURE_LEVEL_11_0 };
        const HRESULT smHr = device->CheckFeatureSupport(D3D12_FEATURE_SHADER_MODEL, &sm, sizeof(sm));
        const HRESULT flHr = device->CheckFeatureSupport(D3D12_FEATURE_FEATURE_LEVELS, &fl, sizeof(fl));
        FILE* file = Open(L"l1-mini-device.txt", L"w");
        if (!file) Require(E_FAIL, "open device log");
        std::fprintf(file, "adapter_hr=0x%08lX vendor=%04X device=%04X software=%u luid=%08lX:%08lX\n",
            static_cast<unsigned long>(adapterHr), desc.VendorId, desc.DeviceId,
            static_cast<unsigned>(!!(desc.Flags & DXGI_ADAPTER_FLAG_SOFTWARE)),
            static_cast<unsigned long>(luid.HighPart), luid.LowPart);
        std::fprintf(file, "sm_hr=0x%08lX sm_at_most_6_2=0x%X fl_hr=0x%08lX fl=0x%X\n",
            static_cast<unsigned long>(smHr), static_cast<unsigned>(sm.HighestShaderModel),
            static_cast<unsigned long>(flHr), static_cast<unsigned>(fl.MaxSupportedFeatureLevel));
        for (const wchar_t* name : {L"dxgi.dll", L"d3d12.dll", L"D3D12Core.dll", L"d3d12warp.dll"})
        {
            wchar_t path[MAX_PATH] = {};
            HMODULE module = GetModuleHandleW(name);
            const DWORD length = module ? GetModuleFileNameW(module, path, _countof(path)) : 0;
            // Print UTF-16 as ASCII escapes only when a path is not ASCII.
            std::fprintf(file, "module %ls ", name);
            for (DWORD i = 0; i < length && i < _countof(path); ++i)
                if (path[i] >= 32 && path[i] < 127) std::fputc(path[i], file);
                else std::fprintf(file, "\\u%04X", static_cast<unsigned>(path[i]));
            std::fputc('\n', file);
        }
        std::fclose(file);
    }

    inline void Capture(ID3D12Device* device, ID3D12CommandQueue* queue, ID3D12Resource* backBuffer)
    {
        using Microsoft::WRL::ComPtr;
        const auto desc = backBuffer->GetDesc();
        FILE* descriptor = Open(L"l1-mini-buffer.txt", L"w");
        if (!descriptor) Require(E_FAIL, "open back-buffer description");
        std::fprintf(descriptor, "width=%llu height=%u format=%u samples=%u layers=%u\n",
            static_cast<unsigned long long>(desc.Width), desc.Height, static_cast<unsigned>(desc.Format),
            desc.SampleDesc.Count, static_cast<unsigned>(desc.DepthOrArraySize));
        if (std::fclose(descriptor)) Require(E_FAIL, "close back-buffer description");
        if (desc.Format != DXGI_FORMAT_R10G10B10A2_UNORM || desc.Width != 1920 || desc.Height != 1080 ||
            desc.SampleDesc.Count != 1 || desc.DepthOrArraySize != 1)
            Require(E_INVALIDARG, "RGB10 dimensions/format");
        D3D12_PLACED_SUBRESOURCE_FOOTPRINT fp = {};
        UINT rows = 0;
        UINT64 rowSize = 0, bytes = 0;
        device->GetCopyableFootprints(&desc, 0, 1, 0, &fp, &rows, &rowSize, &bytes);
        if (rows != desc.Height || rowSize != 4 * desc.Width || fp.Footprint.RowPitch < rowSize ||
            bytes == UINT64_MAX || bytes < fp.Offset + (rows - 1) * static_cast<UINT64>(fp.Footprint.RowPitch) + rowSize)
            Require(E_FAIL, "copy footprint");

        const CD3DX12_HEAP_PROPERTIES heap(D3D12_HEAP_TYPE_READBACK);
        const auto buffer = CD3DX12_RESOURCE_DESC::Buffer(bytes);
        ComPtr<ID3D12Resource> staging;
        ComPtr<ID3D12CommandAllocator> alloc;
        ComPtr<ID3D12GraphicsCommandList> list;
        ComPtr<ID3D12Fence> fence;
        Require(device->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &buffer, D3D12_RESOURCE_STATE_COPY_DEST,
            nullptr, IID_PPV_ARGS(&staging)), "CreateCommittedResource READBACK");
        Require(device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&alloc)), "CreateCommandAllocator");
        Require(device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, alloc.Get(), nullptr,
            IID_PPV_ARGS(&list)), "CreateCommandList");
        Require(device->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&fence)), "CreateFence");
        HANDLE event = CreateEventW(nullptr, FALSE, FALSE, nullptr);
        if (!event) Require(HRESULT_FROM_WIN32(GetLastError()), "CreateEvent");

        auto barrier = CD3DX12_RESOURCE_BARRIER::Transition(backBuffer, D3D12_RESOURCE_STATE_PRESENT, D3D12_RESOURCE_STATE_COPY_SOURCE);
        list->ResourceBarrier(1, &barrier);
        const CD3DX12_TEXTURE_COPY_LOCATION dst(staging.Get(), fp);
        const CD3DX12_TEXTURE_COPY_LOCATION src(backBuffer, 0u);
        list->CopyTextureRegion(&dst, 0, 0, 0, &src, nullptr);
        barrier = CD3DX12_RESOURCE_BARRIER::Transition(backBuffer, D3D12_RESOURCE_STATE_COPY_SOURCE, D3D12_RESOURCE_STATE_PRESENT);
        list->ResourceBarrier(1, &barrier);
        Require(list->Close(), "Close readback list");
        ID3D12CommandList* lists[] = {list.Get()};
        queue->ExecuteCommandLists(1, lists);
        Require(queue->Signal(fence.Get(), 1), "Signal readback fence");
        Require(fence->SetEventOnCompletion(1, event), "SetEventOnCompletion");
        const DWORD wait = WaitForSingleObject(event, 15000);
        if (wait != WAIT_OBJECT_0)
            Require(HRESULT_FROM_WIN32(wait == WAIT_FAILED ? GetLastError() : ERROR_TIMEOUT), "Wait readback fence");
        CloseHandle(event);
        Require(device->GetDeviceRemovedReason(), "GetDeviceRemovedReason");
        if (fence->GetCompletedValue() != 1) Require(E_FAIL, "completed fence value");

        const D3D12_RANGE range = {0, static_cast<SIZE_T>(bytes)};
        void* data = nullptr;
        Require(staging->Map(0, &range, &data), "Map readback");
        FILE* file = Open(L"l1-mini-frame.bin", L"wb");
        if (!file || !data) Require(E_FAIL, "open frame output/map pointer");
        for (UINT y = 0; y < rows; ++y)
        {
            const auto* row = static_cast<const unsigned char*>(data) + fp.Offset + static_cast<size_t>(y) * fp.Footprint.RowPitch;
            if (std::fwrite(row, 1, static_cast<size_t>(rowSize), file) != rowSize)
                Require(E_FAIL, "write frame row");
        }
        if (std::fclose(file)) Require(E_FAIL, "close frame file");
        const D3D12_RANGE written = {0, 0};
        staging->Unmap(0, &written);
        file = Open(L"l1-mini-frame.txt", L"w");
        if (!file) Require(E_FAIL, "open frame metadata");
        std::fprintf(file, "frame=%llu width=%llu height=%u row_pitch=%u format=R10G10B10A2_UNORM color=SDR\n",
            static_cast<unsigned long long>(Frame), static_cast<unsigned long long>(desc.Width), desc.Height, fp.Footprint.RowPitch);
        if (std::fclose(file)) Require(E_FAIL, "close frame metadata");
    }

    inline void Presented(HRESULT hr, uint64_t frame)
    {
        if (FILE* file = Open(L"l1-mini-present.txt", L"a"))
        {
            std::fprintf(file, "frame=%llu hr=0x%08lX\n", static_cast<unsigned long long>(frame), static_cast<unsigned long>(hr));
            if (std::fclose(file)) Require(E_FAIL, "close Present log");
        }
        else Require(E_FAIL, "open Present log");
        // Reject status codes (such as OCCLUDED) as well as failures.
        if (hr != S_OK) Require(FAILED(hr) ? hr : E_FAIL, "Present (see exact status)");
    }
}
