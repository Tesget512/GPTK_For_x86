#import <Foundation/Foundation.h>
#import <CoreGraphics/CoreGraphics.h>
int main(int argc, const char **argv) {
    @autoreleasepool {
        CFArrayRef list = CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly, kCGNullWindowID);
        NSMutableArray *out = [NSMutableArray array];
        for (NSDictionary *w in (__bridge NSArray *)list) {
            NSDictionary *b = w[(id)kCGWindowBounds];
            double width = [b[@"Width"] doubleValue];
            double height = [b[@"Height"] doubleValue];
            NSString *owner = w[(id)kCGWindowOwnerName] ?: @"";
            NSString *name = w[(id)kCGWindowName] ?: @"";
            NSNumber *num = w[(id)kCGWindowNumber];
            NSNumber *pid = w[(id)kCGWindowOwnerPID];
            if (width >= 200 && height >= 200) {
                [out addObject:@{@"id": num ?: @0, @"pid": pid ?: @0, @"owner": owner, @"name": name, @"w": @(width), @"h": @(height)}];
            }
        }
        if (list) CFRelease(list);
        NSData *data = [NSJSONSerialization dataWithJSONObject:out options:0 error:nil];
        printf("%.*s\n", (int)data.length, (const char *)data.bytes);
    }
    return 0;
}
