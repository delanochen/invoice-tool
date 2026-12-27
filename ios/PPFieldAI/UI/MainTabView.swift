import SwiftUI

struct MainTabView: View {
    @ObservedObject var model: AppModel

    var body: some View {
        TabView(selection: $model.selectedTab) {
            cameraTab
                .tabItem { Label(String(localized: "tab.camera"), systemImage: "camera") }
                .tag(0)
            WebContainer(model: model, path: "/field/#orders")
                .tabItem { Label(String(localized: "tab.orders"), systemImage: "list.bullet.rectangle") }
                .tag(1)
            WebContainer(model: model, path: "/field/#ledger")
                .tabItem { Label(String(localized: "tab.ledger"), systemImage: "photo.on.rectangle") }
                .tag(2)
            WebContainer(model: model, path: "/field/#profile")
                .tabItem { Label(String(localized: "tab.profile"), systemImage: "person") }
                .tag(3)
        }
        .tint(PPTheme.brand)
        .fullScreenCover(isPresented: $model.cameraPresented) {
            CameraView(title: model.cameraTitle, tags: model.cameraTags) { results in
                model.finishCamera(results)
            }
        }
        .sheet(isPresented: $model.albumPresented) { AlbumView() }
    }

    private var cameraTab: some View {
        NavigationStack {
            VStack(spacing: 16) {
                WebContainer(model: model, path: "/field/")
                HStack {
                    Button(String(localized: "camera.album")) { model.albumPresented = true }
                        .buttonStyle(PPSecondaryButtonStyle())
                    Button(String(localized: "camera.capture")) {
                        Task { _ = await model.presentCamera(title: SessionClient.shared.userName, tags: []) }
                    }
                    .buttonStyle(PPPrimaryButtonStyle())
                }
                .padding(.horizontal, 16)
                .padding(.bottom, 8)
            }
            .background(PPTheme.background)
            .navigationTitle(String(localized: "app.name"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button(String(localized: "settings.logout")) {
                        Task { await model.logout() }
                    }
                }
            }
        }
    }
}

struct RootView: View {
    @StateObject private var model = AppModel()

    var body: some View {
        Group {
            switch model.phase {
            case .login:
                LoginView(model: model)
            case .unlock:
                UnlockView(model: model)
            case .ready:
                MainTabView(model: model)
            }
        }
        .preferredColorScheme(nil)
    }
}
