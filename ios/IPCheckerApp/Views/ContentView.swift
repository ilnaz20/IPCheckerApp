import SwiftUI

struct ContentView: View {
    @State private var selectedTab: Int = 0
    
    var body: some View {
        TabView(selection: $selectedTab) {
            DashboardView()
                .tabItem {
                    Label("Мой IP", systemImage: "globe.europe.africa.fill")
                }
                .tag(0)
            
            PortScannerView()
                .tabItem {
                    Label("Порты", systemImage: "point.3.connected.trianglepath.dotted")
                }
                .tag(1)
            
            SpeedTestView()
                .tabItem {
                    Label("Скорость", systemImage: "speedometer")
                }
                .tag(2)
            
            WebCompanionView()
                .tabItem {
                    Label("Веб", systemImage: "safari.fill")
                }
                .tag(3)
        }
        .tint(.cyan)
    }
}
