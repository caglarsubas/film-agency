// macOS companion. Keys stay in the user's login keychain.
// Only the two fixed, free account reads below can use them.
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
    func add(_ key: String) -> OSStatus {
        guard valid(key) else { return errSecParam }
        var data = entry
        data[kSecValueData as String] = Data(key.utf8)
        data[kSecAttrLabel as String] = "Pictal · " + title
        return SecItemAdd(data as CFDictionary,nil) // No update or replacement.
    }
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
