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
        .target(name: "OTPX", path: "Sources/OTPX"),
        .testTarget(name: "OTPXTests", dependencies: ["OTPX"], path: "Tests/OTPXTests")
    ]
)
