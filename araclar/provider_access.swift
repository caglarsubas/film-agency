// macOS companion. Keys stay in the user's login keychain.
// Separate builds for account reads and collecting already recorded video jobs.
import AppKit
import Security

enum Account: String, CaseIterable {
    case brioi, loopling
    var title: String { self == .brioi ? "Brioi · HappyWan Budget" : "Loopling · Kling 4.5" }
    var endpoint: URL {
        URL(string: self == .brioi ? "https://vip.brioi.com/v1/models" : "https://loopling.ai/v1/me")!
    }
    var entry: [String:Any] {
        [kSecClass as String:kSecClassGenericPassword,
         kSecAttrService as String:"Pictal Studio · pilot reads",
         kSecAttrAccount as String:title]
    }
    func valid(_ key: String) -> Bool {
        key.hasPrefix(self == .brioi ? "sk-" : "lpl_") && (20...512).contains(key.utf8.count)
            && key.utf8.allSatisfy { (33...126).contains($0) }
    }
#if !HISTORY_ONLY
    func add(_ key: String) -> OSStatus {
        guard valid(key) else { return errSecParam }
        var data = entry
        data[kSecValueData as String] = Data(key.utf8)
        data[kSecAttrLabel as String] = "Pictal · " + title
        return SecItemAdd(data as CFDictionary,nil) // No update or replacement.
    }
#endif
    func stored() -> String? {
        var query = entry
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var item: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary,&item) == errSecSuccess,
              let data = item as? Data, let key = String(data:data,encoding:.utf8), valid(key) else { return nil }
        return key
    }
}

#if HISTORY_ONLY
import CryptoKit

// Only an ID can be supplied. Never accept a URL, path or header from a caller.
func target(_ account: Account, _ job: String, _ content: Bool) -> URL? {
    let prefix = account == .brioi ? "task_" : "vgen_"
    guard (!content || account == .brioi), job.utf8.count <= 128,
          job.range(of: "\\A" + prefix + "[a-zA-Z0-9][a-zA-Z0-9_-]*\\z", options:.regularExpression) != nil
    else { return nil }
    let base = account == .brioi ? "https://vip.brioi.com/v1/videos/" : "https://loopling.ai/v1/video/generations/"
    return URL(string:base + job + (content ? "/content" : ""))
}

// Untrusted account metadata, full prompts and provider errors never cross the pipe.
func video(_ account: Account, _ job: String, _ bytes: Data) -> Data? {
    guard let d = try? JSONSerialization.jsonObject(with:bytes) as? [String:Any],
          d["id"] as? String == job, d["task_id"] == nil || d["task_id"] as? String == job,
          d["error"] == nil || d["error"] is NSNull,
          d["success"] == nil || d["success"] as? Bool == true,
          d["status"] as? String == (account == .brioi ? "completed" : "succeeded"),
          d["object"] == nil || d["object"] as? String == (account == .brioi ? "video" : "video.generation"),
          d["result_expired"] == nil || d["result_expired"] as? Bool == false
    else { return nil }

    let inner = account == .brioi ? "metadata" : "video"
    let fallback = account == .brioi ? "result_url" : "video_url"
    let clip = d[inner] as? [String:Any]
    guard d[inner] == nil || clip != nil,
          clip?["content_type"] == nil || clip?["content_type"] as? String == "video/mp4",
          let url = (clip?["url"] ?? d[fallback]) as? String,
          d[fallback] == nil || d[fallback] as? String == url,
          url.utf8.count <= 8192, url.hasPrefix("https://"),
          let link = URLComponents(string:url), let host = link.host, !host.isEmpty,
          link.user == nil, link.password == nil, link.port == nil, link.fragment == nil,
          !link.path.isEmpty
    else { return nil }
    let output: String
    if account == .brioi {
        // Use the provider's documented same-origin content stream. Never forward
        // a key or follow the optional vendor CDN or origin_uri.
        guard let fixed = target(.brioi, job, true)?.absoluteString,
              host.lowercased() != "vip.brioi.com" || url == fixed else { return nil }
        output = fixed
    } else {
        guard host == "media.loopling.ai", url.hasPrefix("https://media.loopling.ai/") else { return nil }
        output = url
    }
    let request = d["request"] as? [String:Any]
    let model = d["model"] ?? (account == .brioi ? "unknown" : "")
    guard d["request"] == nil || request != nil, let model = model as? String,
          model.range(of:"\\A[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\\z",options:.regularExpression) != nil,
          request?["model"] == nil || request?["model"] as? String == model
    else { return nil }
    var digest = ""
    for raw in [d["prompt"], request?["prompt"]].compactMap({ $0 }) {
        guard let prompt = raw as? String, !prompt.isEmpty else { return nil }
        let next = SHA256.hash(data:Data(prompt.utf8)).map { String(format:"%02x", $0) }.joined()
        guard digest.isEmpty || digest == next else { return nil }
        digest = next
    }
    var row: [String:Any] = ["id":job, "model":model, "created":0, "prompt_sha256":digest, "url":output]
    if let stamp = d["created_at"] as? Int { row["created"] = stamp }
    if let stamp = d["created_at"] as? String, stamp.utf8.count < 50,
       stamp.range(of:"\\A[0-9+:.TZ-]+\\z",options:.regularExpression) != nil { row["created"] = stamp }
    if let draft = request?["draft"] as? NSNumber, CFGetTypeID(draft) == CFBooleanGetTypeID() {
        row["draft"] = draft
    }
    return try? JSONSerialization.data(withJSONObject:row)
}

