// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "GPTK-x86-Patcher",
    platforms: [
        .macOS(.v14)
    ],
    products: [
        .executable(name: "GPTKx86Patcher", targets: ["GPTKx86Patcher"])
    ],
    targets: [
        .executableTarget(
            name: "GPTKx86Patcher",
            path: "Sources/GPTKx86Patcher"
        )
    ]
)
