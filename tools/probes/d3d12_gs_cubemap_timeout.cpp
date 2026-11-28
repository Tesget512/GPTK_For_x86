// L2 probe for Ghostrunner GS Case A (cubemap / SV_RenderTargetArrayIndex GPU timeout).
// Usage: d3d12_gs_cubemap_timeout.exe <dxbc|dxil> [s1|s2|s3|s4|s5|s6|all] [dumped_shader_dir]
#include "d3d12_test.hpp"
#include <algorithm>
#include <cmath>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>

static const char hlsl_basic[] = R"hlsl(
struct VSOut {
  float4 pos : SV_Position;
  float2 uv  : TEXCOORD0;
};

VSOut vs_main(uint vid : SV_VertexID) {
  float2 p[3] = { float2(-1.0, -1.0), float2(-1.0, 3.0), float2(3.0, -1.0) };
  VSOut o;
  o.pos = float4(p[vid % 3], 0.5, 1.0);
  o.uv  = p[vid % 3] * 0.5 + 0.5;
  return o;
}

struct GSOut1 {
  float4 pos : SV_Position;
  float2 uv  : TEXCOORD0;
};

[maxvertexcount(3)]
void gs_1slice(triangle VSOut inp[3], inout TriangleStream<GSOut1> stream) {
  [unroll]
  for (uint i = 0; i < 3; ++i) {
    GSOut1 o;
    o.pos = inp[i].pos;
    o.uv  = inp[i].uv;
    stream.Append(o);
  }
  stream.RestartStrip();
}

float4 ps_1slice(GSOut1 inp) : SV_Target0 {
  return float4(0.25, 0.5, 0.75, 1.0);
}

struct GSOut6 {
  float4 pos   : SV_Position;
  float2 uv    : TEXCOORD0;
  uint   slice : SV_RenderTargetArrayIndex;
};

[maxvertexcount(18)]
void gs_6slice(triangle VSOut inp[3], inout TriangleStream<GSOut6> stream) {
  for (uint f = 0; f < 6; ++f) {
    [unroll]
    for (uint i = 0; i < 3; ++i) {
      GSOut6 o;
      o.pos   = inp[i].pos;
      o.uv    = inp[i].uv;
      o.slice = f;
      stream.Append(o);
    }
    stream.RestartStrip();
  }
}

float4 ps_6slice(GSOut6 inp) : SV_Target0 {
  return float4((inp.slice + 1) / 8.0, 0.25, 0.75, 1.0);
}
)hlsl";

// Matches d1cea162 output layout: TEXCOORD0(float2) + SV_Position + TEXCOORD1(uint) + RTAI(uint), PS outputs SV_Target0 + SV_Depth
static const char hlsl_d1cea162[] = R"hlsl(
struct VSOut {
  float2 uv  : TEXCOORD0;
  float4 pos : SV_Position;
};

VSOut vs_main(uint vid : SV_VertexID) {
  float2 p[3] = { float2(-1.0, -1.0), float2(-1.0, 3.0), float2(3.0, -1.0) };
  VSOut o;
  o.uv  = float2(0.5, 0.5);
  o.pos = float4(p[vid % 3], 0.5, 1.0);
  return o;
}

struct GSOut {
  noperspective float2 uv : TEXCOORD0;
  float4 pos   : SV_Position;
  nointerpolation uint tag : TEXCOORD1;
  uint   slice : SV_RenderTargetArrayIndex;
};

[maxvertexcount(18)]
void gs_main(triangle VSOut inp[3], inout TriangleStream<GSOut> stream) {
  for (uint f = 0; f < 6; ++f) {
    [unroll]
    for (uint i = 0; i < 3; ++i) {
      GSOut o;
      o.uv    = inp[i].uv;
      o.pos   = inp[i].pos;
      o.tag   = f + 10;
      o.slice = f;
      stream.Append(o);
    }
    stream.RestartStrip();
  }
}

struct PSOut {
  float4 color : SV_Target0;
  float  depth : SV_Depth;
};

PSOut ps_main(GSOut inp) {
  PSOut o;
  o.color = float4((inp.slice + 1) / 8.0, inp.uv.x, inp.tag / 32.0, 1.0);
  o.depth = 0.25;
  return o;
}
)hlsl";

// Matches 5be4b31c output layout: 4x float4/float3 user varyings (16 scalars) + SV_Position + RTAI, PS with discard
static const char hlsl_5be4b31c[] = R"hlsl(
struct VSOut {
  float4 t10 : TEXCOORD10;
  float4 t11 : TEXCOORD11;
  float4 t0  : TEXCOORD0;
  float3 t7  : TEXCOORD7;
  float4 t6  : TEXCOORD6;
  float3 t8  : TEXCOORD8;
};

VSOut vs_main(uint vid : SV_VertexID) {
  float2 p[3] = { float2(-1.0, -1.0), float2(-1.0, 3.0), float2(3.0, -1.0) };
  VSOut o;
  o.t10 = float4(1.0, 0.0, 0.0, 1.0);
  o.t11 = float4(0.0, 1.0, 0.0, 1.0);
  o.t0  = float4(0.5, 0.5, 0.0, 1.0);
  o.t7  = float3(0.25, 0.5, 0.75);
  o.t6  = float4(p[vid % 3], 0.5, 1.0);
  o.t8  = float3(0.1, 0.2, 0.3);
  return o;
}

struct GSOut {
  float4 t10 : TEXCOORD10;
  float4 t11 : TEXCOORD11;
  float4 t0  : TEXCOORD0;
  float3 t7  : TEXCOORD7;
  float4 pos : SV_Position;
  uint   slice : SV_RenderTargetArrayIndex;
};

[maxvertexcount(18)]
void gs_main(triangle VSOut inp[3], inout TriangleStream<GSOut> stream) {
  for (uint f = 0; f < 6; ++f) {
    [unroll]
    for (uint i = 0; i < 3; ++i) {
      GSOut o;
      o.t10   = inp[i].t10;
      o.t11   = inp[i].t11;
      o.t0    = inp[i].t0;
      o.t7    = inp[i].t7;
      o.pos   = inp[i].t6;
      o.slice = f;
      stream.Append(o);
    }
    stream.RestartStrip();
  }
}

float4 ps_main(GSOut inp) : SV_Target0 {
  clip(inp.t0.x - 0.1);
  return float4(inp.t10.x * 0.25 + inp.t7.x, inp.t11.y * 0.5, inp.t7.z, 1.0);
}
)hlsl";

// Parameterized budget sweep shader
static const char hlsl_sweep[] = R"hlsl(
struct VSOut {
  float4 pos : SV_Position;
};

VSOut vs_main(uint vid : SV_VertexID) {
  float2 p[3] = { float2(-1.0, -1.0), float2(-1.0, 3.0), float2(3.0, -1.0) };
  VSOut o;
  o.pos = float4(p[vid % 3], 0.5, 1.0);
  return o;
}

struct GSOut {
  float4 pos : SV_Position;
#if EXTRA_REGS >= 1
  float4 r0 : TEXCOORD0;
#endif
#if EXTRA_REGS >= 2
  float4 r1 : TEXCOORD1;
#endif
#if EXTRA_REGS >= 3
  float4 r2 : TEXCOORD2;
#endif
#if EXTRA_REGS >= 4
  float4 r3 : TEXCOORD3;
#endif
#if EXTRA_REGS >= 5
  float4 r4 : TEXCOORD4;
#endif
#if EXTRA_REGS >= 6
  float4 r5 : TEXCOORD5;
#endif
#if EXTRA_REGS >= 7
  float4 r6 : TEXCOORD6;
#endif
#if EXTRA_REGS >= 8
  float4 r7 : TEXCOORD7;
#endif
#if USE_RTAI
  uint slice : SV_RenderTargetArrayIndex;
#endif
};

[maxvertexcount(MAX_VERTS)]
void gs_main(triangle VSOut inp[3], inout TriangleStream<GSOut> stream) {
  for (uint k = 0; k < MAX_VERTS / 3; ++k) {
    for (uint i = 0; i < 3; ++i) {
      GSOut o;
      o.pos = inp[i].pos;
#if EXTRA_REGS >= 1
      o.r0 = float4(0.25, 0.5, 0.75, 1.0);
#endif
#if EXTRA_REGS >= 2
      o.r1 = float4(0.1, 0.2, 0.3, 1.0);
#endif
#if EXTRA_REGS >= 3
      o.r2 = float4(0.1, 0.2, 0.3, 1.0);
#endif
#if EXTRA_REGS >= 4
      o.r3 = float4(0.1, 0.2, 0.3, 1.0);
#endif
#if EXTRA_REGS >= 5
      o.r4 = float4(0.1, 0.2, 0.3, 1.0);
#endif
#if EXTRA_REGS >= 6
      o.r5 = float4(0.1, 0.2, 0.3, 1.0);
#endif
#if EXTRA_REGS >= 7
      o.r6 = float4(0.1, 0.2, 0.3, 1.0);
#endif
#if EXTRA_REGS >= 8
      o.r7 = float4(0.1, 0.2, 0.3, 1.0);
#endif
#if USE_RTAI
      o.slice = k % SLICES;
#endif
      stream.Append(o);
    }
    stream.RestartStrip();
  }
}

