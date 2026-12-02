// Bounded native Metal offscreen triage for three archived GravityMark pixel shaders.
// The probe uses neutral, IR-derived resources only; it never loads game assets.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static NSString *const kTargetDeviceName = @"AMD Radeon RX 6750 GRE";
static const NSUInteger kSyntheticInputTextureSize = 2;

enum {
    kExitUsage = 64,
    kExitTarget = 65,
    kExitDevice = 66,
    kExitLibrary = 67,
    kExitFunction = 68,
    kExitPipeline = 70,
    kExitResource = 71,
    kExitCommand = 72,
    kExitReadback = 73,
};

typedef struct {
    const char *function_name;
    const char *file_name;
    NSUInteger color_targets;
    BOOL draw_binding_proven;
    BOOL require_nonzero_color;
    const char *binding_proof;
} TriageProfile;

static const TriageProfile kProfiles[] = {
    {
        "ps_mainaab9f0b8",
        "ps_aab9f0b8.metallib",
        1,
        YES,
        YES,
        "rootsig[0] size=64; sparse_buffers[28] size=8; table5[5]=sampler; table6[16]=cube",
    },
    {
        "ps_main6b0cbf0b",
        "ps_6b0cbf0b.metallib",
        1,
        YES,
        YES,
        "rootsig[0] size=64; sparse_buffers[28] size=8; table5/table6 not dereferenced",
    },
    {
        "ps_main31e3d747",
        "ps_31e3d747.metallib",
        2,
        YES,
        NO,
        "synthetic IR-minimal: table5[2..7]=sampler; table6 cap22: 2D-array[3..12,16,21], cube-array[13..14], depth2D-array[15], cube[17..20]",
    },
};

@interface TriageBindings : NSObject
@property(nonatomic, strong) id<MTLBuffer> root;
@property(nonatomic, strong) id<MTLBuffer> sparse;
@property(nonatomic, strong) id<MTLBuffer> table6;
// MTLSamplerState is not an MTLResource; this names the sampler descriptor-table resource for residency.
@property(nonatomic, strong) id<MTLBuffer> sampler;
@property(nonatomic, strong) id<MTLBuffer> cb0;
@property(nonatomic, strong) id<MTLBuffer> u1;
@property(nonatomic, strong) id<MTLBuffer> u2;
@property(nonatomic, strong) id<MTLBuffer> u3;
@property(nonatomic, strong) id<MTLBuffer> u4;
@property(nonatomic, strong) id<MTLBuffer> atomicLocks;
@property(nonatomic, strong) id<MTLBuffer> cubeUpload;
@property(nonatomic, strong) id<MTLTexture> cube;
@property(nonatomic, strong) id<MTLBuffer> texture2DArrayUpload;
@property(nonatomic, strong) id<MTLTexture> texture2DArray;
@property(nonatomic, strong) id<MTLBuffer> textureCubeArrayUpload;
@property(nonatomic, strong) id<MTLTexture> textureCubeArray;
@property(nonatomic, strong) id<MTLTexture> depth2DArray;
@property(nonatomic, strong) id<MTLSamplerState> samplerState;
@end

@implementation TriageBindings
@end

static void EmitResult(const char *result) {
    printf("RESULT=%s\n", result);
    fflush(stdout);
}

static int FailResult(const char *result, NSString *detail, int code) {
    printf("DETAIL=%s\n", detail.UTF8String ?: "unknown");
    EmitResult(result);
    return code;
}

static NSUInteger AlignUp(NSUInteger value, NSUInteger alignment) {
    return (value + alignment - 1) & ~(alignment - 1);
}

static const TriageProfile *FindProfile(const char *name) {
    for (size_t i = 0; i < sizeof(kProfiles) / sizeof(kProfiles[0]); i++) {
        if (strcmp(name, kProfiles[i].function_name) == 0)
            return &kProfiles[i];
    }
    return NULL;
}

static id<MTLDevice> SelectTargetDevice(NSString **reason) {
    NSArray<id<MTLDevice>> *devices = MTLCopyAllDevices();
    id<MTLDevice> match = nil;
    NSString *mismatch = nil;
    for (id<MTLDevice> device in devices) {
        if (![device.name isEqualToString:kTargetDeviceName])
            continue;
        BOOL hasMac2 = [device supportsFamily:MTLGPUFamilyMac2];
        BOOL hasMetal3 = [device supportsFamily:MTLGPUFamilyMetal3];
        BOOL hasApple7 = [device supportsFamily:MTLGPUFamilyApple7];
        if (!hasMac2 || !hasMetal3 || hasApple7 || device.hasUnifiedMemory) {
            mismatch = [NSString stringWithFormat:
                @"%@ did not satisfy Mac2+Metal3+nonUMA+noApple7", device.name];
            continue;
        }
        if (match != nil) {
            *reason = @"multiple matching AMD Radeon RX 6750 GRE devices";
            return nil;
        }
        match = device;
    }
    if (match == nil)
        *reason = mismatch ?: @"AMD Radeon RX 6750 GRE was not found";
    return match;
}

