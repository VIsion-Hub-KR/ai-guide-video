// Usage: ocr <image_dir> <out.jsonl>  — macOS Vision text recognition (ko-KR, en-US), parallel.
import Foundation
import Vision
import AppKit

let args = CommandLine.arguments
let dir = URL(fileURLWithPath: args[1])
let outURL = URL(fileURLWithPath: args[2])
let files = try FileManager.default.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil)
    .filter { ["jpg", "png"].contains($0.pathExtension.lowercased()) }
    .sorted { $0.lastPathComponent < $1.lastPathComponent }
var results = [String](repeating: "", count: files.count)
let lock = NSLock()
DispatchQueue.concurrentPerform(iterations: files.count) { i in
    let url = files[i]
    guard let img = NSImage(contentsOf: url),
          let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else { return }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.recognitionLanguages = ["ko-KR", "en-US"]
    req.usesLanguageCorrection = false
    req.minimumTextHeight = 0.004
    let handler = VNImageRequestHandler(cgImage: cg, options: [:])
    try? handler.perform([req])
    var lines: [[String: Any]] = []
    for obs in req.results ?? [] {
        guard let cand = obs.topCandidates(1).first else { continue }
        let b = obs.boundingBox
        lines.append(["t": cand.string, "c": cand.confidence,
                      "b": [b.origin.x, 1 - b.origin.y - b.height, b.width, b.height]])
    }
    let rec: [String: Any] = ["file": url.lastPathComponent, "w": cg.width, "h": cg.height, "lines": lines]
    let data = try! JSONSerialization.data(withJSONObject: rec)
    lock.lock(); results[i] = String(data: data, encoding: .utf8)!; lock.unlock()
}
try results.filter { !$0.isEmpty }.joined(separator: "\n").write(to: outURL, atomically: true, encoding: .utf8)
print("ocr done", files.count)