float4 ps_main(GSOut inp) : SV_Target0 {
#if EXTRA_REGS >= 1
  return inp.r0;
#else
  return float4(0.25, 0.5, 0.75, 1.0);
#endif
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

static int run_dumped_s6(
    ID3D12Device *device, ID3D12CommandQueue *queue, const std::string &dump_dir,
    bool run_a1, bool run_a2, bool same_encoder, UINT tri_count, bool indexed, bool strip,
    UINT passes, const char *label, bool run_a3 = false, UINT instances = 1, bool use_indirect = false
) {
  printf("[case %s] a1=%d a2=%d a3=%d same_enc=%d tris=%u inst=%u idx=%d strip=%d indir=%d passes=%u\n",
         label, run_a1 ? 1 : 0, run_a2 ? 1 : 0, run_a3 ? 1 : 0, same_encoder ? 1 : 0,
         tri_count, instances, indexed ? 1 : 0, strip ? 1 : 0, use_indirect ? 1 : 0, passes);
  fflush(stdout);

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
  auto grs = root_signature(device, grs_desc);

  auto make_pso = [&](const std::string &vs, const std::string &gs, const std::string &ps,
                      const D3D12_INPUT_ELEMENT_DESC *il, UINT il_n, DXGI_FORMAT rtv_fmt,
                      bool with_depth, bool blend) {
    D3D12_GRAPHICS_PIPELINE_STATE_DESC desc{};
    desc.pRootSignature = grs.Get();
    desc.InputLayout = {il, il_n};
    desc.VS = bytecode(vs);
    desc.GS = bytecode(gs);
    desc.PS = bytecode(ps);
    desc.SampleMask = ~0u;
    desc.RasterizerState = {D3D12_FILL_MODE_SOLID, D3D12_CULL_MODE_NONE};
    desc.RasterizerState.DepthClipEnable = TRUE;
    desc.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
    desc.NumRenderTargets = 1;
    desc.RTVFormats[0] = rtv_fmt;
    desc.BlendState.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
    if (blend) {
      desc.BlendState.RenderTarget[0].BlendEnable = TRUE;
      desc.BlendState.RenderTarget[0].SrcBlend = D3D12_BLEND_ONE;
      desc.BlendState.RenderTarget[0].DestBlend = D3D12_BLEND_ONE;
      desc.BlendState.RenderTarget[0].BlendOp = D3D12_BLEND_OP_ADD;
      desc.BlendState.RenderTarget[0].SrcBlendAlpha = D3D12_BLEND_ONE;
      desc.BlendState.RenderTarget[0].DestBlendAlpha = D3D12_BLEND_ONE;
      desc.BlendState.RenderTarget[0].BlendOpAlpha = D3D12_BLEND_OP_ADD;
    }
    desc.SampleDesc = {1, 0};
    if (with_depth) {
      desc.DSVFormat = DXGI_FORMAT_D32_FLOAT;
      desc.DepthStencilState.DepthEnable = TRUE;
      desc.DepthStencilState.DepthWriteMask = D3D12_DEPTH_WRITE_MASK_ALL;
      desc.DepthStencilState.DepthFunc = D3D12_COMPARISON_FUNC_ALWAYS;
    }
    ComPtr<ID3D12PipelineState> pso;
    HRESULT hr = device->CreateGraphicsPipelineState(&desc, IID_PPV_ARGS(&pso));
    if (FAILED(hr) || !pso) {
      printf("  make_pso failed: hr=0x%08lx\n", (unsigned long)hr);
      return ComPtr<ID3D12PipelineState>{};
    }
    return pso;
  };

  std::string vs1, gs1, ps1, vs2, gs2, ps2, vs3, gs3, ps3;
  if (!read_file_bytes(dump_dir + "/5918024cd57c852ebe712eea8bdb632f7dad3011.dxbc", vs1) ||
      !read_file_bytes(dump_dir + "/d1cea162edf2dc02664c060263bba248ebe53d42.dxbc", gs1) ||
      !read_file_bytes(dump_dir + "/f364efa2307a16e221b18b4c1ed848a3a23c2ec9.dxbc", ps1) ||
      !read_file_bytes(dump_dir + "/5f18523f0f682973df278c3ac8ed239d65d262d0.dxbc", vs2) ||
      !read_file_bytes(dump_dir + "/5be4b31cdc234551d90708c5ff05b46091577c68.dxbc", gs2) ||
      !read_file_bytes(dump_dir + "/1bc36127a873520fbe7253d104064374b03b93d2.dxbc", ps2) ||
      !read_file_bytes(dump_dir + "/bf5c577cbe9b6ea14bc8ee0230fcf9a49cd19784.dxbc", vs3) ||
      !read_file_bytes(dump_dir + "/1f3d6dbce282a8e57ec0602ef1410572c9218087.dxbc", gs3) ||
      !read_file_bytes(dump_dir + "/176df73125475c92fd0d1c4dd035e38781aaf26f.dxbc", ps3)) {
    printf("  MISSING dumped shaders in %s\n", dump_dir.c_str());
    return 1;
  }

  D3D12_INPUT_ELEMENT_DESC il1[] = {
      {"ATTRIBUTE", 0, DXGI_FORMAT_R32G32_FLOAT, 0, 0, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
      {"ATTRIBUTE", 1, DXGI_FORMAT_R32G32_FLOAT, 0, 8, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
  };
  D3D12_INPUT_ELEMENT_DESC il2[] = {
      {"ATTRIBUTE", 0, DXGI_FORMAT_R32G32B32A32_FLOAT, 0, 0, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
  };

  ComPtr<ID3D12PipelineState> pso1, pso2, pso3;
  if (run_a1) {
    pso1 = make_pso(vs1, gs1, ps1, il1, 2, DXGI_FORMAT_R16G16B16A16_FLOAT, true, false);
    if (!pso1) return 2;
  }
  if (run_a2) {
    pso2 = make_pso(vs2, gs2, ps2, il2, 1, DXGI_FORMAT_R16G16B16A16_FLOAT, true, true);
    if (!pso2) return 2;
  }
  if (run_a3) {
    pso3 = make_pso(vs3, gs3, ps3, il1, 2, DXGI_FORMAT_R16G16B16A16_FLOAT, false, true);
    if (!pso3) return 2;
  }

  // Descriptor heaps + valid resources
  ComPtr<ID3D12DescriptorHeap> cbv_heap, samp_heap, rtv_heap, dsv_heap;
  {
    D3D12_DESCRIPTOR_HEAP_DESC hd{D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV, 256, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE};
    CHECK(device->CreateDescriptorHeap(&hd, IID_PPV_ARGS(&cbv_heap)));
    D3D12_DESCRIPTOR_HEAP_DESC shd{D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER, 16, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE};
    CHECK(device->CreateDescriptorHeap(&shd, IID_PPV_ARGS(&samp_heap)));
    D3D12_DESCRIPTOR_HEAP_DESC rhd{D3D12_DESCRIPTOR_HEAP_TYPE_RTV, 1};
    CHECK(device->CreateDescriptorHeap(&rhd, IID_PPV_ARGS(&rtv_heap)));
    D3D12_DESCRIPTOR_HEAP_DESC dhd{D3D12_DESCRIPTOR_HEAP_TYPE_DSV, 1};
    CHECK(device->CreateDescriptorHeap(&dhd, IID_PPV_ARGS(&dsv_heap)));
  }

  // CBV populated with identity matrices at 0..3 and 39..62 (for A2 cubemap faces) and non-zero scalars elsewhere
  auto cbuf = buffer(device, D3D12_HEAP_TYPE_UPLOAD, 4096, D3D12_RESOURCE_STATE_GENERIC_READ);
  {
    float *f = nullptr;
    CHECK(cbuf->Map(0, nullptr, (void **)&f));
    for (int i = 0; i < 1024; ++i) f[i] = 1.0f;
    auto write_id = [&](int base_v4) {
      for (int r = 0; r < 4; ++r)
        for (int c = 0; c < 4; ++c)
          f[(base_v4 + r) * 4 + c] = (r == c) ? 1.0f : 0.0f;
    };
    write_id(0);
    for (int face = 0; face < 6; ++face)
      write_id(39 + face * 4);
    cbuf->Unmap(0, nullptr);
  }
  UINT inc = device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV);
  auto cstart = cbv_heap->GetCPUDescriptorHandleForHeapStart();
  for (UINT i = 0; i < 14; ++i) {
    D3D12_CONSTANT_BUFFER_VIEW_DESC cv{cbuf->GetGPUVirtualAddress(), 4096};
    device->CreateConstantBufferView(&cv, {cstart.ptr + i * inc});
  }

  // SRV resources: TextureCube (for A1 PS t0) and structured/typed buffer (for A2 VS t0/t1)
  D3D12_HEAP_PROPERTIES def_heap{D3D12_HEAP_TYPE_DEFAULT};
  ComPtr<ID3D12Resource> cube_tex;
  {
    D3D12_RESOURCE_DESC td{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 64, 64, 6, 1,
                           DXGI_FORMAT_R16G16B16A16_FLOAT, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_NONE};
    CHECK(device->CreateCommittedResource(&def_heap, D3D12_HEAP_FLAG_NONE, &td, D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE, nullptr, IID_PPV_ARGS(&cube_tex)));
  }
  auto tbuf = buffer(device, D3D12_HEAP_TYPE_UPLOAD, 65536, D3D12_RESOURCE_STATE_GENERIC_READ);
  {
    float *tf = nullptr;
    CHECK(tbuf->Map(0, nullptr, (void **)&tf));
    for (int i = 0; i < 16384; i += 4) {
      tf[i + 0] = (i % 12 == 0) ? -1.0f : ((i % 12 == 4) ? -1.0f : 3.0f);
      tf[i + 1] = (i % 12 == 0) ? -1.0f : ((i % 12 == 4) ? 3.0f : -1.0f);
      tf[i + 2] = 0.5f;
      tf[i + 3] = 1.0f;
    }
    tbuf->Unmap(0, nullptr);
  }
  for (UINT i = 0; i < 64; ++i) {
    D3D12_SHADER_RESOURCE_VIEW_DESC sv_cube{};
    sv_cube.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;
    sv_cube.Format = DXGI_FORMAT_R16G16B16A16_FLOAT;
    sv_cube.ViewDimension = D3D12_SRV_DIMENSION_TEXTURECUBE;
    sv_cube.TextureCube = {0, 1, 0.0f};
    device->CreateShaderResourceView(cube_tex.Get(), &sv_cube, {cstart.ptr + (16 + i) * inc});

    D3D12_SHADER_RESOURCE_VIEW_DESC sv_buf{};
    sv_buf.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;
    sv_buf.Format = DXGI_FORMAT_R32G32B32A32_FLOAT;
    sv_buf.ViewDimension = D3D12_SRV_DIMENSION_BUFFER;
    sv_buf.Buffer = {0, 4096, 0, D3D12_BUFFER_SRV_FLAG_NONE};
    device->CreateShaderResourceView(tbuf.Get(), &sv_buf, {cstart.ptr + (80 + i) * inc});
  }
  auto sstart = samp_heap->GetCPUDescriptorHandleForHeapStart();
  UINT sinc = device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER);
  for (UINT i = 0; i < 16; ++i) {
    D3D12_SAMPLER_DESC sd{D3D12_FILTER_MIN_MAG_MIP_LINEAR, D3D12_TEXTURE_ADDRESS_MODE_CLAMP,
                          D3D12_TEXTURE_ADDRESS_MODE_CLAMP, D3D12_TEXTURE_ADDRESS_MODE_CLAMP, 0, 1,
                          D3D12_COMPARISON_FUNC_ALWAYS, {}, 0, 1000};
    device->CreateSampler(&sd, {sstart.ptr + i * sinc});
  }

  // 64x64x6 RTV + DSV
  ComPtr<ID3D12Resource> rt, ds;
  {
    D3D12_RESOURCE_DESC rtd{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 64, 64, 6, 1,
                            DXGI_FORMAT_R16G16B16A16_FLOAT, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN,
                            D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET};
    CHECK(device->CreateCommittedResource(&def_heap, D3D12_HEAP_FLAG_NONE, &rtd, D3D12_RESOURCE_STATE_RENDER_TARGET, nullptr, IID_PPV_ARGS(&rt)));
    D3D12_RENDER_TARGET_VIEW_DESC vd{};
    vd.Format = DXGI_FORMAT_R16G16B16A16_FLOAT;
    vd.ViewDimension = D3D12_RTV_DIMENSION_TEXTURE2DARRAY;
    vd.Texture2DArray = {0, 0, 6, 0};
    device->CreateRenderTargetView(rt.Get(), &vd, rtv_heap->GetCPUDescriptorHandleForHeapStart());

    D3D12_RESOURCE_DESC dsd{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 64, 64, 6, 1,
                            DXGI_FORMAT_D32_FLOAT, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN,
                            D3D12_RESOURCE_FLAG_ALLOW_DEPTH_STENCIL};
    D3D12_CLEAR_VALUE dc{};
    dc.Format = DXGI_FORMAT_D32_FLOAT;
    dc.DepthStencil = {1.0f, 0};
    CHECK(device->CreateCommittedResource(&def_heap, D3D12_HEAP_FLAG_NONE, &dsd, D3D12_RESOURCE_STATE_DEPTH_WRITE, &dc, IID_PPV_ARGS(&ds)));
    D3D12_DEPTH_STENCIL_VIEW_DESC dvd{};
    dvd.Format = DXGI_FORMAT_D32_FLOAT;
    dvd.ViewDimension = D3D12_DSV_DIMENSION_TEXTURE2DARRAY;
    dvd.Texture2DArray = {0, 0, 6};
    device->CreateDepthStencilView(ds.Get(), &dvd, dsv_heap->GetCPUDescriptorHandleForHeapStart());
  }

  // Vertex buffer + Index buffer
  UINT vert_count = strip ? (tri_count + 2) : (tri_count * 3);
  auto vb = buffer(device, D3D12_HEAP_TYPE_UPLOAD, (UINT64)std::max<UINT>(vert_count, 3) * 16, D3D12_RESOURCE_STATE_GENERIC_READ);
  {
    float *v = nullptr;
    CHECK(vb->Map(0, nullptr, (void **)&v));
    const float coords[3][2] = {{-1.0f, -1.0f}, {-1.0f, 3.0f}, {3.0f, -1.0f}};
    for (UINT i = 0; i < vert_count; ++i) {
      v[i * 4 + 0] = coords[i % 3][0];
      v[i * 4 + 1] = coords[i % 3][1];
      v[i * 4 + 2] = 0.5f;
      v[i * 4 + 3] = 1.0f;
    }
    vb->Unmap(0, nullptr);
  }
  auto ib = buffer(device, D3D12_HEAP_TYPE_UPLOAD, (UINT64)std::max<UINT>(vert_count, 3) * 4, D3D12_RESOURCE_STATE_GENERIC_READ);
  {
    uint32_t *idx = nullptr;
    CHECK(ib->Map(0, nullptr, (void **)&idx));
    for (UINT i = 0; i < vert_count; ++i) idx[i] = i;
    ib->Unmap(0, nullptr);
  }

  ComPtr<ID3D12CommandAllocator> alloc;
  ComPtr<ID3D12GraphicsCommandList> list;
  CHECK(device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&alloc)));
  CHECK(device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, alloc.Get(), nullptr, IID_PPV_ARGS(&list)));

  auto rtv_h = rtv_heap->GetCPUDescriptorHandleForHeapStart();
  auto dsv_h = dsv_heap->GetCPUDescriptorHandleForHeapStart();
  const float zero[4] = {0, 0, 0, 0};

  auto setup_pass = [&]() {
    list->SetGraphicsRootSignature(grs.Get());
    ID3D12DescriptorHeap *heaps[] = {cbv_heap.Get(), samp_heap.Get()};
    list->SetDescriptorHeaps(2, heaps);
    auto cg = cbv_heap->GetGPUDescriptorHandleForHeapStart();
    list->SetGraphicsRootDescriptorTable(0, cg);
    list->SetGraphicsRootDescriptorTable(1, {cg.ptr + 16 * inc});
    list->SetGraphicsRootDescriptorTable(2, samp_heap->GetGPUDescriptorHandleForHeapStart());
    list->SetGraphicsRootDescriptorTable(3, {cg.ptr + 144 * inc});
    D3D12_VIEWPORT vp{0, 0, 64, 64, 0, 1};
    D3D12_RECT sc{0, 0, 64, 64};
    list->RSSetViewports(1, &vp);
    list->RSSetScissorRects(1, &sc);
    list->OMSetRenderTargets(1, &rtv_h, FALSE, &dsv_h);
    D3D12_VERTEX_BUFFER_VIEW vbv{vb->GetGPUVirtualAddress(), vert_count * 16, 16};
    list->IASetVertexBuffers(0, 1, &vbv);
    D3D12_INDEX_BUFFER_VIEW ibv{ib->GetGPUVirtualAddress(), vert_count * 4, DXGI_FORMAT_R32_UINT};
    list->IASetIndexBuffer(&ibv);
    list->IASetPrimitiveTopology(strip ? D3D_PRIMITIVE_TOPOLOGY_TRIANGLESTRIP : D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
  };

  ComPtr<ID3D12CommandSignature> cmd_sig;
  ComPtr<ID3D12Resource> arg_buf;
  if (use_indirect) {
    D3D12_INDIRECT_ARGUMENT_DESC arg_desc{};
    arg_desc.Type = D3D12_INDIRECT_ARGUMENT_TYPE_DRAW_INDEXED;
    D3D12_COMMAND_SIGNATURE_DESC sig_desc{sizeof(D3D12_DRAW_INDEXED_ARGUMENTS), 1, &arg_desc};
    CHECK(device->CreateCommandSignature(&sig_desc, nullptr, IID_PPV_ARGS(&cmd_sig)));
    arg_buf = buffer(device, D3D12_HEAP_TYPE_UPLOAD, sizeof(D3D12_DRAW_INDEXED_ARGUMENTS), D3D12_RESOURCE_STATE_GENERIC_READ);
    D3D12_DRAW_INDEXED_ARGUMENTS *da = nullptr;
    CHECK(arg_buf->Map(0, nullptr, (void **)&da));
    *da = {vert_count, instances, 0, 0, 0};
    arg_buf->Unmap(0, nullptr);
  }

  auto emit_draw = [&](ID3D12PipelineState *pso) {
    list->SetPipelineState(pso);
    if (use_indirect && indexed)
      list->ExecuteIndirect(cmd_sig.Get(), 1, arg_buf.Get(), 0, nullptr, 0);
    else if (indexed)
      list->DrawIndexedInstanced(vert_count, instances, 0, 0, 0);
    else
      list->DrawInstanced(vert_count, instances, 0, 0);
  };

  list->ClearRenderTargetView(rtv_h, zero, 0, nullptr);
  list->ClearDepthStencilView(dsv_h, D3D12_CLEAR_FLAG_DEPTH, 1.0f, 0, 0, nullptr);
  setup_pass();
  for (UINT p = 0; p < passes; ++p) {
    if (!same_encoder && p > 0) {
      D3D12_RESOURCE_BARRIER b{D3D12_RESOURCE_BARRIER_TYPE_UAV};
      b.UAV.pResource = nullptr;
      list->ResourceBarrier(1, &b);
      setup_pass();
    }
    auto cg = cbv_heap->GetGPUDescriptorHandleForHeapStart();
    if (run_a1) {
      list->SetGraphicsRootDescriptorTable(1, {cg.ptr + 16 * inc});
      emit_draw(pso1.Get());
    }
    if (run_a2) {
      if (!same_encoder && run_a1) {
        D3D12_RESOURCE_BARRIER b{D3D12_RESOURCE_BARRIER_TYPE_UAV};
        list->ResourceBarrier(1, &b);
        setup_pass();
      }
      list->SetGraphicsRootDescriptorTable(1, {cg.ptr + 80 * inc});
      emit_draw(pso2.Get());
    }
    if (run_a3) {
      list->SetGraphicsRootDescriptorTable(1, {cg.ptr + 16 * inc});
      emit_draw(pso3.Get());
    }
  }

  HRESULT hr = submit(device, queue, list.Get());
  printf("  submit hr=0x%08lx\n", (unsigned long)hr);
  fflush(stdout);
  return SUCCEEDED(hr) ? 0 : 12;
}

