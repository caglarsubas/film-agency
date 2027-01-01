// macOS Vision runs locally on the RGB stream. Only per-frame scalar cues leave this process.
import Foundation
import Vision

guard CommandLine.arguments.count == 3,
      let width = Int(CommandLine.arguments[1]),
      let height = Int(CommandLine.arguments[2]),
      (24...1920).contains(width), (24...1920).contains(height) else { exit(1) }

let frameSize = width * height * 3
let detector = VNDetectFaceRectanglesRequest()
detector.revision = VNDetectFaceRectanglesRequestRevision3
let colorSpace = CGColorSpaceCreateDeviceRGB()

func readFrame() throws -> Data? {
    var bytes = Data(capacity: frameSize)
    while bytes.count < frameSize {
        guard let part = try FileHandle.standardInput.read(upToCount: frameSize - bytes.count),
              !part.isEmpty else {
            if !bytes.isEmpty { exit(1) }
            return nil
        }
        bytes.append(part)
    }
    return bytes
}

// Aperture perpendicular to the line between lip corners, in units of face width.
// This measures visible mouth opening, not emotional state or the start of a smile.
func aperture(_ lips: VNFaceLandmarkRegion2D?, box: CGRect) -> Double? {
    guard let points = lips?.normalizedPoints, points.count > 4 else { return nil }
    let aspect = (box.height * Double(height)) / (box.width * Double(width))
    let corrected = points.map { CGPoint(x: $0.x, y: $0.y * aspect) }
    guard let left = corrected.min(by: { $0.x < $1.x }),
          let right = corrected.max(by: { $0.x < $1.x }) else { return nil }
    let dx = right.x - left.x
    let dy = right.y - left.y
    let distance = hypot(dx, dy)
    guard distance > 0 else { return nil }
    let offsets = corrected.map { (($0.y - left.y) * dx - ($0.x - left.x) * dy) / distance }
    guard let lo = offsets.min(), let hi = offsets.max() else { return nil }
    return hi - lo
}

// Screen-horizontal offset from each eye's midpoint, normalized by its own width.
func offset(_ eye: VNFaceLandmarkRegion2D?, _ pupil: VNFaceLandmarkRegion2D?, box: CGRect) -> Double? {
    guard let xs = eye?.normalizedPoints.map({ $0.x }),
          let left = xs.min(), let right = xs.max(),
          let point = pupil?.normalizedPoints.first,
          (right - left) * box.width * Double(width) > 8,
          (left...right).contains(point.x) else { return nil }
    return (point.x - left) / (right - left) - 0.5
}

func readFaces(_ bytes: Data) throws -> [[String: Double]] {
    guard let provider = CGDataProvider(data: bytes as CFData),
          let image = CGImage(width: width, height: height, bitsPerComponent: 8,
                              bitsPerPixel: 24, bytesPerRow: width * 3, space: colorSpace,
                              bitmapInfo: CGBitmapInfo(rawValue: 0), provider: provider,
                              decode: nil, shouldInterpolate: false, intent: .defaultIntent) else { exit(1) }
    let handler = VNImageRequestHandler(cgImage: image)
    try handler.perform([detector])
    guard let boxes = detector.results, !boxes.isEmpty else { return [] }
    let landmarks = VNDetectFaceLandmarksRequest()
    landmarks.inputFaceObservations = boxes
    try handler.perform([landmarks])
    return (landmarks.results ?? []).compactMap { face -> [String: Double]? in
        guard face.confidence >= 0.58, let roll = face.roll, abs(roll.doubleValue) <= 0.45 else { return nil }
        let box = face.boundingBox
        guard box.width > 0, box.height > 0 else { return nil }
        let points = face.landmarks
        var row = ["x":Double(box.minX), "y":Double(1 - box.maxY), "w":Double(box.width), "h":Double(box.height)]
        row["yaw"] = face.yaw?.doubleValue
        row["pitch"] = face.pitch.map { -$0.doubleValue }
        row["iris_left"] = offset(points?.leftEye, points?.leftPupil, box: box)
        row["iris_right"] = offset(points?.rightEye, points?.rightPupil, box: box)
        row["mouth"] = aperture(points?.innerLips, box: box)
        return row
    }
}

do {
    while let bytes = try readFrame() {
        try autoreleasepool {
            let result = try readFaces(bytes)
            let data = try JSONSerialization.data(withJSONObject: result)
            FileHandle.standardOutput.write(data + Data([10]))
        }
    }
} catch {
    exit(1)
}
