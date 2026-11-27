// SPDX-License-Identifier: LGPL-2.1-or-later
// Finite headless D3D12 microbenchmark for D3DMetal-x86 vs vkd3d+MoltenVK overhead comparison.
// Usage: d3d12_overhead_bench.exe [all | residency_passes | residency_heavy | draw_calls | pso_compile]

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d12.h>
#include <d3dcompiler.h>
#include <dxgi1_4.h>

#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

namespace {

template <typename T>
class ComPtr {
public:
  ComPtr() = default;
  ~ComPtr() { Reset(); }
  ComPtr(const ComPtr &) = delete;
  ComPtr &operator=(const ComPtr &) = delete;
  ComPtr(ComPtr &&o) noexcept : ptr_(o.ptr_) { o.ptr_ = nullptr; }
  ComPtr &operator=(ComPtr &&o) noexcept {
    if (this != &o) {
      Reset();
      ptr_ = o.ptr_;
      o.ptr_ = nullptr;
    }
    return *this;
  }
  T **ReleaseAndGetAddressOf() {
    Reset();
    return &ptr_;
  }
  void **GetVoidAddress() { return reinterpret_cast<void **>(ReleaseAndGetAddressOf()); }
  T *Get() const { return ptr_; }
  T *operator->() const { return ptr_; }
  explicit operator bool() const { return ptr_ != nullptr; }
  void Reset() {
    if (ptr_) {
      ptr_->Release();
      ptr_ = nullptr;
    }
  }

private:
  T *ptr_ = nullptr;
};

#define CHECK_HR(expr)                                                                         \
  do {                                                                                         \
    HRESULT _hr = (expr);                                                                      \
    if (FAILED(_hr)) {                                                                         \
      std::fprintf(stderr, "FATAL HRESULT 0x%08lx at line %d: %s\n",                           \
                   static_cast<unsigned long>(_hr), __LINE__, #expr);                          \
      return 1;                                                                                \
    }                                                                                          \
  } while (0)

struct DeviceCtx {
  ComPtr<IDXGIFactory4> factory;
  ComPtr<IDXGIAdapter1> adapter;
  ComPtr<ID3D12Device> device;
  ComPtr<ID3D12CommandQueue> queue;
  ComPtr<ID3D12Fence> fence;
  HANDLE fenceEvent = nullptr;
  UINT64 fenceVal = 0;

  ~DeviceCtx() {
    if (fenceEvent)
      CloseHandle(fenceEvent);
  }

  int Init() {
    CHECK_HR(CreateDXGIFactory1(IID_PPV_ARGS(factory.ReleaseAndGetAddressOf())));
    CHECK_HR(factory->EnumAdapters1(0, adapter.ReleaseAndGetAddressOf()));
    DXGI_ADAPTER_DESC1 desc{};
    adapter->GetDesc1(&desc);
    char nameUtf8[256]{};
    WideCharToMultiByte(CP_UTF8, 0, desc.Description, -1, nameUtf8, sizeof(nameUtf8), nullptr, nullptr);
    std::printf("ADAPTER \"%s\" vendor=0x%04x device=0x%04x dedicated_vram_mb=%llu\n",
                nameUtf8, desc.VendorId, desc.DeviceId,
                static_cast<unsigned long long>(desc.DedicatedVideoMemory / (1024ULL * 1024ULL)));

    CHECK_HR(D3D12CreateDevice(adapter.Get(), D3D_FEATURE_LEVEL_11_0,
                               IID_PPV_ARGS(device.ReleaseAndGetAddressOf())));
    D3D12_COMMAND_QUEUE_DESC qd{};
    qd.Type = D3D12_COMMAND_LIST_TYPE_DIRECT;
    CHECK_HR(device->CreateCommandQueue(&qd, IID_PPV_ARGS(queue.ReleaseAndGetAddressOf())));
    CHECK_HR(device->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(fence.ReleaseAndGetAddressOf())));
    fenceEvent = CreateEventA(nullptr, FALSE, FALSE, nullptr);
    if (!fenceEvent)
      return 1;
    return 0;
  }

  HRESULT SignalAndWait() {
    UINT64 target = ++fenceVal;
    HRESULT hr = queue->Signal(fence.Get(), target);
    if (FAILED(hr))
      return hr;
    if (fence->GetCompletedValue() < target) {
      hr = fence->SetEventOnCompletion(target, fenceEvent);
      if (FAILED(hr))
        return hr;
      WaitForSingleObject(fenceEvent, 30000);
    }
    return S_OK;
  }
};

double MsSince(std::chrono::steady_clock::time_point t0) {
  auto dt = std::chrono::steady_clock::now() - t0;
  return std::chrono::duration<double, std::milli>(dt).count();
}

int CompileHLSL(const char *src, const char *entry, const char *target,
                const D3D_SHADER_MACRO *macros, ComPtr<ID3DBlob> &out) {
  ComPtr<ID3DBlob> err;
  HRESULT hr = D3DCompile(src, std::strlen(src), "bench.hlsl", macros, nullptr, entry, target,
                          D3DCOMPILE_OPTIMIZATION_LEVEL3, 0,
                          out.ReleaseAndGetAddressOf(), err.ReleaseAndGetAddressOf());
  if (FAILED(hr)) {
    std::fprintf(stderr, "D3DCompile(%s,%s) failed: %s\n", entry, target,
                 err ? static_cast<const char *>(err->GetBufferPointer()) : "unknown");
    return 1;
  }
  return 0;
}

D3D12_HEAP_PROPERTIES HeapProps(D3D12_HEAP_TYPE type) {
  D3D12_HEAP_PROPERTIES p{};
  p.Type = type;
  return p;
}

D3D12_RESOURCE_DESC BufferDesc(UINT64 size, D3D12_RESOURCE_FLAGS flags = D3D12_RESOURCE_FLAG_NONE) {
  D3D12_RESOURCE_DESC d{};
  d.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER;
  d.Width = size;
  d.Height = 1;
  d.DepthOrArraySize = 1;
  d.MipLevels = 1;
  d.Format = DXGI_FORMAT_UNKNOWN;
  d.SampleDesc.Count = 1;
  d.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
  d.Flags = flags;
  return d;
}

D3D12_RESOURCE_DESC Tex2DDesc(UINT w, UINT h, D3D12_RESOURCE_FLAGS flags) {
  D3D12_RESOURCE_DESC d{};
  d.Dimension = D3D12_RESOURCE_DIMENSION_TEXTURE2D;
  d.Width = w;
  d.Height = h;
  d.DepthOrArraySize = 1;
  d.MipLevels = 1;
  d.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
  d.SampleDesc.Count = 1;
  d.Layout = D3D12_TEXTURE_LAYOUT_UNKNOWN;
  d.Flags = flags;
  return d;
}

static const char kBenchHLSL[] = R"hlsl(
cbuffer Push : register(b0) { uint val; uint pad0; uint pad1; uint pad2; };
RWByteAddressBuffer OutBuf : register(u0);

float4 VSMain(uint vid : SV_VertexID) : SV_Position {
  float2 p = float2((vid << 1) & 2, vid & 2);
  return float4(p * float2(2.0, -2.0) + float2(-1.0, 1.0), 0.5, 1.0);
}

float4 VSDraw(uint vid : SV_VertexID) : SV_Position {
  float x = (vid == 1) ? 0.5 : -0.5;
  float y = (vid == 2) ? 0.5 : -0.5;
  return float4(x + 0.0001 * (val & 15), y, 0.5, 1.0);
}

float4 PSMain() : SV_Target {
  float c = float((val & 255)) / 255.0;
#ifdef VARIANT
  c = c * 0.5 + float(VARIANT) * 0.03;
#endif
  return float4(c, 0.25, 0.75, 1.0);
}

[numthreads(1, 1, 1)]
void CSMain(uint3 dtid : SV_DispatchThreadID) {
  OutBuf.Store(0, val + dtid.x);
}
)hlsl";