// URLSession serializes delegate callbacks. Stream only bounded MP4s to a private
// temporary file, and limit JSON while receiving, including chunked responses.
final class VideoRead: NSObject, URLSessionDataDelegate, @unchecked Sendable {
    let url: URL
    let content: Bool
    let done = DispatchSemaphore(value:0)
    var bytes = Data()
    var code: Int32 = 3
    var count = 0
    var expected: Int64 = -1
    var limit: Int { content ? 1024*1024*1024 : 786432 }
    init(_ url: URL, _ content: Bool) { self.url = url; self.content = content }
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) { completionHandler(nil) }
    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive response: URLResponse,
                    completionHandler: @escaping (URLSession.ResponseDisposition) -> Void) {
        guard let http = response as? HTTPURLResponse, http.url == url else { completionHandler(.cancel); return }
        expected = http.expectedContentLength
        if [401,403].contains(http.statusCode) { code = 4 }
        if http.statusCode == 429 { code = 5 }
        guard http.statusCode == 200,
              (http.value(forHTTPHeaderField:"Content-Encoding") ?? "identity") == "identity",
              expected <= limit,
              content ? (expected > 0 && ["video/mp4","application/octet-stream"].contains(http.mimeType ?? ""))
                      : http.mimeType == "application/json"
        else { completionHandler(.cancel); return }
        completionHandler(.allow)
    }
    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        count += data.count
        guard count <= limit else { dataTask.cancel(); return }
        if content {
            do { try FileHandle.standardOutput.write(contentsOf:data) }
            catch { dataTask.cancel() }
        } else { bytes.append(data) }
    }
    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        if error == nil, count > 0, count <= limit, expected == -1 || expected == count { code = 0 }
        done.signal()
    }
}

func readVideo(_ account: Account, _ content: Bool) -> Int32 {
    let input = FileHandle.standardInput.readData(ofLength:129)
    guard isatty(STDOUT_FILENO) == 0, let job = String(data:input,encoding:.utf8),
          let url = target(account,job,content) else { return 3 }
    guard let key = account.stored() else { return 2 }
    let delegate = VideoRead(url,content)
    let config = URLSessionConfiguration.ephemeral
    config.urlCache = nil
    config.httpCookieStorage = nil
    config.urlCredentialStorage = nil
    config.connectionProxyDictionary = [:]
    config.timeoutIntervalForResource = content ? 180 : 18
    let session = URLSession(configuration:config,delegate:delegate,delegateQueue:nil)
    defer { session.invalidateAndCancel() }
    var request = URLRequest(url:url,cachePolicy:.reloadIgnoringLocalCacheData,timeoutInterval:content ? 45 : 12)
    request.httpMethod = "GET"
    request.setValue("Bearer " + key,forHTTPHeaderField:"Authorization")
    request.setValue(content ? "video/mp4" : "application/json",forHTTPHeaderField:"Accept")
    request.setValue("identity",forHTTPHeaderField:"Accept-Encoding")
    session.dataTask(with:request).resume()
    guard delegate.done.wait(timeout:.now()+config.timeoutIntervalForResource+2) == .success else { return 3 }
    guard delegate.code == 0, !content else { return delegate.code }
    guard let projection = video(account,job,delegate.bytes), projection.count <= 16384,
          projection.range(of:Data(key.utf8)) == nil else { return 3 }
    FileHandle.standardOutput.write(projection)
    return 0
}

let args = CommandLine.arguments
#if HISTORY_TEST
// Fixture build has no path to the Keychain or the network.
if args.count == 3, let account = Account(rawValue:args[1]),
   target(account,args[2],false) != nil,
   let out = video(account,args[2],FileHandle.standardInput.readDataToEndOfFile()) {
    FileHandle.standardOutput.write(out)
    exit(0)
}
#else
if args.count == 3, ["--video","--content"].contains(args[1]), let account = Account(rawValue:args[2]) {
    exit(readVideo(account,args[1] == "--content"))
}
#endif
exit(3)
#else
final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) { completionHandler(nil) }
}

