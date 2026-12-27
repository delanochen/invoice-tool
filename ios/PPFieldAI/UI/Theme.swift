import SwiftUI

enum PPTheme {
    static let brand = Color(red: 15 / 255, green: 118 / 255, blue: 110 / 255)
    static let brandDark = Color(red: 9 / 255, green: 83 / 255, blue: 73 / 255)
    static let accent = Color(red: 141 / 255, green: 198 / 255, blue: 63 / 255)
    static let ink = Color(red: 23 / 255, green: 51 / 255, blue: 47 / 255)
    static let muted = Color(red: 96 / 255, green: 115 / 255, blue: 110 / 255)
    static let background = Color(red: 243 / 255, green: 247 / 255, blue: 246 / 255)
    static let cameraChrome = Color(red: 8 / 255, green: 20 / 255, blue: 17 / 255)
    static let touch: CGFloat = 44
    static let primaryTouch: CGFloat = 48
    static let radius: CGFloat = 12
}

struct PPPrimaryButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.headline)
            .frame(maxWidth: .infinity, minHeight: PPTheme.primaryTouch)
            .foregroundStyle(.white)
            .background(PPTheme.brand.opacity(configuration.isPressed ? 0.82 : 1), in: RoundedRectangle(cornerRadius: PPTheme.radius, style: .continuous))
    }
}

struct PPSecondaryButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.body.weight(.semibold))
            .frame(minWidth: PPTheme.touch, minHeight: PPTheme.touch)
            .padding(.horizontal, 12)
            .foregroundStyle(PPTheme.brand)
            .background(PPTheme.background.opacity(configuration.isPressed ? 0.7 : 1), in: RoundedRectangle(cornerRadius: PPTheme.radius, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: PPTheme.radius, style: .continuous)
                    .stroke(PPTheme.brand.opacity(0.35), lineWidth: 1)
            )
    }
}