int RunResidencyPasses(DeviceCtx &ctx, int numCommittedBuffers, const char *label) {
  ComPtr<ID3DBlob> vs, ps, cs;
  if (CompileHLSL(kBenchHLSL, "VSMain", "vs_5_0", nullptr, vs) ||
      CompileHLSL(kBenchHLSL, "PSMain", "ps_5_0", nullptr, ps) ||
      CompileHLSL(kBenchHLSL, "CSMain", "cs_5_0", nullptr, cs))
    return 1;

  // Root sig: slot 0 = 4 32-bit constants (b0), slot 1 = root UAV (u0)
  D3D12_ROOT_PARAMETER params[2]{};
  params[0].ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS;
  params[0].Constants.ShaderRegister = 0;
  params[0].Constants.Num32BitValues = 4;
  params[0].ShaderVisibility = D3D12_SHADER_VISIBILITY_ALL;
  params[1].ParameterType = D3D12_ROOT_PARAMETER_TYPE_UAV;
  params[1].Descriptor.ShaderRegister = 0;
  params[1].ShaderVisibility = D3D12_SHADER_VISIBILITY_ALL;

  D3D12_ROOT_SIGNATURE_DESC rsDesc{};
  rsDesc.NumParameters = 2;
  rsDesc.pParameters = params;
  ComPtr<ID3DBlob> rsBlob, rsErr;
  CHECK_HR(D3D12SerializeRootSignature(&rsDesc, D3D_ROOT_SIGNATURE_VERSION_1,
                                       rsBlob.ReleaseAndGetAddressOf(), rsErr.ReleaseAndGetAddressOf()));
  ComPtr<ID3D12RootSignature> rs;
  CHECK_HR(ctx.device->CreateRootSignature(0, rsBlob->GetBufferPointer(), rsBlob->GetBufferSize(),
                                           IID_PPV_ARGS(rs.ReleaseAndGetAddressOf())));

  D3D12_GRAPHICS_PIPELINE_STATE_DESC gpso{};
  gpso.pRootSignature = rs.Get();
  gpso.VS = {vs->GetBufferPointer(), vs->GetBufferSize()};
  gpso.PS = {ps->GetBufferPointer(), ps->GetBufferSize()};
  gpso.BlendState.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
  gpso.SampleMask = UINT_MAX;
  gpso.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID;
  gpso.RasterizerState.CullMode = D3D12_CULL_MODE_NONE;
  gpso.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
  gpso.NumRenderTargets = 1;
  gpso.RTVFormats[0] = DXGI_FORMAT_R8G8B8A8_UNORM;
  gpso.SampleDesc.Count = 1;
  ComPtr<ID3D12PipelineState> gfxPso;
  CHECK_HR(ctx.device->CreateGraphicsPipelineState(&gpso, IID_PPV_ARGS(gfxPso.ReleaseAndGetAddressOf())));

  D3D12_COMPUTE_PIPELINE_STATE_DESC cpso{};
  cpso.pRootSignature = rs.Get();
  cpso.CS = {cs->GetBufferPointer(), cs->GetBufferSize()};
  ComPtr<ID3D12PipelineState> cmpPso;
  CHECK_HR(ctx.device->CreateComputePipelineState(&cpso, IID_PPV_ARGS(cmpPso.ReleaseAndGetAddressOf())));

  // Populate heaps + committed buffers/textures so fallback residency snapshot has realistic working set.
  std::vector<ComPtr<ID3D12Heap>> heaps(4);
  std::vector<ComPtr<ID3D12Resource>> resources;
  auto defHeap = HeapProps(D3D12_HEAP_TYPE_DEFAULT);
  for (int h = 0; h < 4; ++h) {
    D3D12_HEAP_DESC hd{};
    hd.SizeInBytes = 256 * 1024;
    hd.Properties = defHeap;
    hd.Alignment = D3D12_DEFAULT_RESOURCE_PLACEMENT_ALIGNMENT;
    hd.Flags = D3D12_HEAP_FLAG_ALLOW_ONLY_BUFFERS;
    CHECK_HR(ctx.device->CreateHeap(&hd, IID_PPV_ARGS(heaps[h].ReleaseAndGetAddressOf())));
    for (int j = 0; j < 4; ++j) {
      ComPtr<ID3D12Resource> r;
      auto bd = BufferDesc(64 * 1024, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS);
      CHECK_HR(ctx.device->CreatePlacedResource(heaps[h].Get(), static_cast<UINT64>(j) * 64 * 1024,
                                                &bd, D3D12_RESOURCE_STATE_UNORDERED_ACCESS, nullptr,
                                                IID_PPV_ARGS(r.ReleaseAndGetAddressOf())));
      resources.push_back(std::move(r));
    }
  }
  for (int i = 0; i < numCommittedBuffers; ++i) {
    ComPtr<ID3D12Resource> r;
    auto bd = BufferDesc(64 * 1024, D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS);
    CHECK_HR(ctx.device->CreateCommittedResource(&defHeap, D3D12_HEAP_FLAG_NONE, &bd,
                                                 D3D12_RESOURCE_STATE_UNORDERED_ACCESS, nullptr,
                                                 IID_PPV_ARGS(r.ReleaseAndGetAddressOf())));
    resources.push_back(std::move(r));
  }

  ComPtr<ID3D12DescriptorHeap> rtvHeap;
  D3D12_DESCRIPTOR_HEAP_DESC rhd{};
  rhd.Type = D3D12_DESCRIPTOR_HEAP_TYPE_RTV;
  rhd.NumDescriptors = 8;
  CHECK_HR(ctx.device->CreateDescriptorHeap(&rhd, IID_PPV_ARGS(rtvHeap.ReleaseAndGetAddressOf())));
  UINT rtvStep = ctx.device->GetDescriptorHandleIncrementSize(D3D12_DESCRIPTOR_HEAP_TYPE_RTV);
  D3D12_CPU_DESCRIPTOR_HANDLE rtvBase = rtvHeap->GetCPUDescriptorHandleForHeapStart();

  std::vector<ComPtr<ID3D12Resource>> rts(8);
  for (UINT i = 0; i < 8; ++i) {
    auto td = Tex2DDesc(64, 64, D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET);
    CHECK_HR(ctx.device->CreateCommittedResource(&defHeap, D3D12_HEAP_FLAG_NONE, &td,
                                                 D3D12_RESOURCE_STATE_RENDER_TARGET, nullptr,
                                                 IID_PPV_ARGS(rts[i].ReleaseAndGetAddressOf())));
    D3D12_CPU_DESCRIPTOR_HANDLE h = rtvBase;
    h.ptr += static_cast<SIZE_T>(i) * rtvStep;
    ctx.device->CreateRenderTargetView(rts[i].Get(), nullptr, h);
  }

  constexpr int kInFlight = 4;
  ComPtr<ID3D12CommandAllocator> allocs[kInFlight];
  for (int i = 0; i < kInFlight; ++i)
    CHECK_HR(ctx.device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT,
                                                IID_PPV_ARGS(allocs[i].ReleaseAndGetAddressOf())));
  ComPtr<ID3D12GraphicsCommandList> cmd;
  CHECK_HR(ctx.device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, allocs[0].Get(),
                                         gfxPso.Get(), IID_PPV_ARGS(cmd.ReleaseAndGetAddressOf())));
  CHECK_HR(cmd->Close());

  auto recordFrame = [&](int frameIdx, double &recMs, double &subMs) -> int {
    int slot = frameIdx % kInFlight;
    auto tRec0 = std::chrono::steady_clock::now();
    CHECK_HR(allocs[slot]->Reset());
    CHECK_HR(cmd->Reset(allocs[slot].Get(), gfxPso.Get()));

    D3D12_VIEWPORT vp{0, 0, 64, 64, 0, 1};
    D3D12_RECT sc{0, 0, 64, 64};
    cmd->SetGraphicsRootSignature(rs.Get());
    cmd->SetComputeRootSignature(rs.Get());
    cmd->RSSetViewports(1, &vp);
    cmd->RSSetScissorRects(1, &sc);
    cmd->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);

    // 16 render + 16 compute passes = 32 distinct Metal encoders per frame.
    for (int p = 0; p < 16; ++p) {
      D3D12_CPU_DESCRIPTOR_HANDLE rtv = rtvBase;
      rtv.ptr += static_cast<SIZE_T>(p % 8) * rtvStep;
      cmd->SetPipelineState(gfxPso.Get());
      cmd->OMSetRenderTargets(1, &rtv, FALSE, nullptr);
      UINT cvals[4]{static_cast<UINT>(frameIdx + p), 0, 0, 0};
      cmd->SetGraphicsRoot32BitConstants(0, 4, cvals, 0);
      cmd->DrawInstanced(3, 1, 0, 0);

      cmd->SetPipelineState(cmpPso.Get());
      cmd->SetComputeRoot32BitConstants(0, 4, cvals, 0);
      cmd->SetComputeRootUnorderedAccessView(1, resources[p % resources.size()]->GetGPUVirtualAddress());
      cmd->Dispatch(1, 1, 1);

      D3D12_RESOURCE_BARRIER b{};
      b.Type = D3D12_RESOURCE_BARRIER_TYPE_UAV;
      b.UAV.pResource = resources[p % resources.size()].Get();
      cmd->ResourceBarrier(1, &b);
    }

    CHECK_HR(cmd->Close());
    recMs += MsSince(tRec0);

    auto tSub0 = std::chrono::steady_clock::now();
    ID3D12CommandList *lists[] = {cmd.Get()};
    ctx.queue->ExecuteCommandLists(1, lists);
    subMs += MsSince(tSub0);
    return 0;
  };

  // Warmup
  double dummyRec = 0, dummySub = 0;
  for (int i = 0; i < 4; ++i) {
    if (recordFrame(i, dummyRec, dummySub) != 0)
      return 1;
    CHECK_HR(ctx.SignalAndWait());
  }

  constexpr int kFrames = 80;
  constexpr int kPassesPerFrame = 32;
  double recMs = 0, subMs = 0;
  auto t0 = std::chrono::steady_clock::now();
  for (int i = 0; i < kFrames; ++i) {
    if (recordFrame(i, recMs, subMs) != 0)
      return 1;
    if ((i % kInFlight) == kInFlight - 1)
      CHECK_HR(ctx.SignalAndWait());
  }
  CHECK_HR(ctx.SignalAndWait());
  double wallMs = MsSince(t0);
  std::printf("BENCH %s frames=%d encoders=%d wall_ms=%.3f ms_per_frame=%.3f record_ms=%.3f submit_ms=%.3f\n",
              label, kFrames, kFrames * kPassesPerFrame, wallMs, wallMs / kFrames, recMs, subMs);
  return 0;
}

