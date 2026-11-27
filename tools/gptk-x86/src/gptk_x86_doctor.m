// SPDX-License-Identifier: LGPL-2.1-or-later
// gptk-x86-doctor: Native Metal & macOS hardware probe for GPTK-x86 / D3DMetal-x86.

#import <CoreFoundation/CoreFoundation.h>
#import <Foundation/Foundation.h>
#import <IOKit/IOKitLib.h>
#import <Metal/Metal.h>
#import <MetalFX/MetalFX.h>
#import <objc/message.h>
#include <sys/sysctl.h>
#include <sys/utsname.h>

static NSString *
ReadSysctlString(const char *name) {
  size_t len = 0;
  if (sysctlbyname(name, NULL, &len, NULL, 0) != 0 || len == 0)
    return @"";
  char *buf = (char *)calloc(1, len + 1);
  if (!buf)
    return @"";
  NSString *out = @"";
  if (sysctlbyname(name, buf, &len, NULL, 0) == 0)
    out = [NSString stringWithUTF8String:buf] ?: @"";
  free(buf);
  return out;
}

static int
ReadSysctlInt(const char *name, int fallback) {
  int val = 0;
  size_t len = sizeof(val);
  if (sysctlbyname(name, &val, &len, NULL, 0) == 0 && len == sizeof(val))
    return val;
  return fallback;
}

static BOOL
ReadIORegistryU32(io_registry_entry_t entry, CFStringRef key, uint32_t *outVal) {
  CFTypeRef prop = IORegistryEntryCreateCFProperty(entry, key, kCFAllocatorDefault, 0);
  if (!prop)
    return NO;
  BOOL ok = NO;
  if (CFGetTypeID(prop) == CFDataGetTypeID()) {
    CFDataRef data = (CFDataRef)prop;
    if (CFDataGetLength(data) >= (CFIndex)sizeof(uint32_t)) {
      uint32_t v = 0;
      CFDataGetBytes(data, CFRangeMake(0, sizeof(uint32_t)), (UInt8 *)&v);
      *outVal = v;
      ok = YES;
    }
  } else if (CFGetTypeID(prop) == CFNumberGetTypeID()) {
    int64_t v = 0;
    if (CFNumberGetValue((CFNumberRef)prop, kCFNumberSInt64Type, &v)) {
      *outVal = (uint32_t)v;
      ok = YES;
    }
  }
  CFRelease(prop);
  return ok;
}

static void
QueryPCIVendorDevice(uint64_t registryID, uint32_t *vendorOut, uint32_t *deviceOut) {
  *vendorOut = 0;
  *deviceOut = 0;
  CFMutableDictionaryRef matching = IORegistryEntryIDMatching(registryID);
  if (!matching)
    return;
  io_service_t cur = IOServiceGetMatchingService(kIOMainPortDefault, matching);
  if (!cur)
    return;

  BOOL haveVendor = NO;
  BOOL haveDevice = NO;
  for (int hop = 0; hop < 6 && cur && (!haveVendor || !haveDevice); hop++) {
    if (!haveVendor)
      haveVendor = ReadIORegistryU32(cur, CFSTR("vendor-id"), vendorOut);
    if (!haveDevice)
      haveDevice = ReadIORegistryU32(cur, CFSTR("device-id"), deviceOut);
    if (haveVendor && haveDevice)
      break;
    io_registry_entry_t parent = MACH_PORT_NULL;
    kern_return_t kr = IORegistryEntryGetParentEntry(cur, kIOServicePlane, &parent);
    IOObjectRelease(cur);
    cur = (kr == KERN_SUCCESS) ? parent : MACH_PORT_NULL;
  }
  if (cur)
    IOObjectRelease(cur);
}

static BOOL
ProbeMetal4(id<MTLDevice> dev) {
#if defined(__MAC_26_0)
  if (@available(macOS 26.0, *)) {
    return [dev supportsFamily:MTLGPUFamilyMetal4];
  }
#endif
  return [dev supportsFamily:(MTLGPUFamily)5002];
}

static BOOL
ProbeResidencySetSafe(id<MTLDevice> dev, NSString **noteOut) {
  // Never invoke newResidencySetWithDescriptor: on non-Apple7 GPUs (AMD aborts under MTL_DEBUG_LAYER=1).
  if (![dev supportsFamily:MTLGPUFamilyApple7]) {
    *noteOut = @"guarded (batched useResources/useHeaps fallback active)";
    return NO;
  }
  if (@available(macOS 15.0, *)) {
    MTLResidencySetDescriptor *desc = [[MTLResidencySetDescriptor alloc] init];
    NSError *err = nil;
    id<MTLResidencySet> set = [dev newResidencySetWithDescriptor:desc error:&err];
    if (set) {
      *noteOut = @"native MTLResidencySet supported";
      return YES;
    }
    *noteOut = err ? err.localizedDescription : @"newResidencySetWithDescriptor returned nil";
    return NO;
  }
  *noteOut = @"macOS < 15";
  return NO;
}

