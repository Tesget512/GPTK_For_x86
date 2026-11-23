#!/usr/bin/env python3
"""Instrument pristine copies of ExecuteIndirect and Multithreading at their present boundaries."""
import argparse
from pathlib import Path
from instrument_dynamic_indexing import replace_once


def instrument(src, name):
    changed = {}

    def edit(file, old, new):
        p = src / file
        if p not in changed:
            d = p.read_bytes()
            changed[p] = (b'\r\n' in d, d.decode('utf-8').replace('\r\n', '\n'))
        crlf, current = changed[p]
        changed[p] = (crlf, replace_once(current, old, new))

    header, code = name + '.h', name + '.cpp'
    edit(header, '#pragma once', '#pragma once\n#include "frame_readback.h"')
    edit(header, '    void LoadPipeline();', '    FrameReadback m_readback;\n    void LoadPipeline();')
    edit(code, f'#include "{header}"', f'#include "{header}"\n\nextern FILE* l1Log;')
    edit(code, '    LoadPipeline();\n    LoadAssets();', '''    fputs("L1_LOAD_PIPELINE\\n", l1Log);
    LoadPipeline();
    fputs("L1_LOAD_ASSETS\\n", l1Log);
    LoadAssets();''')
    edit('Main.cpp', f'#include "{header}"', f'#include "{header}"\n#include <cstdlib>\n\nFILE* l1Log = nullptr;')
    edit('Main.cpp', f'    {name} sample(1280, 720,', '''    if (fopen_s(&l1Log, "frame-status.txt", "w") != 0)
        return 10;
    setvbuf(l1Log, nullptr, _IONBF, 0);
    int result = 11;
    try
    {
        fputs("L1_START\\n", l1Log);
        std::srand(1);
        '''+name+' sample(1280, 720,')
    edit('Main.cpp', '    return Win32Application::Run(&sample, hInstance, nCmdShow);', '''        result = Win32Application::Run(&sample, hInstance, nCmdShow);
        fprintf(l1Log, "L1_EXIT %d\\n", result);
    }
    catch (const std::exception& e)
    {
        fprintf(l1Log, "L1_ERROR %s\\n", e.what());
    }
    fclose(l1Log);
    return result;''')
    for operation in ('OnKeyDown', 'OnKeyUp'):
        edit('Win32Application.cpp', f'pSample->{operation}(static_cast<UINT8>(wParam));', '(void)wParam; // Fixed-frame test ignores live input.')

    if name == 'D3D12ExecuteIndirect':
        edit(header, '    FrameReadback m_readback;', '''    FrameReadback m_readback;
    Microsoft::WRL::ComPtr<ID3D12Resource> m_countReadback;
    UINT m_animationUpdates = 0;''')
        edit(code, '    LoadAssets();\n}', '''    LoadAssets();
    if (GetEnvironmentVariableW(L"L1_CULL_OFF", nullptr, 0))
        OnKeyDown(VK_SPACE); // Same toggle as the original sample.
    // All triangles start left of the culling window. Advance only the original
    // CPU animation; the first paint calls OnUpdate once more before rendering.
    for (UINT i = 0; i < 189; ++i)
        OnUpdate();
    fprintf(l1Log, "L1_INIT_OK culling=%d\\n", m_enableCulling);
}''')
        edit(code, 'void D3D12ExecuteIndirect::OnUpdate()\n{', '''void D3D12ExecuteIndirect::OnUpdate()
{
    ++m_animationUpdates;''')
        edit(code, '    // Describe and create the command queues.', '''    LogAdapter(l1Log, factory.Get(), m_device.Get());
    // Describe and create the command queues.''')
        edit(code, '        MoveToNextFrame();', '''        const UINT64 submittedFence = m_fenceValues[m_frameIndex];
        MoveToNextFrame();
        m_readback.Save(l1Log, m_device.Get(), m_fence.Get(), submittedFence, m_fenceEvent);
        fprintf(l1Log, "L1_ANIMATION updates=%u\\n", m_animationUpdates);
        if (m_enableCulling)
        {
            void* mapped = nullptr;
            const D3D12_RANGE read = {0, sizeof(UINT)};
            ThrowIfFailed(m_countReadback->Map(0, &read, &mapped));
            const UINT count = *static_cast<const UINT*>(mapped);
            const D3D12_RANGE written = {0, 0};
            m_countReadback->Unmap(0, &written);
            fprintf(l1Log, "L1_INDIRECT_COUNT gpu=%u max=%u\\n", count, TriangleCount);
            if (!count || count >= TriangleCount)
                throw std::runtime_error("Expected a nonempty, partially culled command buffer");
        }
        else
            fprintf(l1Log, "L1_INDIRECT_COUNT gpu=unused max=%u\\n", TriangleCount);
        PostQuitMessage(0);''')
        edit(code, '''        barriers[1].Transition.StateAfter = D3D12_RESOURCE_STATE_PRESENT;

        m_commandList->ResourceBarrier(_countof(barriers), barriers);''', '''        barriers[1].Transition.StateAfter = D3D12_RESOURCE_STATE_COPY_SOURCE;
        if (m_enableCulling)
            barriers[0].Transition.StateAfter = D3D12_RESOURCE_STATE_COPY_SOURCE;
        m_commandList->ResourceBarrier(_countof(barriers), barriers);
        if (m_enableCulling)
        {
            // Observe the exact counter already consumed by ExecuteIndirect,
            // on the graphics queue after its original wait on compute.
            const auto heap = CD3DX12_HEAP_PROPERTIES(D3D12_HEAP_TYPE_READBACK);
            const auto desc = CD3DX12_RESOURCE_DESC::Buffer(sizeof(UINT));
            ThrowIfFailed(m_device->CreateCommittedResource(&heap, D3D12_HEAP_FLAG_NONE, &desc,
                D3D12_RESOURCE_STATE_COPY_DEST, nullptr, IID_PPV_ARGS(&m_countReadback)));
            auto* processed = m_processedCommandBuffers[m_frameIndex].Get();
            m_commandList->CopyBufferRegion(m_countReadback.Get(), 0, processed,
                CommandBufferCounterOffset, sizeof(UINT));
            const auto reset = CD3DX12_RESOURCE_BARRIER::Transition(processed,
                D3D12_RESOURCE_STATE_COPY_SOURCE, D3D12_RESOURCE_STATE_COPY_DEST);
            m_commandList->ResourceBarrier(1, &reset);
        }
        ID3D12Resource* target = m_renderTargets[m_frameIndex].Get();
        m_readback.Copy(m_device.Get(), m_commandList.Get(), target);
        const auto toPresent = CD3DX12_RESOURCE_BARRIER::Transition(target,
            D3D12_RESOURCE_STATE_COPY_SOURCE, D3D12_RESOURCE_STATE_PRESENT);
        m_commandList->ResourceBarrier(1, &toPresent);''')
    else:
        edit(code, '    LoadContexts();', '''    LoadContexts();
    fprintf(l1Log, "L1_INIT_OK enhanced_barriers=%d single_threaded=%d contexts=%d\\n",
        s_bIsEnhancedBarriersEnabled, SINGLETHREADED, NumContexts);''')
        edit(code, '    D3D12_FEATURE_DATA_D3D12_OPTIONS12 options12 = {};', '''    LogAdapter(l1Log, factory.Get(), m_device.Get());
    D3D12_FEATURE_DATA_D3D12_OPTIONS12 options12 = {};''')
        edit(code, '    float frameTime = static_cast<float>(m_timer.GetElapsedSeconds());', '    const float frameTime = 1.0f / 60.0f; // Keep the original light animation at a fixed timestep.')
        edit(code, '''        m_fenceValue++;
    }
    catch (HrException& e)''', '''        m_fenceValue++;
        m_readback.Save(l1Log, m_device.Get(), m_fence.Get(), m_pCurrentFrameResource->m_fenceValue, m_fenceEvent);
        PostQuitMessage(0);
    }
    catch (HrException& e)''')
        old = '    m_pCurrentFrameResource->Finish();\n'
        start = '''    m_pCurrentFrameResource->Finish();
    auto* list = m_pCurrentFrameResource->m_commandLists[CommandListPost].Get();
    ID3D12Resource* target = m_renderTargets[m_frameIndex].Get();
'''
        edit(code, old, start)
        edit(code, '''                D3D12_BARRIER_SYNC_NONE,                       // SyncAfter
                D3D12_BARRIER_ACCESS_RENDER_TARGET,            // AccessBefore
                D3D12_BARRIER_ACCESS_NO_ACCESS,                // AccessAfter
                D3D12_BARRIER_LAYOUT_RENDER_TARGET,            // LayoutBefore
                D3D12_BARRIER_LAYOUT_PRESENT,                  // LayoutAfter''', '''                D3D12_BARRIER_SYNC_COPY,
                D3D12_BARRIER_ACCESS_RENDER_TARGET,
                D3D12_BARRIER_ACCESS_COPY_SOURCE,
                D3D12_BARRIER_LAYOUT_RENDER_TARGET,
                D3D12_BARRIER_LAYOUT_COPY_SOURCE,''')
        edit(code, '''        m_pCurrentFrameResource->m_commandLists[CommandListPost]->Barrier(_countof(EndFrameBarrierGroups), EndFrameBarrierGroups);''', '''        list->Barrier(_countof(EndFrameBarrierGroups), EndFrameBarrierGroups);
        m_readback.Copy(m_device.Get(), list, target);
        const auto toPresent = CD3DX12_TEXTURE_BARRIER(D3D12_BARRIER_SYNC_COPY, D3D12_BARRIER_SYNC_NONE,
            D3D12_BARRIER_ACCESS_COPY_SOURCE, D3D12_BARRIER_ACCESS_NO_ACCESS,
            D3D12_BARRIER_LAYOUT_COPY_SOURCE, D3D12_BARRIER_LAYOUT_PRESENT, target,
            CD3DX12_BARRIER_SUBRESOURCE_RANGE(0xffffffff), D3D12_TEXTURE_BARRIER_FLAG_NONE);
        const auto group = CD3DX12_BARRIER_GROUP(1, &toPresent);
        list->Barrier(1, &group);''')
        edit(code, '''        m_pCurrentFrameResource->m_commandLists[CommandListPost]->ResourceBarrier(1, &CD3DX12_RESOURCE_BARRIER::Transition(m_renderTargets[m_frameIndex].Get(), D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_PRESENT));''', '''        const auto toCopy = CD3DX12_RESOURCE_BARRIER::Transition(target,
            D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_COPY_SOURCE);
        const auto toPresent = CD3DX12_RESOURCE_BARRIER::Transition(target,
            D3D12_RESOURCE_STATE_COPY_SOURCE, D3D12_RESOURCE_STATE_PRESENT);
        list->ResourceBarrier(1, &toCopy);
        m_readback.Copy(m_device.Get(), list, target);
        list->ResourceBarrier(1, &toPresent);''')

    for p, (crlf, text) in changed.items():
        p.write_bytes((text.replace('\n', '\r\n') if crlf else text).encode('utf-8'))
    (src / 'frame_readback.h').write_bytes(Path(__file__).with_name('frame_readback.h').read_bytes())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('desktop', type=Path, help='Samples/Desktop of a fresh test copy')
    args = parser.parse_args()
    for name in ('D3D12ExecuteIndirect', 'D3D12Multithreading'):
        instrument(args.desktop / name / 'src', name)
