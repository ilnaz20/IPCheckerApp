import SwiftUI

struct DashboardView: View {
    @StateObject private var service = IPNetworkService.shared
    @State private var ipInfo: IPInfo?
    @State private var localInfo: LocalNetworkInfo = LocalNetworkInfo()
    @State private var isLoading: Bool = true
    @State private var errorMessage: String?
    @State private var copied: Bool = false
    
    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 20) {
                    if isLoading && ipInfo == nil {
                        VStack(spacing: 16) {
                            ProgressView()
                                .scaleEffect(1.4)
                                .tint(.cyan)
                            Text("Определяем сетевой адрес...")
                                .font(.subheadline)
                                .foregroundColor(.secondary)
                        }
                        .frame(maxWidth: .infinity, minHeight: 250)
                    } else if let error = errorMessage, ipInfo == nil {
                        VStack(spacing: 12) {
                            Image(systemName: "exclamationmark.triangle.fill")
                                .font(.system(size: 40))
                                .foregroundColor(.orange)
                            Text("Не удалось загрузить данные")
                                .font(.headline)
                            Text(error)
                                .font(.caption)
                                .foregroundColor(.secondary)
                                .multilineTextAlignment(.center)
                            Button("Повторить") {
                                Task { await loadData() }
                            }
                            .buttonStyle(.borderedProminent)
                            .tint(.cyan)
                        }
                        .padding(.vertical, 40)
                    } else if let info = ipInfo {
                        // 1. Hero IP Card
                        VStack(spacing: 14) {
                            HStack {
                                Text("ВАШ ПУБЛИЧНЫЙ IP")
                                    .font(.caption)
                                    .fontWeight(.bold)
                                    .foregroundColor(.secondary)
                                    .tracking(1.2)
                                Spacer()
                                Text(info.isIPv6 ? "IPv6" : "IPv4")
                                    .font(.caption2)
                                    .fontWeight(.heavy)
                                    .padding(.horizontal, 8)
                                    .padding(.vertical, 3)
                                    .background(Capsule().fill(Color.cyan.opacity(0.2)))
                                    .foregroundColor(.cyan)
                            }
                            
                            Button {
                                copyToClipboard(info.ip)
                            } label: {
                                HStack(spacing: 8) {
                                    Text(info.ip)
                                        .font(.system(size: info.isIPv6 ? 22 : 32, weight: .black, design: .monospaced))
                                        .foregroundColor(.white)
                                        .multilineTextAlignment(.center)
                                        .minimumScaleFactor(0.6)
                                        .lineLimit(2)
                                    
                                    Image(systemName: copied ? "checkmark.circle.fill" : "doc.on.doc.fill")
                                        .font(.title3)
                                        .foregroundColor(copied ? .green : .cyan)
                                        .scaleEffect(copied ? 1.2 : 1.0)
                                        .animation(.spring(), value: copied)
                                }
                            }
                            .buttonStyle(.plain)
                            
                            if copied {
                                Text("Скопировано в буфер обмена!")
                                    .font(.caption2)
                                    .fontWeight(.semibold)
                                    .foregroundColor(.green)
                                    .transition(.opacity.combined(with: .scale))
                            }
                            
                            // Country Badge
                            HStack(spacing: 8) {
                                Text(info.flagEmoji)
                                    .font(.title3)
                                Text(info.locationString)
                                    .font(.subheadline)
                                    .fontWeight(.semibold)
                                    .foregroundColor(.primary)
                            }
                            .padding(.horizontal, 16)
                            .padding(.vertical, 8)
                            .background(
                                Capsule()
                                    .fill(Color(UIColor.secondarySystemBackground))
                            )
                        }
                        .padding(22)
                        .frame(maxWidth: .infinity)
                        .background(
                            RoundedRectangle(cornerRadius: 24, style: .continuous)
                                .fill(Color(UIColor.secondarySystemGroupedBackground))
                                .overlay(
                                    RoundedRectangle(cornerRadius: 24, style: .continuous)
                                        .stroke(Color.cyan.opacity(0.25), lineWidth: 1)
                                )
                                .shadow(color: Color.cyan.opacity(0.12), radius: 20, y: 10)
                        )
                        
                        // 2. VPN / Security Status Banner
                        HStack(spacing: 14) {
                            ZStack {
                                Circle()
                                    .fill(info.isVpnOrProxy ? Color.orange.opacity(0.15) : Color.green.opacity(0.15))
                                    .frame(width: 44, height: 44)
                                Image(systemName: info.isVpnOrProxy ? "shield.lefthalf.filled" : "checkmark.shield.fill")
                                    .font(.title3)
                                    .foregroundColor(info.isVpnOrProxy ? .orange : .green)
                            }
                            
                            VStack(alignment: .leading, spacing: 3) {
                                Text(info.isVpnOrProxy ? "Обнаружен VPN / Хостинг" : "Чистый домашний/мобильный IP")
                                    .font(.subheadline)
                                    .fontWeight(.bold)
                                    .foregroundColor(info.isVpnOrProxy ? .orange : .green)
                                Text(info.isVpnOrProxy ? "Трафик идёт через дата-центр или прокси" : "Прямой доступ от интернет-провайдера")
                                    .font(.caption)
                                    .foregroundColor(.secondary)
                            }
                            Spacer()
                        }
                        .padding(16)
                        .frame(maxWidth: .infinity)
                        .background(
                            RoundedRectangle(cornerRadius: 18, style: .continuous)
                                .fill(Color(UIColor.secondarySystemGroupedBackground))
                        )
                        
                        // 3. Detailed Technical Information
                        VStack(spacing: 12) {
                            HStack {
                                Text("СЕТЕВЫЕ ПАРАМЕТРЫ")
                                    .font(.caption)
                                    .fontWeight(.bold)
                                    .foregroundColor(.secondary)
                                    .tracking(1.2)
                                Spacer()
                            }
                            
                            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 12) {
                                InfoCell(title: "Провайдер (ISP)", value: info.isp ?? info.org ?? "—", icon: "building.2.fill")
                                InfoCell(title: "Reverse DNS", value: (info.reverse?.isEmpty ?? true) ? "Нет PTR записи" : info.reverse!, icon: "arrow.triangle.swap")
                                InfoCell(title: "Автономная сеть", value: info.asInfo ?? "—", icon: "network")
                                InfoCell(title: "Город / Регион", value: info.city ?? info.regionName ?? "—", icon: "map.fill")
                            }
                        }
                        
                        // 4. Local Device Network Info
                        VStack(spacing: 12) {
                            HStack {
                                Text("ЛОКАЛЬНО НА ЭТОМ IPHONE")
                                    .font(.caption)
                                    .fontWeight(.bold)
                                    .foregroundColor(.secondary)
                                    .tracking(1.2)
                                Spacer()
                            }
                            
                            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 12) {
                                InfoCell(title: "Локальный IP", value: localInfo.localIP, icon: "iphone")
                                InfoCell(title: "Интерфейс", value: localInfo.interfaceName, icon: "cable.connector")
                                InfoCell(title: "Тип сети", value: localInfo.connectionType, icon: "wifi")
                                InfoCell(title: "VPN Туннель", value: localInfo.isVPNActive ? "Активен" : "Отключен", icon: "lock.shield.fill", accentColor: localInfo.isVPNActive ? .green : .secondary)
                            }
                        }
                    }
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 12)
            }
            .background(Color(UIColor.systemGroupedBackground).ignoresSafeArea())
            .navigationTitle("Мой IP-адрес")
            .navigationBarTitleDisplayMode(.large)
            .toolbar {
                ToolbarItem(placement: .navigationBarTrailing) {
                    Button {
                        Task { await loadData() }
                    } label: {
                        Image(systemName: "arrow.clockwise")
                    }
                }
            }
            .refreshable {
                await loadData()
            }
            .task {
                await loadData()
            }
        }
    }
    
    private func loadData() async {
        isLoading = true
        errorMessage = nil
        localInfo = service.detectLocalNetwork()
        do {
            let fetched = try await service.fetchPublicIPInfo()
            withAnimation(.spring()) {
                self.ipInfo = fetched
                self.isLoading = false
            }
        } catch {
            withAnimation {
                self.errorMessage = error.localizedDescription
                self.isLoading = false
            }
        }
    }
    
    private func copyToClipboard(_ text: String) {
        UIPasteboard.general.string = text
        UIImpactFeedbackGenerator(style: .medium).impactOccurred()
        withAnimation {
            copied = true
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) {
            withAnimation {
                copied = false
            }
        }
    }
}

struct InfoCell: View {
    let title: String
    let value: String
    let icon: String
    var accentColor: Color = .cyan
    
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                Image(systemName: icon)
                    .font(.caption2)
                    .foregroundColor(accentColor)
                Text(title)
                    .font(.caption2)
                    .fontWeight(.semibold)
                    .foregroundColor(.secondary)
                    .lineLimit(1)
            }
            Text(value)
                .font(.subheadline)
                .fontWeight(.bold)
                .foregroundColor(.primary)
                .lineLimit(2)
                .minimumScaleFactor(0.8)
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .fill(Color(UIColor.secondarySystemGroupedBackground))
        )
    }
}
