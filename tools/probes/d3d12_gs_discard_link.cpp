// L2 probe for Ghostrunner GS Case B (fragment input user(regN_0) was not found in vertex shader outputs).
// Usage: d3d12_gs_discard_link.exe <dxbc|dxil> [b1|b2|b3|b4|b5|b6|all] [dumped_shader_dir]
#include "d3d12_test.hpp"
#include <fstream>
#include <string>
#include <vector>

static const char hlsl_pair0[] = R"hlsl(
struct VSOut {
  float2 uv  : TEXCOORD0;
  float4 pos : SV_Position;
  uint   rt  : TEXCOORD1;
};

VSOut vs_main(uint vid : SV_VertexID) {
  float2 p[3] = { float2(-1.0, -1.0), float2(-1.0, 3.0), float2(3.0, -1.0) };
  VSOut o;
  o.uv  = p[vid % 3] * 0.5 + 0.5;
  o.pos = float4(p[vid % 3], 0.5, 1.0);
  o.rt  = 0;
  return o;
}

struct GSOut {
  noperspective float2 uv : TEXCOORD0;
  float4 pos : SV_Position;
  uint   rt  : SV_RenderTargetArrayIndex;
};

[maxvertexcount(3)]
void gs_main(triangle VSOut inp[3], inout TriangleStream<GSOut> stream) {
  [unroll]
  for (uint i = 0; i < 3; ++i) {
    GSOut o;
    o.uv  = inp[i].uv;
    o.pos = inp[i].pos;
    o.rt  = inp[i].rt;
    stream.Append(o);
  }
}

struct PSOut2 {
  float4 c0 : SV_Target0;
  float4 c1 : SV_Target1;
};

PSOut2 ps_nodiscard(GSOut inp) {
  PSOut2 o;
  o.c0 = float4(inp.uv, (float)inp.rt, 1.0);
  o.c1 = float4(0.25, 0.5, 0.75, 1.0);
  return o;
}

PSOut2 ps_discard(GSOut inp) {
  clip(inp.uv.x - 0.1);
  PSOut2 o;
  o.c0 = float4(inp.uv, (float)inp.rt, 1.0);
  o.c1 = float4(0.25, 0.5, 0.75, 1.0);
  return o;
}
)hlsl";

static const char hlsl_pair2[] = R"hlsl(
struct VSOut {
  float4 t10 : TEXCOORD10;
  float4 t11 : TEXCOORD11;
  float4 t0  : TEXCOORD0;
  uint   pid : PRIMITIVE_ID;
  float3 t7  : TEXCOORD7;
  float4 t6  : TEXCOORD6;
  float3 t8  : TEXCOORD8;
};

VSOut vs_main(uint vid : SV_VertexID) {
  float2 p[3] = { float2(-1.0, -1.0), float2(-1.0, 3.0), float2(3.0, -1.0) };
  VSOut o;
  o.t10 = float4(1.0, 0.0, 0.0, 1.0);
  o.t11 = float4(0.0, 1.0, 0.0, 1.0);
  o.t0  = float4(p[vid % 3] * 0.5 + 0.5, 0.0, 1.0);
  o.pid = 0;
  o.t7  = float3(0.2, 0.4, 0.6);
  o.t6  = float4(p[vid % 3], 0.5, 1.0);
  o.t8  = float3(0.1, 0.2, 0.3);
  return o;
}

struct GSOut {
  float4 t10 : TEXCOORD10;
  float4 t11 : TEXCOORD11;
  float4 t0  : TEXCOORD0;
  uint   pid : PRIMITIVE_ID;
  uint   rt  : SV_RenderTargetArrayIndex;
  float3 t7  : TEXCOORD7;
  float4 pos : SV_Position;
};

[maxvertexcount(18)]
void gs_main(triangle VSOut inp[3], inout TriangleStream<GSOut> stream) {
  for (uint f = 0; f < 6; ++f) {
    [unroll]
    for (uint i = 0; i < 3; ++i) {
      GSOut o;
      o.t10 = inp[i].t10;
      o.t11 = inp[i].t11;
      o.t0  = inp[i].t0;
      o.pid = inp[i].pid;
      o.rt  = f;
      o.t7  = inp[i].t7;
      o.pos = inp[i].t6;
      stream.Append(o);
    }
    stream.RestartStrip();
  }
}

