// facex: print the horizontal centre (px) of the largest face in each image, or -1 if none.
//   facex a.png b.png …   (built by produce.py with swiftc; uses macOS Vision)
import Foundation
import Vision
import AppKit

for path in CommandLine.arguments.dropFirst() {
    guard let img = NSImage(contentsOfFile: path),
          let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else { print(-1); continue }
    let req = VNDetectFaceRectanglesRequest()
    try? VNImageRequestHandler(cgImage: cg, options: [:]).perform([req])
    let faces = (req.results ?? []).sorted { $0.boundingBox.width * $0.boundingBox.height > $1.boundingBox.width * $1.boundingBox.height }
    if let f = faces.first { print(Int((f.boundingBox.midX * CGFloat(cg.width)).rounded())) } else { print(-1) }
}
