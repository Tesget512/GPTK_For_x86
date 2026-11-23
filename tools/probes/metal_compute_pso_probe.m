// Replay a captured Metal compute library with Mullion's synchronous PSO options.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <stdio.h>
#include <string.h>

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc != 6 || (strcmp(argv[5], "0") && strcmp(argv[5], "1"))) {
            fprintf(stderr, "usage: metal_compute_pso_probe device-name library function label icb(0|1)\n");
            return 64;
        }
        NSString *name = @(argv[1]);
        id<MTLDevice> match = nil;
        for (id<MTLDevice> device in MTLCopyAllDevices()) {
            if ([device.name isEqualToString:name]) {
                if (match) return 1;
                match = device;
            }
        }
        if (!match) return 1;
        printf("case=%s adapter=%s registryID=0x%llx icb=%s\n", argv[4], match.name.UTF8String,
               (unsigned long long)match.registryID, argv[5]);
        fflush(stdout);
        NSError *error = nil;
        id<MTLLibrary> library = [match newLibraryWithURL:[NSURL fileURLWithPath:@(argv[2])] error:&error];
        printf("newLibrary=%s\n", library ? "ok" : error.description.UTF8String ?: "nil");
        if (!library) return 2;
        id<MTLFunction> function = [library newFunctionWithName:@(argv[3])];
        printf("newFunction=%s\n", function ? "ok" : "nil");
        if (!function) return 3;
        MTLComputePipelineDescriptor *desc = [MTLComputePipelineDescriptor new];
        desc.computeFunction = function;
        desc.supportIndirectCommandBuffers = argv[5][0] == '1';
        desc.threadGroupSizeIsMultipleOfThreadExecutionWidth = NO;
        error = nil;
        id<MTLComputePipelineState> pso = [match newComputePipelineStateWithDescriptor:desc
                                                                              options:MTLPipelineOptionNone
                                                                           reflection:nil error:&error];
        printf("newComputePipelineState=%s\n", pso ? "ok" : error.description.UTF8String ?: "nil");
        return pso ? 0 : 4;
    }
}
