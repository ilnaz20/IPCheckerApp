import SwiftUI

struct SpeedTestView: View {
    @StateObject private var service = IPNetworkService.shared
    @State private var isTesting: Bool = false
    @State private var result: SpeedTestResult = SpeedTestResult()
    
    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 24) {
                    // Gauge / Dial representation
                    ZStack {
                        Circle()
                            .stroke(Color.secondary.opacity(0.15), lineWidth: 18)
                            .frame(width: 220, height: 220)
                        
                        Circle()
                            .trim(from: 0.0, to: CGFloat(result.progress))
                            .stroke(
                                AngularGradient(
                                    gradient: Gradient(colors: [.cyan, .blue, .purple]),
                                    center: .center,
                                    startAngle: .degrees(0),
                                    endAngle: .degrees(360)
                                ),
                                style: StrokeStyle(lineWidth: 18, lineCap: .round)
                            )
                            .rotationEffect(.degrees(-90))
                            .frame(width: 220, height: 220)
                            .animation(.easeOut(duration: 0.3), value: result.progress)
                        
                        VStack(spacing: 4) {
                            Text(displayPrimaryMetric())
                                .font(.system(size: 42, weight: .black, design: .rounded))
                                .foregroundColor(.primary)
                            Text(result.phase.rawValue)
                                .font(.caption2)
                                .fontWeight(.semibold)
                                .foregroundColor(.cyan)
                                .multilineTextAlignment(.center)
                                .padding(.horizontal, 20)
                        }
                    }
                    .padding(.top, 20)
                    
                    // 3 Metric Cards Grid
                    HStack(spacing: 12) {
                        MetricCard(title: "PING", value: "\(Int(result.pingMs))", unit: "мс", icon: "timer", color: .green)
                        MetricCard(title: "СКАЧИВАНИЕ", value: String(format: "%.1f", result.downloadMbps), unit: "Мбит/с", icon: "arrow.down.circle.fill", color: .cyan)
                        MetricCard(title: "ОТДАЧА", value: String(format: "%.1f", result.uploadMbps), unit: "Мбит/с", icon: "arrow.up.circle.fill", color: .purple)
                    }
                    
                    // Action Button
                    Button {
                        startTest()
                    } label: {
                        HStack(spacing: 10) {
                            if isTesting {
                                ProgressView()
                                    .tint(.black)
                            } else {
                                Image(systemName: "play.fill")
                            }
                            Text(isTesting ? "Тестирование..." : (result.phase == .completed ? "Повторить тест скорости" : "Запустить тест скорости"))
                                .font(.headline)
                                .fontWeight(.bold)
                        }
                        .foregroundColor(.black)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 16)
                        .background(
                            RoundedRectangle(cornerRadius: 16, style: .continuous)
                                .fill(isTesting ? Color.secondary : Color.cyan)
                        )
                        .shadow(color: Color.cyan.opacity(0.3), radius: 10, y: 5)
                    }
                    .disabled(isTesting)
                    .padding(.top, 8)
                    
                    // Explanatory info box
                    VStack(alignment: .leading, spacing: 6) {
                        Text("КАК РАБОТАЕТ ТЕСТ")
                            .font(.caption2)
                            .fontWeight(.bold)
                            .foregroundColor(.secondary)
                            .tracking(1.0)
                        Text("Замер задержки и пропускной способности выполняется напрямую к вашему европейскому серверу без посредников, отражая реальную скорость вашего соединения.")
                            .font(.caption)
                            .foregroundColor(.secondary)
                            .lineSpacing(3)
                    }
                    .padding(16)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(
                        RoundedRectangle(cornerRadius: 16)
                            .fill(Color(UIColor.secondarySystemGroupedBackground))
                    )
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 12)
            }
            .background(Color(UIColor.systemGroupedBackground).ignoresSafeArea())
            .navigationTitle("Тест скорости")
            .navigationBarTitleDisplayMode(.large)
        }
    }
    
    private func displayPrimaryMetric() -> String {
        switch result.phase {
        case .idle:
            return "0.0"
        case .pinging:
            return "\(Int(result.pingMs))"
        case .downloading:
            return String(format: "%.1f", result.downloadMbps)
        case .uploading, .completed:
            return String(format: "%.1f", result.downloadMbps)
        }
    }
    
    private func startTest() {
        isTesting = true
        UIImpactFeedbackGenerator(style: .medium).impactOccurred()
        Task {
            await service.runSpeedTest { update in
                DispatchQueue.main.async {
                    withAnimation {
                        self.result = update
                    }
                }
            }
            isTesting = false
            UINotificationFeedbackGenerator().notificationOccurred(.success)
        }
    }
}

struct MetricCard: View {
    let title: String
    let value: String
    let unit: String
    let icon: String
    let color: Color
    
    var body: some View {
        VStack(spacing: 8) {
            Image(systemName: icon)
                .font(.title3)
                .foregroundColor(color)
            Text(value)
                .font(.system(size: 22, weight: .bold, design: .rounded))
                .foregroundColor(.primary)
                .minimumScaleFactor(0.7)
                .lineLimit(1)
            Text(unit)
                .font(.caption2)
                .foregroundColor(.secondary)
            Text(title)
                .font(.system(size: 9, weight: .heavy))
                .foregroundColor(.secondary)
                .tracking(0.5)
        }
        .padding(.vertical, 14)
        .padding(.horizontal, 8)
        .frame(maxWidth: .infinity)
        .background(
            RoundedRectangle(cornerRadius: 16, style: .continuous)
                .fill(Color(UIColor.secondarySystemGroupedBackground))
        )
    }
}