void ps_depth_nodiscard(GSOut inp) {
  // Depth-only pass, reads t0.xy (reg2_0/reg2_1) implicitly? Wait: without SV_Target or discard, compiler may DCE t0!
  // Let's write SV_Depth from t0.x so t0 is guaranteed live!
}

float ps_depth_write_nodiscard(GSOut inp) : SV_Depth {
  return inp.t0.x * 0.5 + 0.25;
}

void ps_depth_discard(GSOut inp) {
  clip(inp.t0.x - 0.1);
}

float4 ps_1rtv_discard(GSOut inp) : SV_Target0 {
  clip(inp.t0.x - 0.1);
  return float4(inp.t0.xy, 0.0, 1.0);
}
)hlsl";

static bool read_file_bytes(const std::string &path, std::string &out) {
  std::ifstream ifs(path, std::ios::binary | std::ios::ate);
  if (!ifs)
    return false;
  auto sz = ifs.tellg();
  if (sz <= 0)
    return false;
  out.resize((size_t)sz);
  ifs.seekg(0);
  return bool(ifs.read(out.data(), sz));
}

static int test_pso(
    ID3D12Device *device, ID3D12CommandQueue *queue, ID3D12RootSignature *rs,
    const std::string &vs, const std::string &gs, const std::string &ps,
    UINT num_rtv, DXGI_FORMAT rtv0, DXGI_FORMAT rtv1, DXGI_FORMAT dsv_fmt,
    D3D12_CULL_MODE cull, bool depth_clip, UINT slices, const char *label,
    const D3D12_INPUT_ELEMENT_DESC *il = nullptr, UINT il_count = 0,
    bool do_draw = true, bool blend0 = false, D3D_PRIMITIVE_TOPOLOGY draw_topo = D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST,
    D3D12_PRIMITIVE_TOPOLOGY_TYPE topo_type = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
    UINT sample_count = 1, UINT forced_samples = 0, bool a2c = false,
    bool wireframe = false, bool conservative = false, bool bind_tables = false,
    bool depth_enable = false, bool logic_op = false, UINT sample_mask = ~0u,
    bool bind_zero_rtv_at_draw = false
) {
  printf("[case %s] rtvs=%u dsv=%u slices=%u il=%u blend=%d strip=%d topo=%u msaa=%u fs=%u a2c=%d wire=%d cons=%d de=%d lo=%d sm=0x%x zrt=%d\n",
         label, num_rtv, (unsigned)dsv_fmt, slices, il_count, blend0 ? 1 : 0,
         draw_topo == D3D_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP ? 1 : 0,
         (unsigned)topo_type, sample_count, forced_samples, a2c ? 1 : 0, wireframe ? 1 : 0, conservative ? 1 : 0,
         depth_enable ? 1 : 0, logic_op ? 1 : 0, sample_mask, bind_zero_rtv_at_draw ? 1 : 0);
  fflush(stdout);

  D3D12_GRAPHICS_PIPELINE_STATE_DESC desc{};
  desc.pRootSignature = rs;
  desc.InputLayout = {il, il_count};
  desc.VS = bytecode(vs);
  desc.GS = gs.empty() ? D3D12_SHADER_BYTECODE{} : bytecode(gs);
  desc.PS = bytecode(ps);
  desc.SampleMask = sample_mask;
  desc.BlendState.AlphaToCoverageEnable = a2c ? TRUE : FALSE;
  desc.RasterizerState = {wireframe ? D3D12_FILL_MODE_WIREFRAME : D3D12_FILL_MODE_SOLID, cull};
  desc.RasterizerState.DepthClipEnable = depth_clip ? TRUE : FALSE;
  desc.RasterizerState.ForcedSampleCount = forced_samples;
  desc.RasterizerState.ConservativeRaster = conservative ? D3D12_CONSERVATIVE_RASTERIZATION_MODE_ON : D3D12_CONSERVATIVE_RASTERIZATION_MODE_OFF;
  desc.PrimitiveTopologyType = topo_type;
  desc.NumRenderTargets = num_rtv;
  if (num_rtv >= 1) {
    desc.RTVFormats[0] = rtv0;
    desc.BlendState.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
    if (logic_op) {
      desc.BlendState.RenderTarget[0].LogicOpEnable = TRUE;
      desc.BlendState.RenderTarget[0].LogicOp = D3D12_LOGIC_OP_XOR;
    } else if (blend0) {
      desc.BlendState.RenderTarget[0].BlendEnable = TRUE;
      desc.BlendState.RenderTarget[0].SrcBlend = D3D12_BLEND_SRC_ALPHA;
      desc.BlendState.RenderTarget[0].DestBlend = D3D12_BLEND_INV_SRC_ALPHA;
      desc.BlendState.RenderTarget[0].BlendOp = D3D12_BLEND_OP_ADD;
      desc.BlendState.RenderTarget[0].SrcBlendAlpha = D3D12_BLEND_ONE;
      desc.BlendState.RenderTarget[0].DestBlendAlpha = D3D12_BLEND_ZERO;
      desc.BlendState.RenderTarget[0].BlendOpAlpha = D3D12_BLEND_OP_ADD;
    }
  }
  if (num_rtv >= 2) {
    desc.RTVFormats[1] = rtv1;
    desc.BlendState.RenderTarget[1].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
  }
  desc.DSVFormat = dsv_fmt;
  if (dsv_fmt != DXGI_FORMAT_UNKNOWN || depth_enable) {
    desc.DepthStencilState.DepthEnable = TRUE;
    desc.DepthStencilState.DepthWriteMask = D3D12_DEPTH_WRITE_MASK_ALL;
    desc.DepthStencilState.DepthFunc = D3D12_COMPARISON_FUNC_LESS_EQUAL;
  }
  desc.SampleDesc = {sample_count, 0};

  ComPtr<ID3D12PipelineState> pso;
  HRESULT hr = device->CreateGraphicsPipelineState(&desc, IID_PPV_ARGS(&pso));
  printf("  CreateGraphicsPipelineState hr=0x%08lx pso=%s\n", (unsigned long)hr, pso ? "non-null" : "null");
  if (FAILED(hr) || !pso) {
    fflush(stdout);
    return 10;
  }
  if (!do_draw) {
    fflush(stdout);
    return 0;
  }

  // Also issue one draw so deferred compilation / runtime variants are exercised
  D3D12_HEAP_PROPERTIES def_heap{D3D12_HEAP_TYPE_DEFAULT};
  std::vector<ComPtr<ID3D12Resource>> rts;
  ComPtr<ID3D12Resource> ds;
  ComPtr<ID3D12DescriptorHeap> rtv_heap, dsv_heap, cbv_heap, samp_heap;
  D3D12_CPU_DESCRIPTOR_HANDLE rtv_h[2]{}, dsv_h{};
  if (num_rtv >= 1) {
    D3D12_DESCRIPTOR_HEAP_DESC hd{D3D12_DESCRIPTOR_HEAP_TYPE_RTV, num_rtv};
    CHECK(device->CreateDescriptorHeap(&hd, IID_PPV_ARGS(&rtv_heap)));
    auto base = rtv_heap->GetCPUDescriptorHandleForHeapStart();
    UINT inc = device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_RTV);
    for (UINT i = 0; i < num_rtv; ++i) {
      DXGI_FORMAT f = i == 0 ? rtv0 : rtv1;
      if (f == DXGI_FORMAT_UNKNOWN)
        continue;
      D3D12_RESOURCE_DESC rd{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 16, 16, (UINT16)slices, 1, f, {sample_count, 0},
                             D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET};
      ComPtr<ID3D12Resource> r;
      CHECK(device->CreateCommittedResource(&def_heap, D3D12_HEAP_FLAG_NONE, &rd, D3D12_RESOURCE_STATE_RENDER_TARGET, nullptr, IID_PPV_ARGS(&r)));
      rts.push_back(r);
      rtv_h[i] = {base.ptr + i * inc};
      D3D12_RENDER_TARGET_VIEW_DESC vd{};
      vd.Format = f;
      if (sample_count > 1) {
        vd.ViewDimension = slices > 1 ? D3D12_RTV_DIMENSION_TEXTURE2DMSARRAY : D3D12_RTV_DIMENSION_TEXTURE2DMS;
        if (slices > 1) vd.Texture2DMSArray = {0, slices};
      } else {
        vd.ViewDimension = slices > 1 ? D3D12_RTV_DIMENSION_TEXTURE2DARRAY : D3D12_RTV_DIMENSION_TEXTURE2D;
        if (slices > 1) vd.Texture2DArray = {0, 0, slices, 0};
      }
      device->CreateRenderTargetView(r.Get(), &vd, rtv_h[i]);
    }
  }
  if (dsv_fmt != DXGI_FORMAT_UNKNOWN) {
    D3D12_RESOURCE_DESC dd{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 16, 16, (UINT16)slices, 1, dsv_fmt, {sample_count, 0},
                           D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_ALLOW_DEPTH_STENCIL};
    CHECK(device->CreateCommittedResource(&def_heap, D3D12_HEAP_FLAG_NONE, &dd, D3D12_RESOURCE_STATE_DEPTH_WRITE, nullptr, IID_PPV_ARGS(&ds)));
    D3D12_DESCRIPTOR_HEAP_DESC hd{D3D12_DESCRIPTOR_HEAP_TYPE_DSV, 1};
    CHECK(device->CreateDescriptorHeap(&hd, IID_PPV_ARGS(&dsv_heap)));
    dsv_h = dsv_heap->GetCPUDescriptorHandleForHeapStart();
    D3D12_DEPTH_STENCIL_VIEW_DESC vd{};
    vd.Format = dsv_fmt;
    vd.ViewDimension = slices > 1 ? D3D12_DSV_DIMENSION_TEXTURE2DARRAY : D3D12_DSV_DIMENSION_TEXTURE2D;
    if (slices > 1) vd.Texture2DArray = {0, 0, slices};
    device->CreateDepthStencilView(ds.Get(), &vd, dsv_h);
  }
  {
    D3D12_DESCRIPTOR_HEAP_DESC chd{D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV, 128, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE};
    CHECK(device->CreateDescriptorHeap(&chd, IID_PPV_ARGS(&cbv_heap)));
    D3D12_DESCRIPTOR_HEAP_DESC shd{D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER, 16, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE};
    CHECK(device->CreateDescriptorHeap(&shd, IID_PPV_ARGS(&samp_heap)));
    if (bind_tables) {
      auto cbuf = buffer(device, D3D12_HEAP_TYPE_UPLOAD, 4096, D3D12_RESOURCE_STATE_GENERIC_READ);
      UINT inc = device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV);
      auto cstart = cbv_heap->GetCPUDescriptorHandleForHeapStart();
      for (UINT i = 0; i < 14; ++i) {
        D3D12_CONSTANT_BUFFER_VIEW_DESC cv{cbuf->GetGPUVirtualAddress(), 256};
        device->CreateConstantBufferView(&cv, {cstart.ptr + i * inc});
      }
      auto sstart = samp_heap->GetCPUDescriptorHandleForHeapStart();
      UINT sinc = device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER);
      for (UINT i = 0; i < 16; ++i) {
        D3D12_SAMPLER_DESC sd{D3D12_FILTER_MIN_MAG_MIP_LINEAR, D3D12_TEXTURE_ADDRESS_MODE_CLAMP,
                              D3D12_TEXTURE_ADDRESS_MODE_CLAMP, D3D12_TEXTURE_ADDRESS_MODE_CLAMP, 0, 1,
                              D3D12_COMPARISON_FUNC_ALWAYS, {}, 0, 1000};
        device->CreateSampler(&sd, {sstart.ptr + i * sinc});
      }
    }
  }

  ComPtr<ID3D12CommandAllocator> alloc;
  ComPtr<ID3D12GraphicsCommandList> list;
  CHECK(device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&alloc)));
  CHECK(device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, alloc.Get(), pso.Get(), IID_PPV_ARGS(&list)));
  list->SetGraphicsRootSignature(rs);
  ID3D12DescriptorHeap *heaps[] = {cbv_heap.Get(), samp_heap.Get()};
  list->SetDescriptorHeaps(2, heaps);
  if (bind_tables) {
    UINT inc = device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV);
    auto cg = cbv_heap->GetGPUDescriptorHandleForHeapStart();
    list->SetGraphicsRootDescriptorTable(0, cg);
    list->SetGraphicsRootDescriptorTable(1, {cg.ptr + 16 * inc});
    list->SetGraphicsRootDescriptorTable(2, samp_heap->GetGPUDescriptorHandleForHeapStart());
    list->SetGraphicsRootDescriptorTable(3, {cg.ptr + 80 * inc});
  }
  D3D12_VIEWPORT vp{0, 0, 16, 16, 0, 1};
  D3D12_RECT sc{0, 0, 16, 16};
  list->RSSetViewports(1, &vp);
  list->RSSetScissorRects(1, &sc);
  list->OMSetRenderTargets(bind_zero_rtv_at_draw ? 0 : num_rtv, (!bind_zero_rtv_at_draw && num_rtv) ? rtv_h : nullptr, FALSE, dsv_fmt != DXGI_FORMAT_UNKNOWN ? &dsv_h : nullptr);
  list->IASetPrimitiveTopology(draw_topo);
  list->DrawInstanced(3, 1, 0, 0);
  hr = submit(device, queue, list.Get());
  printf("  draw submit hr=0x%08lx\n", (unsigned long)hr);
  fflush(stdout);
  return SUCCEEDED(hr) ? 0 : 11;
}