static BOOL
ProbePlacementSparseSafe(id<MTLDevice> dev, NSString **noteOut) {
  // [GFX10_MtlDevice respondsToSelector:@selector(supportsPlacementSparse)] returns YES but throws!
  if (![dev supportsFamily:MTLGPUFamilyApple9]) {
    *noteOut = @"guarded (unsafe selector on non-Apple9)";
    return NO;
  }
  SEL sel = NSSelectorFromString(@"supportsPlacementSparse");
  if ([dev respondsToSelector:sel]) {
    BOOL (*fn)(id, SEL) = (BOOL (*)(id, SEL))objc_msgSend;
    BOOL supported = fn(dev, sel);
    *noteOut = supported ? @"supported" : @"unsupported";
    return supported;
  }
  *noteOut = @"selector unavailable";
  return NO;
}

static NSString *
FormatBytes(uint64_t bytes) {
  double gib = (double)bytes / (1024.0 * 1024.0 * 1024.0);
  if (gib >= 1.0)
    return [NSString stringWithFormat:@"%.2f GiB (%llu bytes)", gib, (unsigned long long)bytes];
  double mib = (double)bytes / (1024.0 * 1024.0);
  return [NSString stringWithFormat:@"%.1f MiB (%llu bytes)", mib, (unsigned long long)bytes];
}

