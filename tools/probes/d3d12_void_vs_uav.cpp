// L2 regression probe for:
// 1. Positionless (void-returning) VS with non-zero DSVFormat/RTVFormats (`c0d733013f` spec fix).
// 2. Large ExecuteIndirect (MaxCommandCount = 200,000) with active PIPELINE_STATISTICS query.
// Usage: d3d12_void_vs_uav.exe <dxil|dxbc>
#include "d3d12_test.hpp"
#include <chrono>
#include <vector>

static const char hlsl[] = R"hlsl(
RWStructuredBuffer<uint> uav_out : register(u0);

void vs_void(uint vid : SV_VertexID) {
  uav_out[vid] = 0xCAFE0000u | vid;
}

float4 vs_tiny(uint vid : SV_VertexID) : SV_Position {
  float2 p[3] = { float2(-0.5, 0.5), float2(0.5, 0.5), float2(-0.5, -0.5) };
  return float4(p[vid % 3], 0.5, 1.0);
}

float4 ps_solid() : SV_Target {
  return float4(1.0, 0.5, 0.25, 1.0);
}
)hlsl";

static int
test_void_vs_uav(ID3D12Device *device, ID3D12CommandQueue *queue, Compiler &compiler) {
  step("Subtest 1: positionless (void) VS with UAV + DSVFormat != UNKNOWN");
  auto vs_void = compiler.compile(hlsl, "vs_void", "vs");
  if (!expect(!vs_void.empty(), "vs_void failed to compile"))
    return 1;

  D3D12_ROOT_PARAMETER param{};
  param.ParameterType = D3D12_ROOT_PARAMETER_TYPE_UAV;
  param.Descriptor = {0, 0};
  param.ShaderVisibility = D3D12_SHADER_VISIBILITY_VERTEX;
  D3D12_ROOT_SIGNATURE_DESC rs_desc{1, &param};
  auto rs = root_signature(device, rs_desc);
  if (!expect(bool(rs), "root signature failed"))
    return 1;

  D3D12_GRAPHICS_PIPELINE_STATE_DESC desc{rs.Get(), bytecode(vs_void), {}};
  desc.BlendState.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
  desc.SampleMask = ~0u;
  desc.RasterizerState = {D3D12_FILL_MODE_SOLID, D3D12_CULL_MODE_NONE};
  desc.DepthStencilState.DepthEnable = TRUE;
  desc.DepthStencilState.DepthWriteMask = D3D12_DEPTH_WRITE_MASK_ALL;
  desc.DepthStencilState.DepthFunc = D3D12_COMPARISON_FUNC_LESS;
  desc.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
  desc.NumRenderTargets = 1;
  desc.RTVFormats[0] = DXGI_FORMAT_R8G8B8A8_UNORM;
  desc.DSVFormat = DXGI_FORMAT_D32_FLOAT;
  desc.SampleDesc = {1, 0};

  ComPtr<ID3D12PipelineState> pso;
  HRESULT hr = device->CreateGraphicsPipelineState(&desc, IID_PPV_ARGS(&pso));
  if (!expect(hr == S_OK && pso, "CreateGraphicsPipelineState for void VS returned hr=%#lx", hr))
    return 1;

  D3D12_HEAP_PROPERTIES def_heap{D3D12_HEAP_TYPE_DEFAULT};
  D3D12_RESOURCE_DESC rt_desc{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 16, 16, 1, 1,
                              DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN,
                              D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET};
  D3D12_RESOURCE_DESC ds_desc{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 16, 16, 1, 1,
                              DXGI_FORMAT_D32_FLOAT, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN,
                              D3D12_RESOURCE_FLAG_ALLOW_DEPTH_STENCIL};
  ComPtr<ID3D12Resource> rt, ds;
  D3D12_CLEAR_VALUE rt_clear{.Format = DXGI_FORMAT_R8G8B8A8_UNORM, .Color = {0, 0, 0, 1}};
  D3D12_CLEAR_VALUE ds_clear{.Format = DXGI_FORMAT_D32_FLOAT, .DepthStencil = {1.0f, 0}};
  CHECK(device->CreateCommittedResource(&def_heap, D3D12_HEAP_FLAG_NONE, &rt_desc,
                                        D3D12_RESOURCE_STATE_RENDER_TARGET, &rt_clear, IID_PPV_ARGS(&rt)));
  CHECK(device->CreateCommittedResource(&def_heap, D3D12_HEAP_FLAG_NONE, &ds_desc,
                                        D3D12_RESOURCE_STATE_DEPTH_WRITE, &ds_clear, IID_PPV_ARGS(&ds)));

  D3D12_DESCRIPTOR_HEAP_DESC rtv_hd{D3D12_DESCRIPTOR_HEAP_TYPE_RTV, 1};
  D3D12_DESCRIPTOR_HEAP_DESC dsv_hd{D3D12_DESCRIPTOR_HEAP_TYPE_DSV, 1};
  ComPtr<ID3D12DescriptorHeap> rtvs, dsvs;
  CHECK(device->CreateDescriptorHeap(&rtv_hd, IID_PPV_ARGS(&rtvs)));
  CHECK(device->CreateDescriptorHeap(&dsv_hd, IID_PPV_ARGS(&dsvs)));
  auto rtv = rtvs->GetCPUDescriptorHandleForHeapStart();
  auto dsv = dsvs->GetCPUDescriptorHandleForHeapStart();
  device->CreateRenderTargetView(rt.Get(), nullptr, rtv);
  device->CreateDepthStencilView(ds.Get(), nullptr, dsv);

  constexpr UINT kCount = 6;
  auto uav = buffer(device, D3D12_HEAP_TYPE_DEFAULT, kCount * sizeof(UINT),
                    D3D12_RESOURCE_STATE_UNORDERED_ACCESS, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS);
  auto rb = buffer(device, D3D12_HEAP_TYPE_READBACK, kCount * sizeof(UINT), D3D12_RESOURCE_STATE_COPY_DEST);

  ComPtr<ID3D12CommandAllocator> alloc;
  ComPtr<ID3D12GraphicsCommandList> list;
  CHECK(device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&alloc)));
  CHECK(device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, alloc.Get(), pso.Get(), IID_PPV_ARGS(&list)));

  D3D12_VIEWPORT vp{0, 0, 16, 16, 0, 1};
  D3D12_RECT sc{0, 0, 16, 16};
  const float black[4]{0, 0, 0, 1};
  list->ClearRenderTargetView(rtv, black, 0, nullptr);
  list->ClearDepthStencilView(dsv, D3D12_CLEAR_FLAG_DEPTH, 1.0f, 0, 0, nullptr);
  list->OMSetRenderTargets(1, &rtv, FALSE, &dsv);
  list->RSSetViewports(1, &vp);
  list->RSSetScissorRects(1, &sc);
  list->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
  list->SetGraphicsRootSignature(rs.Get());
  list->SetGraphicsRootUnorderedAccessView(0, uav->GetGPUVirtualAddress());
  list->DrawInstanced(kCount, 1, 0, 0);
  transition(list.Get(), uav.Get(), D3D12_RESOURCE_STATE_UNORDERED_ACCESS, D3D12_RESOURCE_STATE_COPY_SOURCE);
  list->CopyBufferRegion(rb.Get(), 0, uav.Get(), 0, kCount * sizeof(UINT));
  CHECK(list->Close());
  CHECK(execute(device, queue, list.Get()));

  const UINT *got = nullptr;
  CHECK(rb->Map(0, nullptr, (void **)&got));
  for (UINT i = 0; i < kCount; i++) {
    UINT want = 0xCAFE0000u | i;
    expect(got[i] == want, "uav[%u] = %#x, want %#x", i, got[i], want);
  }
  rb->Unmap(0, nullptr);
  return verdict();
}

