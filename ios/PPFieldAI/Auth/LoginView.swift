import SwiftUI

struct LoginView: View {
    @ObservedObject var model: AppModel
    @State private var server = UserDefaults.standard.string(forKey: "serverURL") ?? ""
    @State private var email = KeychainStore.get("email") ?? ""
    @State private var password = ""
    @State private var busy = false

    var body: some View {
        NavigationStack {
            Form {
                Section(String(localized: "login.server")) {
                    TextField(String(localized: "login.server.placeholder"), text: $server)
                        .textInputAutocapitalization(.never)
                        .keyboardType(.URL)
                        .autocorrectionDisabled()
                        .frame(minHeight: PPTheme.touch)
                }
                Section {
                    TextField(String(localized: "login.email"), text: $email)
                        .textInputAutocapitalization(.never)
                        .keyboardType(.emailAddress)
                        .textContentType(.username)
                        .frame(minHeight: PPTheme.touch)
                    SecureField(String(localized: "login.password"), text: $password)
                        .textContentType(.password)
                        .frame(minHeight: PPTheme.touch)
                }
                if let message = model.errorMessage {
                    Text(message).foregroundStyle(.red)
                }
                Section {
                    Button(String(localized: "login.submit")) {
                        Task { await submit() }
                    }
                    .buttonStyle(PPPrimaryButtonStyle())
                    .disabled(busy)
                    .listRowInsets(EdgeInsets())
                    .listRowBackground(Color.clear)
                }
            }
            .navigationTitle(String(localized: "login.title"))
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
            Text(String(localized: "unlock.title"))
                .font(.title2.weight(.semibold))
                .foregroundStyle(PPTheme.ink)
            Button(String(localized: "unlock.faceid")) {
                Task { await model.unlockWithBiometrics() }
            }
            .buttonStyle(PPPrimaryButtonStyle())
            Button(String(localized: "unlock.password")) {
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