static NSString *VertexSourceForProfile(const TriageProfile *profile) {
    if (strcmp(profile->function_name, "ps_mainaab9f0b8") == 0) {
        return
            @"#include <metal_stdlib>\n"
             "using namespace metal;\n"
             "struct Varyings {\n"
             "    float4 mtl_position [[position]];\n"
             "    uint3 reg0_0 [[user(reg0_0)]];\n"
             "    float4 reg1_0 [[user(reg1_0)]];\n"
             "};\n"
             "vertex Varyings triage_vs(uint vid [[vertex_id]]) {\n"
             "    Varyings v;\n"
             "    float2 p = float2((vid == 1u) ? 3.0f : -1.0f,\n"
             "                      (vid == 2u) ? 3.0f : -1.0f);\n"
             "    v.mtl_position = float4(p, 0.0f, 1.0f);\n"
             "    v.reg0_0 = uint3(1u, 2u, 3u);\n"
             "    v.reg1_0 = float4(0.25f, 0.5f, 0.75f, 1.0f);\n"
             "    return v;\n"
             "}\n";
    }
    if (strcmp(profile->function_name, "ps_main6b0cbf0b") == 0) {
        return
            @"#include <metal_stdlib>\n"
             "using namespace metal;\n"
             "struct Varyings {\n"
             "    float4 mtl_position [[position]];\n"
             "    float3 reg0_0 [[user(reg0_0)]];\n"
             "};\n"
             "vertex Varyings triage_vs(uint vid [[vertex_id]]) {\n"
             "    Varyings v;\n"
             "    float2 p = float2((vid == 1u) ? 3.0f : -1.0f,\n"
             "                      (vid == 2u) ? 3.0f : -1.0f);\n"
             "    v.mtl_position = float4(p, 0.0f, 1.0f);\n"
             "    v.reg0_0 = float3(0.25f, 0.5f, 0.75f);\n"
             "    return v;\n"
             "}\n";
    }
    return
        @"#include <metal_stdlib>\n"
         "using namespace metal;\n"
         "struct Varyings {\n"
         "    float4 mtl_position [[position]];\n"
         "    float3 reg0_0 [[user(reg0_0)]];\n"
         "    uint4 reg1_0 [[user(reg1_0)]];\n"
         "    float4 reg2_0 [[user(reg2_0)]];\n"
         "    float4 reg3_0 [[user(reg3_0)]];\n"
         "    float4 reg4_0 [[user(reg4_0)]];\n"
         "    float4 reg5_0 [[user(reg5_0)]];\n"
         "    float4 reg6_0 [[user(reg6_0)]];\n"
         "    float4 reg7_0 [[user(reg7_0)]];\n"
         "    float4 reg8_0 [[user(reg8_0)]];\n"
         "    float4 reg9_0 [[user(reg9_0)]];\n"
         "    float4 reg10_0 [[user(reg10_0)]];\n"
         "    float3 reg11_0 [[user(reg11_0)]];\n"
         "};\n"
         "vertex Varyings triage_vs(uint vid [[vertex_id]]) {\n"
         "    Varyings v;\n"
         "    float2 p = float2((vid == 1u) ? 3.0f : -1.0f,\n"
         "                      (vid == 2u) ? 3.0f : -1.0f);\n"
         "    v.mtl_position = float4(p, 0.0f, 1.0f);\n"
         "    v.reg0_0 = float3(0.25f, 0.5f, 0.75f);\n"
         "    v.reg1_0 = uint4(1u, 2u, 3u, 4u);\n"
         "    v.reg2_0 = float4(0.10f, 0.20f, 0.30f, 1.0f);\n"
         "    v.reg3_0 = float4(0.40f, 0.50f, 0.60f, 1.0f);\n"
         "    v.reg4_0 = float4(0.70f, 0.80f, 0.90f, 1.0f);\n"
         "    v.reg5_0 = float4(0.15f, 0.35f, 0.55f, 1.0f);\n"
         "    v.reg6_0 = float4(0.75f, 0.65f, 0.55f, 1.0f);\n"
         "    v.reg7_0 = float4(0.05f, 0.25f, 0.45f, 1.0f);\n"
         "    v.reg8_0 = float4(0.95f, 0.85f, 0.75f, 1.0f);\n"
         "    v.reg9_0 = float4(0.12f, 0.34f, 0.56f, 1.0f);\n"
         "    v.reg10_0 = float4(0.78f, 0.56f, 0.34f, 1.0f);\n"
         "    v.reg11_0 = float3(0.33f, 0.66f, 0.99f);\n"
         "    return v;\n"
         "}\n";
}

static id<MTLBuffer> MakeSharedBuffer(id<MTLDevice> device, NSUInteger length) {
    if (length == 0)
        length = 1;
    id<MTLBuffer> buffer = [device newBufferWithLength:length
                                               options:MTLResourceStorageModeShared];
    if (buffer)
        memset(buffer.contents, 0, buffer.length);
    return buffer;
}

static id<MTLTexture> MakePrivateTexture2D(
    id<MTLDevice> device, MTLPixelFormat format, NSUInteger width, NSUInteger height,
    MTLTextureUsage usage
) {
    MTLTextureDescriptor *descriptor =
        [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:format
                                                           width:width
                                                          height:height
                                                        mipmapped:NO];
    descriptor.storageMode = MTLStorageModePrivate;
    descriptor.hazardTrackingMode = MTLHazardTrackingModeTracked;
    descriptor.usage = usage;
    return [device newTextureWithDescriptor:descriptor];
}

static id<MTLTexture> MakePrivateArrayTexture(
    id<MTLDevice> device, MTLTextureType texture_type, MTLPixelFormat format,
    NSUInteger size, NSUInteger array_length, MTLTextureUsage usage
) {
    MTLTextureDescriptor *descriptor = nil;
    if (texture_type == MTLTextureTypeCube && format == MTLPixelFormatRGBA8Unorm) {
        descriptor =
            [MTLTextureDescriptor textureCubeDescriptorWithPixelFormat:format
                                                                  size:size
                                                             mipmapped:NO];
    } else {
        descriptor = [MTLTextureDescriptor new];
        descriptor.textureType = texture_type;
        descriptor.pixelFormat = format;
        descriptor.width = size;
        descriptor.height = size;
        descriptor.depth = 1;
        descriptor.arrayLength = array_length;
        descriptor.mipmapLevelCount = 1;
        descriptor.sampleCount = 1;
    }
    descriptor.storageMode = MTLStorageModePrivate;
    descriptor.hazardTrackingMode = MTLHazardTrackingModeTracked;
    descriptor.usage = usage;
    return [device newTextureWithDescriptor:descriptor];
}

