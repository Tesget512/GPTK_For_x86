// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "Port86",
    platforms: [
        .macOS(.v14)
    ],
    products: [
        .executable(name: "Port86", targets: ["Port86"])
    ],
    targets: [
        .executableTarget(
            name: "Port86",
            path: "Sources/Port86"
        )
    ]
)