static void
PrintHuman(NSDictionary *report) {
  NSDictionary *host = report[@"host"];
  NSArray *gpus = report[@"gpus"];
  printf("=== GPTK-x86 / D3DMetal-x86 Hardware Diagnostic ===\n");
  printf("Host Arch       : %s (proc_translated=%s)\n",
         [host[@"arch"] UTF8String],
         [host[@"proc_translated"] boolValue] ? "1 (Rosetta 2)" : "0 (Native x86_64)");
  printf("CPU             : %s\n", [host[@"cpu_brand"] UTF8String]);
  printf("macOS           : %s (%s)\n",
         [host[@"os_version"] UTF8String],
         [host[@"os_version_string"] UTF8String]);
  printf("GPUs Found      : %lu\n\n", (unsigned long)gpus.count);

  for (NSUInteger i = 0; i < gpus.count; i++) {
    NSDictionary *g = gpus[i];
    NSDictionary *fam = g[@"families"];
    NSDictionary *feat = g[@"features"];
    NSDictionary *cs = feat[@"counter_sampling"];
    NSDictionary *mfx = g[@"metalfx"];
    NSDictionary *arch = g[@"binary_archive"];
    NSDictionary *d3d12 = g[@"d3d12_summary"];

    printf("[GPU #%lu]%s %s\n",
           (unsigned long)i,
           [g[@"is_default"] boolValue] ? " (System Default)" : "",
           [g[@"name"] UTF8String]);
    printf("  PCI ID        : %s:%s  (registryID=0x%llx)\n",
           [g[@"vendor_id_hex"] UTF8String],
           [g[@"device_id_hex"] UTF8String],
           [g[@"registry_id"] unsignedLongLongValue]);
    printf("  Memory Model  : %s  (lowPower=%s, headless=%s, removable=%s)\n",
           [d3d12[@"memory_model"] UTF8String],
           [g[@"is_low_power"] boolValue] ? "yes" : "no",
           [g[@"is_headless"] boolValue] ? "yes" : "no",
           [g[@"is_removable"] boolValue] ? "yes" : "no");
    printf("  Working Set   : %s\n", [FormatBytes([g[@"recommended_max_working_set_size"] unsignedLongLongValue]) UTF8String]);
    printf("  Max Buffer    : %s\n", [FormatBytes([g[@"max_buffer_length"] unsignedLongLongValue]) UTF8String]);
    printf("  Allocated Now : %s%s\n",
           [FormatBytes([g[@"current_allocated_size"] unsignedLongLongValue]) UTF8String],
           [g[@"current_allocated_size_underflow"] boolValue] ? " [clamped from AMD signed underflow]" : "");
    printf("  Metal Families: Mac2=%d Common3=%d Metal3=%d Metal4=%d Apple7=%d Apple8=%d Apple9=%d\n",
           [fam[@"mac2"] boolValue], [fam[@"common3"] boolValue],
           [fam[@"metal3"] boolValue], [fam[@"metal4"] boolValue],
           [fam[@"apple7"] boolValue], [fam[@"apple8"] boolValue], [fam[@"apple9"] boolValue]);
    printf("  Features      : ArgBufTier=%d RWTexturesTier=%d VRS1x=%d Barycentrics=%d\n",
           [feat[@"argument_buffers_tier"] intValue],
           [feat[@"read_write_texture_tier"] intValue],
           [feat[@"supports_vrs_1x"] boolValue],
           [feat[@"supports_barycentric_coordinates"] boolValue]);
    printf("  RayTracing    : Compute=%d Render=%d  (D3D12 DXR: %s)\n",
           [feat[@"supports_raytracing"] boolValue],
           [feat[@"supports_raytracing_from_render"] boolValue],
           [d3d12[@"dxr_tier"] UTF8String]);
    printf("  FuncPtr/DynLib: ComputeFP=%d RenderFP=%d DynLib=%d RenderDynLib=%d\n",
           [feat[@"supports_function_pointers"] boolValue],
           [feat[@"supports_function_pointers_from_render"] boolValue],
           [feat[@"supports_dynamic_libraries"] boolValue],
           [feat[@"supports_render_dynamic_libraries"] boolValue]);
    printf("  Counters      : stage=%d draw=%d dispatch=%d blit=%d\n",
           [cs[@"at_stage_boundary"] boolValue],
           [cs[@"at_draw_boundary"] boolValue],
           [cs[@"at_dispatch_boundary"] boolValue],
           [cs[@"at_blit_boundary"] boolValue]);
    printf("  Residency     : %s (%s)\n",
           [feat[@"supports_residency_set"] boolValue] ? "Native" : "Fallback",
           [feat[@"residency_note"] UTF8String]);
    printf("  Placed Sparse : %s (%s)\n",
           [feat[@"supports_placement_sparse"] boolValue] ? "YES" : "NO",
           [feat[@"placement_sparse_note"] UTF8String]);
    printf("  MetalFX       : Spatial=%s Temporal=%s\n",
           [mfx[@"spatial_scaler"] boolValue] ? "YES" : "NO",
           [mfx[@"temporal_scaler"] boolValue] ? "YES" : "NO");
    printf("  BinaryArchive : %s%s\n",
           [arch[@"supported"] boolValue] ? "YES" : "NO",
           arch[@"error"] && [arch[@"error"] length] ? [[NSString stringWithFormat:@" (%@)", arch[@"error"]] UTF8String] : "");
    printf("  D3D12 Path    : %s | Ready=%s\n",
           [d3d12[@"metal_path"] UTF8String],
           [d3d12[@"ready"] boolValue] ? "YES" : "NO");
    NSArray *adv = d3d12[@"advisories"];
    if (adv.count > 0) {
      printf("  Advisories    :\n");
      for (NSString *line in adv) {
        printf("    - %s\n", [line UTF8String]);
      }
    }
    printf("\n");
  }
  printf("Overall Verdict : %s\n",
         [report[@"d3d12_ready"] boolValue]
             ? "READY (Metal 3 / Mac2 hardware available for D3DMetal-x86)"
             : "NOT READY (no Metal Mac2/Metal3 GPU detected)");
}