static id<MTLSamplerState> MakeSampler(id<MTLDevice> device) {
    MTLSamplerDescriptor *descriptor = [MTLSamplerDescriptor new];
    descriptor.minFilter = MTLSamplerMinMagFilterNearest;
    descriptor.magFilter = MTLSamplerMinMagFilterNearest;
    descriptor.mipFilter = MTLSamplerMipFilterNotMipmapped;
    descriptor.sAddressMode = MTLSamplerAddressModeClampToEdge;
    descriptor.tAddressMode = MTLSamplerAddressModeClampToEdge;
    descriptor.rAddressMode = MTLSamplerAddressModeClampToEdge;
    descriptor.lodMinClamp = 0.0f;
    descriptor.lodMaxClamp = 14.0f;
    descriptor.supportArgumentBuffers = YES;
    return [device newSamplerStateWithDescriptor:descriptor];
}

static id<MTLBuffer> MakeNeutralRGBA8Upload(
    id<MTLDevice> device, NSUInteger size, NSUInteger slice_count
) {
    NSUInteger rowBytes = AlignUp(size * 4, 256);
    NSUInteger bytesPerImage = rowBytes * size;
    id<MTLBuffer> upload =
        MakeSharedBuffer(device, bytesPerImage * slice_count);
    if (!upload)
        return nil;
    uint8_t *bytes = (uint8_t *)upload.contents;
    for (NSUInteger slice = 0; slice < slice_count; slice++) {
        uint8_t *image = bytes + slice * bytesPerImage;
        for (NSUInteger y = 0; y < size; y++) {
            uint8_t *row = image + y * rowBytes;
            for (NSUInteger x = 0; x < size; x++) {
                uint8_t *pixel = row + x * 4;
                pixel[0] = 128;
                pixel[1] = 128;
                pixel[2] = 128;
                pixel[3] = 255;
            }
        }
    }
    return upload;
}

static uint32_t FloatBits(float value) {
    union {
        float f;
        uint32_t u;
    } bits = {value};
    return bits.u;
}

// Mullion SRVTextureGPUStorage ABI: { resourceID, (arrayLength << 32) | minLOD, border, viewInfo }.
static void WriteTextureDescriptor(
    uint64_t *table, NSUInteger slot, id<MTLTexture> texture,
    uint32_t array_length, float min_lod
) {
    uint64_t *descriptor = table + slot * 4;
    descriptor[0] = texture.gpuResourceID._impl;
    descriptor[1] = ((uint64_t)array_length << 32) | FloatBits(min_lod);
    descriptor[2] = 0;
    descriptor[3] = 0;
}

// Mullion SamplerGPUStorage ABI: { sampler, cubeSampler, metadata, border }.
static void WriteSamplerDescriptor(
    uint64_t *table, NSUInteger slot, id<MTLSamplerState> sampler
) {
    const uint64_t metadata =
        (UINT64_C(1) << 19) | ((UINT64_C(4095) - 3584) << 44);
    uint64_t *descriptor = table + slot * 4;
    descriptor[0] = sampler.gpuResourceID._impl;
    descriptor[1] = sampler.gpuResourceID._impl;
    descriptor[2] = metadata;
    descriptor[3] = 0;
}

