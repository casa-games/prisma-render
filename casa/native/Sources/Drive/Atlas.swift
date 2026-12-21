import Foundation
import Metal

struct Atlas: Decodable {
  let version: Int
  let textures: [Texture]
  struct Texture: Decodable {
    let slot, format: String
    let levels: [Level]
  }
  struct Level: Decodable {
    let level, width, height, offset, bytes, bytes_per_row: Int
  }

  func upload(_ slot: String, from data: Data, to device: MTLDevice) throws -> MTLTexture {
    let srgb = slot == "baseColor"
    guard version == 1, let spec = textures.first(where: { $0.slot == slot }),
      spec.format == (srgb ? "astc_6x6_srgb" : "astc_6x6_ldr"),
      let top = spec.levels.first, top.width == top.height,
      (2...16384).contains(top.width), spec.levels.count == 2
    else { throw Failure.invalidMesh }
    let d = MTLTextureDescriptor.texture2DDescriptor(
      pixelFormat: srgb ? .astc_6x6_srgb : .astc_6x6_ldr, width: top.width, height: top.height,
      mipmapped: true)
    d.mipmapLevelCount = 2
    d.storageMode = .shared
    d.usage = .shaderRead
    guard let texture = device.makeTexture(descriptor: d) else { throw Failure.noMetal }
    for (i, level) in spec.levels.enumerated() {
      let size = top.width >> i
      let blocks = (size + 5) / 6
      guard level.level == i, level.width == size, level.height == size,
        level.bytes_per_row == blocks * 16, level.bytes == blocks * blocks * 16,
        level.offset >= 0, level.offset <= data.count - level.bytes
      else { throw Failure.invalidMesh }
      data.withUnsafeBytes { bytes in
        texture.replace(
          region: MTLRegionMake2D(0, 0, size, size), mipmapLevel: i,
          withBytes: bytes.baseAddress!.advanced(by: level.offset),
          bytesPerRow: level.bytes_per_row)
      }
    }
    return texture
  }
}
