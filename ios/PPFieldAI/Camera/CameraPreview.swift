import AVFoundation
import SwiftUI

struct CameraPreview: UIViewRepresentable {
    let session: AVCaptureSession
    var onTap: (CGPoint) -> Void
    var onPinch: (CGFloat) -> Void

    func makeCoordinator() -> Coordinator { Coordinator(onTap: onTap, onPinch: onPinch) }

    func makeUIView(context: Context) -> PreviewView {
        let view = PreviewView()
        view.previewLayer.session = session
        view.previewLayer.videoGravity = .resizeAspectFill
        let tap = UITapGestureRecognizer(target: context.coordinator, action: #selector(Coordinator.handleTap(_:)))
        let pinch = UIPinchGestureRecognizer(target: context.coordinator, action: #selector(Coordinator.handlePinch(_:)))
        view.addGestureRecognizer(tap)
        view.addGestureRecognizer(pinch)
        return view
    }

    func updateUIView(_ uiView: PreviewView, context: Context) {
        uiView.previewLayer.session = session
        if let connection = uiView.previewLayer.connection, connection.isVideoOrientationSupported {
            connection.videoOrientation = currentOrientation()
        }
        context.coordinator.onTap = onTap
        context.coordinator.onPinch = onPinch
    }

    private func currentOrientation() -> AVCaptureVideoOrientation {
        switch UIDevice.current.orientation {
        case .landscapeLeft: return .landscapeRight
        case .landscapeRight: return .landscapeLeft
        case .portraitUpsideDown: return .portraitUpsideDown
        default: return .portrait
        }
    }

    final class Coordinator: NSObject {
        var onTap: (CGPoint) -> Void
        var onPinch: (CGFloat) -> Void
        private var startZoom: CGFloat = 1

        init(onTap: @escaping (CGPoint) -> Void, onPinch: @escaping (CGFloat) -> Void) {
            self.onTap = onTap
            self.onPinch = onPinch
        }

        @objc func handleTap(_ gesture: UITapGestureRecognizer) {
            guard let view = gesture.view as? PreviewView else { return }
            let point = gesture.location(in: view)
            let converted = view.previewLayer.captureDevicePointConverted(fromLayerPoint: point)
            onTap(converted)
        }

        @objc func handlePinch(_ gesture: UIPinchGestureRecognizer) {
            if gesture.state == .began { startZoom = gesture.scale }
            onPinch(max(1, gesture.scale))
        }
    }
}