static int
test_large_indirect_stats(ID3D12Device *device, ID3D12CommandQueue *queue, Compiler &compiler) {
  step("Subtest 2: ExecuteIndirect(MaxCommandCount=200000) under PIPELINE_STATISTICS query");
  auto vs = compiler.compile(hlsl, "vs_tiny", "vs");
  auto ps = compiler.compile(hlsl, "ps_solid", "ps");
  if (!expect(!vs.empty() && !ps.empty(), "vs_tiny/ps_solid failed to compile"))
    return 1;

  auto rs = root_signature(device, {});
  D3D12_GRAPHICS_PIPELINE_STATE_DESC desc{rs.Get(), bytecode(vs), bytecode(ps)};
  desc.BlendState.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
  desc.SampleMask = ~0u;
  desc.RasterizerState = {D3D12_FILL_MODE_SOLID, D3D12_CULL_MODE_NONE};
  desc.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
  desc.NumRenderTargets = 1;
  desc.RTVFormats[0] = DXGI_FORMAT_R8G8B8A8_UNORM;
  desc.SampleDesc = {1, 0};

  ComPtr<ID3D12PipelineState> pso;
  CHECK(device->CreateGraphicsPipelineState(&desc, IID_PPV_ARGS(&pso)));

  D3D12_INDIRECT_ARGUMENT_DESC arg_desc{D3D12_INDIRECT_ARGUMENT_TYPE_DRAW};
  D3D12_COMMAND_SIGNATURE_DESC sig_desc{sizeof(D3D12_DRAW_ARGUMENTS), 1, &arg_desc};
  ComPtr<ID3D12CommandSignature> sig;
  CHECK(device->CreateCommandSignature(&sig_desc, nullptr, IID_PPV_ARGS(&sig)));

  constexpr UINT kCmdCount = 200000;
  constexpr UINT kActualCount = 1024;
  auto args_up = buffer(device, D3D12_HEAP_TYPE_UPLOAD, UINT64(kCmdCount) * sizeof(D3D12_DRAW_ARGUMENTS),
                        D3D12_RESOURCE_STATE_GENERIC_READ);
  auto args_gpu = buffer(device, D3D12_HEAP_TYPE_DEFAULT, UINT64(kCmdCount) * sizeof(D3D12_DRAW_ARGUMENTS),
                         D3D12_RESOURCE_STATE_COPY_DEST);
  auto count_buf = buffer(device, D3D12_HEAP_TYPE_UPLOAD, sizeof(UINT), D3D12_RESOURCE_STATE_GENERIC_READ);
  UINT *pcount = nullptr;
  CHECK(count_buf->Map(0, nullptr, (void **)&pcount));
  *pcount = kActualCount;
  count_buf->Unmap(0, nullptr);
  D3D12_DRAW_ARGUMENTS *pargs = nullptr;
  CHECK(args_up->Map(0, nullptr, (void **)&pargs));
  for (UINT i = 0; i < kCmdCount; i++)
    pargs[i] = {3, 1, 0, 0};
  args_up->Unmap(0, nullptr);

  D3D12_HEAP_PROPERTIES def_heap{D3D12_HEAP_TYPE_DEFAULT};
  D3D12_RESOURCE_DESC rt_desc{D3D12_RESOURCE_DIMENSION_TEXTURE2D, 0, 4, 4, 1, 1,
                              DXGI_FORMAT_R8G8B8A8_UNORM, {1, 0}, D3D12_TEXTURE_LAYOUT_UNKNOWN,
                              D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET};
  ComPtr<ID3D12Resource> rt;
  CHECK(device->CreateCommittedResource(&def_heap, D3D12_HEAP_FLAG_NONE, &rt_desc,
                                        D3D12_RESOURCE_STATE_RENDER_TARGET, nullptr, IID_PPV_ARGS(&rt)));
  D3D12_DESCRIPTOR_HEAP_DESC rtv_hd{D3D12_DESCRIPTOR_HEAP_TYPE_RTV, 1};
  ComPtr<ID3D12DescriptorHeap> rtvs;
  CHECK(device->CreateDescriptorHeap(&rtv_hd, IID_PPV_ARGS(&rtvs)));
  auto rtv = rtvs->GetCPUDescriptorHandleForHeapStart();
  device->CreateRenderTargetView(rt.Get(), nullptr, rtv);

  D3D12_QUERY_HEAP_DESC qdesc{D3D12_QUERY_HEAP_TYPE_PIPELINE_STATISTICS, 1};
  ComPtr<ID3D12QueryHeap> queries;
  CHECK(device->CreateQueryHeap(&qdesc, IID_PPV_ARGS(&queries)));
  auto stats_rb = buffer(device, D3D12_HEAP_TYPE_READBACK, sizeof(D3D12_QUERY_DATA_PIPELINE_STATISTICS),
                         D3D12_RESOURCE_STATE_COPY_DEST);

  ComPtr<ID3D12CommandAllocator> alloc;
  ComPtr<ID3D12GraphicsCommandList> list;
  CHECK(device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&alloc)));
  CHECK(device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, alloc.Get(), pso.Get(), IID_PPV_ARGS(&list)));

  list->CopyBufferRegion(args_gpu.Get(), 0, args_up.Get(), 0, UINT64(kCmdCount) * sizeof(D3D12_DRAW_ARGUMENTS));
  transition(list.Get(), args_gpu.Get(), D3D12_RESOURCE_STATE_COPY_DEST, D3D12_RESOURCE_STATE_INDIRECT_ARGUMENT);
  D3D12_VIEWPORT vp{0, 0, 4, 4, 0, 1};
  D3D12_RECT sc{0, 0, 4, 4};
  list->OMSetRenderTargets(1, &rtv, FALSE, nullptr);
  list->RSSetViewports(1, &vp);
  list->RSSetScissorRects(1, &sc);
  list->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
  list->SetGraphicsRootSignature(rs.Get());
  list->BeginQuery(queries.Get(), D3D12_QUERY_TYPE_PIPELINE_STATISTICS, 0);
  list->ExecuteIndirect(sig.Get(), kCmdCount, args_gpu.Get(), 0, count_buf.Get(), 0);
  list->EndQuery(queries.Get(), D3D12_QUERY_TYPE_PIPELINE_STATISTICS, 0);
  list->ResolveQueryData(queries.Get(), D3D12_QUERY_TYPE_PIPELINE_STATISTICS, 0, 1, stats_rb.Get(), 0);
  CHECK(list->Close());

  // Warm up once, then time the second replay.
  CHECK(execute(device, queue, list.Get()));
  CHECK(forget(stats_rb.Get()));
  auto t0 = std::chrono::steady_clock::now();
  CHECK(execute(device, queue, list.Get()));
  auto t1 = std::chrono::steady_clock::now();
  double ms = std::chrono::duration<double, std::milli>(t1 - t0).count();

  const D3D12_QUERY_DATA_PIPELINE_STATISTICS *got = nullptr;
  CHECK(stats_rb->Map(0, nullptr, (void **)&got));
  printf("large_indirect_stats (200k max, %u active): gpu_wall=%.2f ms, IA=%llu/%llu, VS=%llu, C=%llu/%llu, PS=%llu\n",
         kActualCount, ms, got->IAVertices, got->IAPrimitives, got->VSInvocations,
         got->CInvocations, got->CPrimitives, got->PSInvocations);
  expect(got->IAVertices == UINT64(kActualCount) * 3, "IAVertices=%llu, want %llu", got->IAVertices, UINT64(kActualCount) * 3);
  expect(got->IAPrimitives == kActualCount, "IAPrimitives=%llu, want %u", got->IAPrimitives, kActualCount);
  expect(got->VSInvocations == UINT64(kActualCount) * 3, "VSInvocations=%llu, want %llu", got->VSInvocations, UINT64(kActualCount) * 3);
  expect(got->CInvocations == kActualCount && got->CPrimitives == kActualCount,
         "Clip=%llu/%llu, want %u", got->CInvocations, got->CPrimitives, kActualCount);
  expect(got->PSInvocations >= kActualCount, "PSInvocations=%llu, want >= %u", got->PSInvocations, kActualCount);
  expect(ms < 200.0, "200k ExecuteIndirect + ResolveQueryData took %.2f ms (want < 200 ms)", ms);
  stats_rb->Unmap(0, nullptr);
  return verdict();
}

int
main(int argc, char **argv) {
  Compiler compiler;
  if (!front_end(argc, argv, compiler)) {
    printf("skipped: compiler not found\n");
    return 77;
  }
  ComPtr<ID3D12Device> device;
  CHECK(D3D12CreateDevice(nullptr, D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS(&device)));
  D3D12_COMMAND_QUEUE_DESC qdesc{D3D12_COMMAND_LIST_TYPE_DIRECT};
  ComPtr<ID3D12CommandQueue> queue;
  CHECK(device->CreateCommandQueue(&qdesc, IID_PPV_ARGS(&queue)));

  int r1 = test_void_vs_uav(device.Get(), queue.Get(), compiler);
  if (r1 != 0)
    return r1;
  return test_large_indirect_stats(device.Get(), queue.Get(), compiler);
}
