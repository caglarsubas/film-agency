// Offline Vision landmark extraction. RGB24 frames arrive in decoding order.
// No media paths, face recognition, intermediate images or provider calls.
import Foundation
import Vision

enum InputError: Error { case invalidFrame }

func number(_ index: Int) throws -> Int {
    guard CommandLine.arguments.count == 4, let n = Int(CommandLine.arguments[index]),
          (1...4096).contains(n) else { throw InputError.invalidFrame }
    return n
}

let width = try number(1)
let height = try number(2)
let stride = try number(3)
let bytes = width * height * 3
let request = VNDetectHumanBodyPoseRequest()
let names: [String: VNHumanBodyPoseObservation.JointName] = [
    "nose": .nose, "neck": .neck, "root": .root,
    "left": .leftAnkle, "right": .rightAnkle
]
let stream = FileHandle.standardInput

func readFrame() throws -> Data? {
    var buffer = Data()
    while buffer.count < bytes {
        guard let data = try stream.read(upToCount: bytes - buffer.count), !data.isEmpty else {
            if buffer.isEmpty { return nil }
            throw InputError.invalidFrame
        }
        buffer.append(data)
    }
    return buffer
}

func landmarks(_ data: Data) throws -> [[String: [Double]]] {
    guard let provider = CGDataProvider(data: data as CFData),
          let image = CGImage(width: width, height: height, bitsPerComponent: 8,
              bitsPerPixel: 24, bytesPerRow: width * 3, space: CGColorSpaceCreateDeviceRGB(),
              bitmapInfo: CGBitmapInfo(rawValue: 0), provider: provider, decode: nil,
              shouldInterpolate: false, intent: .defaultIntent) else { throw InputError.invalidFrame }
    try VNImageRequestHandler(cgImage: image).perform([request])
    return try (request.results ?? []).prefix(16).map { observation in
        var result: [String: [Double]] = [:]
        for (key, joint) in names {
            let p = try observation.recognizedPoint(joint)
            if p.confidence >= 0.35 && (0...1).contains(p.x) && (0...1).contains(p.y) {
                result[key] = [p.x, 1 - p.y, Double(p.confidence)]
            }
        }
        return result
    }
}

do {
    var n = 0
    while let data = try readFrame() {
        if n % stride == 0 {
            try autoreleasepool {
                let record: [String: Any] = ["frame": n, "people": try landmarks(data)]
                let line = try JSONSerialization.data(withJSONObject: record)
                FileHandle.standardOutput.write(line + Data([10]))
            }
        }
        n += 1
    }
    print(n)
} catch {
    exit(1)
}
