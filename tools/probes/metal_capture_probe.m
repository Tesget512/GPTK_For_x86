// Native control for MTLCaptureDestinationGPUTraceDocument, without raytracing commands.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <stdio.h>
#include <string.h>

int main(int argc, const char *argv[]) {
  @autoreleasepool {
    if (argc != 3 || (strcmp(argv[1], "device") != 0 && strcmp(argv[1], "queue") != 0) || argv[2][0] != '/') {
      fprintf(stderr, "usage: metal_capture_probe device|queue /absolute/output.gputrace\n");
      return 2;
    }

    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    id<MTLCommandQueue> queue = [device newCommandQueue];
    id<MTLBuffer> buffer = [device newBufferWithLength:256 options:MTLResourceStorageModeShared];
    if (!device || !queue || !buffer) {
      fprintf(stderr, "Metal device, queue, or buffer unavailable\n");
      return 2;
    }
    memset(buffer.contents, 0, buffer.length);

    MTLCaptureManager *manager = [MTLCaptureManager sharedCaptureManager];
    MTLCaptureDescriptor *descriptor = [MTLCaptureDescriptor new];
    descriptor.captureObject = strcmp(argv[1], "queue") == 0 ? (id)queue : (id)device;
    descriptor.destination = MTLCaptureDestinationGPUTraceDocument;
    NSString *path = [NSString stringWithUTF8String:argv[2]];
    descriptor.outputURL = [NSURL fileURLWithPath:path];
    printf("scope=%s device=%s registryID=0x%llx raytracing=%d traceDocuments=%d\n", argv[1],
           device.name.UTF8String, (unsigned long long)device.registryID, device.supportsRaytracing,
           [manager supportsDestination:descriptor.destination]);

    NSError *error = nil;
    if (![manager startCaptureWithDescriptor:descriptor error:&error]) {
      fprintf(stderr, "startCapture: %s code=%ld: %s\n", error.domain.UTF8String ?: "unknown",
              (long)error.code, error.localizedDescription.UTF8String ?: "no error reported");
      return 1;
    }

    id<MTLCommandBuffer> commands = [queue commandBuffer];
    id<MTLBlitCommandEncoder> blit = [commands blitCommandEncoder];
    [blit fillBuffer:buffer range:NSMakeRange(0, buffer.length) value:0xa5];
    [blit endEncoding];
    [commands commit];
    [commands waitUntilCompleted];
    [manager stopCapture];
    if (commands.status != MTLCommandBufferStatusCompleted) {
      fprintf(stderr, "blit did not complete (status=%lu)\n", (unsigned long)commands.status);
      return 1;
    }
    const unsigned char *bytes = buffer.contents;
    for (NSUInteger i = 0; i < buffer.length; i++) {
      if (bytes[i] != 0xa5) {
        fprintf(stderr, "wrong blit value at byte %lu\n", (unsigned long)i);
        return 1;
      }
    }
    if (![[NSFileManager defaultManager] fileExistsAtPath:path]) {
      fprintf(stderr, "Metal did not publish the trace\n");
      return 1;
    }
    printf("trace written, %lu/%lu blit bytes correct\n", (unsigned long)buffer.length, (unsigned long)buffer.length);
    return 0;
  }
}
