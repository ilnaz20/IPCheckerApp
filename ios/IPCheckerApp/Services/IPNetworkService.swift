import Foundation
import Network

final class IPNetworkService: ObservableObject {
    static let shared = IPNetworkService()
    
    private let baseURL = URL(string: "https://iloveputinnnn.ru")!
    private let session: URLSession
    
    private init() {
        let config = URLSessionConfiguration.default
        config.timeoutIntervalForRequest = 8
        config.timeoutIntervalForResource = 15
        config.requestCachePolicy = .reloadIgnoringLocalCacheData
        self.session = URLSession(configuration: config)
    }
    
    // MARK: - Fetch Public IP Info
    func fetchPublicIPInfo() async throws -> IPInfo {
        let url = baseURL.appendingPathComponent("api/ip")
        var request = URLRequest(url: url)
        request.setValue("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15", forHTTPHeaderField: "User-Agent")
        
        let (data, response) = try await session.data(for: request)
        guard let httpResponse = response as? HTTPURLResponse, (200...299).contains(httpResponse.statusCode) else {
            throw URLError(.badServerResponse)
        }
        
        let decoder = JSONDecoder()
        return try decoder.decode(IPInfo.self, from: data)
    }
    
    // MARK: - Port Checker
    func checkPort(host: String, port: Int) async -> PortCheckResult {
        var components = URLComponents(url: baseURL.appendingPathComponent("api/check-port"), resolvingAgainstBaseURL: false)!
        components.queryItems = [
            URLQueryItem(name: "host", value: host),
            URLQueryItem(name: "port", value: String(port))
        ]
        
        guard let url = components.url else {
            return PortCheckResult(host: host, port: port, isOpen: false, pingMs: nil, errorMessage: "Неверный URL")
        }
        
        do {
            let (data, _) = try await session.data(from: url)
            struct ServerPortResponse: Decodable {
                let open: Bool?
                let ip: String?
                let port: Int?
                let ping_ms: Double?
                let error: String?
            }
            let res = try JSONDecoder().decode(ServerPortResponse.self, from: data)
            if let err = res.error {
                return PortCheckResult(host: host, port: port, isOpen: false, pingMs: nil, errorMessage: err)
            }
            return PortCheckResult(host: host, port: port, isOpen: res.open ?? false, pingMs: res.ping_ms, errorMessage: nil)
        } catch {
            return PortCheckResult(host: host, port: port, isOpen: false, pingMs: nil, errorMessage: error.localizedDescription)
        }
    }
    
    // MARK: - Speed Test
    func runSpeedTest(onUpdate: @escaping (SpeedTestResult) -> Void) async {
        var result = SpeedTestResult()
        
        // Phase 1: Ping
        result.phase = .pinging
        result.progress = 0.1
        onUpdate(result)
        
        var pingTimes: [Double] = []
        for _ in 0..<4 {
            let t0 = CFAbsoluteTimeGetCurrent()
            let pingURL = baseURL.appendingPathComponent("api/ping").appending(queryItems: [URLQueryItem(name: "t", value: String(t0))])
            do {
                _ = try await session.data(from: pingURL)
                let elapsedMs = (CFAbsoluteTimeGetCurrent() - t0) * 1000.0
                pingTimes.append(elapsedMs)
            } catch {
                // Ignore transient ping failure
            }
        }
        let bestPing = pingTimes.min() ?? 0
        result.pingMs = Double(round(bestPing * 10) / 10)
        result.progress = 0.3
        onUpdate(result)
        
        // Phase 2: Download Test (5 MB)
        result.phase = .downloading
        result.progress = 0.4
        onUpdate(result)
        
        let dlURL = baseURL.appendingPathComponent("api/speedtest/download").appending(queryItems: [
            URLQueryItem(name: "mb", value: "5"),
            URLQueryItem(name: "t", value: String(CFAbsoluteTimeGetCurrent()))
        ])
        
        let dlStart = CFAbsoluteTimeGetCurrent()
        do {
            let (dlData, _) = try await session.data(from: dlURL)
            let dlSec = max(0.01, CFAbsoluteTimeGetCurrent() - dlStart)
            let bytes = Double(dlData.count)
            let mbps = (bytes * 8.0) / (dlSec * 1_000_000.0)
            result.downloadMbps = Double(round(mbps * 10) / 10)
        } catch {
            result.downloadMbps = 0
        }
        result.progress = 0.7
        onUpdate(result)
        
        // Phase 3: Upload Test (2 MB)
        result.phase = .uploading
        result.progress = 0.8
        onUpdate(result)
        
        let ulURL = baseURL.appendingPathComponent("api/speedtest/upload")
        var ulRequest = URLRequest(url: ulURL)
        ulRequest.httpMethod = "POST"
        ulRequest.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
        let dummyPayload = Data(count: 2 * 1024 * 1024)
        
        let ulStart = CFAbsoluteTimeGetCurrent()
        do {
            _ = try await session.upload(for: ulRequest, from: dummyPayload)
            let ulSec = max(0.01, CFAbsoluteTimeGetCurrent() - ulStart)
            let bytes = Double(dummyPayload.count)
            let mbps = (bytes * 8.0) / (ulSec * 1_000_000.0)
            result.uploadMbps = Double(round(mbps * 10) / 10)
        } catch {
            result.uploadMbps = 0
        }
        
        result.progress = 1.0
        result.phase = .completed
        onUpdate(result)
    }
    
    // MARK: - Local Network Detection
    func detectLocalNetwork() -> LocalNetworkInfo {
        var info = LocalNetworkInfo()
        var ifaddr: UnsafeMutablePointer<ifaddrs>?
        
        guard getifaddrs(&ifaddr) == 0, let firstAddr = ifaddr else {
            return info
        }
        defer { freeifaddrs(ifaddr) }
        
        var addresses: [String: String] = [:]
        var hasVPN = false
        
        for ptr in sequence(first: firstAddr, next: { $0.pointee.ifa_next }) {
            let flags = Int32(ptr.pointee.ifa_flags)
            let addr = ptr.pointee.ifa_addr.pointee
            let name = String(cString: ptr.pointee.ifa_name)
            
            // Check VPN / Tunnel
            if name.hasPrefix("tun") || name.hasPrefix("ppp") || name.hasPrefix("utun") || name.hasPrefix("ipsec") {
                if (flags & IFF_UP) == IFF_UP {
                    hasVPN = true
                }
            }
            
            // IPv4 only
            if addr.sa_family == UInt8(AF_INET) {
                var hostname = [CChar](repeating: 0, count: Int(NI_MAXHOST))
                if getnameinfo(ptr.pointee.ifa_addr, socklen_t(addr.sa_len), &hostname, socklen_t(hostname.count), nil, socklen_t(0), NI_NUMERICHOST) == 0 {
                    let ipStr = String(cString: hostname)
                    if ipStr != "127.0.0.1" {
                        addresses[name] = ipStr
                    }
                }
            }
        }
        
        info.isVPNActive = hasVPN
        
        // Priority: en0 (Wi-Fi), then pdp_ip0 (Cellular)
        if let wifiIP = addresses["en0"] {
            info.localIP = wifiIP
            info.interfaceName = "en0"
            info.connectionType = "Wi-Fi сеть"
        } else if let cellIP = addresses["pdp_ip0"] {
            info.localIP = cellIP
            info.interfaceName = "pdp_ip0"
            info.connectionType = "Сотовая связь (LTE/5G)"
        } else if let anyIP = addresses.values.first {
            info.localIP = anyIP
            info.interfaceName = addresses.keys.first ?? "net"
            info.connectionType = "Локальная сеть"
        }
        
        return info
    }
}
