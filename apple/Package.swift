// swift-tools-version: 6.4
import PackageDescription
import Foundation

guard let path = ProcessInfo.processInfo.environment["DAWN_ENGINE"] else {
    fatalError("Set DAWN_ENGINE to a local DawnEngine package path")
}
let package = Package(
    name: "CasaDrive",
    platforms: [.macOS("27.3")],
    dependencies: [.package(name: "Engine", path: path)],
    targets: [.executableTarget(name: "Drive", dependencies: [
        .product(name: "DawnEngine", package: "Engine")
    ])]
)