int RunDrawCalls(DeviceCtx &ctx) {
  ComPtr<ID3DBlob> vs, ps;
  if (CompileHLSL(kBenchHLSL, "VSDraw", "vs_5_0", nullptr, vs) ||
      CompileHLSL(kBenchHLSL, "PSMain", "ps_5_0", nullptr, ps))
    return 1;

  D3D12_ROOT_PARAMETER param{};
  param.ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS;
  param.Constants.ShaderRegister = 0;
  param.Constants.Num32BitValues = 4;
  param.ShaderVisibility = D3D12_SHADER_VISIBILITY_ALL;

  D3D12_ROOT_SIGNATURE_DESC rsDesc{};
  rsDesc.NumParameters = 1;
  rsDesc.pParameters = &param;
  ComPtr<ID3DBlob> rsBlob, rsErr;
  CHECK_HR(D3D12SerializeRootSignature(&rsDesc, D3D_ROOT_SIGNATURE_VERSION_1,
                                       rsBlob.ReleaseAndGetAddressOf(), rsErr.ReleaseAndGetAddressOf()));
  ComPtr<ID3D12RootSignature> rs;
  CHECK_HR(ctx.device->CreateRootSignature(0, rsBlob->GetBufferPointer(), rsBlob->GetBufferSize(),
                                           IID_PPV_ARGS(rs.ReleaseAndGetAddressOf())));

  D3D12_GRAPHICS_PIPELINE_STATE_DESC gpso{};
  gpso.pRootSignature = rs.Get();
  gpso.VS = {vs->GetBufferPointer(), vs->GetBufferSize()};
  gpso.PS = {ps->GetBufferPointer(), ps->GetBufferSize()};
  gpso.BlendState.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
  gpso.SampleMask = UINT_MAX;
  gpso.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID;
  gpso.RasterizerState.CullMode = D3D12_CULL_MODE_NONE;
  gpso.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
  gpso.NumRenderTargets = 1;
  gpso.RTVFormats[0] = DXGI_FORMAT_R8G8B8A8_UNORM;
  gpso.SampleDesc.Count = 1;
  ComPtr<ID3D12PipelineState> pso;
  CHECK_HR(ctx.device->CreateGraphicsPipelineState(&gpso, IID_PPV_ARGS(pso.ReleaseAndGetAddressOf())));

  auto upHeap = HeapProps(D3D12_HEAP_TYPE_UPLOAD);
  auto defHeap = HeapProps(D3D12_HEAP_TYPE_DEFAULT);
  ComPtr<ID3D12Resource> ib;
  auto ibDesc = BufferDesc(64);
  CHECK_HR(ctx.device->CreateCommittedResource(&upHeap, D3D12_HEAP_FLAG_NONE, &ibDesc,
                                               D3D12_RESOURCE_STATE_GENERIC_READ, nullptr,
                                               IID_PPV_ARGS(ib.ReleaseAndGetAddressOf())));
  uint16_t *idxPtr = nullptr;
  CHECK_HR(ib->Map(0, nullptr, reinterpret_cast<void **>(&idxPtr)));
  idxPtr[0] = 0;
  idxPtr[1] = 1;
  idxPtr[2] = 2;
  ib->Unmap(0, nullptr);
  D3D12_INDEX_BUFFER_VIEW ibv{ib->GetGPUVirtualAddress(), 6, DXGI_FORMAT_R16_UINT};

  ComPtr<ID3D12DescriptorHeap> rtvHeap;
  D3D12_DESCRIPTOR_HEAP_DESC rhd{};
  rhd.Type = D3D12_DESCRIPTOR_HEAP_TYPE_RTV;
  rhd.NumDescriptors = 1;
  CHECK_HR(ctx.device->CreateDescriptorHeap(&rhd, IID_PPV_ARGS(rtvHeap.ReleaseAndGetAddressOf())));
  ComPtr<ID3D12Resource> rt;
  auto rtDesc = Tex2DDesc(128, 128, D3D12_RESOURCE_FLAG_ALLOW_RENDER_TARGET);
  CHECK_HR(ctx.device->CreateCommittedResource(&defHeap, D3D12_HEAP_FLAG_NONE, &rtDesc,
                                               D3D12_RESOURCE_STATE_RENDER_TARGET, nullptr,
                                               IID_PPV_ARGS(rt.ReleaseAndGetAddressOf())));
  D3D12_CPU_DESCRIPTOR_HANDLE rtv = rtvHeap->GetCPUDescriptorHandleForHeapStart();
  ctx.device->CreateRenderTargetView(rt.Get(), nullptr, rtv);

  constexpr int kInFlight = 4;
  ComPtr<ID3D12CommandAllocator> allocs[kInFlight];
  for (int i = 0; i < kInFlight; ++i)
    CHECK_HR(ctx.device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT,
                                                IID_PPV_ARGS(allocs[i].ReleaseAndGetAddressOf())));
  ComPtr<ID3D12GraphicsCommandList> cmd;
  CHECK_HR(ctx.device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, allocs[0].Get(),
                                         pso.Get(), IID_PPV_ARGS(cmd.ReleaseAndGetAddressOf())));
  CHECK_HR(cmd->Close());

  constexpr int kDrawsPerFrame = 1500;
  auto runFrame = [&](int frameIdx) -> int {
    int slot = frameIdx % kInFlight;
    CHECK_HR(allocs[slot]->Reset());
    CHECK_HR(cmd->Reset(allocs[slot].Get(), pso.Get()));
    D3D12_VIEWPORT vp{0, 0, 128, 128, 0, 1};
    D3D12_RECT sc{0, 0, 128, 128};
    cmd->SetGraphicsRootSignature(rs.Get());
    cmd->RSSetViewports(1, &vp);
    cmd->RSSetScissorRects(1, &sc);
    cmd->OMSetRenderTargets(1, &rtv, FALSE, nullptr);
    cmd->IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    cmd->IASetIndexBuffer(&ibv);
    for (int d = 0; d < kDrawsPerFrame; ++d) {
      UINT cvals[4]{static_cast<UINT>((frameIdx * 13 + d) & 255), 0, 0, 0};
      cmd->SetGraphicsRoot32BitConstants(0, 4, cvals, 0);
      cmd->DrawIndexedInstanced(3, 1, 0, 0, 0);
    }
    CHECK_HR(cmd->Close());
    ID3D12CommandList *lists[] = {cmd.Get()};
    ctx.queue->ExecuteCommandLists(1, lists);
    return 0;
  };

  for (int i = 0; i < 5; ++i) {
    if (runFrame(i) != 0)
      return 1;
    CHECK_HR(ctx.SignalAndWait());
  }

  constexpr int kFrames = 80;
  auto t0 = std::chrono::steady_clock::now();
  for (int i = 0; i < kFrames; ++i) {
    if (runFrame(i) != 0)
      return 1;
    if ((i % kInFlight) == kInFlight - 1)
      CHECK_HR(ctx.SignalAndWait());
  }
  CHECK_HR(ctx.SignalAndWait());
  double wallMs = MsSince(t0);
  double totalDraws = static_cast<double>(kFrames) * kDrawsPerFrame;
  std::printf("BENCH draw_calls frames=%d draws=%d wall_ms=%.3f ms_per_frame=%.3f draws_per_sec=%.1f\n",
              kFrames, kFrames * kDrawsPerFrame, wallMs, wallMs / kFrames, totalDraws / (wallMs / 1000.0));
  return 0;
}

