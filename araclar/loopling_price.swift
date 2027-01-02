// Mac-only, read-only price check for the existing dedicated Loopling pilot key.
// The quote handle never leaves this process. No submission or key-management path.
import Foundation
#if !PRICE_TEST
import Security
#endif

typealias Object = [String: Any]
let prompt = "One continuous locked wide shot on a ferry pier in daylight. A lone adult in a "
    + "blue coat stands behind a yellow line, both shoes visible and still. The passenger "
    + "raises a red ticket with the right hand, then lowers it. A white ferry moves "
    + "steadily from left to right behind the passenger. No cuts, text or logos."
let settings: Object = ["model": "kling-4.5", "duration": 5, "resolution": "480p", "aspect_ratio": "16:9"]
let limit = 512 * 1024

func encode(_ value: Object) -> Data? {
    try? JSONSerialization.data(withJSONObject: value, options: .sortedKeys)
}

func object(_ bytes: Data) -> Object? {
    try? JSONSerialization.jsonObject(with: bytes) as? Object
}

func integer(_ value: Any?) -> Int? {
    guard let n = value as? NSNumber, CFGetTypeID(n) != CFBooleanGetTypeID(),
          ["s", "i", "q", "l"].contains(String(cString: n.objCType)),
          (0...10_000_000).contains(n.intValue) else { return nil }
    return n.intValue
}

func boolean(_ value: Any?) -> Bool? {
    guard let n = value as? NSNumber, CFGetTypeID(n) == CFBooleanGetTypeID() else { return nil }
    return n.boolValue
}

// Match one exact request, then build the outgoing body from trusted constants.
func request(_ bytes: Data) -> (String, Data)? {
    guard bytes.count <= 2048, bytes.last == 10, !bytes.dropLast().contains(10),
          let input = object(bytes), input.count == 2, let name = input["name"] as? String,
          let args = input["arguments"] as? Object else { return nil }
    let expected: Object
    switch name {
    case "clip_models": expected = [:]
    case "clip_quote":
        guard integer(args["duration"]) == 5 else { return nil }
        expected = settings.merging(["prompt": prompt]) { old, _ in old }
    default: return nil
    }
    guard encode(args) == encode(expected),
          let wire = encode(["jsonrpc": "2.0", "id": 1, "method": "tools/call",
                             "params": ["name": name, "arguments": expected] as Object]) else { return nil }
    return (name, wire)
}

func message(_ data: Data, _ mime: String) -> Object? {
    guard data.count <= limit else { return nil }
    let payload: Data
    if mime == "text/event-stream" {
        guard let text = String(data: data, encoding: .utf8) else { return nil }
        let lines = text.split(whereSeparator: { $0.isNewline }).filter { $0.hasPrefix("data:") }
        guard lines.count == 1 else { return nil }
        payload = Data(lines[0].dropFirst(5).utf8)
    } else if mime == "application/json" { payload = data }
    else { return nil }
    guard let rpc = object(payload), rpc["jsonrpc"] as? String == "2.0", integer(rpc["id"]) == 1,
          rpc["error"] == nil, let result = rpc["result"] as? Object, result["error"] == nil,
          result["isError"] == nil || boolean(result["isError"]) == false else { return nil }
    let structured = result["structuredContent"] as? Object
    guard result["structuredContent"] == nil || structured != nil else { return nil }
    if result["content"] == nil { return structured }
    guard let blocks = result["content"] as? [Object] else { return nil }
    if blocks.isEmpty { return structured }
    guard blocks.count == 1, blocks[0]["type"] as? String == "text",
          let text = blocks[0]["text"] as? String, let parsed = object(Data(text.utf8)) else { return nil }
    if let structured = structured, encode(structured) != encode(parsed) { return nil }
    return parsed
}

