import SwiftUI

struct MainTabView: View {
    @ObservedObject var model: AppModel

    var body: some View {
        TabView(selection: $model.selectedTab) {
            cameraTab
                .tabItem { Label(model.localized("tab.camera"), systemImage: "camera") }
                .tag(0)
            WebContainer(model: model, path: "/field/#orders", tabIndex: 1)
                .tabItem { Label(model.localized("tab.orders"), systemImage: "list.bullet.rectangle") }
                .tag(1)
            WebContainer(model: model, path: "/field/#ledger", tabIndex: 2)
                .tabItem { Label(model.localized("tab.ledger"), systemImage: "photo.on.rectangle") }
                .tag(2)
            WebContainer(model: model, path: "/field/#profile", tabIndex: 3)
                .tabItem { Label(model.localized("tab.profile"), systemImage: "person") }
                .tag(3)
        }
        .tint(PPTheme.brand)
        .fullScreenCover(isPresented: $model.cameraPresented) {
            CameraView(title: model.cameraTitle, tags: model.cameraTags) { results in
                model.finishCamera(results)
            }
            .id(model.languageRevision)
        }
        .sheet(isPresented: $model.albumPresented) {
            AlbumView()
                .id(model.languageRevision)
        }
        .id(model.languageRevision)
    }

    private var cameraTab: some View {
        NavigationStack {
            VStack(spacing: 16) {
                WebContainer(model: model, path: "/field/#camera", tabIndex: 0)
                HStack {
                    Button(model.localized("camera.album")) { model.albumPresented = true }
                        .buttonStyle(PPSecondaryButtonStyle())
                    Button(model.localized("camera.capture")) {
                        Task { _ = await model.presentCamera(title: SessionClient.shared.userName, tags: []) }
                    }
                    .buttonStyle(PPPrimaryButtonStyle())
                }
                .padding(.horizontal, 16)
                .padding(.bottom, 8)
            }
            .background(PPTheme.background)
            .navigationTitle(model.localized("app.name"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    LanguagePicker(model: model, compact: true)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button(model.localized("settings.logout")) {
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
        .environment(\.locale, Locale(identifier: model.resolvedLanguage))
        .preferredColorScheme(nil)
    }
}