int RunPsoCompile(DeviceCtx &ctx) {
  ComPtr<ID3DBlob> vs;
  if (CompileHLSL(kBenchHLSL, "VSMain", "vs_5_0", nullptr, vs))
    return 1;

  constexpr int kCount = 16;
  std::vector<ComPtr<ID3DBlob>> psList(kCount);
  for (int i = 0; i < kCount; ++i) {
    std::string defVal = std::to_string(i);
    D3D_SHADER_MACRO macros[] = {{"VARIANT", defVal.c_str()}, {nullptr, nullptr}};
    if (CompileHLSL(kBenchHLSL, "PSMain", "ps_5_0", macros, psList[i]))
      return 1;
  }

  D3D12_ROOT_PARAMETER param{};
  param.ParameterType = D3D12_ROOT_PARAMETER_TYPE_32BIT_CONSTANTS;
  param.Constants.ShaderRegister = 0;
  param.Constants.Num32BitValues = 4;
  param.ShaderVisibility = D3D12_SHADER_VISIBILITY_ALL;

  D3D12_ROOT_SIGNATURE_DESC rsDesc{};
  rsDesc.NumParameters = 1;
  rsDesc.pParameters = &param;
  ComPtr<ID3DBlob> rsBlob, rsErr;
  CHECK_HR(D3D12SerializeRootSignature(&rsDesc, D3D_ROOT_SIGNATURE_VERSION_1,
                                       rsBlob.ReleaseAndGetAddressOf(), rsErr.ReleaseAndGetAddressOf()));
  ComPtr<ID3D12RootSignature> rs;
  CHECK_HR(ctx.device->CreateRootSignature(0, rsBlob->GetBufferPointer(), rsBlob->GetBufferSize(),
                                           IID_PPV_ARGS(rs.ReleaseAndGetAddressOf())));

  std::vector<ComPtr<ID3D12PipelineState>> psos(kCount);
  auto t0 = std::chrono::steady_clock::now();
  for (int i = 0; i < kCount; ++i) {
    D3D12_GRAPHICS_PIPELINE_STATE_DESC gpso{};
    gpso.pRootSignature = rs.Get();
    gpso.VS = {vs->GetBufferPointer(), vs->GetBufferSize()};
    gpso.PS = {psList[i]->GetBufferPointer(), psList[i]->GetBufferSize()};
    gpso.BlendState.RenderTarget[0].BlendEnable = (i & 1) ? TRUE : FALSE;
    gpso.BlendState.RenderTarget[0].SrcBlend = D3D12_BLEND_SRC_ALPHA;
    gpso.BlendState.RenderTarget[0].DestBlend = D3D12_BLEND_INV_SRC_ALPHA;
    gpso.BlendState.RenderTarget[0].BlendOp = D3D12_BLEND_OP_ADD;
    gpso.BlendState.RenderTarget[0].SrcBlendAlpha = D3D12_BLEND_ONE;
    gpso.BlendState.RenderTarget[0].DestBlendAlpha = D3D12_BLEND_ZERO;
    gpso.BlendState.RenderTarget[0].BlendOpAlpha = D3D12_BLEND_OP_ADD;
    gpso.BlendState.RenderTarget[0].RenderTargetWriteMask = D3D12_COLOR_WRITE_ENABLE_ALL;
    gpso.SampleMask = UINT_MAX;
    gpso.RasterizerState.FillMode = D3D12_FILL_MODE_SOLID;
    gpso.RasterizerState.CullMode = (i & 2) ? D3D12_CULL_MODE_BACK : D3D12_CULL_MODE_NONE;
    gpso.PrimitiveTopologyType = D3D12_PRIMITIVE_TOPOLOGY_TYPE_TRIANGLE;
    gpso.NumRenderTargets = 1;
    gpso.RTVFormats[0] = (i & 4) ? DXGI_FORMAT_B8G8R8A8_UNORM : DXGI_FORMAT_R8G8B8A8_UNORM;
    gpso.SampleDesc.Count = 1;
    CHECK_HR(ctx.device->CreateGraphicsPipelineState(&gpso, IID_PPV_ARGS(psos[i].ReleaseAndGetAddressOf())));
  }
  double totalMs = MsSince(t0);
  std::printf("BENCH pso_compile psos=%d total_ms=%.3f ms_per_pso=%.3f\n",
              kCount, totalMs, totalMs / kCount);
  return 0;
}

} // namespace

int main(int argc, char **argv) {
  std::string mode = (argc > 1) ? argv[1] : "all";
  DeviceCtx ctx;
  if (ctx.Init() != 0)
    return 1;
  int rc = 0;
  if (mode == "all" || mode == "residency_passes")
    rc |= RunResidencyPasses(ctx, 40, "residency_passes");
  if (mode == "residency_heavy")
    rc |= RunResidencyPasses(ctx, 512, "residency_heavy");
  if (mode == "all" || mode == "draw_calls")
    rc |= RunDrawCalls(ctx);
  if (mode == "all" || mode == "pso_compile")
    rc |= RunPsoCompile(ctx);
  return rc;
}
