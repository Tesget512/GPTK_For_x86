#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

static NSString *const kFenceShaderSource = @R"(
#include <metal_stdlib>
using namespace metal;

struct ArgTex {
    texture2d<float, access::sample> texSample [[id(0)]];
};

struct VSOut {
    float4 pos [[position]];
    float2 uv;
};

vertex VSOut fsQuadVS(uint vid [[vertex_id]]) {
    VSOut out;
    float2 pos = float2((vid == 1) ? 3.0f : -1.0f, (vid == 2) ? 3.0f : -1.0f);
    out.pos = float4(pos, 0.0f, 1.0f);
    out.uv = float2(pos.x * 0.5f + 0.5f, 0.5f - pos.y * 0.5f);
    return out;
}

fragment float4 dummyDepthClearUnusedFS(VSOut in [[stage_in]]) {
    return float4(0);
}

fragment float4 fillPass1FS(VSOut in [[stage_in]], constant uint &mode [[buffer(0)]]) {
    uint2 px = uint2(in.pos.xy);
    uint pat = ((px.x >> 5) ^ (px.y >> 5)) & 3u;
    if (mode == 1u) {
        // Additive blend initial pass: exact multiple of 1/256
        float c = float(1u + pat) / 256.0f;
        return float4(c, 0.0f, 0.0f, 1.0f);
    }
    float r = float(pat) * 0.0625f + 0.0625f;
    return float4(r, 0.25f, 0.50f, 1.0f);
}

fragment float4 pingPongAddFS(VSOut in [[stage_in]], constant ArgTex &arg [[buffer(0)]]) {
    constexpr sampler s(coord::normalized, address::clamp_to_edge, filter::nearest);
    float4 c = arg.texSample.sample(s, in.uv);
    return float4(c.r + 0.0625f, c.g, c.b, 1.0f);
}

fragment float4 samplePassthroughFS(VSOut in [[stage_in]], constant ArgTex &arg [[buffer(0)]]) {
    constexpr sampler s(coord::normalized, address::clamp_to_edge, filter::nearest);
    return arg.texSample.sample(s, in.uv);
}
)";

typedef struct {
    float r, g, b, a;
} RGBA32;

@interface FenceCtx : NSObject
@property(nonatomic, strong) id<MTLDevice> dev;
@property(nonatomic, strong) id<MTLCommandQueue> queue;
@property(nonatomic, strong) id<MTLRenderPipelineState> psoFill16;
@property(nonatomic, strong) id<MTLRenderPipelineState> psoPing16;
@property(nonatomic, strong) id<MTLRenderPipelineState> psoBlend16;
@property(nonatomic, strong) id<MTLRenderPipelineState> psoPass32;
@property(nonatomic, strong) id<MTLFunction> fnPing;
@property(nonatomic, strong) NSArray<id<MTLResource>> *extraRes;
@end

@implementation FenceCtx
@end

static id<MTLRenderPipelineState> makeRPSO(id<MTLDevice> dev, id<MTLLibrary> lib,
                                           NSString *frag, MTLPixelFormat fmt, BOOL additiveBlend) {
    MTLRenderPipelineDescriptor *d = [MTLRenderPipelineDescriptor new];
    d.vertexFunction = [lib newFunctionWithName:@"fsQuadVS"];
    d.fragmentFunction = [lib newFunctionWithName:frag];
    d.colorAttachments[0].pixelFormat = fmt;
    if (additiveBlend) {
        d.colorAttachments[0].blendingEnabled = YES;
        d.colorAttachments[0].rgbBlendOperation = MTLBlendOperationAdd;
        d.colorAttachments[0].alphaBlendOperation = MTLBlendOperationMax;
        d.colorAttachments[0].sourceRGBBlendFactor = MTLBlendFactorOne;
        d.colorAttachments[0].destinationRGBBlendFactor = MTLBlendFactorOne;
        d.colorAttachments[0].sourceAlphaBlendFactor = MTLBlendFactorOne;
        d.colorAttachments[0].destinationAlphaBlendFactor = MTLBlendFactorOne;
    }
    NSError *err = nil;
    id<MTLRenderPipelineState> p = [dev newRenderPipelineStateWithDescriptor:d error:&err];
    if (!p) fprintf(stderr, "RPSO %s failed: %s\n", frag.UTF8String, err.localizedDescription.UTF8String);
    return p;
}

