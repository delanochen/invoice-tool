import SwiftUI

struct CameraTag: Identifiable, Hashable {
    let id: String
    var label: String
}

struct CameraCaptureResult {
    let jpeg: Data
    let original: Data
    let tags: [String]
    let capturedAt: Date
}

struct CameraView: View {
    @StateObject private var camera = CameraSession()
    @Environment(\.dismiss) private var dismiss
    @State private var selected: Set<String> = []
    @State private var tags: [CameraTag]
    @State private var newTag = ""
    @State private var burst: [Data] = []
    @State private var showAlbum = false
    var title: String
    var onFinish: ([CameraCaptureResult]) -> Void

    init(title: String, tags: [CameraTag], onFinish: @escaping ([CameraCaptureResult]) -> Void) {
        self.title = title
        _tags = State(initialValue: tags)
        self.onFinish = onFinish
    }

    var body: some View {
        ZStack {
            PPTheme.cameraChrome.ignoresSafeArea()
            VStack(spacing: 0) {
                HStack {
                    Button(String(localized: "camera.close")) { finish() }
                        .frame(minWidth: PPTheme.touch, minHeight: PPTheme.touch)
                    Spacer()
                    Text(title).font(.headline).foregroundStyle(.white).lineLimit(1)
                    Spacer()
                    Button(camera.usingFront ? String(localized: "camera.rear") : String(localized: "camera.front")) { camera.flip() }
                        .frame(minWidth: PPTheme.touch, minHeight: PPTheme.touch)
                }
                .foregroundStyle(.white)
                .padding(.horizontal, 12)

                tagBar

                CameraPreview(session: camera.session, onTap: { camera.focus(at: $0) }, onPinch: { camera.setZoom($0) })
                    .ignoresSafeArea(edges: .horizontal)

                HStack(spacing: 20) {
                    Button(flashLabel) { cycleFlash() }
                        .frame(minWidth: PPTheme.touch, minHeight: PPTheme.touch)
                    Button {
                        Task { await shoot() }
                    } label: {
                        Circle().fill(.white).frame(width: 72, height: 72)
                            .overlay(Circle().stroke(PPTheme.brand, lineWidth: 4))
                    }
                    .accessibilityLabel(String(localized: "camera.capture"))
                    Button(String(localized: "camera.album")) { showAlbum = true }
                        .frame(minWidth: PPTheme.touch, minHeight: PPTheme.touch)
                }
                .foregroundStyle(.white)
                .padding(.vertical, 16)
            }
        }
        .onAppear { camera.start() }
        .onDisappear { camera.stop() }
        .sheet(isPresented: $showAlbum) {
            AlbumView()
        }
        .alert(String(localized: "camera.permission"), isPresented: $camera.permissionDenied) {
            Button("OK", role: .cancel) { dismiss() }
        }
    }

    private var tagBar: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("\(String(localized: "camera.tags")) \(selected.count)/5")
                .font(.caption)
                .foregroundStyle(.white.opacity(0.8))
            ScrollView(.horizontal, showsIndicators: false) {
                HStack {
                    ForEach(tags) { tag in
                        Button(tag.label) { toggle(tag.label) }
                            .padding(.horizontal, 12)
                            .frame(minHeight: PPTheme.touch)
                            .background(selected.contains(tag.label) ? PPTheme.brand.opacity(0.72) : Color.white.opacity(0.18), in: Capsule())
                            .foregroundStyle(.white)
                    }
                }
            }
            HStack {
                TextField(String(localized: "camera.tags.add"), text: $newTag)
                    .textFieldStyle(.roundedBorder)
                    .frame(minHeight: PPTheme.touch)
                Button(String(localized: "camera.tags.add")) { addTag() }
                    .buttonStyle(PPSecondaryButtonStyle())
            }
        }
        .padding(12)
        .background(Color.clear)
    }

    private var flashLabel: String {
        switch camera.flashMode {
        case .on: return String(localized: "camera.flash.on")
        case .auto: return String(localized: "camera.flash.auto")
        default: return String(localized: "camera.flash.off")
        }
    }

    private func cycleFlash() {
        switch camera.flashMode {
        case .off: camera.flashMode = .on
        case .on: camera.flashMode = .auto
        default: camera.flashMode = .off
        }
    }

    private func toggle(_ label: String) {
        if selected.contains(label) { selected.remove(label) }
        else if selected.count < 5 { selected.insert(label) }
    }

    private func addTag() {
        let label = String(newTag.trimmingCharacters(in: .whitespacesAndNewlines).prefix(20))
        guard !label.isEmpty else { return }
        if !tags.contains(where: { $0.label == label }) {
            tags.append(CameraTag(id: label, label: label))
        }
        toggle(label)
        newTag = ""
    }

    private func shoot() async {
        do {
            let data = try await camera.capture()
            burst.append(data)
        } catch {}
    }

    private func finish() {
        let results = burst.map { CameraCaptureResult(jpeg: $0, original: $0, tags: Array(selected), capturedAt: Date()) }
        onFinish(results)
        dismiss()
    }
}
