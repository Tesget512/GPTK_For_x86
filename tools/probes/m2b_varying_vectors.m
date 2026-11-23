#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <math.h>
#include <string.h>

static const char source[] =
    "#include <metal_stdlib>\n"
    "using namespace metal;\n"
    "struct Output {\n"
    "  float4 position [[position]];\n"
    "  float4 smooth [[user(packed_f)]];\n"
    "  float3 linear [[user(packed_l)]];\n"
    "  float2 flat [[user(packed_flat)]];\n"
    "  int3 signed_value [[user(packed_i)]];\n"
    "  uint2 unsigned_value [[user(packed_u)]];\n"
    "};\n"
    "struct Input {\n"
    "  float4 position [[position]];\n"
    "  float4 smooth [[user(packed_f), center_perspective]];\n"
    "  float3 linear [[user(packed_l), centroid_no_perspective]];\n"
    "  float2 flat [[user(packed_flat), flat]];\n"
    "  int3 signed_value [[user(packed_i), flat]];\n"
    "  uint2 unsigned_value [[user(packed_u), flat]];\n"
    "};\n"
    "Output output_for(uint vid) {\n"
    "  const float2 xy[] = {float2(-1,-1), float2(3,-1), float2(-1,3)};\n"
    "  const float w[] = {1,2,4};\n"
    "  float v = float(vid);\n"
    "  Output o;\n"
    "  o.position = float4(xy[vid] * w[vid], 0.5 * w[vid], w[vid]);\n"
    "  o.smooth = float4(1+v, 2+2*v, 3+3*v, 4+4*v);\n"
    "  o.linear = float3(2+v, 4+2*v, 6+3*v);\n"
    "  o.flat = float2(11, 17);\n"
    "  o.signed_value = int3(-7, 19, -29);\n"
    "  o.unsigned_value = uint2(41, 53);\n"
    "  return o;\n"
    "}\n"
    "vertex Output vs(uint vid [[vertex_id]]) { return output_for(vid); }\n"
    "[[object, max_total_threads_per_threadgroup(1), max_total_threadgroups_per_mesh_grid(1)]]\n"
    "void os(object_data uint &seed [[payload]], mesh_grid_properties grid) {\n"
    "  seed = 0; grid.set_threadgroups_per_grid(uint3(1));\n"
    "}\n"
    "using Mesh = mesh<Output, void, 3, 1, topology::triangle>;\n"
    "void emit(Mesh out, uint seed) {\n"
    "  for (uint i = 0; i < 3; ++i) { out.set_vertex(i, output_for(i + seed)); out.set_index(i, uchar(i)); }\n"
    "  out.set_primitive_count(1);\n"
    "}\n"
    "[[mesh, max_total_threads_per_threadgroup(1)]] void ms(Mesh out) { emit(out, 0); }\n"
    "[[mesh, max_total_threads_per_threadgroup(1)]] void ms_object(Mesh out, const object_data uint &seed [[payload]]) { emit(out, seed); }\n"
    "fragment float4 fs(Input in [[stage_in]]) {\n"
    "  return float4(dot(in.smooth, float4(1,2,3,4)), dot(in.linear, float3(1,2,3)),\n"
    "                dot(in.flat, float2(1,2)) + float(in.signed_value.x + 2 * in.signed_value.y + 3 * in.signed_value.z),\n"
    "                float(in.unsigned_value.x + 2 * in.unsigned_value.y) + in.position.x);\n"
    "}\n";