static int run_casea_s7(
    ID3D12Device *device, ID3D12CommandQueue *queue, const std::string &dump_dir,
    bool with_a1, UINT draw2_count, UINT tex_size, DXGI_FORMAT rtv_fmt, DXGI_FORMAT dsv_fmt,
    bool fullscreen_tris, const char *label, bool use_r32_ib = false, bool use_indirect = false
) {
  printf("[case %s] a1=%d count2=%u tex=%ux%ux6 rtv_fmt=%d dsv_fmt=%d full_tri=%d r32=%d indir=%d\n",
         label, with_a1 ? 1 : 0, draw2_count, tex_size, tex_size, int(rtv_fmt), int(dsv_fmt),
         fullscreen_tris ? 1 : 0, use_r32_ib ? 1 : 0, use_indirect ? 1 : 0);
  fflush(stdout);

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
  auto grs = root_signature(device, grs_desc);

  std::string vs1, gs1, ps1, vs2, gs2, ps2;
  if (!read_file_bytes(dump_dir + "/5918024cd57c852ebe712eea8bdb632f7dad3011.dxbc", vs1) ||
      !read_file_bytes(dump_dir + "/d1cea162edf2dc02664c060263bba248ebe53d42.dxbc", gs1) ||
      !read_file_bytes(dump_dir + "/f364efa2307a16e221b18b4c1ed848a3a23c2ec9.dxbc", ps1) ||
      !read_file_bytes(dump_dir + "/5f18523f0f682973df278c3ac8ed239d65d262d0.dxbc", vs2) ||
      !read_file_bytes(dump_dir + "/5be4b31cdc234551d90708c5ff05b46091577c68.dxbc", gs2) ||
      !read_file_bytes(dump_dir + "/1bc36127a873520fbe7253d104064374b03b93d2.dxbc", ps2)) {
    printf("  MISSING dumped shaders in %s\n", dump_dir.c_str());
    return 1;
  }

  auto make_pso = [&](const std::string &vs, const std::string &gs, const std::string &ps,
                      const D3D12_INPUT_ELEMENT_DESC *il, UINT il_n) {
    D3D12_GRAPHICS_PIPELINE_STATE_DESC desc{};
    desc.pRootSignature = grs.Get();
    desc.InputLayout = {il, il_n};
    desc.VS = bytecode(vs);
    desc.GS = bytecode(gs);
    desc.PS = bytecode(ps);
    desc.SampleMask = ~0u;
    desc.RasterizerState = {D3D12_FILL_MODE_SOLID, D3D12_CULL_MODE_NONE};
    desc.RasterizerState.DepthClipEnable = TRUE;
    desc.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
    if (rtv_fmt != DXGI_FORMAT_UNKNOWN) {
      desc.NumRenderTargets = 1;
      desc.RTVFormats[0] = rtv_fmt;
      desc.BlendState.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
    } else {
      desc.NumRenderTargets = 0;
    }
    desc.SampleDesc = {1, 0};
    if (dsv_fmt != DXGI_FORMAT_UNKNOWN) {
      desc.DSVFormat = dsv_fmt;
      desc.DepthStencilState.DepthEnable = TRUE;
      desc.DepthStencilState.DepthWriteMask = D3D12_DEPTH_WRITE_MASK_ALL;
      desc.DepthStencilState.DepthFunc = D3D12_COMPARISON_FUNC_ALWAYS;
    }
    ComPtr<ID3D12PipelineState> pso;
    HRESULT hr = device->CreateGraphicsPipelineState(&desc, IID_PPV_ARGS(&pso));
    if (FAILED(hr) || !pso)
      printf("  make_pso failed: hr=0x%08lx\n", (unsigned long)hr);
    return pso;
  };

  D3D12_INPUT_ELEMENT_DESC il1[] = {
      {"ATTRIBUTE", 0, DXGI_FORMAT_R32G32_FLOAT, 0, 0, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
      {"ATTRIBUTE", 1, DXGI_FORMAT_R32G32_FLOAT, 0, 8, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
  };
  D3D12_INPUT_ELEMENT_DESC il2[] = {
      {"ATTRIBUTE", 0, DXGI_FORMAT_R32G32B32A32_FLOAT, 0, 0, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
  };

  ComPtr<ID3D12PipelineState> pso1, pso2;
  if (with_a1) {
    pso1 = make_pso(vs1, gs1, ps1, il1, 2);
    if (!pso1) return 2;
  }
  pso2 = make_pso(vs2, gs2, ps2, il2, 1);
  if (!pso2) return 2;

  ComPtr<ID3D12DescriptorHeap> cbv_heap, samp_heap, rtv_heap, dsv_heap;
  {
    D3D12_DESCRIPTOR_HEAP_DESC hd{D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV, 256, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE};
    CHECK(device->CreateDescriptorHeap(&hd, IID_PPV_ARGS(&cbv_heap)));
    D3D12_DESCRIPTOR_HEAP_DESC shd{D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER, 16, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE};
    CHECK(device->CreateDescriptorHeap(&shd, IID_PPV_ARGS(&samp_heap)));
    if (rtv_fmt != DXGI_FORMAT_UNKNOWN) {
      D3D12_DESCRIPTOR_HEAP_DESC rhd{D3D12_DESCRIPTOR_HEAP_TYPE_RTV, 1};
      CHECK(device->CreateDescriptorHeap(&rhd, IID_PPV_ARGS(&rtv_heap)));
    }
    if (dsv_fmt != DXGI_FORMAT_UNKNOWN) {
      D3D12_DESCRIPTOR_HEAP_DESC dhd{D3D12_DESCRIPTOR_HEAP_TYPE_DSV, 1};
      CHECK(device->CreateDescriptorHeap(&dhd, IID_PPV_ARGS(&dsv_heap)));
    }
  }

  auto cbuf = buffer(device, D3D12_HEAP_TYPE_UPLOAD, 4096, D3D12_RESOURCE_STATE_GENERIC_READ);
  {
    float *f = nullptr;
    CHECK(cbuf->Map(0, nullptr, (void **)&f));
    for (int i = 0; i < 1024; ++i) f[i] = 1.0f;
    auto write_id = [&](int base_v4) {
      for (int r = 0; r < 4; ++r)
        for (int c = 0; c < 4; ++c)
          f[(base_v4 + r) * 4 + c] = (r == c) ? 1.0f : 0.0f;
    };
    write_id(0);
    for (int face = 0; face < 6; ++face)
      write_id(39 + face * 4);
    cbuf->Unmap(0, nullptr);
  }
  UINT inc = device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV);
  auto cstart = cbv_heap->GetCPUDescriptorHandleForHeapStart();
  for (UINT i = 0; i < 14; ++i) {
    D3D12_CONSTANT_BUFFER_VIEW_DESC cv{cbuf->GetGPUVirtualAddress(), 4096};
    device->CreateConstantBufferView(&cv, {cstart.ptr + i * inc});
  }

  D3D12_HEAP_PROPERTIES def_heap{D3D12_HEAP_TYPE_DEFAULT};
  ComPtr<ID3D12Resource> cube_tex;
  {
    D3D12_RESOURCE_DESC td{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 64, 64, 6, 1,
                           DXGI_FORMAT_R16G16B16A16_FLOAT, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_NONE};
    CHECK(device->CreateCommittedResource(&def_heap, D3D12_HEAP_FLAG_NONE, &td, D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE, nullptr, IID_PPV_ARGS(&cube_tex)));
  }
  auto tbuf = buffer(device, D3D12_HEAP_TYPE_UPLOAD, 65536 * 16, D3D12_RESOURCE_STATE_GENERIC_READ);
  {
    float *tf = nullptr;
    CHECK(tbuf->Map(0, nullptr, (void **)&tf));
    for (int i = 0; i < 65536 * 4; i += 4) {
      int k = (i / 4) % 3;
      tf[i + 0] = fullscreen_tris ? (k == 2 ? 3.0f : -1.0f) : (k == 2 ? 0.05f : -0.05f);
      tf[i + 1] = fullscreen_tris ? (k == 1 ? 3.0f : -1.0f) : (k == 1 ? 0.05f : -0.05f);
      tf[i + 2] = 0.5f;
      tf[i + 3] = 1.0f;
    }
    tbuf->Unmap(0, nullptr);
  }
  for (UINT i = 0; i < 64; ++i) {
    D3D12_SHADER_RESOURCE_VIEW_DESC sv_cube{};
    sv_cube.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;
    sv_cube.Format = DXGI_FORMAT_R16G16B16A16_FLOAT;
    sv_cube.ViewDimension = D3D12_SRV_DIMENSION_TEXTURECUBE;
    sv_cube.TextureCube = {0, 1, 0.0f};
    device->CreateShaderResourceView(cube_tex.Get(), &sv_cube, {cstart.ptr + (16 + i) * inc});

    D3D12_SHADER_RESOURCE_VIEW_DESC sv_buf{};
    sv_buf.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;
    sv_buf.Format = DXGI_FORMAT_R32G32B32A32_FLOAT;
    sv_buf.ViewDimension = D3D12_SRV_DIMENSION_BUFFER;
    sv_buf.Buffer = {0, 65536, 0, D3D12_BUFFER_SRV_FLAG_NONE};
    device->CreateShaderResourceView(tbuf.Get(), &sv_buf, {cstart.ptr + (80 + i) * inc});
  }
  auto sstart = samp_heap->GetCPUDescriptorHandleForHeapStart();
  UINT sinc = device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER);
  for (UINT i = 0; i < 16; ++i) {
    D3D12_SAMPLER_DESC sd{D3D12_FILTER_MIN_MAG_MIP_LINEAR, D3D12_TEXTURE_ADDRESS_MODE_CLAMP,
                          D3D12_TEXTURE_ADDRESS_MODE_CLAMP, D3D12_TEXTURE_ADDRESS_MODE_CLAMP, 0, 1,
                          D3D12_COMPARISON_FUNC_ALWAYS, {}, 0, 1000};
    device->CreateSampler(&sd, {sstart.ptr + i * sinc});
  }

  ComPtr<ID3D12Resource> rt, ds;
  D3D12_CPU_DESCRIPTOR_HANDLE rtv_h{}, dsv_h{};
  if (rtv_fmt != DXGI_FORMAT_UNKNOWN) {
    D3D12_RESOURCE_DESC rtd{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, tex_size, tex_size, 6, 1,
                            rtv_fmt, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN,
                            D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET};
    CHECK(device->CreateCommittedResource(&def_heap, D3D12_HEAP_FLAG_NONE, &rtd, D3D12_RESOURCE_STATE_RENDER_TARGET, nullptr, IID_PPV_ARGS(&rt)));
    D3D12_RENDER_TARGET_VIEW_DESC vd{};
    vd.Format = rtv_fmt;
    vd.ViewDimension = D3D12_RTV_DIMENSION_TEXTURE2DARRAY;
    vd.Texture2DArray = {0, 0, 6, 0};
    rtv_h = rtv_heap->GetCPUDescriptorHandleForHeapStart();
    device->CreateRenderTargetView(rt.Get(), &vd, rtv_h);
  }
  if (dsv_fmt != DXGI_FORMAT_UNKNOWN) {
    D3D12_RESOURCE_DESC dsd{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, tex_size, tex_size, 6, 1,
                            dsv_fmt, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN,
                            D3D12_RESOURCE_FLAG_ALLOW_DEPTH_STENCIL};
    D3D12_CLEAR_VALUE dc{};
    dc.Format = dsv_fmt;
    dc.DepthStencil = {1.0f, 0};
    CHECK(device->CreateCommittedResource(&def_heap, D3D12_HEAP_FLAG_NONE, &dsd, D3D12_RESOURCE_STATE_DEPTH_WRITE, &dc, IID_PPV_ARGS(&ds)));
    D3D12_DEPTH_STENCIL_VIEW_DESC dvd{};
    dvd.Format = dsv_fmt;
    dvd.ViewDimension = D3D12_DSV_DIMENSION_TEXTURE2DARRAY;
    dvd.Texture2DArray = {0, 0, 6};
    dsv_h = dsv_heap->GetCPUDescriptorHandleForHeapStart();
    device->CreateDepthStencilView(ds.Get(), &dvd, dsv_h);
  }

  // Vertex buffer covering full 16-bit index space (65536 vertices)
  auto vb = buffer(device, D3D12_HEAP_TYPE_UPLOAD, 65536ULL * 16, D3D12_RESOURCE_STATE_GENERIC_READ);
  {
    float *v = nullptr;
    CHECK(vb->Map(0, nullptr, (void **)&v));
    const float fcoords[3][2] = {{-1.0f, -1.0f}, {-1.0f, 3.0f}, {3.0f, -1.0f}};
    const float scoords[3][2] = {{-0.05f, -0.05f}, {-0.05f, 0.05f}, {0.05f, -0.05f}};
    for (UINT i = 0; i < 65536; ++i) {
      const float (*c)[2] = fullscreen_tris ? fcoords : scoords;
      v[i * 4 + 0] = c[i % 3][0];
      v[i * 4 + 1] = c[i % 3][1];
      v[i * 4 + 2] = 0.5f;
      v[i * 4 + 3] = 1.0f;
    }
    vb->Unmap(0, nullptr);
  }
  auto ib1 = buffer(device, D3D12_HEAP_TYPE_UPLOAD, 32, D3D12_RESOURCE_STATE_GENERIC_READ);
  {
    uint16_t *idx = nullptr;
    CHECK(ib1->Map(0, nullptr, (void **)&idx));
    for (UINT i = 0; i < 6; ++i) idx[i] = uint16_t(i);
    ib1->Unmap(0, nullptr);
  }
  auto ib2 = buffer(device, D3D12_HEAP_TYPE_UPLOAD, (UINT64)draw2_count * (use_r32_ib ? 4 : 2), D3D12_RESOURCE_STATE_GENERIC_READ);
  {
    void *idx = nullptr;
    CHECK(ib2->Map(0, nullptr, &idx));
    if (use_r32_ib) {
      auto *p32 = static_cast<uint32_t *>(idx);
      for (UINT i = 0; i < draw2_count; ++i) p32[i] = uint32_t(i % 65535);
    } else {
      auto *p16 = static_cast<uint16_t *>(idx);
      for (UINT i = 0; i < draw2_count; ++i) p16[i] = uint16_t(i % 65535);
    }
    ib2->Unmap(0, nullptr);
  }

  ComPtr<ID3D12CommandSignature> cmd_sig;
  ComPtr<ID3D12Resource> arg_buf;
  if (use_indirect) {
    D3D12_INDIRECT_ARGUMENT_DESC arg_desc{};
    arg_desc.Type = D3D12_INDIRECT_ARGUMENT_TYPE_DRAW_INDEXED;
    D3D12_COMMAND_SIGNATURE_DESC sig_desc{sizeof(D3D12_DRAW_INDEXED_ARGUMENTS), 1, &arg_desc};
    CHECK(device->CreateCommandSignature(&sig_desc, nullptr, IID_PPV_ARGS(&cmd_sig)));
    arg_buf = buffer(device, D3D12_HEAP_TYPE_UPLOAD, sizeof(D3D12_DRAW_INDEXED_ARGUMENTS), D3D12_RESOURCE_STATE_GENERIC_READ);
    D3D12_DRAW_INDEXED_ARGUMENTS *da = nullptr;
    CHECK(arg_buf->Map(0, nullptr, (void **)&da));
    *da = {draw2_count, 1, 0, 0, 0};
    arg_buf->Unmap(0, nullptr);
  }

  ComPtr<ID3D12CommandAllocator> alloc;
  ComPtr<ID3D12GraphicsCommandList> list;
  CHECK(device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&alloc)));
  CHECK(device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, alloc.Get(), nullptr, IID_PPV_ARGS(&list)));

  const float zero[4] = {0, 0, 0, 0};
  if (rtv_fmt != DXGI_FORMAT_UNKNOWN) list->ClearRenderTargetView(rtv_h, zero, 0, nullptr);
  if (dsv_fmt != DXGI_FORMAT_UNKNOWN) list->ClearDepthStencilView(dsv_h, D3D12_CLEAR_FLAG_DEPTH, 1.0f, 0, 0, nullptr);
  list->SetGraphicsRootSignature(grs.Get());
  ID3D12DescriptorHeap *heaps[] = {cbv_heap.Get(), samp_heap.Get()};
  list->SetDescriptorHeaps(2, heaps);
  auto cg = cbv_heap->GetGPUDescriptorHandleForHeapStart();
  list->SetGraphicsRootDescriptorTable(0, cg);
  list->SetGraphicsRootDescriptorTable(2, samp_heap->GetGPUDescriptorHandleForHeapStart());
  list->SetGraphicsRootDescriptorTable(3, {cg.ptr + 144 * inc});
  D3D12_VIEWPORT vp{0, 0, float(tex_size), float(tex_size), 0, 1};
  D3D12_RECT sc{0, 0, LONG(tex_size), LONG(tex_size)};
  list->RSSetViewports(1, &vp);
  list->RSSetScissorRects(1, &sc);
  list->OMSetRenderTargets(rtv_fmt != DXGI_FORMAT_UNKNOWN ? 1 : 0,
                           rtv_fmt != DXGI_FORMAT_UNKNOWN ? &rtv_h : nullptr,
                           FALSE,
                           dsv_fmt != DXGI_FORMAT_UNKNOWN ? &dsv_h : nullptr);
  D3D12_VERTEX_BUFFER_VIEW vbv{vb->GetGPUVirtualAddress(), 65536 * 16, 16};
  list->IASetVertexBuffers(0, 1, &vbv);
  list->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);

  if (with_a1) {
    list->SetGraphicsRootDescriptorTable(1, {cg.ptr + 16 * inc});
    list->SetPipelineState(pso1.Get());
    D3D12_INDEX_BUFFER_VIEW ibv1{ib1->GetGPUVirtualAddress(), 12, DXGI_FORMAT_R16_UINT};
    list->IASetIndexBuffer(&ibv1);
    list->DrawIndexedInstanced(6, 1, 0, 0, 0);
  }
  list->SetGraphicsRootDescriptorTable(1, {cg.ptr + 80 * inc});
  list->SetPipelineState(pso2.Get());
  D3D12_INDEX_BUFFER_VIEW ibv2{ib2->GetGPUVirtualAddress(), draw2_count * (use_r32_ib ? 4u : 2u),
                                  use_r32_ib ? DXGI_FORMAT_R32_UINT : DXGI_FORMAT_R16_UINT};
  list->IASetIndexBuffer(&ibv2);
  if (use_indirect)
    list->ExecuteIndirect(cmd_sig.Get(), 1, arg_buf.Get(), 0, nullptr, 0);
  else
    list->DrawIndexedInstanced(draw2_count, 1, 0, 0, 0);

  HRESULT hr = submit(device, queue, list.Get());
  printf("  submit hr=0x%08lx\n", (unsigned long)hr);
  fflush(stdout);
  return SUCCEEDED(hr) ? 0 : 12;
}

