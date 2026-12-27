import SwiftUI
import UIKit

struct LoginView: View {
    @ObservedObject var model: AppModel
    @State private var server = {
        let saved = UserDefaults.standard.string(forKey: "serverURL")?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        return saved.isEmpty ? "https://invoice.prasinospower.com" : saved
    }()
    @State private var email = KeychainStore.get("email") ?? ""
    @State private var password = ""
    @State private var busy = false

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    HStack {
                        Spacer()
                        OfficialLogoView(size: 72)
                        Spacer()
                    }
                    .listRowBackground(Color.clear)
                }
                Section(model.localized("login.server")) {
                    TextField(model.localized("login.server.placeholder"), text: $server)
                        .textInputAutocapitalization(.never)
                        .keyboardType(.URL)
                        .autocorrectionDisabled()
                        .frame(minHeight: PPTheme.touch)
                }
                Section {
                    TextField(model.localized("login.email"), text: $email)
                        .textInputAutocapitalization(.never)
                        .keyboardType(.emailAddress)
                        .textContentType(.username)
                        .frame(minHeight: PPTheme.touch)
                    SecureField(model.localized("login.password"), text: $password)
                        .textContentType(.password)
                        .frame(minHeight: PPTheme.touch)
                }
                if let message = model.errorMessage {
                    Text(message).foregroundStyle(.red)
                }
                Section {
                    Button(model.localized("login.submit")) {
                        Task { await submit() }
                    }
                    .buttonStyle(PPPrimaryButtonStyle())
                    .disabled(busy)
                    .listRowInsets(EdgeInsets())
                    .listRowBackground(Color.clear)
                }
            }
            .navigationTitle(model.localized("login.title"))
            .tint(PPTheme.brand)
        }
    }

    private func submit() async {
        busy = true
        defer { busy = false }
        await model.login(server: server, email: email, password: password)
    }
}

struct OfficialLogoView: View {
    var size: CGFloat = 72

    var body: some View {
        Group {
            if let image = OfficialLogo.image {
                Image(uiImage: image)
                    .resizable()
                    .scaledToFit()
            }
        }
        .frame(width: size, height: size)
        .clipShape(RoundedRectangle(cornerRadius: size * 0.22, style: .continuous))
        .accessibilityHidden(true)
    }
}

enum OfficialLogo {
    static var image: UIImage? {
        guard let url = Bundle.main.url(forResource: "field-logo-128", withExtension: "png"),
              let data = try? Data(contentsOf: url) else { return nil }
        return UIImage(data: data)
    }
}

struct UnlockView: View {
    @ObservedObject var model: AppModel

    var body: some View {
        VStack(spacing: 20) {
            OfficialLogoView(size: 72)
            Text(model.localized("unlock.title"))
                .font(.title2.weight(.semibold))
                .foregroundStyle(PPTheme.ink)
            Button(L10n.biometricUnlockTitle) {
                Task { await model.unlockWithBiometrics() }
            }
            .buttonStyle(PPPrimaryButtonStyle())
            Button(model.localized("unlock.password")) {
                model.requirePasswordLogin()
            }
            .buttonStyle(PPSecondaryButtonStyle())
        }
        .padding(24)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(PPTheme.background)
        .task { await model.unlockWithBiometrics() }
    }
}