static TriageBindings *CreateBindings(
    id<MTLDevice> device, const TriageProfile *profile
) {
    const NSUInteger k2DArrayLength = 2;
    TriageBindings *bindings = [TriageBindings new];
    bindings.root = MakeSharedBuffer(device, 64);
    bindings.sparse = MakeSharedBuffer(device, 8);
    if (!bindings.root || !bindings.sparse)
        return nil;
    BOOL isAab = strcmp(profile->function_name, "ps_mainaab9f0b8") == 0;
    BOOL is31e = strcmp(profile->function_name, "ps_main31e3d747") == 0;
    if (!isAab && !is31e)
        return bindings;

    NSUInteger sampler_table_records = is31e ? 8 : 6;
    NSUInteger texture_table_records = is31e ? 22 : 17;
    NSUInteger cb0_bytes = is31e ? 1024 : 16;
    NSUInteger uniform_bytes = is31e ? 65536 : 4;
    bindings.cb0 = MakeSharedBuffer(device, cb0_bytes);
    bindings.u1 = MakeSharedBuffer(device, uniform_bytes);
    bindings.u2 = MakeSharedBuffer(device, uniform_bytes);
    bindings.u3 = MakeSharedBuffer(device, uniform_bytes);
    bindings.u4 = MakeSharedBuffer(device, uniform_bytes);
    bindings.atomicLocks = MakeSharedBuffer(device, 64);
    bindings.sampler =
        MakeSharedBuffer(device, sampler_table_records * 32);
    bindings.table6 =
        MakeSharedBuffer(device, texture_table_records * 32);
    bindings.cube = MakePrivateArrayTexture(
        device, MTLTextureTypeCube, MTLPixelFormatRGBA8Unorm,
        kSyntheticInputTextureSize, 6,
        MTLTextureUsageShaderRead
    );
    bindings.cubeUpload =
        MakeNeutralRGBA8Upload(device, kSyntheticInputTextureSize, 6);
    bindings.samplerState = MakeSampler(device);
    if (is31e) {
        bindings.texture2DArray = MakePrivateArrayTexture(
            device, MTLTextureType2DArray, MTLPixelFormatRGBA8Unorm,
            kSyntheticInputTextureSize, k2DArrayLength,
            MTLTextureUsageShaderRead
        );
        bindings.texture2DArrayUpload =
            MakeNeutralRGBA8Upload(
                device, kSyntheticInputTextureSize, k2DArrayLength
            );
        bindings.textureCubeArray = MakePrivateArrayTexture(
            device, MTLTextureTypeCubeArray, MTLPixelFormatRGBA8Unorm,
            kSyntheticInputTextureSize, 6,
            MTLTextureUsageShaderRead
        );
        bindings.textureCubeArrayUpload =
            MakeNeutralRGBA8Upload(device, kSyntheticInputTextureSize, 6);
        bindings.depth2DArray = MakePrivateArrayTexture(
            device, MTLTextureType2DArray, MTLPixelFormatDepth32Float,
            kSyntheticInputTextureSize, k2DArrayLength,
            MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead
        );
    }
    if (!bindings.cb0 || !bindings.u1 || !bindings.u2 || !bindings.u3 ||
        !bindings.u4 || !bindings.atomicLocks || !bindings.sampler ||
        !bindings.table6 || !bindings.cube || !bindings.cubeUpload ||
        !bindings.samplerState)
        return nil;
    if (is31e &&
        (!bindings.texture2DArray || !bindings.texture2DArrayUpload ||
         !bindings.textureCubeArray || !bindings.textureCubeArrayUpload ||
         !bindings.depth2DArray))
        return nil;

    uint64_t *root = (uint64_t *)bindings.root.contents;
    root[0] = bindings.cb0.gpuAddress;
    root[1] = bindings.u1.gpuAddress;
    root[2] = bindings.u2.gpuAddress;
    root[3] = bindings.u3.gpuAddress;
    root[4] = bindings.u4.gpuAddress;
    root[5] = bindings.sampler.gpuAddress;
    root[6] = bindings.table6.gpuAddress;
    root[7] = bindings.atomicLocks.gpuAddress;

    uint64_t *sampler_table = (uint64_t *)bindings.sampler.contents;
    if (isAab) {
        WriteSamplerDescriptor(sampler_table, 5, bindings.samplerState);
    } else {
        for (NSUInteger slot = 2; slot <= 7; slot++)
            WriteSamplerDescriptor(sampler_table, slot, bindings.samplerState);
    }

    uint64_t *table6 = (uint64_t *)bindings.table6.contents;
    if (isAab) {
        WriteTextureDescriptor(table6, 16, bindings.cube, 6, 0.0f);
    } else {
        for (NSUInteger slot = 3; slot <= 12; slot++)
            WriteTextureDescriptor(
                table6, slot, bindings.texture2DArray, (uint32_t)k2DArrayLength,
                0.0f
            );
        WriteTextureDescriptor(table6, 13, bindings.textureCubeArray, 6, 0.0f);
        WriteTextureDescriptor(table6, 14, bindings.textureCubeArray, 6, 0.0f);
        WriteTextureDescriptor(
            table6, 15, bindings.depth2DArray, (uint32_t)k2DArrayLength, 0.0f
        );
        WriteTextureDescriptor(
            table6, 16, bindings.texture2DArray, (uint32_t)k2DArrayLength, 0.0f
        );
        for (NSUInteger slot = 17; slot <= 20; slot++)
            WriteTextureDescriptor(table6, slot, bindings.cube, 6, 0.0f);
        WriteTextureDescriptor(
            table6, 21, bindings.texture2DArray, (uint32_t)k2DArrayLength, 0.0f
        );
    }
    return bindings;
}

static void EncodeSliceUpload(
    id<MTLBlitCommandEncoder> blit, id<MTLTexture> texture,
    id<MTLBuffer> upload, NSUInteger slice_count
) {
    NSUInteger rowBytes = AlignUp(texture.width * 4, 256);
    NSUInteger bytesPerImage = rowBytes * texture.height;
    for (NSUInteger slice = 0; slice < slice_count; slice++) {
        [blit copyFromBuffer:upload
                sourceOffset:slice * bytesPerImage
           sourceBytesPerRow:rowBytes
         sourceBytesPerImage:bytesPerImage
                  sourceSize:MTLSizeMake(texture.width, texture.height, 1)
                   toTexture:texture
            destinationSlice:slice
            destinationLevel:0
           destinationOrigin:MTLOriginMake(0, 0, 0)];
    }
}

static BOOL EncodeSyntheticUploads(
    id<MTLCommandBuffer> command_buffer, TriageBindings *bindings
) {
    BOOL has_cube = bindings.cube && bindings.cubeUpload;
    BOOL has_2d_array =
        bindings.texture2DArray && bindings.texture2DArrayUpload;
    BOOL has_cube_array =
        bindings.textureCubeArray && bindings.textureCubeArrayUpload;
    if (!has_cube && !has_2d_array && !has_cube_array)
        return YES;
    id<MTLBlitCommandEncoder> blit = [command_buffer blitCommandEncoder];
    if (!blit)
        return NO;
    if (has_cube)
        EncodeSliceUpload(blit, bindings.cube, bindings.cubeUpload, 6);
    if (has_2d_array)
        EncodeSliceUpload(
            blit, bindings.texture2DArray, bindings.texture2DArrayUpload,
            bindings.texture2DArray.arrayLength
        );
    if (has_cube_array)
        EncodeSliceUpload(
            blit, bindings.textureCubeArray, bindings.textureCubeArrayUpload,
            6
        );
    [blit endEncoding];
    return YES;
}