static int run_casea_s7_diff_dsv(
    ID3D12Device *device, ID3D12CommandQueue *queue, const std::string &dump_dir,
    UINT draw2_count, UINT tex_size, DXGI_FORMAT dsv_fmt, bool fullscreen_tris, const char *label,
    bool use_r32_ib = false, bool use_indirect = false
) {
  printf("[case %s] a1_diff_dsv count2=%u tex=%ux%ux6 dsv_fmt=%d full_tri=%d\n",
         label, draw2_count, tex_size, tex_size, int(dsv_fmt), fullscreen_tris ? 1 : 0);
  fflush(stdout);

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
  auto grs = root_signature(device, grs_desc);

  std::string vs1, gs1, ps1, vs2, gs2, ps2;
  if (!read_file_bytes(dump_dir + "/5918024cd57c852ebe712eea8bdb632f7dad3011.dxbc", vs1) ||
      !read_file_bytes(dump_dir + "/d1cea162edf2dc02664c060263bba248ebe53d42.dxbc", gs1) ||
      !read_file_bytes(dump_dir + "/f364efa2307a16e221b18b4c1ed848a3a23c2ec9.dxbc", ps1) ||
      !read_file_bytes(dump_dir + "/5f18523f0f682973df278c3ac8ed239d65d262d0.dxbc", vs2) ||
      !read_file_bytes(dump_dir + "/5be4b31cdc234551d90708c5ff05b46091577c68.dxbc", gs2) ||
      !read_file_bytes(dump_dir + "/1bc36127a873520fbe7253d104064374b03b93d2.dxbc", ps2)) {
    return 1;
  }

  auto make_pso = [&](const std::string &vs, const std::string &gs, const std::string &ps,
                      const D3D12_INPUT_ELEMENT_DESC *il, UINT il_n) -> ComPtr<ID3D12PipelineState> {
    D3D12_GRAPHICS_PIPELINE_STATE_DESC desc{};
    desc.pRootSignature = grs.Get();
    desc.InputLayout = {il, il_n};
    desc.VS = bytecode(vs);
    desc.GS = bytecode(gs);
    desc.PS = bytecode(ps);
    desc.SampleMask = ~0u;
    desc.RasterizerState = {D3D12_FILL_MODE_SOLID, D3D12_CULL_MODE_NONE};
    desc.RasterizerState.DepthClipEnable = TRUE;
    desc.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
    desc.SampleDesc = {1, 0};
    desc.DSVFormat = dsv_fmt;
    desc.DepthStencilState.DepthEnable = TRUE;
    desc.DepthStencilState.DepthWriteMask = D3D12_DEPTH_WRITE_MASK_ALL;
    desc.DepthStencilState.DepthFunc = D3D12_COMPARISON_FUNC_ALWAYS;
    ComPtr<ID3D12PipelineState> pso;
    HRESULT phr = device->CreateGraphicsPipelineState(&desc, IID_PPV_ARGS(&pso));
    if (FAILED(phr) || !pso)
      printf("  make_pso diff_dsv failed: hr=0x%08lx\n", (unsigned long)phr);
    return pso;
  };
  D3D12_INPUT_ELEMENT_DESC il1[] = {
      {"ATTRIBUTE", 0, DXGI_FORMAT_R32G32_FLOAT, 0, 0, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
      {"ATTRIBUTE", 1, DXGI_FORMAT_R32G32_FLOAT, 0, 8, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
  };
  D3D12_INPUT_ELEMENT_DESC il2[] = {
      {"ATTRIBUTE", 0, DXGI_FORMAT_R32G32B32A32_FLOAT, 0, 0, D3D12_INPUT_CLASSIFICATION_PER_VERTEX_DATA, 0},
  };
  auto pso1 = make_pso(vs1, gs1, ps1, il1, 2);
  auto pso2 = make_pso(vs2, gs2, ps2, il2, 1);
  if (!pso1 || !pso2) return 2;

  ComPtr<ID3D12DescriptorHeap> cbv_heap, samp_heap, dsv_heap;
  {
    D3D12_DESCRIPTOR_HEAP_DESC hd{D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV, 256, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE};
    CHECK(device->CreateDescriptorHeap(&hd, IID_PPV_ARGS(&cbv_heap)));
    D3D12_DESCRIPTOR_HEAP_DESC shd{D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER, 16, D3D12_DESCRIPTOR_HEAP_FLAG_SHADER_VISIBLE};
    CHECK(device->CreateDescriptorHeap(&shd, IID_PPV_ARGS(&samp_heap)));
    D3D12_DESCRIPTOR_HEAP_DESC dhd{D3D12_DESCRIPTOR_HEAP_TYPE_DSV, 2};
    CHECK(device->CreateDescriptorHeap(&dhd, IID_PPV_ARGS(&dsv_heap)));
  }

  auto cbuf = buffer(device, D3D12_HEAP_TYPE_UPLOAD, 4096, D3D12_RESOURCE_STATE_GENERIC_READ);
  {
    float *f = nullptr;
    CHECK(cbuf->Map(0, nullptr, (void **)&f));
    for (int i = 0; i < 1024; ++i) f[i] = 1.0f;
    auto write_id = [&](int base_v4) {
      for (int r = 0; r < 4; ++r)
        for (int c = 0; c < 4; ++c)
          f[(base_v4 + r) * 4 + c] = (r == c) ? 1.0f : 0.0f;
    };
    write_id(0);
    for (int face = 0; face < 6; ++face) write_id(39 + face * 4);
    cbuf->Unmap(0, nullptr);
  }
  UINT inc = device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_CBV_SRV_UAV);
  auto cstart = cbv_heap->GetCPUDescriptorHandleForHeapStart();
  for (UINT i = 0; i < 14; ++i) {
    D3D12_CONSTANT_BUFFER_VIEW_DESC cv{cbuf->GetGPUVirtualAddress(), 4096};
    device->CreateConstantBufferView(&cv, {cstart.ptr + i * inc});
  }

  D3D12_HEAP_PROPERTIES def_heap{D3D12_HEAP_TYPE_DEFAULT};
  ComPtr<ID3D12Resource> cube_tex;
  {
    D3D12_RESOURCE_DESC td{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 64, 64, 6, 1,
                           DXGI_FORMAT_R16G16B16A16_FLOAT, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_NONE};
    CHECK(device->CreateCommittedResource(&def_heap, D3D12_HEAP_FLAG_NONE, &td, D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE, nullptr, IID_PPV_ARGS(&cube_tex)));
  }
  auto tbuf = buffer(device, D3D12_HEAP_TYPE_UPLOAD, 65536 * 16, D3D12_RESOURCE_STATE_GENERIC_READ);
  {
    float *tf = nullptr;
    CHECK(tbuf->Map(0, nullptr, (void **)&tf));
    for (int i = 0; i < 65536 * 4; i += 4) {
      int k = (i / 4) % 3;
      tf[i + 0] = fullscreen_tris ? (k == 2 ? 3.0f : -1.0f) : (k == 2 ? 0.05f : -0.05f);
      tf[i + 1] = fullscreen_tris ? (k == 1 ? 3.0f : -1.0f) : (k == 1 ? 0.05f : -0.05f);
      tf[i + 2] = 0.5f;
      tf[i + 3] = 1.0f;
    }
    tbuf->Unmap(0, nullptr);
  }
  for (UINT i = 0; i < 64; ++i) {
    D3D12_SHADER_RESOURCE_VIEW_DESC sv_cube{};
    sv_cube.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;
    sv_cube.Format = DXGI_FORMAT_R16G16B16A16_FLOAT;
    sv_cube.ViewDimension = D3D12_SRV_DIMENSION_TEXTURECUBE;
    sv_cube.TextureCube = {0, 1, 0.0f};
    device->CreateShaderResourceView(cube_tex.Get(), &sv_cube, {cstart.ptr + (16 + i) * inc});
    D3D12_SHADER_RESOURCE_VIEW_DESC sv_buf{};
    sv_buf.Shader4ComponentMapping = D3D12_DEFAULT_SHADER_4_COMPONENT_MAPPING;
    sv_buf.Format = DXGI_FORMAT_R32G32B32A32_FLOAT;
    sv_buf.ViewDimension = D3D12_SRV_DIMENSION_BUFFER;
    sv_buf.Buffer = {0, 65536, 0, D3D12_BUFFER_SRV_FLAG_NONE};
    device->CreateShaderResourceView(tbuf.Get(), &sv_buf, {cstart.ptr + (80 + i) * inc});
  }
  auto sstart = samp_heap->GetCPUDescriptorHandleForHeapStart();
  UINT sinc = device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_SAMPLER);
  for (UINT i = 0; i < 16; ++i) {
    D3D12_SAMPLER_DESC sd{D3D12_FILTER_MIN_MAG_MIP_LINEAR, D3D12_TEXTURE_ADDRESS_MODE_CLAMP,
                          D3D12_TEXTURE_ADDRESS_MODE_CLAMP, D3D12_TEXTURE_ADDRESS_MODE_CLAMP, 0, 1,
                          D3D12_COMPARISON_FUNC_ALWAYS, {}, 0, 1000};
    device->CreateSampler(&sd, {sstart.ptr + i * sinc});
  }

  UINT dinc = device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_DSV);
  D3D12_CPU_DESCRIPTOR_HANDLE dsv_h1 = dsv_heap->GetCPUDescriptorHandleForHeapStart();
  D3D12_CPU_DESCRIPTOR_HANDLE dsv_h2{dsv_h1.ptr + dinc};
  ComPtr<ID3D12Resource> ds1, ds2;
  {
    D3D12_RESOURCE_DESC dsd{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, tex_size, tex_size, 6, 1,
                            dsv_fmt, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN, D3D12_RESOURCE_FLAG_ALLOW_DEPTH_STENCIL};
    D3D12_CLEAR_VALUE dc{};
    dc.Format = dsv_fmt;
    dc.DepthStencil = {1.0f, 0};
    CHECK(device->CreateCommittedResource(&def_heap, D3D12_HEAP_FLAG_NONE, &dsd, D3D12_RESOURCE_STATE_DEPTH_WRITE, &dc, IID_PPV_ARGS(&ds1)));
    CHECK(device->CreateCommittedResource(&def_heap, D3D12_HEAP_FLAG_NONE, &dsd, D3D12_RESOURCE_STATE_DEPTH_WRITE, &dc, IID_PPV_ARGS(&ds2)));
    D3D12_DEPTH_STENCIL_VIEW_DESC dvd{};
    dvd.Format = dsv_fmt;
    dvd.ViewDimension = D3D12_DSV_DIMENSION_TEXTURE2DARRAY;
    dvd.Texture2DArray = {0, 0, 6};
    device->CreateDepthStencilView(ds1.Get(), &dvd, dsv_h1);
    device->CreateDepthStencilView(ds2.Get(), &dvd, dsv_h2);
  }

  auto vb = buffer(device, D3D12_HEAP_TYPE_UPLOAD, 65536ULL * 16, D3D12_RESOURCE_STATE_GENERIC_READ);
  {
    float *v = nullptr;
    CHECK(vb->Map(0, nullptr, (void **)&v));
    const float fcoords[3][2] = {{-1.0f, -1.0f}, {-1.0f, 3.0f}, {3.0f, -1.0f}};
    const float scoords[3][2] = {{-0.05f, -0.05f}, {-0.05f, 0.05f}, {0.05f, -0.05f}};
    for (UINT i = 0; i < 65536; ++i) {
      const float (*c)[2] = fullscreen_tris ? fcoords : scoords;
      v[i * 4 + 0] = c[i % 3][0];
      v[i * 4 + 1] = c[i % 3][1];
      v[i * 4 + 2] = 0.5f;
      v[i * 4 + 3] = 1.0f;
    }
    vb->Unmap(0, nullptr);
  }
  auto ib1 = buffer(device, D3D12_HEAP_TYPE_UPLOAD, 32, D3D12_RESOURCE_STATE_GENERIC_READ);
  {
    uint16_t *idx = nullptr;
    CHECK(ib1->Map(0, nullptr, (void **)&idx));
    for (UINT i = 0; i < 6; ++i) idx[i] = uint16_t(i);
    ib1->Unmap(0, nullptr);
  }
  auto ib2 = buffer(device, D3D12_HEAP_TYPE_UPLOAD, (UINT64)draw2_count * (use_r32_ib ? 4 : 2), D3D12_RESOURCE_STATE_GENERIC_READ);
  {
    void *idx = nullptr;
    CHECK(ib2->Map(0, nullptr, &idx));
    if (use_r32_ib) {
      auto *p32 = static_cast<uint32_t *>(idx);
      for (UINT i = 0; i < draw2_count; ++i) p32[i] = uint32_t(i % 65535);
    } else {
      auto *p16 = static_cast<uint16_t *>(idx);
      for (UINT i = 0; i < draw2_count; ++i) p16[i] = uint16_t(i % 65535);
    }
    ib2->Unmap(0, nullptr);
  }

  ComPtr<ID3D12CommandSignature> cmd_sig;
  ComPtr<ID3D12Resource> arg_buf;
  if (use_indirect) {
    D3D12_INDIRECT_ARGUMENT_DESC arg_desc{};
    arg_desc.Type = D3D12_INDIRECT_ARGUMENT_TYPE_DRAW_INDEXED;
    D3D12_COMMAND_SIGNATURE_DESC sig_desc{sizeof(D3D12_DRAW_INDEXED_ARGUMENTS), 1, &arg_desc};
    CHECK(device->CreateCommandSignature(&sig_desc, nullptr, IID_PPV_ARGS(&cmd_sig)));
    arg_buf = buffer(device, D3D12_HEAP_TYPE_UPLOAD, sizeof(D3D12_DRAW_INDEXED_ARGUMENTS), D3D12_RESOURCE_STATE_GENERIC_READ);
    D3D12_DRAW_INDEXED_ARGUMENTS *da = nullptr;
    CHECK(arg_buf->Map(0, nullptr, (void **)&da));
    *da = {draw2_count, 1, 0, 0, 0};
    arg_buf->Unmap(0, nullptr);
  }

  ComPtr<ID3D12CommandAllocator> alloc;
  ComPtr<ID3D12GraphicsCommandList> list;
  CHECK(device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&alloc)));
  CHECK(device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, alloc.Get(), nullptr, IID_PPV_ARGS(&list)));

  list->ClearDepthStencilView(dsv_h1, D3D12_CLEAR_FLAG_DEPTH, 1.0f, 0, 0, nullptr);
  list->ClearDepthStencilView(dsv_h2, D3D12_CLEAR_FLAG_DEPTH, 1.0f, 0, 0, nullptr);
  list->SetGraphicsRootSignature(grs.Get());
  ID3D12DescriptorHeap *heaps[] = {cbv_heap.Get(), samp_heap.Get()};
  list->SetDescriptorHeaps(2, heaps);
  auto cg = cbv_heap->GetGPUDescriptorHandleForHeapStart();
  list->SetGraphicsRootDescriptorTable(0, cg);
  list->SetGraphicsRootDescriptorTable(2, samp_heap->GetGPUDescriptorHandleForHeapStart());
  list->SetGraphicsRootDescriptorTable(3, {cg.ptr + 144 * inc});
  D3D12_VIEWPORT vp{0, 0, float(tex_size), float(tex_size), 0, 1};
  D3D12_RECT sc{0, 0, LONG(tex_size), LONG(tex_size)};
  list->RSSetViewports(1, &vp);
  list->RSSetScissorRects(1, &sc);
  D3D12_VERTEX_BUFFER_VIEW vbv{vb->GetGPUVirtualAddress(), 65536 * 16, 16};
  list->IASetVertexBuffers(0, 1, &vbv);
  list->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);

  list->OMSetRenderTargets(0, nullptr, FALSE, &dsv_h1);
  list->SetGraphicsRootDescriptorTable(1, {cg.ptr + 16 * inc});
  list->SetPipelineState(pso1.Get());
  D3D12_INDEX_BUFFER_VIEW ibv1{ib1->GetGPUVirtualAddress(), 12, DXGI_FORMAT_R16_UINT};
  list->IASetIndexBuffer(&ibv1);
  list->DrawIndexedInstanced(6, 1, 0, 0, 0);

  list->OMSetRenderTargets(0, nullptr, FALSE, &dsv_h2);
  list->SetGraphicsRootDescriptorTable(1, {cg.ptr + 80 * inc});
  list->SetPipelineState(pso2.Get());
  D3D12_INDEX_BUFFER_VIEW ibv2{ib2->GetGPUVirtualAddress(), draw2_count * (use_r32_ib ? 4u : 2u),
                                  use_r32_ib ? DXGI_FORMAT_R32_UINT : DXGI_FORMAT_R16_UINT};
  list->IASetIndexBuffer(&ibv2);
  if (use_indirect)
    list->ExecuteIndirect(cmd_sig.Get(), 1, arg_buf.Get(), 0, nullptr, 0);
  else
    list->DrawIndexedInstanced(draw2_count, 1, 0, 0, 0);

  HRESULT hr = submit(device, queue, list.Get());
  printf("  submit hr=0x%08lx\n", (unsigned long)hr);
  fflush(stdout);
  return SUCCEEDED(hr) ? 0 : 12;
}

