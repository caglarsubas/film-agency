// Mac-only read-only price check. QUOTA_VERIFY also checks the two pilot key limits.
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

// Disabling the local URL cache does not rule out an intermediary serving an old response.
func acceptsAge(_ age: String?) -> Bool {
    age == nil || age == "0"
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

#if QUOTA_VERIFY
// Integer units only. Never serialize raw responses, key labels, identifiers or wallet balances.
func quotaCheck(_ input: Object, brioi: Bool, cents: Int, keyPrefix: String) -> Bool {
    guard (1...10000).contains(cents), input["error"] == nil,
          input["success"] == nil || boolean(input["success"]) == true else { return false }
    if brioi {
        guard input["data"] == nil || input["data"] is Object else { return false }
        let row: Object
        if let nested = input["data"] {
            let fields = ["unlimited_quota", "total_used", "total_granted", "total_available", "expires_at"]
            guard let data = nested as? Object, fields.allSatisfy({ input[$0] == nil }) else { return false }
            row = data
        } else {
            row = input
        }
        // Brioi represents a dollar as 500,000 units. Never round to a display price.
        let units = cents * 5000
        guard row["error"] == nil, row["success"] == nil || boolean(row["success"]) == true,
              boolean(row["unlimited_quota"]) == false,
              integer(row["total_used"]) == 0, integer(row["total_granted"]) == units,
              integer(row["total_available"]) == units else { return false }
        if let value = row["expires_at"], !(value is NSNull) {
            guard let n = value as? NSNumber, CFGetTypeID(n) != CFBooleanGetTypeID(),
                  ["s", "i", "q", "l"].contains(String(cString: n.objCType)),
                  n.int64Value == -1 || n.int64Value == 0 || n.doubleValue > Date().timeIntervalSince1970 + 900
            else { return false }
        }
        return true
    }
    // Match LooplingWire.verify_quota. The provider may omit prefix but never contradict it.
    guard input["object"] as? String == "account", let key = input["key"] as? Object,
          let user = input["user_id"] as? String, !user.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
          let id = key["id"] as? String, !id.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
          key["prefix"] == nil || key["prefix"] as? String == keyPrefix,
          let wallet = input["ink"] as? Object,
          let balance = integer(wallet["balance"]), balance >= cents,
          integer(key["ink_limit"]) == cents, integer(key["ink_charged"]) == 0,
          integer(key["ink_reserved"]) == 0 else { return false }
    return true
}
#endif
#if PRICE_TEST
// Offline fixture build excludes both networking and keychain access.
precondition(acceptsAge(nil) && acceptsAge("0"))
for age in ["1", "-1", "0, 1", "invalid", ""] { precondition(!acceptsAge(age)) }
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
#if QUOTA_VERIFY
func acceptsQuota(_ input: Object, brioi: Bool, cents: Int = 20) -> Bool {
    quotaCheck(input, brioi:brioi, cents:cents, keyPrefix:"mock-prefix1")
}
let capped: Object = ["unlimited_quota": false, "total_used": 0, "total_granted": 100000, "total_available": 100000]
let keyInfo: Object = ["id":"mock", "ink_limit":20, "ink_reserved":0, "ink_charged":0]
let account: Object = ["object":"account", "user_id":"fixture", "key":keyInfo, "ink":["balance":21]]
for brioi in [false,true] {
    let input: Object = brioi ? ["success":true, "data":capped] : account
    precondition(acceptsQuota(object(encode(input)!)!, brioi:brioi))
    for cents in [0,19,21] { precondition(!acceptsQuota(input, brioi:brioi, cents:cents)) }
    for name in (brioi ? Array(capped.keys) : Array(keyInfo.keys)) {
        for bad in [nil, NSNull(), true, 1, "", " \n"] as [Any?] {
            var row = brioi ? capped : keyInfo
            row[name] = bad
            var changed = input
            changed[brioi ? "data" : "key"] = row
            precondition(!acceptsQuota(changed, brioi:brioi))
        }
    }
}
for data in [capped, NSNull(), 0, "other"] as [Any] {
    var ambiguous = capped
    ambiguous["data"] = data
    precondition(!acceptsQuota(ambiguous, brioi:true))
}
for change in [["total_available":99999],["total_granted":100001],["expires_at":1]] {
    precondition(!acceptsQuota(capped.merging(change) { _, next in next }, brioi:true))
}
for bad in [nil, NSNull(), 1, false, " \n"] as [Any?] {
    var changed = account
    changed["user_id"] = bad
    precondition(!acceptsQuota(changed, brioi:false))
}
for prefix in ["mock-prefix1", "mock-prefix2", "", NSNull(), 1] as [Any] {
    var changed = account
    changed["key"] = keyInfo.merging(["prefix":prefix]) { _, next in next }
    precondition(acceptsQuota(changed, brioi:false) == (prefix as? String == "mock-prefix1"))
}
for result in [true, false, NSNull(), 1, "true"] as [Any] {
    let nested = capped.merging(["success":result]) { _, next in next }
    let ok = acceptsQuota(["success":true, "data":nested], brioi:true)
    precondition(ok == (boolean(result) == true))
}
precondition(!acceptsQuota(account.merging(["ink":["balance":19]]) { _, next in next }, brioi:false))
print("Pictal quota offline checks passed")
#endif
print("Pictal Quote offline checks passed")
#else
import Dispatch

func pilotKey(brioi: Bool = false) -> String? {
    let query: Object = [kSecClass as String: kSecClassGenericPassword,
                         kSecAttrService as String: "Pictal Studio · pilot reads",
                         kSecAttrAccount as String: brioi ? "Brioi · HappyWan Budget" : "Loopling · Kling 4.5",
                         kSecMatchLimit as String: kSecMatchLimitOne,
                         kSecReturnData as String: true]
    var item: CFTypeRef?
    guard SecItemCopyMatching(query as CFDictionary, &item) == errSecSuccess,
          let bytes = item as? Data, (20...512).contains(bytes.count),
          let key = String(data: bytes, encoding: .utf8), key.hasPrefix(brioi ? "sk-" : "lpl_"),
          bytes.allSatisfy({ (33...126).contains($0) }) else { return nil }
    return key
}

let endpoint = URL(string: "https://loopling.ai/mcp")!
final class PriceRead: NSObject, URLSessionDataDelegate {
    let expected: URL
    init(_ url: URL) { expected = url }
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
        guard let http = response as? HTTPURLResponse, http.url == expected else { completionHandler(.cancel); return }
        if [401, 403].contains(http.statusCode) { code = 4 }
        if http.statusCode == 429 { code = 5 }
        guard http.statusCode == 200, http.expectedContentLength <= limit,
              acceptsAge(http.value(forHTTPHeaderField: "Age")),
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

func fetch(_ url: URL, _ body: Data?, _ key: String) -> PriceRead {
    let config = URLSessionConfiguration.ephemeral
    config.httpCookieStorage = nil
    config.urlCredentialStorage = nil
    config.urlCache = nil
    config.connectionProxyDictionary = [:]
    config.timeoutIntervalForResource = 18
    let reader = PriceRead(url)
    let session = URLSession(configuration: config, delegate: reader, delegateQueue: nil)
    defer { session.invalidateAndCancel() }
    var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 12)
    request.httpMethod = body == nil ? "GET" : "POST"
    request.httpBody = body
    request.setValue("no-cache, no-store", forHTTPHeaderField: "Cache-Control")
    request.setValue("Bearer " + key, forHTTPHeaderField: "Authorization")
    request.setValue("application/json", forHTTPHeaderField: "Content-Type")
    request.setValue("application/json, text/event-stream", forHTTPHeaderField: "Accept")
    request.setValue("identity", forHTTPHeaderField: "Accept-Encoding")
    session.dataTask(with: request).resume()
    guard reader.done.wait(timeout: .now() + 20) == .success else { return PriceRead(url) }
    return reader
}

func price(_ name: String, _ body: Data, _ key: String) -> Int32 {
    let reader = fetch(endpoint, body, key)
    guard reader.code == 0 else { return reader.code }
    guard let result = message(reader.bytes, reader.mime), let safe = project(result, name),
          safe.count <= 2048, safe.range(of: Data(key.utf8)) == nil else { return 3 }
    FileHandle.standardOutput.write(safe + Data([10]))
    return 0
}
// Explicit interactive invocation only. The OS owns the access prompt.
func run() -> Int32 {
    #if QUOTA_VERIFY
    let options = Array(CommandLine.arguments.dropFirst())
    guard options == ["--brioi"] || options == ["--loopling"] else { return 3 }
    let brioi = options == ["--brioi"]
    let line = FileHandle.standardInput.readData(ofLength: 1025)
    guard line.count <= 1024, let input = object(line), input.count == 2,
          let cents = integer(input["cents"]), (1...10000).contains(cents),
          let nonce = input["challenge"] as? String, UUID(uuidString:nonce) != nil else { return 3 }
    guard let key = pilotKey(brioi:brioi) else { return 2 }
    let url = URL(string:brioi ? "https://vip.brioi.com/api/usage/token/" : "https://loopling.ai/v1/me")!
    let reply = fetch(url, nil, key)
    guard reply.code == 0 else { return reply.code }
    guard reply.mime == "application/json", let data = object(reply.bytes),
          quotaCheck(data, brioi:brioi, cents:cents, keyPrefix:String(key.prefix(12))) else { return 6 }
    let check: Object = ["provider":brioi ? "brioi" : "loopling", "challenge":nonce, "cents":cents,
                         "unused":true, "allowed":false]
    FileHandle.standardOutput.write(encode(check)! + Data([10]))
    if brioi { return 0 }
    #else
    guard Array(CommandLine.arguments.dropFirst()) == ["--pilot-quote"] else { return 3 }
    guard let key = pilotKey() else { return 2 }
    #endif
    let args = settings.merging(["prompt": prompt]) { old, _ in old }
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