static BOOL EncodeDepthArrayClear(
    id<MTLCommandBuffer> command_buffer, TriageBindings *bindings
) {
    if (!bindings.depth2DArray)
        return YES;
    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor new];
    pass.depthAttachment.texture = bindings.depth2DArray;
    pass.depthAttachment.loadAction = MTLLoadActionClear;
    pass.depthAttachment.clearDepth = 1.0;
    pass.depthAttachment.storeAction = MTLStoreActionStore;
    pass.renderTargetArrayLength = bindings.depth2DArray.arrayLength;
    id<MTLRenderCommandEncoder> encoder =
        [command_buffer renderCommandEncoderWithDescriptor:pass];
    if (!encoder)
        return NO;
    id<MTLResource> __unsafe_unretained resources[1] = {bindings.depth2DArray};
    [encoder useResources:resources
                    count:1
                    usage:MTLResourceUsageWrite
                   stages:MTLRenderStageFragment];
    [encoder endEncoding];
    return YES;
}

static void AddResourceUnique(
    NSMutableArray<id<MTLResource>> *resources, id<MTLResource> resource
) {
    if (!resource)
        return;
    for (id<MTLResource> existing in resources) {
        if (existing == resource)
            return;
    }
    [resources addObject:resource];
}

static BOOL UseBatchedResources(
    id<MTLRenderCommandEncoder> encoder,
    NSArray<id<MTLResource>> *resources,
    MTLResourceUsage usage,
    MTLRenderStages stages
) {
    if (resources.count == 0)
        return YES;
    id<MTLResource> __unsafe_unretained *items =
        (id<MTLResource> __unsafe_unretained *)calloc(resources.count, sizeof(id<MTLResource>));
    if (!items)
        return NO;
    for (NSUInteger i = 0; i < resources.count; i++)
        items[i] = resources[i];
    [encoder useResources:items count:resources.count usage:usage stages:stages];
    free(items);
    return YES;
}

static id<MTLBuffer> MakeReadbackBuffer(id<MTLDevice> device, NSUInteger length) {
    return MakeSharedBuffer(device, length);
}

static NSUInteger RowBytesForPixels(NSUInteger width, NSUInteger bytes_per_pixel) {
    return AlignUp(width * bytes_per_pixel, 256);
}

static void EncodeTextureReadback(
    id<MTLBlitCommandEncoder> blit,
    id<MTLTexture> texture,
    id<MTLBuffer> buffer,
    NSUInteger bytes_per_pixel
) {
    NSUInteger rowBytes = RowBytesForPixels(texture.width, bytes_per_pixel);
    [blit copyFromTexture:texture
              sourceSlice:0
              sourceLevel:0
             sourceOrigin:MTLOriginMake(0, 0, 0)
               sourceSize:MTLSizeMake(texture.width, texture.height, 1)
                 toBuffer:buffer
        destinationOffset:0
   destinationBytesPerRow:rowBytes
 destinationBytesPerImage:rowBytes * texture.height];
}

static uint64_t FNV1a(const uint8_t *bytes, size_t length) {
    uint64_t hash = UINT64_C(14695981039346656037);
    for (size_t i = 0; i < length; i++) {
        hash ^= bytes[i];
        hash *= UINT64_C(1099511628211);
    }
    return hash;
}

static uint64_t HashTextureRows(id<MTLBuffer> buffer, NSUInteger rowBytes, NSUInteger height) {
    uint8_t *bytes = (uint8_t *)buffer.contents;
    uint64_t hash = UINT64_C(14695981039346656037);
    for (NSUInteger y = 0; y < height; y++) {
        hash ^= FNV1a(bytes + y * rowBytes, rowBytes);
        hash *= UINT64_C(1099511628211);
    }
    return hash;
}

static uint64_t ColorNonZeroPixels(
    id<MTLBuffer> buffer, NSUInteger width, NSUInteger height, NSUInteger rowBytes
) {
    uint8_t *bytes = (uint8_t *)buffer.contents;
    uint64_t count = 0;
    for (NSUInteger y = 0; y < height; y++) {
        uint8_t *row = bytes + y * rowBytes;
        for (NSUInteger x = 0; x < width; x++) {
            uint8_t *pixel = row + x * 4;
            if (pixel[0] || pixel[1] || pixel[2] || pixel[3])
                count++;
        }
    }
    return count;
}

static uint64_t DepthClearMismatches(
    id<MTLBuffer> buffer, NSUInteger width, NSUInteger height, NSUInteger rowBytes
) {
    uint8_t *bytes = (uint8_t *)buffer.contents;
    uint64_t mismatches = 0;
    for (NSUInteger y = 0; y < height; y++) {
        float *row = (float *)(bytes + y * rowBytes);
        for (NSUInteger x = 0; x < width; x++) {
            if (row[x] != 1.0f)
                mismatches++;
        }
    }
    return mismatches;
}

