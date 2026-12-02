// Minimal L2 probe for an implicit SIMD-group execution barrier placed in control flow reached by one thread.
// Usage: d3d12_divergent_shared_barrier.exe <dxil|dxbc> <uniform|divergent> [wait-ms]
#include "d3d12_test.hpp"
#include <dxgi1_4.h>
#include <cwchar>

static HRESULT
create_target_device(ComPtr<ID3D12Device> &device) {
  ComPtr<IDXGIFactory1> factory;
  HRESULT hr = CreateDXGIFactory1(IID_PPV_ARGS(&factory));
  if (FAILED(hr))
    return hr;
  ComPtr<IDXGIAdapter1> target;
  unsigned matches = 0;
  for (UINT index = 0;; index++) {
    ComPtr<IDXGIAdapter1> adapter;
    hr = factory->EnumAdapters1(index, &adapter);
    if (hr == DXGI_ERROR_NOT_FOUND)
      break;
    if (FAILED(hr))
      return hr;
    DXGI_ADAPTER_DESC1 desc{};
    if (FAILED(adapter->GetDesc1(&desc)))
      continue;
    printf("dxgi_adapter[%u]=%04x:%04x name=%ls flags=%#lx\n",
           index, desc.VendorId, desc.DeviceId, desc.Description,
           static_cast<unsigned long>(desc.Flags));
    // Wine's DXGI wrapper reports the verified AMD device as 1002:0000; the exact name remains the identity.
    if ((desc.Flags & DXGI_ADAPTER_FLAG_SOFTWARE) || desc.VendorId != 0x1002 ||
        (desc.DeviceId != 0x73df && desc.DeviceId != 0) ||
        wcscmp(desc.Description, L"AMD Radeon RX 6750 GRE"))
      continue;
    target = adapter;
    matches++;
  }
  printf("dxgi_matching_adapters=%u\n", matches);
  if (matches != 1 || !target)
    return E_FAIL;
  DXGI_ADAPTER_DESC1 desc{};
  if (FAILED(target->GetDesc1(&desc)))
    return E_FAIL;
  printf("adapter=%04x:%04x name=%ls luid=%08lx:%08lx\n",
         desc.VendorId, desc.DeviceId, desc.Description,
         static_cast<unsigned long>(desc.AdapterLuid.LowPart),
         static_cast<unsigned long>(desc.AdapterLuid.HighPart));
  hr = D3D12CreateDevice(target.Get(), D3D_FEATURE_LEVEL_11_0, IID_PPV_ARGS(&device));
  printf("D3D12CreateDevice(target)=%#lx\n", static_cast<unsigned long>(hr));
  return hr;
}

static const char hlsl[] = R"hlsl(
StructuredBuffer<uint> input : register(t0);
RWStructuredBuffer<uint> output : register(u0);
groupshared uint shared_values[2];

[numthreads(128, 1, 1)]
void cs(uint3 tid : SV_DispatchThreadID) {
#if DIVERGENT
  if (tid.x == 0) {
    uint index = input[1] & 1;
    shared_values[0] = input[0];
    shared_values[1] = input[0] ^ 0xA5A5A5A5u;
    output[1] = shared_values[index];
  }
#else
  uint index = input[1] & 1;
  shared_values[0] = input[0];
  shared_values[1] = input[0] ^ 0xA5A5A5A5u;
  output[1] = shared_values[index];
#endif

  GroupMemoryBarrierWithGroupSync();
  if (tid.x == 1)
    output[0] = shared_values[0];
}
)hlsl";

static HRESULT
execute_bounded(
    ID3D12Device *device,
    ID3D12CommandQueue *queue,
    ID3D12GraphicsCommandList *list,
    DWORD wait_ms,
    bool &timed_out
) {
  timed_out = false;
  ComPtr<ID3D12Fence> fence;
  HRESULT hr = device->CreateFence(0, D3D12_FENCE_FLAG_NONE, IID_PPV_ARGS(&fence));
  if (FAILED(hr))
    return hr;
  HANDLE event = CreateEventA(nullptr, FALSE, FALSE, nullptr);
  if (!event)
    return HRESULT_FROM_WIN32(GetLastError());
  ID3D12CommandList *lists[] = {list};
  queue->ExecuteCommandLists(1, lists);
  hr = queue->Signal(fence.Get(), 1);
  if (SUCCEEDED(hr))
    hr = fence->SetEventOnCompletion(1, event);
  if (SUCCEEDED(hr)) {
    DWORD wait = WaitForSingleObject(event, wait_ms);
    if (wait == WAIT_TIMEOUT) {
      timed_out = true;
      hr = HRESULT_FROM_WIN32(ERROR_TIMEOUT);
    } else if (wait != WAIT_OBJECT_0) {
      hr = HRESULT_FROM_WIN32(GetLastError());
    }
  }
  CloseHandle(event);
  return SUCCEEDED(hr) ? device->GetDeviceRemovedReason() : hr;
}