// The Python reader needs the presence of an authenticated account, never the identifiers.
func project(_ account: Account, _ data: Data) -> [String:Any]? {
    guard data.count < 786432, let d = try? JSONSerialization.jsonObject(with:data) as? [String:Any],
          d["error"] == nil, d["success"] == nil || d["success"] as? Bool == true else { return nil }
    if account == .brioi {
        guard d["object"] as? String == "list", let rows = d["data"] as? [[String:Any]],
              d["has_more"] == nil || d["has_more"] as? Bool == false,
              rows.allSatisfy({ $0["object"] as? String == "model" && ($0["id"] as? String)?.isEmpty == false })
        else { return nil }
        let matches = rows.filter { $0["id"] as? String == "happywan" }
        guard matches.count <= 1 else { return nil }
        return ["object":"list","data":matches.map { _ in ["id":"happywan","object":"model"] }]
    }
    guard d["object"] as? String == "account", let key = d["key"] as? [String:Any],
          (d["user_id"] as? String)?.isEmpty == false, (key["id"] as? String)?.isEmpty == false else { return nil }
    var result: [String:Any] = ["object":"account","user_id":"redacted","key":["id":"redacted"]]
    if let tier = d["volume_tier"] as? [String:Any], tier["tier"] as? String == "standard",
       let multiplier = tier["multiplier"] as? NSNumber, CFGetTypeID(multiplier) != CFBooleanGetTypeID() {
        result["volume_tier"] = ["tier":"standard","multiplier":multiplier] as [String:Any]
    }
    return result
}

func check(_ account: Account) -> Int32 {
    guard let key = account.stored() else { return 2 }
    var request = URLRequest(url:account.endpoint,cachePolicy:.reloadIgnoringLocalCacheData,timeoutInterval:12)
    request.httpMethod = "GET"
    request.setValue("Bearer " + key, forHTTPHeaderField:"Authorization")
    request.setValue("application/json", forHTTPHeaderField:"Accept")
    let config = URLSessionConfiguration.ephemeral
    config.urlCache = nil
    config.httpCookieStorage = nil
    config.urlCredentialStorage = nil
    config.connectionProxyDictionary = [:]
    let session = URLSession(configuration:config,delegate:NoRedirect(),delegateQueue:nil)
    let wait = DispatchSemaphore(value:0)
    defer { session.invalidateAndCancel() }
    session.dataTask(with:request) { data,response,error in
        defer { wait.signal() }
        guard error == nil, let http = response as? HTTPURLResponse, http.url == account.endpoint else { return }
        if [401,403].contains(http.statusCode) { print("{\"error\":\"unauthorized\"}"); return }
        guard http.statusCode == 200, http.mimeType == "application/json", let bytes = data,
              let result = project(account,bytes),
              let out = try? JSONSerialization.data(withJSONObject:result) else {
            print("{\"error\":\"invalid_response\"}"); return
        }
        FileHandle.standardOutput.write(out)
    }.resume()
    return wait.wait(timeout:.now()+18) == .success ? 0 : 3
}

func menu() {
    let app = NSApplication.shared
    app.setActivationPolicy(.regular)
    let main = NSMenu()
    let root = main.addItem(withTitle:"Edit",action:nil,keyEquivalent:"")
    let edit = NSMenu(title:"Edit")
    edit.addItem(withTitle:"Paste",action:#selector(NSText.paste(_:)),keyEquivalent:"v")
    edit.addItem(withTitle:"Select All",action:#selector(NSText.selectAll(_:)),keyEquivalent:"a")
    root.submenu = edit
    app.mainMenu = main
    app.activate(ignoringOtherApps:true)
    for account in Account.allCases {
        let alert = NSAlert()
        alert.messageText = "Pictal Studio · " + account.title
        alert.informativeText = "Save a dedicated pilot key in your Mac login keychain. This helper only checks " + account.endpoint.path + " and cannot submit a job."
        let field = NSSecureTextField(frame:NSRect(x:0,y:0,width:360,height:30))
        field.placeholderString = "Paste the " + account.rawValue.capitalized + " key"
        alert.accessoryView = field
        alert.addButton(withTitle:"Save in Keychain")
        alert.addButton(withTitle:"Skip")
        alert.window.initialFirstResponder = field
        if alert.runModal() != .alertFirstButtonReturn { continue }
        let status = account.add(field.stringValue)
        field.stringValue = ""
        let result = NSAlert()
        result.messageText = status == errSecSuccess ? account.title + " saved" : "Key was not added"
        result.informativeText = status == errSecSuccess ? "Saved on this Mac." : "Keychain status \(status). Existing keys are never replaced."
        result.runModal()
    }
}
let args = CommandLine.arguments
if args.count == 3 && args[1] == "--read", let account = Account(rawValue:args[2]) { exit(check(account)) }
if args.count == 1 {
    let app = NSApplication.shared
    app.setActivationPolicy(.regular)
    // Let LaunchServices finish registering the app before presenting a modal window.
    DispatchQueue.main.async { menu(); app.terminate(nil) }
    app.run()
    exit(0)
}
exit(2)
#endif