static MTLTextureDescriptor *makeRTDesc(MTLPixelFormat fmt, NSUInteger w, NSUInteger h) {
    MTLTextureDescriptor *td = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:fmt width:w height:h mipmapped:NO];
    td.storageMode = MTLStorageModePrivate;
    td.hazardTrackingMode = MTLHazardTrackingModeUntracked;
    td.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
    td.allowGPUOptimizedContents = YES;
    return td;
}

static id<MTLTexture> makePrivTex(id<MTLDevice> dev, MTLPixelFormat fmt, MTLTextureUsage usage) {
    MTLTextureDescriptor *td = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:fmt width:1024 height:1024 mipmapped:NO];
    td.storageMode = MTLStorageModePrivate;
    td.hazardTrackingMode = MTLHazardTrackingModeUntracked;
    td.usage = usage;
    td.allowGPUOptimizedContents = YES;
    return [dev newTextureWithDescriptor:td];
}

static id<MTLTexture> makeSmallExtraTex(id<MTLDevice> dev) {
    MTLTextureDescriptor *td = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm width:64 height:64 mipmapped:NO];
    td.storageMode = MTLStorageModePrivate;
    td.hazardTrackingMode = MTLHazardTrackingModeUntracked;
    td.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
    return [dev newTextureWithDescriptor:td];
}

static id<MTLBuffer> makeArgTex(FenceCtx *ctx, id<MTLTexture> t) {
    id<MTLArgumentEncoder> enc = [ctx.fnPing newArgumentEncoderWithBufferIndex:0];
    id<MTLBuffer> b = [ctx.dev newBufferWithLength:enc.encodedLength options:MTLResourceStorageModeShared];
    [enc setArgumentBuffer:b offset:0];
    [enc setTexture:t atIndex:0];
    return b;
}

static void useRenderAll(id<MTLRenderCommandEncoder> enc, id<MTLHeap> heap, NSArray<id<MTLResource>> *res) {
    MTLRenderStages stages = MTLRenderStageVertex | MTLRenderStageFragment | MTLRenderStageObject | MTLRenderStageMesh;
    if (heap) {
        [enc useHeaps:&heap count:1 stages:stages];
    }
    if (!res || res.count == 0) return;
    id<MTLResource> __unsafe_unretained *ptr =
        (id<MTLResource> __unsafe_unretained *)calloc(res.count, sizeof(id<MTLResource>));
    for (NSUInteger i = 0; i < res.count; i++) ptr[i] = res[i];
    [enc useResources:ptr count:res.count usage:(MTLResourceUsageRead | MTLResourceUsageWrite) stages:stages];
    free(ptr);
}

static void clearInit(FenceCtx *ctx, id<MTLTexture> depthTex, NSArray<id<MTLTexture>> *colors) {
    id<MTLCommandBuffer> cb = [ctx.queue commandBuffer];
    MTLRenderPassDescriptor *dp = [MTLRenderPassDescriptor new];
    dp.depthAttachment.texture = depthTex;
    dp.depthAttachment.loadAction = MTLLoadActionClear;
    dp.depthAttachment.clearDepth = 1.0;
    dp.depthAttachment.storeAction = MTLStoreActionStore;
    [[cb renderCommandEncoderWithDescriptor:dp] endEncoding];
    for (id<MTLTexture> t in colors) {
        MTLRenderPassDescriptor *rp = [MTLRenderPassDescriptor new];
        rp.colorAttachments[0].texture = t;
        rp.colorAttachments[0].loadAction = MTLLoadActionClear;
        rp.colorAttachments[0].clearColor = MTLClearColorMake(0, 0, 0, 0);
        rp.colorAttachments[0].storeAction = MTLStoreActionStore;
        [[cb renderCommandEncoderWithDescriptor:rp] endEncoding];
    }
    [cb commit];
    [cb waitUntilCompleted];
}

