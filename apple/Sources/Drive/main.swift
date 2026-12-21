import DawnEngine
import Foundation
import Metal
import MetalKit
import simd

struct Span: Decodable {
  let first, count: Int
  let center: SIMD3<Double>
  let glass: Bool
}
struct Lamp: Decodable {
  let position, color: SIMD3<Float>
  let size, power: Float
}
struct Request: Decodable {
  let width, height: Int
  let roadX: Double
  let spans: [Span]
  let lights: [Lamp]
  let glb: String
  let ambient, sky, sunlight, sun: SIMD3<Float>
}
struct View {
  let eye, right, up, forward, clip: SIMD4<Float>
  let ambient, sky, sunlight, sun: SIMD4<Float>
}
struct Sample: Encodable {
  let tick: Int
  let station, speed: Double
  let anchor: SIMD2<Double>?
  let gpuMS: Double
}
struct Stats: Encodable {
  let glb, device, textures: String
  let triangles, width, height, bytes, ticks: Int
  let passes: [String]
  let samples: [Sample]
  let metres: Double
}
enum Failure: Error { case noMetal, invalidMesh, render }

func run(_ folder: URL, _ shader: URL) throws {
  guard let device = MTLCreateSystemDefaultDevice() else { throw Failure.noMetal }
  let scene = try JSONDecoder().decode(
    Request.self, from: Data(contentsOf: folder.appending(path: "drive.json")))
  let w = scene.width
  let h = scene.height
  let source = try String(contentsOf: shader, encoding: .utf8)
  let library = try device.makeLibrary(source: source, options: nil)
  let graph = try RenderGraph(
    device: device, library: library,
    stages: [
      .init("sky", vertex: "skyVertex", fragment: "skyColor", depth: .none),
      .init("solid", inputs: ["sky"], vertex: "worldVertex", fragment: "worldColor", depth: .write),
      .init(
        "glass", inputs: ["solid"], vertex: "worldVertex", fragment: "worldColor", depth: .test,
        blend: .over),
    ])
  let desc = MTLTextureDescriptor.texture2DDescriptor(
    pixelFormat: .bgra8Unorm, width: w, height: h, mipmapped: false)
  desc.usage = .renderTarget
  desc.storageMode = .shared
  let data = try Data(contentsOf: folder.appending(path: "world.bin"))
  guard !data.isEmpty, data.count % 48 == 0,
    scene.spans.allSatisfy({
      $0.first >= 0 && $0.count > 0 && $0.count % 3 == 0 && $0.first <= data.count / 48 - $0.count
    }),
    let world = data.withUnsafeBytes({ device.makeBuffer(bytes: $0.baseAddress!, length: $0.count) }
    ),
    let color = device.makeTexture(descriptor: desc)
  else { throw Failure.invalidMesh }
  let loader = MTKTextureLoader(device: device)
  func map(_ name: String, srgb: Bool) throws -> MTLTexture {
    try loader.newTexture(
      URL: folder.appending(path: name + ".png"),
      options: [.SRGB: srgb, .generateMipmaps: true, .origin: MTKTextureLoader.Origin.topLeft])
  }
  let albedo: MTLTexture
  let surface: MTLTexture
  let manifest = folder.appending(path: "atlas.json")
  let compressed =
    FileManager.default.fileExists(atPath: manifest.path) && device.supportsFamily(.apple2)
  if compressed {
    let atlas = try JSONDecoder().decode(Atlas.self, from: Data(contentsOf: manifest))
    let bytes = try Data(contentsOf: folder.appending(path: "atlas.bin"))
    albedo = try atlas.upload("baseColor", from: bytes, to: device)
    surface = try atlas.upload("metallicRoughness", from: bytes, to: device)
  } else {
    albedo = try map("color", srgb: true)
    surface = try map("surface", srgb: false)
  }
  var lights = [SIMD4<Float>(Float(scene.lights.count), 0, 0, 0)]
  for l in scene.lights { lights += [SIMD4(l.position, l.size), SIMD4(l.color, l.power)] }
  guard
    let lighting = lights.withUnsafeBytes({
      device.makeBuffer(bytes: $0.baseAddress!, length: $0.count)
    })
  else { throw Failure.invalidMesh }
  var drive = DriveSession(
    vehicle: try Vehicle(initialSpeed: 8), controls: .init(mode: .roadFollowing))
  var pixels = Data(count: w * h * 4)
  let opaque = scene.spans.filter { !$0.glass }
  let shadow = try shadowMap(device, library, world, opaque, scene.sun)
  let glass = scene.spans.filter(\.glass)
  var history = [Sample]()
  let pass = MTLRenderPassDescriptor()
  pass.colorAttachments[0].texture = color
  for _ in 0..<150 {
    try autoreleasepool {
      for _ in 0..<2 { drive.step(DriveInput()) }
      // Passenger view yawed 37 degrees forward from broadside.
      let eye = SIMD3(scene.roadX, 1.62, drive.pose.station - 25)
      let frame = CameraFrame(
        width: w, height: h, eye: eye, direction: SIMD3(1.0, 0.34, 0.76),
        focalLength: Double(h) * 0.745, near: 0.08, far: 400)!
      var uniforms = View(
        eye: SIMD4(SIMD3<Float>(eye), 0),
        right: SIMD4(SIMD3<Float>(frame.right), 0),
        up: SIMD4(SIMD3<Float>(frame.up), 0),
        forward: SIMD4(SIMD3<Float>(frame.forward), 0),
        clip: SIMD4<Float>(frame.clip),
        ambient: SIMD4(scene.ambient, 0), sky: SIMD4(scene.sky, 0),
        sunlight: SIMD4(scene.sunlight, 0), sun: SIMD4(scene.sun.x, scene.sun.y, -scene.sun.z, 0))
      let transparent = glass.sorted {
        simd_distance_squared(eye, $0.center) > simd_distance_squared(eye, $1.center)
      }
      let command = try graph.encode(pass: pass, width: w, height: h) { stage, e in
        e.setVertexBytes(&uniforms, length: MemoryLayout<View>.stride, index: 0)
        e.setFragmentBytes(&uniforms, length: MemoryLayout<View>.stride, index: 0)
        if stage == "sky" {
          e.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: 3)
        } else {
          e.setVertexBuffer(world, offset: 0, index: 1)
          e.setFragmentBuffer(lighting, offset: 0, index: 1)
          e.setFragmentTexture(albedo, index: 0)
          e.setFragmentTexture(surface, index: 1)
          e.setFragmentTexture(shadow, index: 2)
          for s in stage == "solid" ? opaque : transparent {
            e.drawPrimitives(type: .triangle, vertexStart: s.first, vertexCount: s.count)
          }
        }
      }
      command.commit()
      command.waitUntilCompleted()
      guard command.status == .completed else { throw command.error ?? Failure.render }
      history.append(
        Sample(
          tick: drive.tick, station: drive.pose.station, speed: drive.pose.speed,
          anchor: frame.project(SIMD3(0, 4, 0)),
          gpuMS: 1000 * (command.gpuEndTime - command.gpuStartTime)))
      pixels.withUnsafeMutableBytes {
        color.getBytes(
          $0.baseAddress!, bytesPerRow: w * 4, from: MTLRegionMake2D(0, 0, w, h), mipmapLevel: 0)
      }
      try FileHandle.standardOutput.write(contentsOf: pixels)
    }
  }
  let stats = Stats(
    glb: scene.glb, device: device.name, textures: compressed ? "ASTC6x6" : "RGBA8",
    triangles: data.count / 144, width: w, height: h,
    bytes: world.allocatedSize + lighting.allocatedSize + color.allocatedSize + graph.depthBytes
      + surface.allocatedSize + albedo.allocatedSize + shadow.allocatedSize,
    ticks: drive.tick, passes: graph.order, samples: history, metres: drive.pose.odometer)
  let encoder = JSONEncoder()
  encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
  try encoder.encode(stats).write(to: folder.appending(path: "metal.json"))
}

do {
  try run(URL(filePath: CommandLine.arguments[1]), URL(filePath: CommandLine.arguments[2]))
} catch {
  FileHandle.standardError.write(Data("Metal review failed: \(error)\n".utf8))
  exit(1)
}