func project(_ data: Object, _ name: String) -> Data? {
    guard data["error"] == nil, data["isError"] == nil || boolean(data["isError"]) == false else { return nil }
    if name == "clip_models" {
        guard let models = data["models"] as? [Object] else { return nil }
        let rows = models.filter { $0["model"] as? String == "kling-4.5" }
        guard rows.count == 1, let row = rows.first, let times = row["seconds"] as? Object,
              let low = integer(times["min"]), let high = integer(times["max"]), low > 0, low <= 5, high >= 5,
              row["audio"] as? String == "always", let ratios = row["aspect_ratios"] as? [String],
              ratios.contains("16:9"), let rates = row["rates"] as? [Object] else { return nil }
        let selected = rates.filter { $0["resolution"] as? String == "480p" }
        guard selected.count == 1, let rate = selected[0]["usd_per_second"] as? String,
              rate.range(of: #"\A\$[0-9]{1,5}(?:\.[0-9]{1,10})?\z"#, options: .regularExpression) != nil
        else { return nil }
        let model: Object = ["model": "kling-4.5", "audio": "always", "seconds": ["min": low, "max": high],
                             "aspect_ratios": ["16:9"], "rates": [["resolution": "480p", "usd_per_second": rate]]]
        return encode(["models": [model]])
    }
    let effective = settings.merging(["generate_audio": true]) { old, _ in old }
    guard name == "clip_quote", let quote = data["quote"] as? String,
          (1...200).contains(quote.utf8.count), !quote.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
          let cents = integer(data["price_cents"]), cents > 0,
          data["price"] as? String == String(format: "$%d.%02d", cents / 100, cents % 100),
          let end = data["quote_ends_at"] as? String,
          end.range(of: #"\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z\z"#,
                    options: .regularExpression) != nil,
          let enough = boolean(data["enough"]), data["at_most"] == nil || boolean(data["at_most"]) == false,
          let priced = data["priced_as"] as? Object, integer(priced["duration"]) == 5,
          boolean(priced["generate_audio"]) == true, encode(priced) == encode(effective)
    else { return nil }
    return encode(["price": String(format: "$%d.%02d", cents / 100, cents % 100), "price_cents": cents,
                   "enough": enough, "priced_as": effective, "quote_ends_at": end, "quote": "observed"])
}

#if PRICE_TEST
// Offline fixture build excludes both networking and keychain access.
let synthetic = settings.merging(["prompt": prompt]) { old, _ in old }
let quoteInput = encode(["arguments": synthetic, "name": "clip_quote"])! + Data([10])
let modelsInput = Data("{\"name\":\"clip_models\",\"arguments\":{}}\n".utf8)
precondition(request(quoteInput)?.0 == "clip_quote" && request(modelsInput)?.0 == "clip_models")
precondition(request(modelsInput + modelsInput) == nil && request(Data(quoteInput.dropLast())) == nil)
precondition(request(Data("{\"name\":\"clip_make\",\"arguments\":{}}\n".utf8)) == nil)
precondition(request(encode(["arguments": settings, "name": "clip_quote"])! + Data([10])) == nil)
var offer: Object = ["price_cents": 20, "price": "$0.20", "quote": "opaque-secret", "clip_balance": "private",
                     "quote_ends_at": "2027-02-03T11:00:00.000Z", "enough": true,
                     "priced_as": settings.merging(["generate_audio": true]) { old, _ in old }]
let content: Object = ["type": "text", "text": String(decoding: encode(offer)!, as: UTF8.self)]
let rpc = encode(["jsonrpc": "2.0", "id": 1, "result": ["content": [content]]])!
for cents in [20, 21] {
    var structured = offer
    structured["price_cents"] = cents
    let result: Object = ["content": [content], "structuredContent": structured]
    let both = encode(["jsonrpc": "2.0", "id": 1, "result": result])!
    precondition((message(both, "application/json") != nil) == (cents == 20))
}
let event = Data("event: message\r\ndata: ".utf8) + rpc + Data("\r\n\r\n".utf8)
for (bytes, mime) in [(rpc, "application/json"), (event, "text/event-stream")] {
    let output = project(message(bytes, mime)!, "clip_quote")!
    precondition(object(output)!["quote"] as? String == "observed")
    precondition(output.range(of: Data("private".utf8)) == nil && output.range(of: Data("opaque-secret".utf8)) == nil)
}
precondition(message(event + event, "text/event-stream") == nil && message(Data(count: limit + 1), "application/json") == nil)
for (field, value) in ["at_most": true, "enough": 1, "price_cents": 1.1, "price": "$1.00",
                       "quote": "", "error": "wrong", "priced_as": settings] as Object {
    var changed = offer
    changed[field] = value
    precondition(project(changed, "clip_quote") == nil)
}
let model: Object = ["model": "kling-4.5", "audio": "always", "seconds": ["min": 3, "max": 30],
                     "aspect_ratios": ["16:9"], "rates": [["resolution": "480p", "usd_per_second": "$0.0400"]]]
precondition(project(["models": [model]], "clip_models") != nil)
precondition(project(["models": [model, model]], "clip_models") == nil)
print("Pictal Quote offline checks passed")
#else
import Dispatch

func pilotKey() -> String? {
    let query: Object = [kSecClass as String: kSecClassGenericPassword,
                         kSecAttrService as String: "Pictal Studio · pilot reads",
                         kSecAttrAccount as String: "Loopling · Kling 4.5",
                         kSecMatchLimit as String: kSecMatchLimitOne,
                         kSecReturnData as String: true]
    var item: CFTypeRef?
    guard SecItemCopyMatching(query as CFDictionary, &item) == errSecSuccess,
          let bytes = item as? Data, (20...512).contains(bytes.count),
          let key = String(data: bytes, encoding: .utf8), key.hasPrefix("lpl_"),
          bytes.allSatisfy({ (33...126).contains($0) }) else { return nil }
    return key
}

let endpoint = URL(string: "https://loopling.ai/mcp")!
final class PriceRead: NSObject, URLSessionDataDelegate {
    let done = DispatchSemaphore(value: 0)
    var bytes = Data()
    var mime = ""
    var code: Int32 = 3

    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive response: URLResponse,
                    completionHandler: @escaping (URLSession.ResponseDisposition) -> Void) {
        guard let http = response as? HTTPURLResponse, http.url == endpoint else { completionHandler(.cancel); return }
        if [401, 403].contains(http.statusCode) { code = 4 }
        if http.statusCode == 429 { code = 5 }
        guard http.statusCode == 200, http.expectedContentLength <= limit,
              (http.value(forHTTPHeaderField: "Content-Encoding") ?? "identity") == "identity",
              let type = http.mimeType, ["application/json", "text/event-stream"].contains(type)
        else { completionHandler(.cancel); return }
        mime = type
        completionHandler(.allow)
    }
    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        guard data.count <= limit - bytes.count else { dataTask.cancel(); return }
        bytes.append(data)
    }
    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        if error == nil, !mime.isEmpty, !bytes.isEmpty { code = 0 }
        done.signal()
    }
}