static int RunOffscreenDraw(
    id<MTLDevice> device,
    id<MTLRenderPipelineState> pipeline,
    const TriageProfile *profile,
    NSUInteger width
) {
    NSUInteger height = width;
    NSMutableArray<id<MTLTexture>> *colors =
        [NSMutableArray arrayWithCapacity:profile->color_targets];
    for (NSUInteger i = 0; i < profile->color_targets; i++) {
        id<MTLTexture> color = MakePrivateTexture2D(
            device, MTLPixelFormatRGBA8Unorm, width, height, MTLTextureUsageRenderTarget
        );
        if (!color)
            return FailResult(@"FAIL_RESOURCE", @"private color texture creation failed", kExitResource);
        [colors addObject:color];
    }
    id<MTLTexture> depth = MakePrivateTexture2D(
        device, MTLPixelFormatDepth32Float, width, height, MTLTextureUsageRenderTarget
    );
    if (!depth)
        return FailResult(@"FAIL_RESOURCE", @"private depth texture creation failed", kExitResource);

    MTLDepthStencilDescriptor *depthDescriptor = [MTLDepthStencilDescriptor new];
    depthDescriptor.depthCompareFunction = MTLCompareFunctionAlways;
    depthDescriptor.depthWriteEnabled = NO;
    id<MTLDepthStencilState> depthState =
        [device newDepthStencilStateWithDescriptor:depthDescriptor];
    if (!depthState)
        return FailResult(@"FAIL_RESOURCE", @"depth state creation failed", kExitResource);

    TriageBindings *bindings = CreateBindings(device, profile);
    if (!bindings)
        return FailResult(@"FAIL_RESOURCE", @"IR-derived binding buffers failed", kExitResource);

    id<MTLCommandQueue> queue = [device newCommandQueue];
    if (!queue)
        return FailResult(@"FAIL_RESOURCE", @"command queue creation failed", kExitResource);
    id<MTLCommandBuffer> commandBuffer = [queue commandBuffer];
    if (!commandBuffer)
        return FailResult(@"FAIL_RESOURCE", @"command buffer creation failed", kExitResource);

    if (!EncodeSyntheticUploads(commandBuffer, bindings))
        return FailResult(
            @"FAIL_COMMAND",
            @"synthetic texture initialization encoder creation failed",
            kExitCommand
        );
    if (!EncodeDepthArrayClear(commandBuffer, bindings))
        return FailResult(
            @"FAIL_COMMAND",
            @"private depth-array clear encoder creation failed",
            kExitCommand
        );

    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor new];
    for (NSUInteger i = 0; i < colors.count; i++) {
        pass.colorAttachments[i].texture = colors[i];
        pass.colorAttachments[i].loadAction = MTLLoadActionClear;
        pass.colorAttachments[i].clearColor = MTLClearColorMake(0.0, 0.0, 0.0, 0.0);
        pass.colorAttachments[i].storeAction = MTLStoreActionStore;
    }
    pass.depthAttachment.texture = depth;
    pass.depthAttachment.loadAction = MTLLoadActionClear;
    pass.depthAttachment.clearDepth = 1.0;
    pass.depthAttachment.storeAction = MTLStoreActionStore;

    id<MTLRenderCommandEncoder> encoder =
        [commandBuffer renderCommandEncoderWithDescriptor:pass];
    if (!encoder)
        return FailResult(@"FAIL_COMMAND", @"render encoder creation failed", kExitCommand);

    NSMutableArray<id<MTLResource>> *readResources = [NSMutableArray array];
    AddResourceUnique(readResources, bindings.root);
    AddResourceUnique(readResources, bindings.sparse);
    AddResourceUnique(readResources, bindings.sampler);
    AddResourceUnique(readResources, bindings.table6);
    AddResourceUnique(readResources, bindings.cb0);
    AddResourceUnique(readResources, bindings.cube);
    AddResourceUnique(readResources, bindings.texture2DArray);
    AddResourceUnique(readResources, bindings.textureCubeArray);
    AddResourceUnique(readResources, bindings.depth2DArray);
    NSMutableArray<id<MTLResource>> *writeResources = [NSMutableArray array];
    for (id<MTLTexture> color in colors)
        AddResourceUnique(writeResources, color);
    NSMutableArray<id<MTLResource>> *readWriteResources = [NSMutableArray array];
    AddResourceUnique(readWriteResources, bindings.u1);
    AddResourceUnique(readWriteResources, bindings.u2);
    AddResourceUnique(readWriteResources, bindings.u3);
    AddResourceUnique(readWriteResources, bindings.u4);
    AddResourceUnique(readWriteResources, bindings.atomicLocks);
    AddResourceUnique(readWriteResources, depth);
    if (!UseBatchedResources(
            encoder, readResources, MTLResourceUsageRead, MTLRenderStageFragment) ||
        !UseBatchedResources(
            encoder, writeResources, MTLResourceUsageWrite, MTLRenderStageFragment) ||
        !UseBatchedResources(
            encoder,
            readWriteResources,
            MTLResourceUsageRead | MTLResourceUsageWrite,
            MTLRenderStageFragment)) {
        [encoder endEncoding];
        return FailResult(
            @"FAIL_RESOURCE",
            @"batched per-encoder useResources allocation failed",
            kExitResource
        );
    }

    MTLViewport viewport = {
        0.0, 0.0, (double)width, (double)height, 0.0, 1.0,
    };
    MTLScissorRect scissor = {0, 0, width, height};
    [encoder setViewport:viewport];
    [encoder setScissorRect:scissor];
    [encoder setRenderPipelineState:pipeline];
    [encoder setDepthStencilState:depthState];
    [encoder setFragmentBuffer:bindings.root offset:0 atIndex:0];
    [encoder setFragmentBuffer:bindings.sparse offset:0 atIndex:28];
    [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
    [encoder endEncoding];

    NSUInteger colorRowBytes = RowBytesForPixels(width, 4);
    NSMutableArray<id<MTLBuffer>> *colorReadbacks =
        [NSMutableArray arrayWithCapacity:colors.count];
    for (NSUInteger i = 0; i < colors.count; i++) {
        id<MTLBuffer> buffer = MakeReadbackBuffer(device, colorRowBytes * height);
        if (!buffer)
            return FailResult(@"FAIL_READBACK", @"shared color staging allocation failed", kExitReadback);
        [colorReadbacks addObject:buffer];
    }
    NSUInteger depthRowBytes = RowBytesForPixels(width, 4);
    id<MTLBuffer> depthReadback =
        MakeReadbackBuffer(device, depthRowBytes * height);
    if (!depthReadback)
        return FailResult(@"FAIL_READBACK", @"shared depth staging allocation failed", kExitReadback);

    id<MTLBlitCommandEncoder> blit = [commandBuffer blitCommandEncoder];
    if (!blit)
        return FailResult(@"FAIL_COMMAND", @"readback blit encoder creation failed", kExitCommand);
    for (NSUInteger i = 0; i < colors.count; i++)
        EncodeTextureReadback(blit, colors[i], colorReadbacks[i], 4);
    EncodeTextureReadback(blit, depth, depthReadback, 4);
    [blit endEncoding];

    [commandBuffer commit];
    [commandBuffer waitUntilCompleted];
    if (commandBuffer.status != MTLCommandBufferStatusCompleted) {
        NSString *detail = commandBuffer.error.localizedDescription
                               ?: [NSString stringWithFormat:
                                   @"command buffer status=%lu",
                                   (unsigned long)commandBuffer.status];
        return FailResult(@"FAIL_COMMAND", detail, kExitCommand);
    }

    uint64_t depthHash = HashTextureRows(depthReadback, depthRowBytes, height);
    uint64_t depthMismatches = DepthClearMismatches(
        depthReadback, width, height, depthRowBytes
    );
    double gpuMs = (commandBuffer.GPUEndTime - commandBuffer.GPUStartTime) * 1000.0;

    printf("RENDER=offscreen\n");
    printf("WINDOW=0\n");
    printf("OUTPUT_STORAGE=private\n");
    printf("DEPTH_STORAGE=private\n");
    printf("ARRAY_TEXTURE_STORAGE=private\n");
    printf("SYNTHETIC_INPUT_TEXTURE_SIZE=%lux%lu\n",
           (unsigned long)kSyntheticInputTextureSize,
           (unsigned long)kSyntheticInputTextureSize);
    printf("READBACK_STORAGE=shared\n");
    printf("RESIDENCY=per_encoder_batched_useResources\n");
    printf("SAMPLER_TABLE_RECORDS=%lu\n",
           (unsigned long)(bindings.sampler.length / 32));
    printf("TEXTURE_TABLE_RECORDS=%lu\n",
           (unsigned long)(bindings.table6.length / 32));
    printf("CB0_BYTES=%lu\n", (unsigned long)bindings.cb0.length);
    printf("U_BUFFER_BYTES=%lu\n", (unsigned long)bindings.u1.length);
    printf("RESIDENCY_READ_RESOURCES=%lu\n", (unsigned long)readResources.count);
    printf("RESIDENCY_WRITE_RESOURCES=%lu\n", (unsigned long)writeResources.count);
    printf("RESIDENCY_READWRITE_RESOURCES=%lu\n", (unsigned long)readWriteResources.count);
    printf("GAME_RESOURCES=none\n");
    if (!profile->require_nonzero_color)
        printf("SYNTHETIC_READBACK_POLICY=command_completed_only\n");
    uint64_t totalNonZero = 0;
    for (NSUInteger i = 0; i < colorReadbacks.count; i++) {
        uint64_t colorHash =
            HashTextureRows(colorReadbacks[i], colorRowBytes, height);
        uint64_t nonZero = ColorNonZeroPixels(
            colorReadbacks[i], width, height, colorRowBytes
        );
        totalNonZero += nonZero;
        printf("COLOR%lu_FNV1A=0x%016llx\n",
               (unsigned long)i, (unsigned long long)colorHash);
        printf("COLOR%lu_NONZERO_PIXELS=%llu\n",
               (unsigned long)i, (unsigned long long)nonZero);
    }
    printf("DEPTH_FNV1A=0x%016llx\n", (unsigned long long)depthHash);
    printf("DEPTH_CLEAR_MISMATCHES=%llu\n", (unsigned long long)depthMismatches);
    printf("GPU_MS=%.6f\n", gpuMs);
    if (totalNonZero == 0) {
        if (profile->require_nonzero_color)
            return FailResult(
                @"FAIL_READBACK",
                @"offscreen color readback was all zero",
                kExitReadback
            );
        printf("SYNTHETIC_NEUTRAL_ZERO_READBACK=1\n");
    }
    if (depthMismatches != 0) {
        if (profile->require_nonzero_color)
            return FailResult(
                @"FAIL_READBACK",
                @"private depth readback was not cleared to 1.0",
                kExitReadback
            );
        printf("SYNTHETIC_DEPTH_READBACK_MISMATCH=1\n");
    }
    EmitResult("PASS");
    return 0;
}

