import UIKit

struct WatermarkContext {
    var siteName: String
    var siteAddress: String
    var employeeName: String
    var equipmentNumber: String
    var equipmentModel: String
    var positionNumber: String
    var containerNumber: String
    var photoType: String
    var photoRole: String
    var note: String
    var tags: [String]
    var watermarkAt: Date
    var timezoneName: String
    var latitude: Double
    var longitude: Double
    var accuracy: Double
    var source: String
}

enum WatermarkRenderer {
    static func stamp(_ image: UIImage, context: WatermarkContext) -> UIImage {
        let size = image.size
        let format = UIGraphicsImageRendererFormat.default()
        format.scale = image.scale
        let renderer = UIGraphicsImageRenderer(size: size, format: format)
        return renderer.image { ctx in
            image.draw(in: CGRect(origin: .zero, size: size))
            drawCard(in: ctx.cgContext, width: size.width, height: size.height, context: context)
        }
    }

    static func jpegData(_ image: UIImage, quality: CGFloat = 0.82, maxEdge: CGFloat = 1800) -> Data? {
        let scaled = scale(image, maxEdge: maxEdge)
        return scaled.jpegData(compressionQuality: quality)
    }

    private static func scale(_ image: UIImage, maxEdge: CGFloat) -> UIImage {
        let longest = max(image.size.width, image.size.height)
        guard longest > maxEdge else { return image }
        let ratio = maxEdge / longest
        let size = CGSize(width: image.size.width * ratio, height: image.size.height * ratio)
        let renderer = UIGraphicsImageRenderer(size: size)
        return renderer.image { _ in image.draw(in: CGRect(origin: .zero, size: size)) }
    }

    private static func drawCard(in context: CGContext, width: CGFloat, height: CGFloat, context info: WatermarkContext) {
        let fontSize = max(11, min(width, height) * 0.021)
        let cardWidth = width * (width > height ? 0.50 : 0.65)
        let pad = fontSize * 0.68
        let labelWidth = fontSize * 5.8
        let lineHeight = fontSize * 1.18
        let innerWidth = cardWidth - pad * 2
        let valueWidth = innerWidth - labelWidth
        let headerFont = fontSize * 1.22
        let companyFont = fontSize * 0.90
        let logoSize = fontSize * 2.12
        let logoGap = fontSize * 0.55

        let typeLabels = [
            "equipment": L10n.t("watermark.type.equipment"),
            "arrival": L10n.t("watermark.type.arrival"),
            "departure": L10n.t("watermark.type.departure"),
            "safety": L10n.t("watermark.type.safety"),
            "general": L10n.t("watermark.type.general"),
            "legacy": L10n.t("watermark.type.legacy"),
        ]
        let typeText = ["nameplate", "device_info"].contains(info.photoRole) ? L10n.t("watermark.type.device_info") : (typeLabels[info.photoType] ?? info.photoType)
        var rows: [(String, String, Int)] = []
        if !info.equipmentNumber.isEmpty { rows.append((L10n.t("watermark.machine"), info.equipmentNumber, 2)) }
        if !info.equipmentModel.isEmpty { rows.append((L10n.t("watermark.model"), info.equipmentModel, 2)) }
        if !info.positionNumber.isEmpty { rows.append((L10n.t("watermark.location"), info.positionNumber, 1)) }
        if !info.containerNumber.isEmpty { rows.append((L10n.t("watermark.container"), info.containerNumber, 1)) }
        rows.append((L10n.t("watermark.type"), typeText, 1))
        if !info.note.isEmpty { rows.append((L10n.t("watermark.note"), info.note, 2)) }
        if !info.tags.isEmpty { rows.append((L10n.t("watermark.tags"), info.tags.joined(separator: " / "), 2)) }
        rows.append((L10n.t("watermark.technician"), info.employeeName, 2))
        rows.append((L10n.t("watermark.time"), localTime(info), 2))
        rows.append((L10n.t("watermark.address"), info.siteAddress.isEmpty ? (info.siteName.isEmpty ? L10n.t("watermark.address.empty") : info.siteName) : info.siteAddress, 3))

        let title = wrap(info.siteName.isEmpty ? "Prasinos Power" : info.siteName, font: .boldSystemFont(ofSize: headerFont), width: innerWidth - logoSize - logoGap, maxLines: 2)
        let headerHeight = pad * 1.65 + CGFloat(title.count) * headerFont * 1.08 + companyFont * 1.28
        let rendered = rows.map { row in (row.0, wrap(row.1, font: .systemFont(ofSize: fontSize, weight: .semibold), width: valueWidth, maxLines: row.2)) }
        let bodyHeight = rendered.reduce(CGFloat(0)) { $0 + CGFloat($1.1.count) * lineHeight + fontSize * 0.20 }
        let footerFont = fontSize * 0.72
        let cardHeight = headerHeight + pad * 1.5 + bodyHeight + footerFont * 2.75
        let scale = min(1, height * 0.43 / cardHeight)
        let margin = max(6, min(width, height) * 0.018)
        let origin = CGPoint(x: margin, y: height - margin - cardHeight * scale)

        context.saveGState()
        context.translateBy(x: origin.x, y: origin.y)
        context.scaleBy(x: scale, y: scale)

        let card = CGRect(x: 0, y: 0, width: cardWidth, height: cardHeight)
        let path = UIBezierPath(roundedRect: card, cornerRadius: fontSize * 0.4)
        context.setShadow(offset: CGSize(width: 0, height: fontSize * 0.16), blur: fontSize * 0.6, color: UIColor.black.withAlphaComponent(0.18).cgColor)
        UIColor.white.withAlphaComponent(0.84).setFill()
        path.fill()
        context.setShadow(offset: .zero, blur: 0, color: nil)

        context.saveGState()
        path.addClip()
        let colors = [UIColor(red: 9/255, green: 83/255, blue: 73/255, alpha: 0.88).cgColor,
                      UIColor(red: 15/255, green: 118/255, blue: 110/255, alpha: 0.85).cgColor] as CFArray
        if let gradient = CGGradient(colorsSpace: CGColorSpaceCreateDeviceRGB(), colors: colors, locations: [0, 1]) {
            context.drawLinearGradient(gradient, start: .zero, end: CGPoint(x: cardWidth, y: 0), options: [])
        }
        UIColor(red: 141/255, green: 198/255, blue: 63/255, alpha: 1).setFill()
        context.fill(CGRect(x: 0, y: headerHeight - fontSize * 0.13, width: cardWidth, height: fontSize * 0.13))
        context.restoreGState()

        if let logo = officialLogo() ?? UIImage(named: "logo") ?? loadLogo() {
            logo.draw(in: CGRect(x: pad, y: pad, width: logoSize, height: logoSize))
        }
        let titleX = pad + logoSize + logoGap
        for (index, line) in title.enumerated() {
            (line as NSString).draw(at: CGPoint(x: titleX, y: pad + CGFloat(index) * headerFont * 1.08), withAttributes: [
                .font: UIFont.boldSystemFont(ofSize: headerFont),
                .foregroundColor: UIColor.white,
            ])
        }
        ("Prasinos Power" as NSString).draw(at: CGPoint(x: titleX, y: pad + CGFloat(title.count) * headerFont * 1.08 + companyFont * 0.10), withAttributes: [
            .font: UIFont.systemFont(ofSize: companyFont, weight: .semibold),
            .foregroundColor: UIColor(red: 225/255, green: 242/255, blue: 236/255, alpha: 1),
        ])

        var rowY = headerHeight + pad * 0.75
        for row in rendered {
            (row.0 as NSString).draw(at: CGPoint(x: pad, y: rowY + fontSize * 0.08), withAttributes: [
                .font: UIFont.systemFont(ofSize: fontSize * 0.86, weight: .medium),
                .foregroundColor: UIColor(red: 83/255, green: 100/255, blue: 94/255, alpha: 1),
            ])
            for (index, line) in row.1.enumerated() {
                (line as NSString).draw(at: CGPoint(x: pad + labelWidth, y: rowY + CGFloat(index) * lineHeight), withAttributes: [
                    .font: UIFont.systemFont(ofSize: fontSize, weight: .semibold),
                    .foregroundColor: UIColor(red: 20/255, green: 46/255, blue: 40/255, alpha: 1),
                ])
            }
            rowY += CGFloat(row.1.count) * lineHeight + fontSize * 0.20
        }
        UIColor(red: 15/255, green: 118/255, blue: 110/255, alpha: 0.18).setFill()
        context.fill(CGRect(x: pad, y: rowY, width: innerWidth, height: max(1, fontSize * 0.035)))
        let coords = String(format: "%.5f, %.5f  ·  ±%dm", info.latitude, info.longitude, Int(info.accuracy.rounded()))
        let source = info.source == "camera" ? L10n.t("watermark.source.camera") : L10n.t("watermark.source.other")
        for (index, line) in [coords, source].enumerated() {
            (line as NSString).draw(at: CGPoint(x: pad, y: rowY + fontSize * 0.4 + CGFloat(index) * footerFont * 1.4), withAttributes: [
                .font: UIFont.systemFont(ofSize: footerFont, weight: .medium),
                .foregroundColor: UIColor(red: 88/255, green: 107/255, blue: 99/255, alpha: 1),
            ])
        }
        context.restoreGState()
    }