typedef enum {
    ProbePlacementDedicated = 0,
    ProbePlacementHeapOnly = 1,
    ProbePlacementHeapAndResources = 2,
} ProbePlacementMode;

static BOOL runSequenceOnce(FenceCtx *ctx, const char *label, MTLRenderStages waitStages,
                            BOOL reuseFence, BOOL perEncoder, BOOL includeExtra148,
                            BOOL additiveBlend, ProbePlacementMode placement, int runIdx) {
    id<MTLTexture> depthTex = makePrivTex(ctx.dev, MTLPixelFormatDepth32Float, MTLTextureUsageRenderTarget);
    id<MTLTexture> outTex = makePrivTex(ctx.dev, MTLPixelFormatRGBA32Float, MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead);
    id<MTLHeap> heap = nil;
    id<MTLTexture> texA = nil;
    id<MTLTexture> texB = nil;

    if (placement == ProbePlacementDedicated) {
        texA = makePrivTex(ctx.dev, MTLPixelFormatRGBA16Float, MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead);
        texB = makePrivTex(ctx.dev, MTLPixelFormatRGBA16Float, MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead);
    } else {
        MTLTextureDescriptor *td = makeRTDesc(MTLPixelFormatRGBA16Float, 1024, 1024);
        MTLSizeAndAlign sa = [ctx.dev heapTextureSizeAndAlignWithDescriptor:td];
        NSUInteger offsetA = 0;
        NSUInteger offsetB = ((sa.size + sa.align - 1) / sa.align) * sa.align;
        MTLHeapDescriptor *hd = [MTLHeapDescriptor new];
        hd.type = MTLHeapTypePlacement;
        hd.storageMode = MTLStorageModePrivate;
        hd.hazardTrackingMode = MTLHazardTrackingModeUntracked;
        hd.size = offsetB + sa.size;
        heap = [ctx.dev newHeapWithDescriptor:hd];
        if (!heap) {
            fprintf(stderr, "%-36s => newHeapWithDescriptor returned nil\n", label);
            return NO;
        }
        texA = [heap newTextureWithDescriptor:td offset:offsetA];
        texB = [heap newTextureWithDescriptor:td offset:offsetB];
    }

    clearInit(ctx, depthTex, @[texA, texB, outTex]);

    NSMutableArray<id<MTLResource>> *res = [NSMutableArray array];
    if (placement != ProbePlacementHeapOnly) {
        [res addObject:texA];
        [res addObject:texB];
    }
    if (includeExtra148) [res addObjectsFromArray:ctx.extraRes];

    id<MTLBuffer> argA = makeArgTex(ctx, texA);
    id<MTLBuffer> argB = makeArgTex(ctx, texB);

    NSMutableArray<id<MTLFence>> *fences = [NSMutableArray arrayWithCapacity:14];
    if (reuseFence) {
        id<MTLFence> single = [ctx.dev newFence];
        for (int i = 0; i < 14; i++) [fences addObject:single];
    } else {
        for (int i = 0; i < 14; i++) [fences addObject:[ctx.dev newFence]];
    }

    id<MTLCommandBuffer> cb = [ctx.queue commandBuffer];

    // Pass 0: Drawless depth-only ClearPass calling useHeaps/useResources + updateFence(Fragment)
    {
        MTLRenderPassDescriptor *rp = [MTLRenderPassDescriptor new];
        rp.depthAttachment.texture = depthTex;
        rp.depthAttachment.loadAction = MTLLoadActionClear;
        rp.depthAttachment.clearDepth = 1.0;
        rp.depthAttachment.storeAction = MTLStoreActionStore;
        id<MTLRenderCommandEncoder> enc = [cb renderCommandEncoderWithDescriptor:rp];
        useRenderAll(enc, heap, res);
        [enc updateFence:fences[0] afterStages:MTLRenderStageFragment];
        [enc endEncoding];
    }

    // Pass 1: Draw initial pattern into texA
    {
        MTLRenderPassDescriptor *rp = [MTLRenderPassDescriptor new];
        rp.colorAttachments[0].texture = texA;
        rp.colorAttachments[0].loadAction = MTLLoadActionClear;
        rp.colorAttachments[0].clearColor = MTLClearColorMake(0, 0, 0, 0);
        rp.colorAttachments[0].storeAction = MTLStoreActionStore;
        id<MTLRenderCommandEncoder> enc = [cb renderCommandEncoderWithDescriptor:rp];
        if (perEncoder) useRenderAll(enc, heap, res);
        [enc waitForFence:fences[0] beforeStages:waitStages];
        [enc setRenderPipelineState:ctx.psoFill16];
        uint32_t mode = additiveBlend ? 1u : 0u;
        [enc setFragmentBytes:&mode length:sizeof(mode) atIndex:0];
        [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
        [enc updateFence:fences[1] afterStages:MTLRenderStageFragment];
        [enc endEncoding];
    }

    // Passes 2..11 (10 ping-pong passes; pass 11 writes texA)
    for (int p = 2; p <= 11; p++) {
        BOOL writeB = ((p & 1) == 0);
        id<MTLTexture> dst = writeB ? texB : texA;
        id<MTLBuffer> srcArg = writeB ? argA : argB;

        MTLRenderPassDescriptor *rp = [MTLRenderPassDescriptor new];
        rp.colorAttachments[0].texture = dst;
        rp.colorAttachments[0].loadAction = additiveBlend ? MTLLoadActionLoad : MTLLoadActionClear;
        if (!additiveBlend) rp.colorAttachments[0].clearColor = MTLClearColorMake(0, 0, 0, 0);
        rp.colorAttachments[0].storeAction = MTLStoreActionStore;
        id<MTLRenderCommandEncoder> enc = [cb renderCommandEncoderWithDescriptor:rp];
        if (perEncoder) useRenderAll(enc, heap, res);
        [enc waitForFence:fences[p - 1] beforeStages:waitStages];
        [enc setRenderPipelineState:additiveBlend ? ctx.psoBlend16 : ctx.psoPing16];
        [enc setFragmentBuffer:srcArg offset:0 atIndex:0];
        [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
        [enc updateFence:fences[p] afterStages:MTLRenderStageFragment];
        [enc endEncoding];
    }

    // Pass 12: Sample final texA into outTex (RGBA32Float)
    {
        MTLRenderPassDescriptor *rp = [MTLRenderPassDescriptor new];
        rp.colorAttachments[0].texture = outTex;
        rp.colorAttachments[0].loadAction = MTLLoadActionClear;
        rp.colorAttachments[0].clearColor = MTLClearColorMake(0, 0, 0, 0);
        rp.colorAttachments[0].storeAction = MTLStoreActionStore;
        id<MTLRenderCommandEncoder> enc = [cb renderCommandEncoderWithDescriptor:rp];
        if (perEncoder) useRenderAll(enc, heap, res);
        [enc waitForFence:fences[11] beforeStages:waitStages];
        [enc setRenderPipelineState:ctx.psoPass32];
        [enc setFragmentBuffer:argA offset:0 atIndex:0];
        [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
        [enc updateFence:fences[12] afterStages:MTLRenderStageFragment];
        [enc endEncoding];
    }

    NSUInteger bpr = 1024 * sizeof(RGBA32);
    id<MTLBuffer> rb = [ctx.dev newBufferWithLength:bpr * 1024 options:MTLResourceStorageModeShared];
    id<MTLBlitCommandEncoder> bl = [cb blitCommandEncoder];
    [bl waitForFence:fences[12]];
    [bl copyFromTexture:outTex sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0, 0, 0)
               sourceSize:MTLSizeMake(1024, 1024, 1) toBuffer:rb destinationOffset:0
      destinationBytesPerRow:bpr destinationBytesPerImage:bpr * 1024];
    [bl endEncoding];
    [cb commit];
    [cb waitUntilCompleted];

    double gpuUs = (cb.GPUEndTime - cb.GPUStartTime) * 1e6;
    const RGBA32 *got = (const RGBA32 *)rb.contents;
    uint64_t ok = 0, mis = 0;
    double rSum = 0.0;
    float rMin = INFINITY, rMax = -INFINITY;
    uint32_t badX = 0, badY = 0;
    RGBA32 badGot = {0}, badExp = {0};

    for (uint32_t y = 0; y < 1024; y++) {
        for (uint32_t x = 0; x < 1024; x++) {
            uint32_t pat = ((x >> 5) ^ (y >> 5)) & 3u;
            RGBA32 exp;
            if (additiveBlend) {
                float c = (float)(1u + pat) / 256.0f;
                exp = (RGBA32){89.0f * c, 0.0f, 0.0f, 1.0f};
            } else {
                float r = (float)pat * 0.0625f + 0.6875f;
                exp = (RGBA32){r, 0.25f, 0.50f, 1.0f};
            }
            RGBA32 g = got[(size_t)y * 1024 + x];
            rSum += g.r;
            if (g.r < rMin) rMin = g.r;
            if (g.r > rMax) rMax = g.r;
            float e = fmaxf(fmaxf(fabsf(g.r - exp.r), fabsf(g.g - exp.g)),
                            fmaxf(fabsf(g.b - exp.b), fabsf(g.a - exp.a)));
            if (e <= 2e-3f) {
                ok++;
            } else {
                if (mis == 0) {
                    badX = x; badY = y; badGot = g; badExp = exp;
                }
                mis++;
            }
        }
    }
    double rMean = rSum / (1024.0 * 1024.0);
    BOOL passed = (mis == 0 && cb.status == MTLCommandBufferStatusCompleted);
    if (passed) {
        printf("%-38s [r%d] gpu=%7.1fus ok=%llu mis=0 R=[%.4f..%.4f mean=%.4f] [PASS]\n",
               label, runIdx, gpuUs, (unsigned long long)ok, rMin, rMax, rMean);
    } else {
        printf("%-38s [r%d] status=%ld gpu=%7.1fus ok=%llu mis=%llu R=[%.4f..%.4f mean=%.4f] @(%u,%u) got=(%.4f,%.4f,%.4f,%.4f) exp=(%.4f,%.4f,%.4f,%.4f) [FAIL]\n",
               label, runIdx, (long)cb.status, gpuUs, (unsigned long long)ok, (unsigned long long)mis,
               rMin, rMax, rMean, badX, badY, badGot.r, badGot.g, badGot.b, badGot.a,
               badExp.r, badExp.g, badExp.b, badExp.a);
    }
    return passed;
}

static BOOL runCasePair(FenceCtx *ctx, const char *label, MTLRenderStages waitStages,
                        BOOL reuseFence, BOOL perEncoder, BOOL includeExtra148,
                        BOOL additiveBlend, ProbePlacementMode placement) {
    BOOL p0 = runSequenceOnce(ctx, label, waitStages, reuseFence, perEncoder, includeExtra148, additiveBlend, placement, 0);
    BOOL p1 = runSequenceOnce(ctx, label, waitStages, reuseFence, perEncoder, includeExtra148, additiveBlend, placement, 1);
    return p0 && p1;
}

int main(void) {
    int rc = 0;
    @autoreleasepool {
        id<MTLDevice> dev = MTLCreateSystemDefaultDevice();
        if (!dev) return 2;
        printf("Device: %s\n", dev.name.UTF8String);

        MTLCompileOptions *opts = [MTLCompileOptions new];
        opts.languageVersion = MTLLanguageVersion3_1;
        NSError *err = nil;
        id<MTLLibrary> lib = [dev newLibraryWithSource:kFenceShaderSource options:opts error:&err];
        if (!lib) {
            fprintf(stderr, "Compile err: %s\n", err.localizedDescription.UTF8String);
            return 3;
        }

        FenceCtx *ctx = [FenceCtx new];
        ctx.dev = dev;
        ctx.queue = [dev newCommandQueue];
        ctx.psoFill16 = makeRPSO(dev, lib, @"fillPass1FS", MTLPixelFormatRGBA16Float, NO);
        ctx.psoPing16 = makeRPSO(dev, lib, @"pingPongAddFS", MTLPixelFormatRGBA16Float, NO);
        ctx.psoBlend16 = makeRPSO(dev, lib, @"samplePassthroughFS", MTLPixelFormatRGBA16Float, YES);
        ctx.psoPass32 = makeRPSO(dev, lib, @"samplePassthroughFS", MTLPixelFormatRGBA32Float, NO);
        ctx.fnPing = [lib newFunctionWithName:@"pingPongAddFS"];

        NSMutableArray<id<MTLResource>> *extras = [NSMutableArray arrayWithCapacity:148];
        for (int i = 0; i < 100; i++) [extras addObject:makeSmallExtraTex(dev)];
        for (int i = 0; i < 48; i++) {
            [extras addObject:[dev newBufferWithLength:4096
                                               options:(MTLResourceStorageModePrivate | MTLResourceHazardTrackingModeUntracked)]];
        }
        ctx.extraRes = extras;

        MTLRenderStages preRaster = MTLRenderStageVertex | MTLRenderStageObject | MTLRenderStageMesh;
        MTLRenderStages allStages = preRaster | MTLRenderStageFragment;

        BOOL req = YES;
        req &= runCasePair(ctx, "F1  reuseFence PreRaster perEnc=NO", preRaster, YES, NO, NO, NO, ProbePlacementDedicated);
        req &= runCasePair(ctx, "F2a reuseFence Vertex    perEnc=NO", MTLRenderStageVertex, YES, NO, NO, NO, ProbePlacementDedicated);
        req &= runCasePair(ctx, "F2b reuseFence Fragment  perEnc=NO", MTLRenderStageFragment, YES, NO, NO, NO, ProbePlacementDedicated);
        req &= runCasePair(ctx, "F2c reuseFence Vtx|Frag  perEnc=NO", MTLRenderStageVertex | MTLRenderStageFragment, YES, NO, NO, NO, ProbePlacementDedicated);
        req &= runCasePair(ctx, "F2d reuseFence All4Stg   perEnc=NO", allStages, YES, NO, NO, NO, ProbePlacementDedicated);
        req &= runCasePair(ctx, "F3  reuseFence PreRaster perEnc=YES", preRaster, YES, YES, NO, NO, ProbePlacementDedicated);
        req &= runCasePair(ctx, "F4  distinctF  PreRaster perEnc=NO", preRaster, NO, NO, NO, NO, ProbePlacementDedicated);
        req &= runCasePair(ctx, "F5  reuseF+148 PreRaster perEnc=NO", preRaster, YES, NO, YES, NO, ProbePlacementDedicated);
        req &= runCasePair(ctx, "F5p reuseF+148 PreRaster perEnc=YES", preRaster, YES, YES, YES, NO, ProbePlacementDedicated);

        // Expected driver bug demonstration when omitting per-encoder useResources:
        (void)runCasePair(ctx, "F6A blendPre   PreRaster perEnc=NO", preRaster, YES, NO, NO, YES, ProbePlacementDedicated);
        (void)runCasePair(ctx, "F6B blendVF    Vtx|Frag  perEnc=NO", MTLRenderStageVertex | MTLRenderStageFragment, YES, NO, NO, YES, ProbePlacementDedicated);
        req &= runCasePair(ctx, "F6C blendPer   PreRaster perEnc=YES", preRaster, YES, YES, NO, YES, ProbePlacementDedicated);

        // Placed MTLHeap audit: useHeaps: only vs useHeaps: + useResources:
        BOOL f7a = runCasePair(ctx, "F7A placedHeap useHeapsOnly perEnc=YES", preRaster, YES, YES, NO, YES, ProbePlacementHeapOnly);
        BOOL f7b = runCasePair(ctx, "F7B placedHeap useHeaps+Res perEnc=YES", preRaster, YES, YES, NO, YES, ProbePlacementHeapAndResources);
        req &= f7b;

        printf("F7A_PLACED_HEAP_ONLY=%s CRITICAL_CHECK=%s\n", f7a ? "PASS" : "FAIL", req ? "PASS" : "FAIL");
        rc = req ? 0 : 1;
    }
    return rc;
}