int
main(int argc, const char *argv[]) {
  @autoreleasepool {
    BOOL wantJSON = NO;
    for (int i = 1; i < argc; i++) {
      if (strcmp(argv[i], "--json") == 0) {
        wantJSON = YES;
      } else if (strcmp(argv[i], "--help") == 0 || strcmp(argv[i], "-h") == 0) {
        fprintf(stderr, "Usage: gptk-x86-doctor [--json]\n");
        return 0;
      } else {
        fprintf(stderr, "Unknown argument: %s\n", argv[i]);
        return 1;
      }
    }

    struct utsname uts;
    uname(&uts);
    NSProcessInfo *pi = [NSProcessInfo processInfo];
    NSOperatingSystemVersion osv = pi.operatingSystemVersion;
    NSString *osVer = [NSString stringWithFormat:@"%ld.%ld.%ld",
                                                 (long)osv.majorVersion,
                                                 (long)osv.minorVersion,
                                                 (long)osv.patchVersion];
    int procTranslated = ReadSysctlInt("sysctl.proc_translated", 0);

    NSDictionary *hostInfo = @{
      @"arch" : [NSString stringWithUTF8String:uts.machine] ?: @"unknown",
      @"cpu_brand" : ReadSysctlString("machdep.cpu.brand_string"),
      @"proc_translated" : @(procTranslated != 0),
      @"os_version" : osVer,
      @"os_major" : @(osv.majorVersion),
      @"os_minor" : @(osv.minorVersion),
      @"os_patch" : @(osv.patchVersion),
      @"os_version_string" : pi.operatingSystemVersionString ?: @"",
    };

    id<MTLDevice> defaultDev = MTLCreateSystemDefaultDevice();
    uint64_t defaultRegID = defaultDev ? defaultDev.registryID : 0;
    NSArray<id<MTLDevice>> *devices = MTLCopyAllDevices();
    NSMutableArray *gpuList = [NSMutableArray arrayWithCapacity:devices.count];
    BOOL anyReady = NO;

    for (id<MTLDevice> dev in devices) {
      uint32_t vendorID = 0, deviceID = 0;
      QueryPCIVendorDevice(dev.registryID, &vendorID, &deviceID);

      uint64_t rawAlloc = (uint64_t)dev.currentAllocatedSize;
      BOOL allocUnderflow = ((int64_t)rawAlloc < 0);
      uint64_t clampedAlloc = allocUnderflow ? 0ULL : rawAlloc;

      BOOL mac2 = [dev supportsFamily:MTLGPUFamilyMac2];
      BOOL common3 = [dev supportsFamily:MTLGPUFamilyCommon3];
      BOOL metal3 = [dev supportsFamily:MTLGPUFamilyMetal3];
      BOOL metal4 = ProbeMetal4(dev);
      BOOL apple7 = [dev supportsFamily:MTLGPUFamilyApple7];
      BOOL apple8 = [dev supportsFamily:MTLGPUFamilyApple8];
      BOOL apple9 = [dev supportsFamily:MTLGPUFamilyApple9];

      NSString *residencyNote = @"";
      BOOL supportsResidency = ProbeResidencySetSafe(dev, &residencyNote);
      NSString *sparseNote = @"";
      BOOL supportsSparse = ProbePlacementSparseSafe(dev, &sparseNote);

      BOOL mfxSpatial = [MTLFXSpatialScalerDescriptor supportsDevice:dev];
      BOOL mfxTemporal = [MTLFXTemporalScalerDescriptor supportsDevice:dev];

      MTLBinaryArchiveDescriptor *archDesc = [[MTLBinaryArchiveDescriptor alloc] init];
      NSError *archErr = nil;
      id<MTLBinaryArchive> arch = [dev newBinaryArchiveWithDescriptor:archDesc error:&archErr];
      BOOL supportsArchive = (arch != nil);

      BOOL ready = (mac2 || metal3);
      if (ready)
        anyReady = YES;

      NSString *metalPath = metal4 ? @"Metal 4" : (metal3 ? @"Metal 3" : @"Unsupported");
      NSString *memModel = dev.hasUnifiedMemory ? @"Unified UMA" : @"Discrete Non-UMA";
      NSString *dxrTier = dev.supportsRaytracing
                              ? (dev.supportsRaytracingFromRender ? @"Tier 1.1" : @"Tier 1.0 (Compute)")
                              : @"None";
      NSString *residencyStrat = supportsResidency ? @"Native MTLResidencySet" : @"Batched Fallback (useResources/useHeaps)";

      NSMutableArray<NSString *> *advisories = [NSMutableArray array];
      if (!apple7) {
        [advisories addObject:@"32-byte constant buffer offset alignment enforced (!Apple7); shader A2C fallback active"];
      }
      if (!dev.hasUnifiedMemory) {
        [advisories addObject:@"Discrete Non-UMA VRAM: placement heaps & DS/MSAA textures use MTLStorageModePrivate"];
      }
      if (!supportsSparse) {
        [advisories addObject:@"No placed sparse textures: D3D12 reports FL 12_0 without TiledResourcesTier3"];
      }
      if (vendorID == 0x1002) {
        [advisories addObject:@"AMDRadeonX6000MTLDriver: MetalFX uses MTLSharedEvent barriers; indirect compute ICB uses fenced dual passes; singular viewport/scissor used for count==1"];
        [advisories addObject:@"AMDRadeonX6000MTLDriver: if indirect mesh shaders time out, try --gpu-errors (MULLION_D3D12_GPU_ERRORS=1)"];
      }

      [gpuList addObject:@{
        @"name" : dev.name ?: @"Unknown GPU",
        @"registry_id" : @(dev.registryID),
        @"is_default" : @(dev.registryID == defaultRegID && defaultRegID != 0),
        @"vendor_id" : @(vendorID),
        @"vendor_id_hex" : [NSString stringWithFormat:@"0x%04x", vendorID],
        @"device_id" : @(deviceID),
        @"device_id_hex" : [NSString stringWithFormat:@"0x%04x", deviceID],
        @"has_unified_memory" : @(dev.hasUnifiedMemory),
        @"is_low_power" : @(dev.isLowPower),
        @"is_headless" : @(dev.isHeadless),
        @"is_removable" : @(dev.isRemovable),
        @"recommended_max_working_set_size" : @((unsigned long long)dev.recommendedMaxWorkingSetSize),
        @"max_buffer_length" : @((unsigned long long)dev.maxBufferLength),
        @"current_allocated_size" : @((unsigned long long)clampedAlloc),
        @"current_allocated_size_raw" : @((unsigned long long)rawAlloc),
        @"current_allocated_size_underflow" : @(allocUnderflow),
        @"families" : @{
          @"mac2" : @(mac2),
          @"common3" : @(common3),
          @"metal3" : @(metal3),
          @"metal4" : @(metal4),
          @"apple7" : @(apple7),
          @"apple8" : @(apple8),
          @"apple9" : @(apple9),
        },
        @"features" : @{
          @"argument_buffers_tier" : @(dev.argumentBuffersSupport == MTLArgumentBuffersTier2 ? 2 : 1),
          @"read_write_texture_tier" : @(dev.readWriteTextureSupport == MTLReadWriteTextureTier2 ? 2
                                         : (dev.readWriteTextureSupport == MTLReadWriteTextureTier1 ? 1 : 0)),
          @"supports_raytracing" : @(dev.supportsRaytracing),
          @"supports_raytracing_from_render" : @(dev.supportsRaytracingFromRender),
          @"supports_function_pointers" : @(dev.supportsFunctionPointers),
          @"supports_function_pointers_from_render" : @(dev.supportsFunctionPointersFromRender),
          @"supports_dynamic_libraries" : @(dev.supportsDynamicLibraries),
          @"supports_render_dynamic_libraries" : @(dev.supportsRenderDynamicLibraries),
          @"supports_barycentric_coordinates" : @(dev.supportsShaderBarycentricCoordinates),
          @"supports_vrs_1x" : @([dev supportsRasterizationRateMapWithLayerCount:1]),
          @"supports_residency_set" : @(supportsResidency),
          @"residency_note" : residencyNote,
          @"supports_placement_sparse" : @(supportsSparse),
          @"placement_sparse_note" : sparseNote,
          @"counter_sampling" : @{
            @"at_stage_boundary" : @([dev supportsCounterSampling:MTLCounterSamplingPointAtStageBoundary]),
            @"at_draw_boundary" : @([dev supportsCounterSampling:MTLCounterSamplingPointAtDrawBoundary]),
            @"at_dispatch_boundary" : @([dev supportsCounterSampling:MTLCounterSamplingPointAtDispatchBoundary]),
            @"at_blit_boundary" : @([dev supportsCounterSampling:MTLCounterSamplingPointAtBlitBoundary]),
          },
        },
        @"metalfx" : @{
          @"spatial_scaler" : @(mfxSpatial),
          @"temporal_scaler" : @(mfxTemporal),
        },
        @"binary_archive" : @{
          @"supported" : @(supportsArchive),
          @"error" : archErr ? (archErr.localizedDescription ?: @"") : @"",
        },
        @"d3d12_summary" : @{
          @"ready" : @(ready),
          @"metal_path" : metalPath,
          @"memory_model" : memModel,
          @"dxr_tier" : dxrTier,
          @"residency_strategy" : residencyStrat,
          @"advisories" : advisories,
        },
      }];
    }

    NSDictionary *report = @{
      @"host" : hostInfo,
      @"gpus" : gpuList,
      @"d3d12_ready" : @(anyReady),
    };

    if (wantJSON) {
      NSError *jsonErr = nil;
      NSData *data = [NSJSONSerialization dataWithJSONObject:report
                                                     options:NSJSONWritingPrettyPrinted | NSJSONWritingSortedKeys
                                                       error:&jsonErr];
      if (!data) {
        fprintf(stderr, "Failed to encode JSON: %s\n", jsonErr.localizedDescription.UTF8String);
        return 1;
      }
      fwrite(data.bytes, 1, data.length, stdout);
      fputc('\n', stdout);
    } else {
      PrintHuman(report);
    }

    return anyReady ? 0 : 2;
  }
}