int
main(int argc, char **argv) {
  if (argc < 3 || (strcmp(argv[1], "dxil") && strcmp(argv[1], "dxbc")) ||
      (strcmp(argv[2], "uniform") && strcmp(argv[2], "divergent"))) {
    fprintf(stderr, "usage: d3d12_divergent_shared_barrier.exe <dxil|dxbc> <uniform|divergent> [wait-ms]\n");
    return 64;
  }
  const bool divergent = !strcmp(argv[2], "divergent");
  const DWORD wait_ms = argc > 3 ? DWORD(strtoul(argv[3], nullptr, 10)) : 1500;
  Compiler compiler;
  if (!front_end(argc, argv, compiler)) {
    printf("skipped: compiler not found\n");
    return 77;
  }
  auto shader = compiler.compile(hlsl, "cs", "cs", {"DIVERGENT=" + std::to_string(divergent ? 1 : 0)});
  if (!expect(!shader.empty(), "HLSL did not compile"))
    return 1;

  ComPtr<ID3D12Device> device;
  HRESULT adapter_hr = create_target_device(device);
  if (FAILED(adapter_hr)) {
    printf("SKIP_DEVICE: exact AMD Radeon RX 6750 GRE adapter unavailable (hr=%#lx)\n",
           static_cast<unsigned long>(adapter_hr));
    return 2;
  }
  D3D12_COMMAND_QUEUE_DESC queue_desc{D3D12_COMMAND_LIST_TYPE_DIRECT};
  ComPtr<ID3D12CommandQueue> queue;
  CHECK(device->CreateCommandQueue(&queue_desc, IID_PPV_ARGS(&queue)));

  D3D12_ROOT_PARAMETER params[2]{};
  params[0].ParameterType = D3D12_ROOT_PARAMETER_TYPE_SRV;
  params[0].Descriptor = {0, 0};
  params[0].ShaderVisibility = D3D12_SHADER_VISIBILITY_ALL;
  params[1].ParameterType = D3D12_ROOT_PARAMETER_TYPE_UAV;
  params[1].Descriptor = {0, 0};
  params[1].ShaderVisibility = D3D12_SHADER_VISIBILITY_ALL;
  D3D12_ROOT_SIGNATURE_DESC root_desc{2, params};
  auto root = root_signature(device.Get(), root_desc);
  CHECK(root ? S_OK : E_FAIL);

  D3D12_COMPUTE_PIPELINE_STATE_DESC pso_desc{};
  pso_desc.pRootSignature = root.Get();
  pso_desc.CS = bytecode(shader);
  ComPtr<ID3D12PipelineState> pso;
  CHECK(device->CreateComputePipelineState(&pso_desc, IID_PPV_ARGS(&pso)));

  auto input = buffer(
      device.Get(), D3D12_HEAP_TYPE_UPLOAD, 2 * sizeof(UINT), D3D12_RESOURCE_STATE_GENERIC_READ
  );
  auto output = buffer(
      device.Get(), D3D12_HEAP_TYPE_DEFAULT, 2 * sizeof(UINT), D3D12_RESOURCE_STATE_UNORDERED_ACCESS,
      D3D12_RESOURCE_FLAG_ALLOW_UNORDERED_ACCESS
  );
  auto readback = buffer(
      device.Get(), D3D12_HEAP_TYPE_READBACK, 2 * sizeof(UINT), D3D12_RESOURCE_STATE_COPY_DEST
  );
  CHECK(input && output && readback ? S_OK : E_FAIL);
  UINT *values = nullptr;
  CHECK(input->Map(0, nullptr, reinterpret_cast<void **>(&values)));
  values[0] = 0x12345678u;
  values[1] = 1;
  input->Unmap(0, nullptr);
  CHECK(forget(readback.Get()));

  ComPtr<ID3D12CommandAllocator> allocator;
  ComPtr<ID3D12GraphicsCommandList> list;
  CHECK(device->CreateCommandAllocator(D3D12_COMMAND_LIST_TYPE_DIRECT, IID_PPV_ARGS(&allocator)));
  CHECK(device->CreateCommandList(0, D3D12_COMMAND_LIST_TYPE_DIRECT, allocator.Get(), pso.Get(), IID_PPV_ARGS(&list)));
  list->SetComputeRootSignature(root.Get());
  list->SetComputeRootShaderResourceView(0, input->GetGPUVirtualAddress());
  list->SetComputeRootUnorderedAccessView(1, output->GetGPUVirtualAddress());
  list->Dispatch(1, 1, 1);
  transition(
      list.Get(), output.Get(), D3D12_RESOURCE_STATE_UNORDERED_ACCESS, D3D12_RESOURCE_STATE_COPY_SOURCE
  );
  list->CopyBufferRegion(readback.Get(), 0, output.Get(), 0, 2 * sizeof(UINT));
  CHECK(list->Close());

  bool timed_out = false;
  HRESULT hr = execute_bounded(device.Get(), queue.Get(), list.Get(), wait_ms, timed_out);
  if (timed_out) {
    printf("TIMEOUT: variant=%s wait_ms=%lu\n", argv[2], static_cast<unsigned long>(wait_ms));
    return 124;
  }
  if (FAILED(hr)) {
    printf("GPU_ERROR: variant=%s hr=%#lx\n", argv[2], static_cast<unsigned long>(hr));
    return 1;
  }

  void *mapped = nullptr;
  CHECK(readback->Map(0, nullptr, &mapped));
  const UINT *got = static_cast<const UINT *>(mapped);
  const UINT want0 = 0x12345678u;
  const UINT want1 = want0 ^ 0xA5A5A5A5u;
  const UINT output0 = got[0];
  const UINT output1 = got[1];
  readback->Unmap(0, nullptr);
  expect(output0 == want0, "output[0]=%#x, want %#x", output0, want0);
  expect(output1 == want1, "output[1]=%#x, want %#x", output1, want1);
  printf("variant=%s wait_ms=%lu output0=%#x output1=%#x\n",
         argv[2], static_cast<unsigned long>(wait_ms), output0, output1);
  return verdict();
}
