#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

static void probe(id<MTLDevice> device, unsigned chunks, unsigned consumed, unsigned width, BOOL position, BOOL clip, BOOL mesh) {
  NSString *type = width == 1 ? @"float" : [NSString stringWithFormat:@"float%u", width];
  NSMutableString *source = [NSMutableString stringWithString:@"#include <metal_stdlib>\nusing namespace metal;\nstruct O { float4 pos [[position]];\n"];
  for (unsigned i = 0; i < chunks; ++i)
    [source appendFormat:@"%@ v%u [[user(reg%u)]];\n", type, i, i];
  if (clip) [source appendString:@"float d [[clip_distance]] [1];\n"];
  [source appendString:@"};\nO output_for(uint id) { O o; o.pos=float4(float(id), 0, 0, 1);\n"];
  for (unsigned i = 0; i < chunks; ++i)
    [source appendFormat:@"o.v%u = %@(float(id)+%u);\n", i, type, i];
  if (clip) [source appendString:@"o.d[0] = 1;\n"];
  [source appendString:@"return o; }\nvertex O vs(uint id [[vertex_id]]) { return output_for(id); }\n"];
  [source appendString:@"[[mesh]] void ms(mesh<O, void, 3, 1, topology::triangle> out) { for (uint i=0; i<3; ++i) { out.set_vertex(i, output_for(i)); out.set_index(i, uchar(i)); } out.set_primitive_count(1); }\nstruct I {\n"];
  if (position) [source appendString:@"float4 pos [[position]];\n"];
  for (unsigned i = 0; i < consumed; ++i)
    [source appendFormat:@"%@ v%u [[user(reg%u)]];\n", type, i, i];
  [source appendString:@"};\nfragment float4 fs(I input [[stage_in]]) { float a=0;\n"];
  if (position) [source appendString:@"a += dot(input.pos, float4(1));\n"];
  for (unsigned i = 0; i < consumed; ++i) {
    if (width == 1) [source appendFormat:@"a += input.v%u;\n", i];
    else [source appendFormat:@"a += dot(input.v%u, %@(1));\n", i, type];
  }
  [source appendString:@"return float4(a); }\n"];
  NSError *error = nil;
  MTLCompileOptions *options = [MTLCompileOptions new];
  options.languageVersion = MTLLanguageVersion3_1;
  id<MTLLibrary> library = [device newLibraryWithSource:source options:options error:&error];
  printf("%s producer=%u fragment=%u width=%u position=%d clip=%d ", mesh ? "mesh" : "vertex", chunks, consumed, width, position, clip);
  if (!library) { printf("compile %s\n", error.localizedDescription.UTF8String); return; }
  MTLRenderPipelineDescriptor *desc = [MTLRenderPipelineDescriptor new];
  desc.vertexFunction = [library newFunctionWithName:@"vs"];
  desc.fragmentFunction = [library newFunctionWithName:@"fs"];
  desc.colorAttachments[0].pixelFormat = MTLPixelFormatBGRA8Unorm;
  id<MTLRenderPipelineState> pipeline;
  if (mesh) {
    MTLMeshRenderPipelineDescriptor *md = [MTLMeshRenderPipelineDescriptor new];
    md.meshFunction = [library newFunctionWithName:@"ms"];
    md.fragmentFunction = desc.fragmentFunction;
    md.colorAttachments[0].pixelFormat = MTLPixelFormatBGRA8Unorm;
    pipeline = [device newRenderPipelineStateWithMeshDescriptor:md options:0 reflection:nil error:&error];
  } else {
    pipeline = [device newRenderPipelineStateWithDescriptor:desc error:&error];
  }
  printf("%s\n", pipeline ? "OK" : error.localizedDescription.UTF8String);
}

int main(void) {
  @autoreleasepool {
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (!device) return 1;
    printf("%s\n", device.name.UTF8String);
    for (unsigned route = 0; route < 2; ++route) {
      probe(device, 31, 31, 1, NO, NO, route);
      probe(device, 32, 32, 1, NO, NO, route);
      probe(device, 30, 30, 4, YES, NO, route);
      probe(device, 31, 31, 4, YES, NO, route);
    }
  }
}
