import SwiftUI

struct LanguagePicker: View {
    @ObservedObject var model: AppModel
    var compact = false

    var body: some View {
        Group {
            if compact {
                Picker(model.localized("settings.language.title"), selection: preferenceBinding) {
                    ForEach(AppLanguagePreference.allCases) { option in
                        Text(option.menuLabel).tag(option)
                    }
                }
                .pickerStyle(.menu)
            } else {
                Picker(model.localized("settings.language.title"), selection: preferenceBinding) {
                    ForEach(AppLanguagePreference.allCases) { option in
                        Text(option.menuLabel).tag(option)
                    }
                }
                .pickerStyle(.inline)
            }
        }
        .frame(minHeight: PPTheme.touch)
        .accessibilityLabel(model.localized("settings.language.title"))
    }

    private var preferenceBinding: Binding<AppLanguagePreference> {
        Binding(
            get: { model.languagePreference },
            set: { model.setLanguagePreference($0) }
        )
    }
}