int main(int argc, char **argv) {
  Compiler compiler;
  if (!front_end(argc, argv, compiler)) {
    printf("skipped: dxcompiler.dll not found\n");
    return 77;
  }
  std::string which = argc > 2 ? argv[2] : "all";
  std::string dump_dir = argc > 3 ? argv[3] : "";

  ComPtr<ID3D12Device> device;
  CHECK(D3D12CreateDevice(nullptr, D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS(&device)));
  D3D12_ROOT_SIGNATURE_DESC rs_desc{0, nullptr, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_ALLOW_INPUT_ASSEMBLER_INPUT_LAYOUT};
  auto rs = root_signature(device.Get(), rs_desc);
  D3D12_COMMAND_QUEUE_DESC qdesc{D3D12_COMMAND_LIST_TYPE_DIRECT};
  ComPtr<ID3D12CommandQueue> queue;
  CHECK(device->CreateCommandQueue(&qdesc, IID_PPV_ARGS(&queue)));

  int rc = 0;
  if (which == "plain_seed" || which == "b6_seeded" || which == "all_seeded") {
    // Plain VS+PS pipeline so MTLBinaryArchive serializes a non-empty shard and WriteArchive() calls setArchived().
    static const char hlsl_plain[] = R"hlsl(
      float4 vs_p(uint id : SV_VertexID) : SV_Position { return float4(id == 1 ? 3 : -1, id == 2 ? -3 : 1, 0.5, 1); }
      float4 ps_p() : SV_Target0 { return float4(0.1, 0.2, 0.3, 1.0); }
    )hlsl";
    auto vs = compiler.compile(hlsl_plain, "vs_p", "vs");
    auto ps = compiler.compile(hlsl_plain, "ps_p", "ps");
    rc |= test_pso(device.Get(), queue.Get(), rs.Get(), vs, std::string{}, ps, 1,
                   DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_UNKNOWN,
                   D3D12_CULL_MODE_NONE, true, 1, "plain_seed");
  }
  const bool run_all = (which == "all" || which == "all_seeded");
  if (which == "b1" || run_all) {
    auto vs = compiler.compile(hlsl_pair0, "vs_main", "vs");
    auto gs = compiler.compile(hlsl_pair0, "gs_main", "gs");
    auto ps = compiler.compile(hlsl_pair0, "ps_nodiscard", "ps");
    rc |= test_pso(device.Get(), queue.Get(), rs.Get(), vs, gs, ps, 2,
                   DXGI_FORMAT_R16G16B16A16_FLOAT, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_D32_FLOAT,
                   D3D12_CULL_MODE_NONE, true, 1, "b1_2rtv_nodiscard");
  }
  if (which == "b2" || run_all) {
    auto vs = compiler.compile(hlsl_pair0, "vs_main", "vs");
    auto gs = compiler.compile(hlsl_pair0, "gs_main", "gs");
    auto ps = compiler.compile(hlsl_pair0, "ps_discard", "ps");
    rc |= test_pso(device.Get(), queue.Get(), rs.Get(), vs, gs, ps, 2,
                   DXGI_FORMAT_R16G16B16A16_FLOAT, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_D32_FLOAT,
                   D3D12_CULL_MODE_NONE, true, 1, "b2_2rtv_discard");
  }
  if (which == "b3" || run_all) {
    auto vs = compiler.compile(hlsl_pair2, "vs_main", "vs");
    auto gs = compiler.compile(hlsl_pair2, "gs_main", "gs");
    auto ps = compiler.compile(hlsl_pair2, "ps_depth_write_nodiscard", "ps");
    rc |= test_pso(device.Get(), queue.Get(), rs.Get(), vs, gs, ps, 0,
                   DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D32_FLOAT,
                   D3D12_CULL_MODE_NONE, true, 6, "b3_depth_only_nodiscard");
  }
  if (which == "b4" || run_all) {
    auto vs = compiler.compile(hlsl_pair2, "vs_main", "vs");
    auto gs = compiler.compile(hlsl_pair2, "gs_main", "gs");
    auto ps = compiler.compile(hlsl_pair2, "ps_depth_discard", "ps");
    rc |= test_pso(device.Get(), queue.Get(), rs.Get(), vs, gs, ps, 0,
                   DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D32_FLOAT,
                   D3D12_CULL_MODE_NONE, true, 6, "b4_depth_only_discard");
  }
  if (which == "b5" || run_all) {
    auto vs = compiler.compile(hlsl_pair2, "vs_main", "vs");
    auto gs = compiler.compile(hlsl_pair2, "gs_main", "gs");
    auto ps = compiler.compile(hlsl_pair2, "ps_1rtv_discard", "ps");
    rc |= test_pso(device.Get(), queue.Get(), rs.Get(), vs, gs, ps, 1,
                   DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D32_FLOAT,
                   D3D12_CULL_MODE_NONE, true, 6, "b5_1rtv_discard");
  }
  if ((which == "b6" || which == "b6_seeded" || which == "b7" || which == "all_seeded") && !dump_dir.empty()) {
    // Replay actual dumped Ghostrunner triples using a generic descriptor-table root signature + matching InputLayout
    D3D12_DESCRIPTOR_RANGE ranges[4] = {
        {D3D12_DESCRIPTOR_RANGE_TYPE_CBV, 14, 0, 0, D3D12_DESCRIPTOR_RANGE_OFFSET_APPEND},
        {D3D12_DESCRIPTOR_RANGE_TYPE_SRV, 64, 0, 0, D3D12_DESCRIPTOR_RANGE_OFFSET_APPEND},
        {D3D12_DESCRIPTOR_RANGE_TYPE_SAMPLER, 16, 0, 0, D3D12_DESCRIPTOR_RANGE_OFFSET_APPEND},
        {D3D12_DESCRIPTOR_RANGE_TYPE_UAV, 16, 0, 0, D3D12_DESCRIPTOR_RANGE_OFFSET_APPEND},
    };
    D3D12_ROOT_PARAMETER params[4]{};
    for (int i = 0; i < 4; ++i) {
      params[i].ParameterType = D3D12_ROOT_PARAMETER_TYPE_DESCRIPTOR_TABLE;
      params[i].DescriptorTable = {1, &ranges[i]};
      params[i].ShaderVisibility = D3D12_SHADER_VISIBILITY_ALL;
    }
    D3D12_ROOT_SIGNATURE_DESC grs_desc{4, params, 0, nullptr, D3D12_ROOT_SIGNATURE_FLAG_ALLOW_INPUT_ASSEMBLER_INPUT_LAYOUT};
    auto grs = root_signature(device.Get(), grs_desc);

    D3D12_INPUT_ELEMENT_DESC il0[] = {
        {"ATTRIBUTE", 0, DXGI_FORMAT_R32G32_FLOAT, 0, 0, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
        {"ATTRIBUTE", 1, DXGI_FORMAT_R32G32_FLOAT, 0, 8, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
    };
    D3D12_INPUT_ELEMENT_DESC il2[] = {
        {"ATTRIBUTE", 0, DXGI_FORMAT_R32G32B32A32_FLOAT, 0, 0, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
        {"ATTRIBUTE", 13, DXGI_FORMAT_R32_UINT, 0, 16, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
    };

    std::string vs0, gs0, ps0_fail, ps0_fail2, ps0_ok;
    if (read_file_bytes(dump_dir + "/bf5c577cbe9b6ea14bc8ee0230fcf9a49cd19784.dxbc", vs0) &&
        read_file_bytes(dump_dir + "/1f3d6dbce282a8e57ec0602ef1410572c9218087.dxbc", gs0) &&
        read_file_bytes(dump_dir + "/30c415e0da7e62ebdd7e9b571d3e49aa55e7cb4f.dxbc", ps0_fail) &&
        read_file_bytes(dump_dir + "/fc0d9b94118286d77b84bbad398876e8116d5f59.dxbc", ps0_fail2) &&
        read_file_bytes(dump_dir + "/f63f1f7525dd70cf0cb19bc9ebc909b3472176fd.dxbc", ps0_ok)) {
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_ok, 1,
                     DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_UNKNOWN,
                     D3D12_CULL_MODE_NONE, true, 1, "b6_dumped_pair0_ok", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 2,
                     DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_UNKNOWN,
                     D3D12_CULL_MODE_NONE, true, 1, "b6_dumped_pair0_fail_30c4_2rtv", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 2,
                     DXGI_FORMAT_R16G16B16A16_FLOAT, DXGI_FORMAT_R16G16B16A16_FLOAT, DXGI_FORMAT_D32_FLOAT,
                     D3D12_CULL_MODE_NONE, true, 6, "b6_dumped_pair0_fail_30c4_blend_d32", il0, 2, true, true,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 0,
                     DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D32_FLOAT,
                     D3D12_CULL_MODE_NONE, true, 6, "b6_dumped_pair0_fail_30c4_0rtv_d32", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail2, 2,
                     DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_D32_FLOAT,
                     D3D12_CULL_MODE_NONE, true, 6, "b6_dumped_pair0_fail_fc0d_6slice_d32", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      // Sweep PSO variations on pair0_fail_30c4
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 2,
                     DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_D32_FLOAT_S8X24_UINT,
                     D3D12_CULL_MODE_NONE, true, 1, "b6_pair0_d32s8", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 2,
                     DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_D24_UNORM_S8_UINT,
                     D3D12_CULL_MODE_NONE, true, 1, "b6_pair0_d24s8", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 2,
                     DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_UNKNOWN,
                     D3D12_CULL_MODE_NONE, true, 1, "b6_pair0_strip", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 2,
                     DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_UNKNOWN,
                     D3D12_CULL_MODE_NONE, true, 1, "b6_pair0_wireframe", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, true, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 2,
                     DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_UNKNOWN,
                     D3D12_CULL_MODE_NONE, true, 1, "b6_pair0_a2c", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, true, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 2,
                     DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_UNKNOWN,
                     D3D12_CULL_MODE_NONE, true, 1, "b6_pair0_msaa4", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     4, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 2,
                     DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_UNKNOWN,
                     D3D12_CULL_MODE_NONE, true, 1, "b6_pair0_point_topo", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_POINTLIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_POINT,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 2,
                     DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_UNKNOWN,
                     D3D12_CULL_MODE_NONE, true, 1, "b6_pair0_line_topo", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_LINELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_LINE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 2,
                     DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_UNKNOWN,
                     D3D12_CULL_MODE_NONE, true, 1, "b6_pair0_dsv_any_format", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true, true, false, ~0u, false);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 2,
                     DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_D32_FLOAT,
                     D3D12_CULL_MODE_NONE, false, 1, "b6_pair0_logicop_noclip_sm1_zrt", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true, true, true, 0x1, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 2,
                     DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_D32_FLOAT,
                     D3D12_CULL_MODE_NONE, true, 1, "b6_pair0_null_rtv0", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 0,
                     DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_UNKNOWN,
                     D3D12_CULL_MODE_NONE, true, 1, "b6_pair0_forced1", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 1, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 2,
                     DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_UNKNOWN,
                     D3D12_CULL_MODE_NONE, true, 1, "b6_pair0_conservative", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, true, true);
    }
    std::string vs2, vs2b, gs2, ps2_fail, ps2_fail2, ps2_fail3, ps2_fail4, ps2_ok;
    if (read_file_bytes(dump_dir + "/139d820427be003d50092d9fb847297b8953d278.dxbc", vs2) &&
        read_file_bytes(dump_dir + "/e359ee22be02e381c16809bdbb9a78da4b15fe4a.dxbc", vs2b) &&
        read_file_bytes(dump_dir + "/c0ba2dbdbb944be0b2819960c413fe541abf41fa.dxbc", gs2) &&
        read_file_bytes(dump_dir + "/d22956c36254038018ec81d6deff772f9771d7a2.dxbc", ps2_fail) &&
        read_file_bytes(dump_dir + "/0c03fd0985dbf8c763a26fdcc14e1715bd292c62.dxbc", ps2_fail2) &&
        read_file_bytes(dump_dir + "/a0cdd94cae1cdb3d4f5e8128908bd3dfacb60f12.dxbc", ps2_fail3) &&
        read_file_bytes(dump_dir + "/bed00d2ec4e7d62b677769023b91801ed7dda1fd.dxbc", ps2_fail4) &&
        read_file_bytes(dump_dir + "/7cacbeaac28734bb6e39adc061c8ee8c092b1328.dxbc", ps2_ok)) {
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs2, gs2, ps2_ok, 0,
                     DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D32_FLOAT,
                     D3D12_CULL_MODE_NONE, true, 6, "b6_dumped_pair2_ok", il2, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs2, gs2, ps2_fail, 0,
                     DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D32_FLOAT,
                     D3D12_CULL_MODE_NONE, true, 6, "b6_dumped_pair2_fail_d229", il2, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs2b, gs2, ps2_fail2, 1,
                     DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D32_FLOAT,
                     D3D12_CULL_MODE_NONE, true, 6, "b6_dumped_pair2_fail_e359_0c03", il2, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs2, gs2, ps2_fail3, 0,
                     DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D32_FLOAT,
                     D3D12_CULL_MODE_NONE, true, 6, "b6_dumped_pair2_fail_a0cd", il2, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs2, gs2, ps2_fail4, 0,
                     DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D32_FLOAT,
                     D3D12_CULL_MODE_NONE, true, 6, "b6_dumped_pair2_fail_bed0", il2, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
    }
    if (!vs0.empty() && !gs0.empty() && !ps0_fail.empty() && !ps0_fail2.empty()) {
      std::string ps0_5341;
      read_file_bytes(dump_dir + "/534171716a445bf2b4372f809269bed25ef85dad.dxbc", ps0_5341);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 2,
                     DXGI_FORMAT_R16G16B16A16_FLOAT, DXGI_FORMAT_R16G16B16A16_FLOAT, DXGI_FORMAT_UNKNOWN,
                     D3D12_CULL_MODE_NONE, true, 64, "b7_1f3d6dbc_30c4_2xrgba16f_nodsv_list", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail, 2,
                     DXGI_FORMAT_R16G16B16A16_FLOAT, DXGI_FORMAT_R16G16B16A16_FLOAT, DXGI_FORMAT_UNKNOWN,
                     D3D12_CULL_MODE_NONE, true, 64, "b7_1f3d6dbc_30c4_2xrgba16f_nodsv_strip", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      if (!ps0_5341.empty()) {
        rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_5341, 2,
                       DXGI_FORMAT_R16G16B16A16_FLOAT, DXGI_FORMAT_R16G16B16A16_FLOAT, DXGI_FORMAT_UNKNOWN,
                       D3D12_CULL_MODE_NONE, true, 64, "b7_1f3d6dbc_5341_2xrgba16f_nodsv_list", il0, 2, true, false,
                       D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                       1, 0, false, false, false, true);
      }
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs0, gs0, ps0_fail2, 2,
                     DXGI_FORMAT_R16G16B16A16_FLOAT, DXGI_FORMAT_R16G16B16A16_FLOAT, DXGI_FORMAT_UNKNOWN,
                     D3D12_CULL_MODE_NONE, true, 64, "b7_1f3d6dbc_fc0d_2xrgba16f_nodsv_list", il0, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
    }
    if (!vs2.empty() && !gs2.empty() && !ps2_fail.empty() && !ps2_fail2.empty()) {
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs2, gs2, ps2_fail, 0,
                     DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D16_UNORM,
                     D3D12_CULL_MODE_NONE, true, 6, "b7_c0ba2dbd_139d_d229_0rtv_d16", il2, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs2b, gs2, ps2_fail2, 0,
                     DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D16_UNORM,
                     D3D12_CULL_MODE_NONE, true, 6, "b7_c0ba2dbd_e359_0c03_0rtv_d16", il2, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs2, gs2, ps2_fail3, 0,
                     DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D16_UNORM,
                     D3D12_CULL_MODE_NONE, true, 6, "b7_c0ba2dbd_139d_a0cd_0rtv_d16", il2, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
      rc |= test_pso(device.Get(), queue.Get(), grs.Get(), vs2, gs2, ps2_fail4, 0,
                     DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D16_UNORM,
                     D3D12_CULL_MODE_NONE, true, 6, "b7_c0ba2dbd_139d_bed0_0rtv_d16", il2, 2, true, false,
                     D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST, D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE,
                     1, 0, false, false, false, true);
    }
  }
  return rc;
}
