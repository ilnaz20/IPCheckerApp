import SwiftUI

struct PortScannerView: View {
    @StateObject private var service = IPNetworkService.shared
    @State private var hostInput: String = ""
    @State private var portInput: String = "443"
    @State private var isChecking: Bool = false
    @State private var currentResult: PortCheckResult?
    @State private var history: [PortCheckResult] = []
    
    private let presets: [(port: Int, name: String)] = [
        (22, "22 (SSH)"),
        (80, "80 (HTTP)"),
        (443, "443 (HTTPS)"),
        (2053, "2053 (X-UI)"),
        (3389, "3389 (RDP)"),
        (4435, "4435 (HY2)"),
        (8080, "8080 (Web)"),
        (8443, "8443 (CDN)"),
        (25565, "25565 (MC)")
    ]
    
    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 20) {
                    // 1. Input Box Card
                    VStack(alignment: .leading, spacing: 14) {
                        Text("ПАРАМЕТРЫ ПРОВЕРКИ")
                            .font(.caption)
                            .fontWeight(.bold)
                            .foregroundColor(.secondary)
                            .tracking(1.2)
                        
                        VStack(spacing: 10) {
                            HStack {
                                Image(systemName: "globe")
                                    .foregroundColor(.cyan)
                                TextField("IP адрес или домен", text: $hostInput)
                                    .keyboardType(.asciiCapable)
                                    .autocapitalization(.none)
                                    .disableAutocorrection(true)
                                
                                Button {
                                    Task {
                                        if let info = try? await service.fetchPublicIPInfo() {
                                            hostInput = info.ip
                                        }
                                    }
                                } label: {
                                    Text("Мой IP")
                                        .font(.caption2)
                                        .fontWeight(.bold)
                                        .padding(.horizontal, 8)
                                        .padding(.vertical, 4)
                                        .background(Capsule().fill(Color.cyan.opacity(0.15)))
                                        .foregroundColor(.cyan)
                                }
                            }
                            .padding(12)
                            .background(RoundedRectangle(cornerRadius: 12).fill(Color(UIColor.tertiarySystemGroupedBackground)))
                            
                            HStack {
                                Image(systemName: "number")
                                    .foregroundColor(.cyan)
                                TextField("Порт (1-65535)", text: $portInput)
                                    .keyboardType(.numberPad)
                            }
                            .padding(12)
                            .background(RoundedRectangle(cornerRadius: 12).fill(Color(UIColor.tertiarySystemGroupedBackground)))
                        }
                        
                        // Presets Grid
                        Text("Быстрый выбор:")
                            .font(.caption2)
                            .foregroundColor(.secondary)
                        
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 8) {
                                ForEach(presets, id: \.port) { p in
                                    Button {
                                        portInput = String(p.port)
                                        UIImpactFeedbackGenerator(style: .light).impactOccurred()
                                        Task { await runCheck() }
                                    } label: {
                                        Text(p.name)
                                            .font(.caption)
                                            .fontWeight(.medium)
                                            .padding(.horizontal, 10)
                                            .padding(.vertical, 6)
                                            .background(
                                                Capsule()
                                                    .fill(portInput == String(p.port) ? Color.cyan : Color(UIColor.tertiarySystemGroupedBackground))
                                            )
                                            .foregroundColor(portInput == String(p.port) ? .black : .primary)
                                    }
                                }
                            }
                        }
                        
                        Button {
                            Task { await runCheck() }
                        } label: {
                            HStack {
                                if isChecking {
                                    ProgressView()
                                        .tint(.white)
                                } else {
                                    Image(systemName: "bolt.horizontal.fill")
                                }
                                Text(isChecking ? "Проверяем подключение..." : "Проверить порт")
                                    .fontWeight(.bold)
                            }
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 14)
                            .background(
                                RoundedRectangle(cornerRadius: 14)
                                    .fill(isChecking ? Color.secondary : Color.cyan)
                            )
                            .foregroundColor(.black)
                        }
                        .disabled(isChecking || hostInput.trimmingCharacters(in: .whitespaces).isEmpty || portInput.isEmpty)
                    }
                    .padding(20)
                    .background(
                        RoundedRectangle(cornerRadius: 24, style: .continuous)
                            .fill(Color(UIColor.secondarySystemGroupedBackground))
                    )
                    
                    // 2. Active Result Card
                    if let result = currentResult {
                        VStack(spacing: 12) {
                            HStack(spacing: 12) {
                                ZStack {
                                    Circle()
                                        .fill(result.isOpen ? Color.green.opacity(0.18) : Color.red.opacity(0.18))
                                        .frame(width: 48, height: 48)
                                    Image(systemName: result.isOpen ? "checkmark.circle.fill" : "xmark.circle.fill")
                                        .font(.title2)
                                        .foregroundColor(result.isOpen ? .green : .red)
                                }
                                
                                VStack(alignment: .leading, spacing: 3) {
                                    Text(result.isOpen ? "ПОРТ ОТКРЫТ" : "ПОРТ ЗАКРЫТ / ТАЙМАУТ")
                                        .font(.headline)
                                        .fontWeight(.heavy)
                                        .foregroundColor(result.isOpen ? .green : .red)
                                    Text("\(result.serviceName) на \(result.host):\(result.port)")
                                        .font(.caption)
                                        .foregroundColor(.secondary)
                                }
                                Spacer()
                                
                                if let ms = result.pingMs {
                                    VStack(alignment: .trailing, spacing: 2) {
                                        Text("\(Int(ms)) мс")
                                            .font(.headline)
                                            .fontWeight(.bold)
                                            .foregroundColor(.cyan)
                                        Text("отклик")
                                            .font(.caption2)
                                            .foregroundColor(.secondary)
                                    }
                                }
                            }
                            
                            if let err = result.errorMessage {
                                Text(err)
                                    .font(.caption2)
                                    .foregroundColor(.orange)
                                    .frame(maxWidth: .infinity, alignment: .leading)
                            }
                        }
                        .padding(18)
                        .background(
                            RoundedRectangle(cornerRadius: 20, style: .continuous)
                                .fill(result.isOpen ? Color.green.opacity(0.08) : Color.red.opacity(0.08))
                                .overlay(
                                    RoundedRectangle(cornerRadius: 20, style: .continuous)
                                        .stroke(result.isOpen ? Color.green.opacity(0.3) : Color.red.opacity(0.3), lineWidth: 1)
                                )
                        )
                        .transition(.scale.combined(with: .opacity))
                    }
                    
                    // 3. History
                    if !history.isEmpty {
                        VStack(alignment: .leading, spacing: 12) {
                            HStack {
                                Text("ИСТОРИЯ ПРОВЕРОК")
                                    .font(.caption)
                                    .fontWeight(.bold)
                                    .foregroundColor(.secondary)
                                    .tracking(1.2)
                                Spacer()
                                Button("Очистить") {
                                    withAnimation { history.removeAll() }
                                }
                                .font(.caption2)
                                .foregroundColor(.secondary)
                            }
                            
                            VStack(spacing: 8) {
                                ForEach(history) { item in
                                    HStack {
                                        Circle()
                                            .fill(item.isOpen ? Color.green : Color.red)
                                            .frame(width: 8, height: 8)
                                        Text("\(item.host):\(item.port)")
                                            .font(.subheadline)
                                            .fontWeight(.semibold)
                                        Text("(\(item.serviceName))")
                                            .font(.caption)
                                            .foregroundColor(.secondary)
                                        Spacer()
                                        if let ms = item.pingMs {
                                            Text("\(Int(ms)) мс")
                                                .font(.caption)
                                                .foregroundColor(.cyan)
                                        }
                                    }
                                    .padding(12)
                                    .background(RoundedRectangle(cornerRadius: 12).fill(Color(UIColor.secondarySystemGroupedBackground)))
                                }
                            }
                        }
                    }
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 12)
            }
            .background(Color(UIColor.systemGroupedBackground).ignoresSafeArea())
            .navigationTitle("Проверка портов")
            .navigationBarTitleDisplayMode(.large)
            .task {
                if hostInput.isEmpty {
                    if let info = try? await service.fetchPublicIPInfo() {
                        hostInput = info.ip
                    }
                }
            }
        }
    }
    
    private func runCheck() async {
        guard let p = Int(portInput), p > 0, p <= 65535 else { return }
        let h = hostInput.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !h.isEmpty else { return }
        
        isChecking = true
        let res = await service.checkPort(host: h, port: p)
        UIImpactFeedbackGenerator(style: res.isOpen ? .medium : .light).impactOccurred()
        withAnimation(.spring()) {
            currentResult = res
            history.insert(res, at: 0)
            if history.count > 10 { history.removeLast() }
            isChecking = false
        }
    }
}