func price(_ name: String, _ body: Data, _ key: String) -> Int32 {
    let config = URLSessionConfiguration.ephemeral
    config.httpCookieStorage = nil
    config.urlCredentialStorage = nil
    config.urlCache = nil
    config.connectionProxyDictionary = [:]
    config.timeoutIntervalForResource = 18
    let reader = PriceRead()
    let session = URLSession(configuration: config, delegate: reader, delegateQueue: nil)
    defer { session.invalidateAndCancel() }
    var request = URLRequest(url: endpoint, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 12)
    request.httpMethod = "POST"
    request.httpBody = body
    request.setValue("Bearer " + key, forHTTPHeaderField: "Authorization")
    request.setValue("application/json", forHTTPHeaderField: "Content-Type")
    request.setValue("application/json, text/event-stream", forHTTPHeaderField: "Accept")
    request.setValue("identity", forHTTPHeaderField: "Accept-Encoding")
    session.dataTask(with: request).resume()
    guard reader.done.wait(timeout: .now() + 20) == .success else { return 3 }
    guard reader.code == 0 else { return reader.code }
    guard let result = message(reader.bytes, reader.mime), let safe = project(result, name),
          safe.count <= 2048, safe.range(of: Data(key.utf8)) == nil else { return 3 }
    FileHandle.standardOutput.write(safe + Data([10]))
    return 0
}
// Explicit interactive invocation only. The OS owns the access prompt.
func run() -> Int32 {
    guard Array(CommandLine.arguments.dropFirst()) == ["--pilot-quote"] else { return 3 }
    let args = settings.merging(["prompt": prompt]) { old, _ in old }
    guard let key = pilotKey() else { return 2 }
    for (tool, parameters) in [("clip_models", Object()), ("clip_quote", args)] {
        guard let raw = encode(["name": tool, "arguments": parameters]),
              let (name, body) = request(raw + Data([10])) else { return 3 }
        let code = price(name, body, key)
        if code != 0 { return code }
    }
    return 0
}
exit(run())
#endif