static int run_draw_case(
    ID3D12Device *device, ID3D12CommandQueue *queue, ID3D12RootSignature *rs,
    const std::string &vs, const std::string &gs, const std::string &ps,
    UINT width, UINT height, UINT slices, UINT tri_count, bool with_depth,
    const char *label
) {
  printf("[case %s] slices=%u tris=%u depth=%d\n", label, slices, tri_count, with_depth ? 1 : 0);
  fflush(stdout);

  D3D12_GRAPHICS_PIPELINE_STATE_DESC desc{};
  desc.pRootSignature = rs;
  desc.VS = bytecode(vs);
  desc.GS = bytecode(gs);
  desc.PS = bytecode(ps);
  desc.BlendState.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
  desc.SampleMask = ~0u;
  desc.RasterizerState = {D3D12_FILL_MODE_SOLID, D3D12_CULL_MODE_NONE};
  desc.RasterizerState.DepthClipEnable = TRUE;
  desc.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
  desc.NumRenderTargets = 1;
  desc.RTVFormats[0] = DXGI_FORMAT_R8G8B8A8_UNORM;
  desc.SampleDesc = {1, 0};
  if (with_depth) {
    desc.DSVFormat = DXGI_FORMAT_D32_FLOAT;
    desc.DepthStencilState.DepthEnable = TRUE;
    desc.DepthStencilState.DepthWriteMask = D3D12_DEPTH_WRITE_MASK_ALL;
    desc.DepthStencilState.DepthFunc = D3D12_COMPARISON_FUNC_ALWAYS;
  }

  ComPtr<ID3D12PipelineState> pso;
  HRESULT hr = device->CreateGraphicsPipelineState(&desc, IID_PPV_ARGS(&pso));
  if (FAILED(hr)) {
    printf("  CreateGraphicsPipelineState FAILED: hr=0x%08lx\n", (unsigned long)hr);
    return 2;
  }

  D3D12_HEAP_PROPERTIES def_heap{D3D12_HEAP_TYPE_DEFAULT};
  D3D12_RESOURCE_DESC rt_desc{
      D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, width, height, (UINT16)slices, 1,
      DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN,
      D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET
  };
  ComPtr<ID3D12Resource> rt;
  CHECK(device->CreateCommittedResource(&def_heap, D3D12_HEAP_FLAG_NONE, &rt_desc, D3D12_RESOURCE_STATE_RENDER_TARGET, nullptr, IID_PPV_ARGS(&rt)));

  ComPtr<ID3D12Resource> ds;
  ComPtr<ID3D12DescriptorHeap> dsv_heap;
  D3D12_CPU_DESCRIPTOR_HANDLE dsv{};
  if (with_depth) {
    D3D12_RESOURCE_DESC ds_desc{
        D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, width, height, (UINT16)slices, 1,
        DXGI_FORMAT_D32_FLOAT, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN,
        D3D12_RESOURCE_FLAG_ALLOW_DEPTH_STENCIL
    };
    D3D12_CLEAR_VALUE ds_clear{};
    ds_clear.Format = DXGI_FORMAT_D32_FLOAT;
    ds_clear.DepthStencil = {1.0f, 0};
    CHECK(device->CreateCommittedResource(&def_heap, D3D12_HEAP_FLAG_NONE, &ds_desc, D3D12_RESOURCE_STATE_DEPTH_WRITE, &ds_clear, IID_PPV_ARGS(&ds)));
    D3D12_DESCRIPTOR_HEAP_DESC dsv_hdesc{D3D12_DESCRIPTOR_HEAP_TYPE_DSV, 1};
    CHECK(device->CreateDescriptorHeap(&dsv_hdesc, IID_PPV_ARGS(&dsv_heap)));
    dsv = dsv_heap->GetCPUDescriptorHandleForHeapStart();
    D3D12_DEPTH_STENCIL_VIEW_DESC dsv_desc{};
    dsv_desc.Format = DXGI_FORMAT_D32_FLOAT;
    dsv_desc.ViewDimension = D3D12_DSV_DIMENSION_TEXTURE2DARRAY;
    dsv_desc.Texture2DArray = {0, 0, slices};
    device->CreateDepthStencilView(ds.Get(), &dsv_desc, dsv);
  }

  ComPtr<ID3D12DescriptorHeap> rtv_heap;
  D3D12_DESCRIPTOR_HEAP_DESC rtv_hdesc{D3D12_DESCRIPTOR_HEAP_TYPE_RTV, 1};
  CHECK(device->CreateDescriptorHeap(&rtv_hdesc, IID_PPV_ARGS(&rtv_heap)));
  auto rtv = rtv_heap->GetCPUDescriptorHandleForHeapStart();
  D3D12_RENDER_TARGET_VIEW_DESC rtv_desc{};
  rtv_desc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
  if (slices > 1) {
    rtv_desc.ViewDimension = D3D12_RTV_DIMENSION_TEXTURE2DARRAY;
    rtv_desc.Texture2DArray = {0, 0, slices, 0};
  } else {
    rtv_desc.ViewDimension = D3D12_RTV_DIMENSION_TEXTURE2D;
    rtv_desc.Texture2D = {0, 0};
  }
  device->CreateRenderTargetView(rt.Get(), &rtv_desc, rtv);

  const UINT row_pitch = (width * 4 + D3D12_TEXTURE_DATA_PITCH_ALIGNMENT - 1) /
                         D3D12_TEXTURE_DATA_PITCH_ALIGNMENT * D3D12_TEXTURE_DATA_PITCH_ALIGNMENT;
  const UINT slice_bytes = row_pitch * height;
  auto readback = buffer(device, D3D12_HEAP_TYPE_READBACK, (UINT64)slice_bytes * slices, D3D12_RESOURCE_STATE_COPY_DEST);
  CHECK(forget(readback.Get()));

  ComPtr<ID3D12CommandAllocator> alloc;
  ComPtr<ID3D12GraphicsCommandList> list;
  CHECK(device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&alloc)));
  CHECK(device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, alloc.Get(), pso.Get(), IID_PPV_ARGS(&list)));

  const float clear_col[4] = {0, 0, 0, 0};
  list->ClearRenderTargetView(rtv, clear_col, 0, nullptr);
  if (with_depth)
    list->ClearDepthStencilView(dsv, D3D12_CLEAR_FLAG_DEPTH, 1.0f, 0, 0, nullptr);
  list->SetGraphicsRootSignature(rs);
  D3D12_VIEWPORT vp{0, 0, (float)width, (float)height, 0, 1};
  D3D12_RECT sc{0, 0, (LONG)width, (LONG)height};
  list->RSSetViewports(1, &vp);
  list->RSSetScissorRects(1, &sc);
  list->OMSetRenderTargets(1, &rtv, FALSE, with_depth ? &dsv : nullptr);
  list->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
  list->DrawInstanced(tri_count * 3, 1, 0, 0);

  transition(list.Get(), rt.Get(), D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_COPY_SOURCE);
  for (UINT s = 0; s < slices; ++s) {
    D3D12_TEXTURE_COPY_LOCATION dst{readback.Get(), D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT};
    dst.PlacedFootprint = {(UINT64)s * slice_bytes, {DXGI_FORMAT_R8G8B8A8_UNORM, width, height, 1, row_pitch}};
    D3D12_TEXTURE_COPY_LOCATION src{rt.Get(), D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX};
    src.SubresourceIndex = s;
    list->CopyTextureRegion(&dst, 0, 0, 0, &src, nullptr);
  }
  hr = submit(device, queue, list.Get());
  if (FAILED(hr)) {
    printf("  submit FAILED: hr=0x%08lx\n", (unsigned long)hr);
    return 3;
  }

  const uint8_t *px = nullptr;
  CHECK(readback->Map(0, nullptr, (void **)&px));
  bool all_ok = true;
  for (UINT s = 0; s < slices; ++s) {
    const uint8_t *p = px + (size_t)s * slice_bytes + (height / 2) * row_pitch + (width / 2) * 4;
    printf("  slice %u center RGBA=(%u,%u,%u,%u)\n", s, p[0], p[1], p[2], p[3]);
    if (p[3] == 0)
      all_ok = false;
  }
  readback->Unmap(0, nullptr);
  printf("  result=%s\n", all_ok ? "PASS" : "FAIL_BLANK");
  fflush(stdout);
  return all_ok ? 0 : 4;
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
  if (which == "s1" || which == "all") {
    auto vs = compiler.compile(hlsl_basic, "vs_main", "vs");
    auto gs = compiler.compile(hlsl_basic, "gs_1slice", "gs");
    auto ps = compiler.compile(hlsl_basic, "ps_1slice", "ps");
    rc |= run_draw_case(device.Get(), queue.Get(), rs.Get(), vs, gs, ps, 64, 64, 1, 1, false, "s1_tri_1slice");
  }
  if (which == "s2" || which == "all") {
    auto vs = compiler.compile(hlsl_basic, "vs_main", "vs");
    auto gs = compiler.compile(hlsl_basic, "gs_6slice", "gs");
    auto ps = compiler.compile(hlsl_basic, "ps_6slice", "ps");
    rc |= run_draw_case(device.Get(), queue.Get(), rs.Get(), vs, gs, ps, 64, 64, 6, 1, false, "s2_tri_6slice_min");
  }
  if (which == "s3" || which == "all") {
    auto vs = compiler.compile(hlsl_d1cea162, "vs_main", "vs");
    auto gs = compiler.compile(hlsl_d1cea162, "gs_main", "gs");
    auto ps = compiler.compile(hlsl_d1cea162, "ps_main", "ps");
    rc |= run_draw_case(device.Get(), queue.Get(), rs.Get(), vs, gs, ps, 128, 128, 6, 1, true, "s3_d1cea162_1tri");
    rc |= run_draw_case(device.Get(), queue.Get(), rs.Get(), vs, gs, ps, 128, 128, 6, 64, true, "s3_d1cea162_64tri");
  }
  if (which == "s4" || which == "all") {
    auto vs = compiler.compile(hlsl_5be4b31c, "vs_main", "vs");
    auto gs = compiler.compile(hlsl_5be4b31c, "gs_main", "gs");
    auto ps = compiler.compile(hlsl_5be4b31c, "ps_main", "ps");
    rc |= run_draw_case(device.Get(), queue.Get(), rs.Get(), vs, gs, ps, 128, 128, 6, 1, false, "s4_5be4b31c_1tri");
    rc |= run_draw_case(device.Get(), queue.Get(), rs.Get(), vs, gs, ps, 128, 128, 6, 64, false, "s4_5be4b31c_64tri");
    rc |= run_draw_case(device.Get(), queue.Get(), rs.Get(), vs, gs, ps, 128, 128, 6, 1024, false, "s4_5be4b31c_1024tri");
  }
  if (which == "s5" || which == "all") {
    struct Sweep { int max_verts; int extra_regs; int use_rtai; int slices; const char *name; };
    Sweep cases[] = {
        {18,  4, 0, 1, "s5_18v_4r_nortai"},
        {18,  4, 1, 6, "s5_18v_4r_rtai"},
        {120, 8, 0, 1, "s5_120v_8r_nortai_gt16k"},
        {120, 8, 1, 6, "s5_120v_8r_rtai_gt16k"},
        {252, 8, 0, 1, "s5_252v_8r_nortai_gt32k"},
        {252, 8, 1, 6, "s5_252v_8r_rtai_gt32k"},
    };
    for (auto &c : cases) {
      std::vector<std::string> defs = {
          "MAX_VERTS=" + std::to_string(c.max_verts),
          "EXTRA_REGS=" + std::to_string(c.extra_regs),
          "USE_RTAI=" + std::to_string(c.use_rtai),
          "SLICES=" + std::to_string(c.slices),
      };
      auto vs = compiler.compile(hlsl_sweep, "vs_main", "vs", defs);
      auto gs = compiler.compile(hlsl_sweep, "gs_main", "gs", defs);
      auto ps = compiler.compile(hlsl_sweep, "ps_main", "ps", defs);
      rc |= run_draw_case(device.Get(), queue.Get(), rs.Get(), vs, gs, ps, 64, 64, (UINT)c.slices, 1, false, c.name);
    }
  }
  if (!dump_dir.empty()) {
    const bool s6_all = (which == "s6");
    if (s6_all || which == "s6a") {
      rc |= run_dumped_s6(device.Get(), queue.Get(), dump_dir, true, false, false, 1, false, false, 1, "s6a_A1_1tri");
      rc |= run_dumped_s6(device.Get(), queue.Get(), dump_dir, true, false, false, 1024, true, false, 1, "s6a_A1_1024tri_idx");
    }
    if (s6_all || which == "s6b") {
      rc |= run_dumped_s6(device.Get(), queue.Get(), dump_dir, false, true, false, 1, false, false, 1, "s6b_A2_1tri");
      rc |= run_dumped_s6(device.Get(), queue.Get(), dump_dir, false, true, false, 1024, true, false, 1, "s6b_A2_1024tri_idx");
      rc |= run_dumped_s6(device.Get(), queue.Get(), dump_dir, false, true, false, 1024, true, true, 1, "s6b_A2_1024tri_strip");
    }
    if (s6_all || which == "s6c") {
      rc |= run_dumped_s6(device.Get(), queue.Get(), dump_dir, true, true, true, 64, true, false, 1, "s6c_A1_A2_same_encoder_64tri");
      rc |= run_dumped_s6(device.Get(), queue.Get(), dump_dir, true, true, true, 1024, true, false, 1, "s6c_A1_A2_same_encoder_1024tri");
    }
    if (s6_all || which == "s6d") {
      rc |= run_dumped_s6(device.Get(), queue.Get(), dump_dir, false, true, false, 16384, true, false, 1, "s6d_A2_16384tri");
      rc |= run_dumped_s6(device.Get(), queue.Get(), dump_dir, true, true, false, 256, true, false, 6, "s6d_multipass_6x");
    }
    if (s6_all || which == "s6e") {
      rc |= run_dumped_s6(device.Get(), queue.Get(), dump_dir, false, false, false, 1024, true, false, 4, "s6e_A3_nav_hang_1024tri", true);
    }
    if (s6_all || which == "s6f") {
      rc |= run_dumped_s6(device.Get(), queue.Get(), dump_dir, true, true, true, 65536, true, false, 1, "s6f_A1_A2_65536tri_inst4_indir", false, 4, true);
    }
    if (which == "s7" || which == "s7_exact") {
      rc |= run_casea_s7(device.Get(), queue.Get(), dump_dir, true, 207618, 1024, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D16_UNORM, false, "s7_exact_smalltri_a1a2_d16");
      rc |= run_casea_s7(device.Get(), queue.Get(), dump_dir, true, 207618, 1024, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D16_UNORM, true, "s7_exact_fulltri_a1a2_d16");
    }
    if (which == "s7_a2_only") {
      rc |= run_casea_s7(device.Get(), queue.Get(), dump_dir, false, 207618, 1024, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D16_UNORM, true, "s7_a2_only_fulltri_d16");
    }
    const bool s7_abl = (which == "s7_ablate");
    if (s7_abl || which == "s7_ab1") {
      rc |= run_casea_s7(device.Get(), queue.Get(), dump_dir, false, 207618, 1024, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D16_UNORM, false, "s7_ab1_a2_only_smalltri_d16");
    }
    if (s7_abl || which == "s7_ab2") {
      rc |= run_casea_s7(device.Get(), queue.Get(), dump_dir, false, 207618, 1024, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D16_UNORM, true, "s7_ab2_a2_only_fulltri_d16");
    }
    if (s7_abl || which == "s7_ab3") {
      rc |= run_casea_s7(device.Get(), queue.Get(), dump_dir, true, 207618, 1024, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D32_FLOAT, false, "s7_ab3_a1_a2_d32");
    }
    if (s7_abl || which == "s7_ab4") {
      rc |= run_casea_s7_diff_dsv(device.Get(), queue.Get(), dump_dir, 207618, 1024, DXGI_FORMAT_D16_UNORM, false, "s7_ab4_a1_diff_dsv_a2_fresh_d16");
    }
    if (s7_abl || which == "s7_ab5") {
      rc |= run_casea_s7(device.Get(), queue.Get(), dump_dir, true, 6, 1024, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D16_UNORM, false, "s7_ab5_a1_a2_count6_d16");
    }
    if (which == "s7_iso_small") {
      rc |= run_casea_s7(device.Get(), queue.Get(), dump_dir, false, 300, 1024, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D16_UNORM, true, "s7_iso_small_300_d16", false, false);
    }
    if (which == "s7_iso_rtv_d32") {
      rc |= run_casea_s7(device.Get(), queue.Get(), dump_dir, false, 207618, 1024, DXGI_FORMAT_R16G16B16A16_FLOAT, DXGI_FORMAT_D32_FLOAT, true, "s7_iso_rtv_d32", false, false);
    }
    if (which == "s7_iso_r32") {
      rc |= run_casea_s7(device.Get(), queue.Get(), dump_dir, false, 207618, 1024, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D16_UNORM, true, "s7_iso_r32_d16", true, false);
    }
    if (which == "s7_iso_indirect") {
      rc |= run_casea_s7(device.Get(), queue.Get(), dump_dir, false, 207618, 1024, DXGI_FORMAT_UNKNOWN, DXGI_FORMAT_D16_UNORM, true, "s7_iso_indirect_d16", false, true);
    }
  }
  return rc;
}
