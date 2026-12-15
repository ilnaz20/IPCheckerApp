import Foundation

struct IPInfo: Codable, Identifiable {
    var id: String { ip }
    let ip: String
    let status: String?
    let country: String?
    let countryCode: String?
    let regionName: String?
    let city: String?
    let isp: String?
    let org: String?
    let asInfo: String?
    let reverse: String?
    let proxy: Bool?
    let hosting: Bool?
    let query: String?
    let userAgent: String?

    enum CodingKeys: String, CodingKey {
        case ip, status, country, countryCode, regionName, city, isp, org, reverse, proxy, hosting, query
        case asInfo = "as"
        case userAgent = "user_agent"
    }

    var isVpnOrProxy: Bool {
        (proxy ?? false) || (hosting ?? false)
    }

    var isIPv6: Bool {
        ip.contains(":")
    }

    var flagEmoji: String {
        guard let code = countryCode?.uppercased(), code.count == 2 else { return "🌐" }
        let base: UInt32 = 127397
        var emoji = ""
        for scalar in code.unicodeScalars {
            if let scalarValue = UnicodeScalar(base + scalar.value) {
                emoji.append(String(scalarValue))
            }
        }
        return emoji.isEmpty ? "🌐" : emoji
    }

    var locationString: String {
        var parts: [String] = []
        if let c = country, !c.isEmpty { parts.append(c) }
        if let city = city, !city.isEmpty { parts.append(city) }
        return parts.isEmpty ? "Неизвестно" : parts.joined(separator: ", ")
    }
}

struct PortCheckResult: Identifiable, Equatable {
    let id = UUID()
    let host: String
    let port: Int
    let isOpen: Bool
    let pingMs: Double?
    let errorMessage: String?
    let checkedAt: Date = Date()

    var serviceName: String {
        switch port {
        case 22: return "SSH"
        case 80: return "HTTP"
        case 443: return "HTTPS / TLS"
        case 2053: return "3X-UI Web / Sub"
        case 2096: return "3X-UI Sub Port"
        case 3389: return "RDP (Remote Desktop)"
        case 4433: return "Shadowsocks RU"
        case 4435: return "Hysteria 2 UDP"
        case 8080: return "HTTP Alt / Proxy"
        case 8443: return "VLESS CDN / HTTPS Alt"
        case 25565: return "Minecraft Server"
        case 48547: return "VLESS RU Direct"
        case 51820: return "WireGuard VPN"
        default: return "Port \(port)"
        }
    }
}

enum SpeedTestPhase: String {
    case idle = "Готов"
    case pinging = "Замер задержки (Ping)..."
    case downloading = "Тест скачивания (Download)..."
    case uploading = "Тест отдачи (Upload)..."
    case completed = "Тест завершён"
}

struct SpeedTestResult: Identifiable {
    let id = UUID()
    var pingMs: Double = 0
    var downloadMbps: Double = 0
    var uploadMbps: Double = 0
    var phase: SpeedTestPhase = .idle
    var progress: Double = 0.0
}

struct LocalNetworkInfo {
    var localIP: String = "—"
    var interfaceName: String = "—"
    var connectionType: String = "—"
    var isVPNActive: Bool = false
}
