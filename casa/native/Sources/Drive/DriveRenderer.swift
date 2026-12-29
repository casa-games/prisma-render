import Metal

/// The preview always uses one color attachment and one shared depth buffer.
/// Cache the three draw states for every frame in a drive.
struct DriveRenderer {
  enum Layer: String, CaseIterable { case sky, solid, glass }

  private let queue: MTLCommandQueue
  private let pass = MTLRenderPassDescriptor()
  private let draws: [(Layer, MTLRenderPipelineState, MTLDepthStencilState)]
  let depthBytes: Int

  init(color: MTLTexture, library: MTLLibrary) throws {
    let device = color.device
    let format = MTLTextureDescriptor.texture2DDescriptor(
      pixelFormat: .depth32Float, width: color.width, height: color.height, mipmapped: false)
    format.storageMode = .private
    format.usage = .renderTarget
    guard let depth = device.makeTexture(descriptor: format),
      let queue = device.makeCommandQueue()
    else { throw Failure.noMetal }
    self.queue = queue
    depthBytes = depth.allocatedSize
    pass.colorAttachments[0].texture = color
    pass.colorAttachments[0].loadAction = .dontCare  // The sky covers the full frame.
    pass.colorAttachments[0].storeAction = .store
    pass.depthAttachment.texture = depth
    pass.depthAttachment.loadAction = .clear
    pass.depthAttachment.clearDepth = 1
    pass.depthAttachment.storeAction = .dontCare

    draws = try Layer.allCases.map { layer in
      let pipeline = MTLRenderPipelineDescriptor()
      pipeline.label = layer.rawValue
      let program = layer == .sky ? "sky" : "world"
      guard let vertex = library.makeFunction(name: program + "Vertex"),
        let fragment = library.makeFunction(name: program + "Color")
      else { throw Failure.render }
      pipeline.vertexFunction = vertex
      pipeline.fragmentFunction = fragment
      pipeline.depthAttachmentPixelFormat = depth.pixelFormat
      let output = pipeline.colorAttachments[0]!
      output.pixelFormat = color.pixelFormat
      if layer == .glass {
        // worldColor emits straight alpha. Draw the panes back to front.
        output.isBlendingEnabled = true
        output.sourceRGBBlendFactor = .sourceAlpha
        output.destinationRGBBlendFactor = .oneMinusSourceAlpha
        output.sourceAlphaBlendFactor = .one
        output.destinationAlphaBlendFactor = .oneMinusSourceAlpha
      }
      let test = MTLDepthStencilDescriptor()
      test.depthCompareFunction = layer == .sky ? .always : .less
      test.isDepthWriteEnabled = layer == .solid
      guard let state = device.makeDepthStencilState(descriptor: test) else { throw Failure.noMetal }
      return (layer, try device.makeRenderPipelineState(descriptor: pipeline), state)
    }
  }

  func encode(_ draw: (Layer, MTLRenderCommandEncoder) -> Void) throws -> MTLCommandBuffer {
    guard let command = queue.makeCommandBuffer(),
      let encoder = command.makeRenderCommandEncoder(descriptor: pass)
    else { throw Failure.render }
    for (layer, pipeline, depth) in draws {
      encoder.setRenderPipelineState(pipeline)
      encoder.setDepthStencilState(depth)
      draw(layer, encoder)
    }
    encoder.endEncoding()
    return command
  }
}