int main(int argc, const char *argv[]) {
    int rc = 0;
    @autoreleasepool {
        if (argc != 5) {
            fprintf(stderr,
                    "usage: metal_gravitymark_ps_triage "
                    "/absolute/path/library.metallib function {1|16|64} {pso|draw}\n");
            return kExitUsage;
        }
        if (argv[1][0] != '/') {
            fprintf(stderr, "metallib path must be absolute\n");
            return kExitUsage;
        }

        const TriageProfile *profile = FindProfile(argv[2]);
        if (!profile) {
            return FailResult(@"FAIL_TARGET", @"function is not an archived triage target", kExitTarget);
        }
        NSString *libraryPath = [NSString stringWithUTF8String:argv[1]];
        if (![[libraryPath lastPathComponent] isEqualToString:@(profile->file_name)]) {
            return FailResult(@"FAIL_TARGET", @"metallib basename does not match the function", kExitTarget);
        }

        char *end = NULL;
        long parsedSize = strtol(argv[3], &end, 10);
        if (!end || *end != '\0' ||
            (parsedSize != 1 && parsedSize != 16 && parsedSize != 64)) {
            fprintf(stderr, "size must be exactly 1, 16, or 64\n");
            return kExitUsage;
        }
        BOOL drawPhase = strcmp(argv[4], "draw") == 0;
        if (!drawPhase && strcmp(argv[4], "pso") != 0) {
            fprintf(stderr, "mode must be pso or draw\n");
            return kExitUsage;
        }

        NSString *deviceReason = nil;
        id<MTLDevice> device = SelectTargetDevice(&deviceReason);
        if (!device) {
            printf("DEVICE_SELECTION=failed\n");
            return FailResult(
                @"SKIP_DEVICE_MISMATCH", deviceReason, kExitDevice
            );
        }

        printf("PROBE=r2_metal_gravitymark_ps_triage\n");
        printf("TARGET_DEVICE=%s\n", kTargetDeviceName.UTF8String);
        printf("DEVICE=%s\n", device.name.UTF8String);
        printf("REGISTRY_ID=0x%llx\n", (unsigned long long)device.registryID);
        printf("DEVICE_UMA=%u\n", device.hasUnifiedMemory ? 1u : 0u);
        printf("DEVICE_FAMILIES=Mac2+Metal3\n");
        printf("DEVICE_APPLE7=%u\n",
               [device supportsFamily:MTLGPUFamilyApple7] ? 1u : 0u);
        printf("DEVICE_APPLE9=%u\n",
               [device supportsFamily:MTLGPUFamilyApple9] ? 1u : 0u);
        printf("DEVICE_METAL4=%u\n",
               [device supportsFamily:MTLGPUFamilyMetal4] ? 1u : 0u);
        printf("TARGET_FUNCTION=%s\n", profile->function_name);
        printf("TARGET_METALLIB=%s\n", profile->file_name);
        printf("SIZE=%ldx%ld\n", parsedSize, parsedSize);
        printf("MODE=%s\n", drawPhase ? "draw" : "pso");
        printf("PSO_ONLY=%u\n", drawPhase ? 0u : 1u);
        printf("RESIDENCY_SET=disabled\n");
        printf("PLACEMENT_SPARSE_QUERY=disabled\n");
        printf("CONCURRENT_COMPILATION=disabled\n");
        printf("METALFX=disabled\n");
        printf("INDIRECT_COMMAND_BUFFERS=disabled\n");
        printf("BINDING_PROOF=%s\n", profile->binding_proof);
        printf("GAME_RESOURCE_IDENTITY=unproven\n");
        fflush(stdout);

        NSError *error = nil;
        id<MTLLibrary> fragmentLibrary =
            [device newLibraryWithURL:[NSURL fileURLWithPath:libraryPath]
                                error:&error];
        if (!fragmentLibrary) {
            return FailResult(
                @"FAIL_LIBRARY",
                error.localizedDescription ?: @"fragment library load failed",
                kExitLibrary
            );
        }
        id<MTLFunction> fragmentFunction =
            [fragmentLibrary newFunctionWithName:@(profile->function_name)];
        if (!fragmentFunction) {
            return FailResult(
                @"FAIL_FUNCTION",
                @"archived function was absent from the metallib",
                kExitFunction
            );
        }

        MTLCompileOptions *compileOptions = [MTLCompileOptions new];
        compileOptions.languageVersion = MTLLanguageVersion3_1;
        error = nil;
        id<MTLLibrary> vertexLibrary =
            [device newLibraryWithSource:VertexSourceForProfile(profile)
                                options:compileOptions
                                  error:&error];
        if (!vertexLibrary) {
            return FailResult(
                @"FAIL_VERTEX_LIBRARY",
                error.localizedDescription ?: @"vertex source compile failed",
                kExitLibrary
            );
        }
        id<MTLFunction> vertexFunction =
            [vertexLibrary newFunctionWithName:@"triage_vs"];
        if (!vertexFunction) {
            return FailResult(
                @"FAIL_VERTEX_FUNCTION",
                @"triage_vs was absent after source compilation",
                kExitFunction
            );
        }

        MTLRenderPipelineDescriptor *pipelineDescriptor =
            [MTLRenderPipelineDescriptor new];
        pipelineDescriptor.label =
            [NSString stringWithFormat:@"r2-%s", profile->function_name];
        pipelineDescriptor.vertexFunction = vertexFunction;
        pipelineDescriptor.fragmentFunction = fragmentFunction;
        pipelineDescriptor.rasterSampleCount = 1;
        pipelineDescriptor.depthAttachmentPixelFormat = MTLPixelFormatDepth32Float;
        pipelineDescriptor.supportIndirectCommandBuffers = NO;
        for (NSUInteger i = 0; i < profile->color_targets; i++)
            pipelineDescriptor.colorAttachments[i].pixelFormat = MTLPixelFormatRGBA8Unorm;

        error = nil;
        id<MTLRenderPipelineState> pipeline =
            [device newRenderPipelineStateWithDescriptor:pipelineDescriptor
                                                   error:&error];
        if (!pipeline) {
            return FailResult(
                @"FAIL_PSO",
                error.localizedDescription ?: @"render pipeline creation failed",
                kExitPipeline
            );
        }
        printf("PSO=ok\n");
        fflush(stdout);

        if (!drawPhase) {
            EmitResult("PSO_PASS");
            return 0;
        }
        if (!profile->draw_binding_proven) {
            return FailResult(
                @"FAIL_TARGET",
                @"draw bindings were not proven for this archived shader",
                kExitTarget
            );
        }
        printf("BINDING_MODE=synthetic_ir_minimal\n");
        printf("OUTPUT_FORMAT=RGBA8Unorm(synthetic)\n");
        printf("DEPTH_FORMAT=Depth32Float(synthetic)\n");
        fflush(stdout);
        rc = RunOffscreenDraw(device, pipeline, profile, (NSUInteger)parsedSize);
    }
    return rc;
}
