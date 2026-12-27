import SwiftUI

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
                Section(model.localized("settings.language.title")) {
                    LanguagePicker(model: model)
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

struct UnlockView: View {
    @ObservedObject var model: AppModel

    var body: some View {
        VStack(spacing: 20) {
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
            LanguagePicker(model: model, compact: true)
        }
        .padding(24)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(PPTheme.background)
        .task { await model.unlockWithBiometrics() }
    }
}
