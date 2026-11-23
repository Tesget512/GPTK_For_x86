#!/usr/bin/env python3
"""Generate only the observer overlay for the pinned MiniEngine source copy."""
import argparse
import hashlib
import json
from pathlib import Path


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'expected a unique upstream anchor: {old!r}')
    return text.replace(old, new, 1)


def generate(source, overlay, manifest):
    source_hashes = {name: digest for digest, name in
                     (line.split('  ', 1) for line in manifest.read_text().splitlines())}
    patches = {
        'Display.cpp': [
            ('#include "TemporalEffects.h"', '#include "TemporalEffects.h"\n#include "L1MiniObserver.h"'),
            ('    ASSERT_SUCCEEDED(dxgiFactory->CreateSwapChainForHwnd(',
             '    L1Mini::Require(dxgiFactory->CreateSwapChainForHwnd('),
            ('        &s_SwapChain1));', '        &s_SwapChain1), "CreateSwapChainForHwnd");'),
            ('    s_SwapChain1->Present(PresentInterval, 0);',
             '''    if (s_FrameIndex == L1Mini::Frame)
    {
        if (g_bEnableHDROutput) L1Mini::Require(E_FAIL, "observer requires SDR");
        L1Mini::Capture(g_Device, g_CommandManager.GetCommandQueue(), g_DisplayPlane[g_CurrentBuffer].GetResource());
    }
    L1Mini::Presented(s_SwapChain1->Present(PresentInterval, 0), s_FrameIndex);'''),
        ],
        'GameCore.cpp': [
            ('#include "Display.h"', '#include "Display.h"\n#include "L1MiniObserver.h"'),
            ('        GameInput::Update(DeltaTime);\n        EngineTuning::Update(DeltaTime);',
             '        // Test fixture: retain neutral startup input; do not sample the desktop.'),
            ('        EngineTuning::Display( UiContext, 10.0f, 40.0f, 1900.0f, 1040.0f );',
             '        // Test fixture: suppress live engine timing/debug overlay only.'),
            ('        return !game.IsDone();',
             '        return Graphics::GetFrameCount() <= L1Mini::Frame && !game.IsDone();'),
            ('            Display::Resize((UINT)(UINT64)lParam & 0xFFFF, (UINT)(UINT64)lParam >> 16);',
             '            // The fixture keeps the original 1920x1080 swap chain even if the desktop clips the window.'),
        ],
        'GraphicsCore.cpp': [
            ('#include "pch.h"', '#include "pch.h"\n#include "L1MiniObserver.h"'),
            ('    g_CommandManager.Create(g_Device);',
             '    L1Mini::Device(g_Device);\n    g_CommandManager.Create(g_Device);'),
        ],
        'PipelineState.cpp': [
            ('#include "GraphicsCore.h"', '#include "GraphicsCore.h"\n#include "L1MiniObserver.h"'),
            *[(f'        ASSERT_SUCCEEDED( g_Device->Create{kind}PipelineState(&m_PSODesc, MY_IID_PPV_ARGS(&m_PSO)) );',
               f'        L1Mini::Require(g_Device->Create{kind}PipelineState(&m_PSODesc, MY_IID_PPV_ARGS(&m_PSO)),\n'
               f'            "Create{kind}PipelineState", m_Name);') for kind in ('Graphics', 'Compute')],
        ],
        'ParticleEffectManager.cpp': [
            ('    if (s_ReproFrame > 0)\n        s_RNG.SetSeed(1);',
             '    s_RNG.SetSeed(1); // Test fixture: seed without freezing particle updates.'),
        ],
    }
    outputs = {}
    for filename, replacements in patches.items():
        path = 'MiniEngine/Core/' + filename
        original = (source / path).read_bytes()
        if hashlib.sha256(original).hexdigest() != source_hashes[path]:
            raise ValueError(f'base does not match verified source: {path}')
        text = original.decode('ascii')
        for old, new in replacements:
            text = replace_once(text, old, new)
        outputs[filename] = text.encode('ascii')
    outputs['L1MiniObserver.h'] = Path(__file__).with_name('miniengine_observer.h').read_bytes()
    overlay.mkdir(parents=True, exist_ok=False)
    for name, content in outputs.items():
        (overlay / name).write_bytes(content)
    (overlay / 'overlay-sha256.json').write_text(json.dumps({name: hashlib.sha256(content).hexdigest()
        for name, content in sorted(outputs.items())}, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('overlay', type=Path)
    args = parser.parse_args()
    generate(args.source, args.overlay, args.manifest)