static BOOL run(id<MTLDevice> device, id<MTLLibrary> library, unsigned route) {
  const char *name = route == 0 ? "vertex" : route == 1 ? "mesh" : "object+mesh";
  NSError *error = nil;
  id<MTLRenderPipelineState> pipeline;
  id<MTLFunction> fragment = [library newFunctionWithName:@"fs"];
  if (route) {
    MTLMeshRenderPipelineDescriptor *desc = [MTLMeshRenderPipelineDescriptor new];
    desc.meshFunction = [library newFunctionWithName:route == 2 ? @"ms_object" : @"ms"];
    if (route == 2) desc.objectFunction = [library newFunctionWithName:@"os"];
    desc.fragmentFunction = fragment;
    desc.colorAttachments[0].pixelFormat = MTLPixelFormatRGBA32Float;
    pipeline = [device newRenderPipelineStateWithMeshDescriptor:desc options:0 reflection:nil error:&error];
  } else {
    MTLRenderPipelineDescriptor *desc = [MTLRenderPipelineDescriptor new];
    desc.vertexFunction = [library newFunctionWithName:@"vs"];
    desc.fragmentFunction = fragment;
    desc.colorAttachments[0].pixelFormat = MTLPixelFormatRGBA32Float;
    pipeline = [device newRenderPipelineStateWithDescriptor:desc error:&error];
  }
  if (!pipeline) {
    fprintf(stderr, "%s link failed: %s\n", name, error.localizedDescription.UTF8String);
    return NO;
  }
  const unsigned side = 8;
  const unsigned stride = 256;
  MTLTextureDescriptor *desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA32Float
                                                                                width:side height:side mipmapped:NO];
  desc.usage = MTLTextureUsageRenderTarget;
  desc.storageMode = MTLStorageModePrivate;
  id<MTLTexture> texture = [device newTextureWithDescriptor:desc];
  id<MTLBuffer> readback = [device newBufferWithLength:stride * side options:MTLResourceStorageModeShared];
  if (!texture || !readback) return NO;
  memset(readback.contents, 0, stride * side);
  MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
  pass.colorAttachments[0].texture = texture;
  pass.colorAttachments[0].loadAction = MTLLoadActionClear;
  pass.colorAttachments[0].storeAction = MTLStoreActionStore;
  pass.colorAttachments[0].clearColor = MTLClearColorMake(-1, -1, -1, -1);
  id<MTLCommandQueue> queue = [device newCommandQueue];
  id<MTLCommandBuffer> command = [queue commandBuffer];
  id<MTLRenderCommandEncoder> render = [command renderCommandEncoderWithDescriptor:pass];
  [render setRenderPipelineState:pipeline];
  if (route) {
    MTLSize one = MTLSizeMake(1, 1, 1);
    [render drawMeshThreadgroups:one threadsPerObjectThreadgroup:one threadsPerMeshThreadgroup:one];
  } else {
    [render drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
  }
  [render endEncoding];
  id<MTLBlitCommandEncoder> blit = [command blitCommandEncoder];
  [blit copyFromTexture:texture sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0, 0, 0)
             sourceSize:MTLSizeMake(side, side, 1) toBuffer:readback destinationOffset:0
  destinationBytesPerRow:stride destinationBytesPerImage:stride * side];
  [blit endEncoding];
  [command commit];
  [command waitUntilCompleted];
  if (command.status != MTLCommandBufferStatusCompleted) {
    fprintf(stderr, "%s draw failed: %s\n", name, command.error.localizedDescription.UTF8String);
    return NO;
  }
  unsigned correct = 0;
  for (unsigned y = 0; y < side; ++y) {
    const float *row = (const void *)((const char *)readback.contents + y * stride);
    for (unsigned x = 0; x < side; ++x) {
      const float wx = (x + 0.5f) / (2 * side), wy = (side - y - 0.5f) / (2 * side);
      const float v = (wx * 0.5f + wy * 0.5f) / (1 - wx - wy + wx * 0.5f + wy * 0.25f);
      const float expected[] = {30 * (1 + v), 14 * (2 + wx + 2 * wy), -11, 147 + x + 0.5f};
      const float *p = row + 4 * x;
      if (fabsf(p[0] - expected[0]) < .04f && fabsf(p[1] - expected[1]) < .04f &&
          fabsf(p[2] - expected[2]) < .001f && fabsf(p[3] - expected[3]) < .001f) {
        ++correct;
      } else if (!x && !y) {
        fprintf(stderr, "%s first pixel: (%g,%g,%g,%g) expected (%g,%g,%g,%g)\n", name,
                p[0], p[1], p[2], p[3], expected[0], expected[1], expected[2], expected[3]);
      }
    }
  }
  printf("%s linked, readback %u/%u\n", name, correct, side * side);
  fflush(stdout);
  return correct == side * side;
}

int main(void) {
  @autoreleasepool {
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (!device) return 1;
    printf("device=%s class=%s registryID=0x%llx\n", device.name.UTF8String,
           NSStringFromClass(device.class).UTF8String, (unsigned long long)device.registryID);
    fflush(stdout);
    MTLCompileOptions *options = [MTLCompileOptions new];
    options.languageVersion = MTLLanguageVersion3_1;
    NSError *error = nil;
    id<MTLLibrary> lib = [device newLibraryWithSource:@(source) options:options error:&error];
    if (!lib) {
      fprintf(stderr, "library compile failed: %s\n", error.localizedDescription.UTF8String);
      return 1;
    }
    BOOL vertex = run(device, lib, 0), mesh = run(device, lib, 1), object = run(device, lib, 2);
    return !(vertex && mesh && object);
  }
}
