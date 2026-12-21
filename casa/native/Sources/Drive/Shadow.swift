import Metal

/// Fixed geometry and sun permit one directional depth pass per drive.
func shadowMap(
  _ device: MTLDevice, _ library: MTLLibrary, _ world: MTLBuffer,
  _ spans: [Span], _ sun: SIMD3<Float>
) throws -> MTLTexture {
  let d = MTLTextureDescriptor.texture2DDescriptor(
    pixelFormat: .depth32Float, width: 2048, height: 2048, mipmapped: false)
  d.storageMode = .private
  d.usage = [.renderTarget, .shaderRead]
  let pipeline = MTLRenderPipelineDescriptor()
  pipeline.vertexFunction = library.makeFunction(name: "shadowVertex")
  pipeline.depthAttachmentPixelFormat = .depth32Float
  let state = try device.makeRenderPipelineState(descriptor: pipeline)
  let depth = MTLDepthStencilDescriptor()
  depth.isDepthWriteEnabled = true
  depth.depthCompareFunction = .less
  guard let target = device.makeTexture(descriptor: d),
    let queue = device.makeCommandQueue(), let command = queue.makeCommandBuffer(),
    let z = device.makeDepthStencilState(descriptor: depth)
  else { throw Failure.noMetal }
  let pass = MTLRenderPassDescriptor()
  pass.depthAttachment.texture = target
  pass.depthAttachment.loadAction = .clear
  pass.depthAttachment.clearDepth = 1
  pass.depthAttachment.storeAction = .store
  guard let e = command.makeRenderCommandEncoder(descriptor: pass) else { throw Failure.render }
  e.setRenderPipelineState(state)
  e.setDepthStencilState(z)
  var direction = SIMD4(sun.x, sun.y, -sun.z, 0)
  e.setVertexBytes(&direction, length: 16, index: 0)
  e.setVertexBuffer(world, offset: 0, index: 1)
  for s in spans { e.drawPrimitives(type: .triangle, vertexStart: s.first, vertexCount: s.count) }
  e.endEncoding()
  command.commit()
  command.waitUntilCompleted()
  guard command.status == .completed else { throw command.error ?? Failure.render }
  return target
}
