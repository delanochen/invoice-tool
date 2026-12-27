import SwiftUI
import UIKit

struct AlbumView: View {
    @Environment(\.dismiss) private var dismiss
    @State private var drafts: [DraftPhoto] = []
    @State private var selected: Set<String> = []
    @State private var preview: DraftPhoto?
    @State private var shareItems: [Any] = []
    @State private var showShare = false

    var body: some View {
        NavigationStack {
            Group {
                if drafts.isEmpty {
                    Text(String(localized: "album.empty")).foregroundStyle(PPTheme.muted)
                } else {
                    ScrollView {
                        LazyVGrid(columns: [GridItem(.adaptive(minimum: 104), spacing: 8)], spacing: 8) {
                            ForEach(drafts) { draft in
                                Button {
                                    if selected.contains(draft.clientId) { selected.remove(draft.clientId) }
                                    else { selected.insert(draft.clientId) }
                                } label: {
                                    thumb(draft)
                                }
                                .simultaneousGesture(LongPressGesture().onEnded { _ in preview = draft })
                            }
                        }
                        .padding(12)
                    }
                }
            }
            .navigationTitle(String(localized: "album.title"))
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button(String(localized: "camera.close")) { dismiss() } }
                ToolbarItemGroup(placement: .bottomBar) {
                    Button(String(localized: "album.share")) { shareSelected() }.disabled(selected.isEmpty)
                    Button(String(localized: "album.save")) { saveSelected() }.disabled(selected.isEmpty)
                    Button(String(localized: "album.delete"), role: .destructive) { deleteSelected() }.disabled(selected.isEmpty)
                }
            }
            .sheet(item: $preview) { draft in
                PhotoPreviewView(draft: draft) {
                    SQLiteStore.shared.deleteDraft(clientId: draft.clientId)
                    reload()
                }
            }
            .sheet(isPresented: $showShare) {
                ShareSheet(items: shareItems)
            }
            .onAppear(perform: reload)
        }
    }

    private func thumb(_ draft: DraftPhoto) -> some View {
        let image = UIImage(contentsOfFile: draft.watermarkedPath) ?? UIImage(contentsOfFile: draft.originalPath)
        return ZStack(alignment: .topTrailing) {
            if let image {
                Image(uiImage: image).resizable().scaledToFill().frame(height: 104).clipped()
            } else {
                Color.gray.opacity(0.2).frame(height: 104)
            }
            if selected.contains(draft.clientId) {
                Image(systemName: "checkmark.circle.fill").foregroundStyle(PPTheme.brand).padding(6)
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
    }

    private func reload() {
        drafts = SQLiteStore.shared.drafts(userId: SessionClient.shared.userId ?? 0)
    }

    private func selectedDrafts() -> [DraftPhoto] {
        drafts.filter { selected.contains($0.clientId) }
    }

    private func shareSelected() {
        shareItems = selectedDrafts().compactMap { UIImage(contentsOfFile: $0.watermarkedPath) }
        showShare = !shareItems.isEmpty
    }

    private func saveSelected() {
        for draft in selectedDrafts() {
            if let image = UIImage(contentsOfFile: draft.watermarkedPath) {
                UIImageWriteToSavedPhotosAlbum(image, nil, nil, nil)
            }
        }
    }

    private func deleteSelected() {
        selected.forEach { SQLiteStore.shared.deleteDraft(clientId: $0) }
        selected.removeAll()
        reload()
    }
}

struct PhotoPreviewView: View {
    let draft: DraftPhoto
    var onDelete: () -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var scale: CGFloat = 1

    var body: some View {
        NavigationStack {
            TabView {
                previewImage(draft.watermarkedPath)
                previewImage(draft.originalPath)
            }
            .tabViewStyle(.page)
            .background(Color.black)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button(String(localized: "camera.close")) { dismiss() } }
                ToolbarItem(placement: .destructiveAction) {
                    Button(String(localized: "preview.delete"), role: .destructive) {
                        onDelete()
                        dismiss()
                    }
                }
            }
        }
    }

    private func previewImage(_ path: String) -> some View {
        Group {
            if let image = UIImage(contentsOfFile: path) {
                Image(uiImage: image)
                    .resizable()
                    .scaledToFit()
                    .scaleEffect(scale)
                    .gesture(MagnificationGesture().onChanged { scale = max(1, $0) }.onEnded { _ in if scale < 1 { scale = 1 } })
            }
        }
    }
}

struct ShareSheet: UIViewControllerRepresentable {
    let items: [Any]
    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: items, applicationActivities: nil)
    }
    func updateUIViewController(_ uiViewController: UIActivityViewController, context: Context) {}
}
