// swift-tools-version:6.0
import PackageDescription

let package = Package(
    name: "OTPX",
    platforms: [
        .macOS(.v13),
        .iOS(.v16)
    ],
    products: [
        .library(name: "OTPX", targets: ["OTPX"])
    ],
    targets: [
        .binaryTarget(name: "COTPX", path: "swift/COTPX.xcframework.zip"),
        .target(name: "OTPX", dependencies: ["COTPX"], path: "swift/Sources/OTPX"),
        .testTarget(name: "OTPXTests", dependencies: ["OTPX"], path: "swift/Tests/OTPXTests")
    ]
)