    private static func localTime(_ info: WatermarkContext) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_GB")
        formatter.timeZone = TimeZone(identifier: info.timezoneName) ?? .current
        formatter.dateFormat = "yyyy-MM-dd HH:mm:ss"
        let offset = formatter.timeZone.secondsFromGMT(for: info.watermarkAt)
        let hours = offset / 3600
        let minutes = abs(offset / 60) % 60
        let gmt = minutes == 0 ? String(format: "GMT%+d", hours) : String(format: "GMT%+d:%02d", hours, minutes)
        return formatter.string(from: info.watermarkAt) + " " + gmt
    }

    private static func wrap(_ value: String, font: UIFont, width: CGFloat, maxLines: Int) -> [String] {
        let chars = Array(value.replacingOccurrences(of: "\\s+", with: " ", options: .regularExpression).trimmingCharacters(in: .whitespacesAndNewlines))
        var lines: [String] = []
        var line = ""
        for char in chars {
            let next = line + String(char)
            if !line.isEmpty && (next as NSString).size(withAttributes: [.font: font]).width > width {
                lines.append(line.trimmingCharacters(in: .whitespaces))
                line = String(char).trimmingCharacters(in: .whitespaces)
            } else {
                line = next
            }
        }
        if !line.isEmpty { lines.append(line) }
        if lines.count > maxLines {
            var visible = Array(lines.prefix(maxLines))
            var last = visible[maxLines - 1]
            while !last.isEmpty && ((last + "…") as NSString).size(withAttributes: [.font: font]).width > width {
                last = String(last.dropLast())
            }
            visible[maxLines - 1] = last + "…"
            return visible
        }
        return lines.isEmpty ? ["—"] : lines
    }

    private static func officialLogo() -> UIImage? {
        guard let url = Bundle.main.url(forResource: "field-logo-128", withExtension: "png"),
              let data = try? Data(contentsOf: url) else { return nil }
        return UIImage(data: data)
    }

    private static func loadLogo() -> UIImage? {
        officialLogo()
    }
}
