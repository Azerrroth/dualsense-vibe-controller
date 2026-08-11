import AppKit
import ApplicationServices
import AVFoundation
import Darwin
import Foundation

@Sendable func log(_ message: String) {
    FileHandle.standardOutput.write(Data("[native-launcher] \(message)\n".utf8))
}

guard let projectRoot = CommandLine.arguments.dropFirst().first else {
    log("missing project root argument")
    exit(2)
}

let projectURL = URL(fileURLWithPath: projectRoot, isDirectory: true)
let pythonURL = projectURL.appendingPathComponent(".venv/bin/python3")
guard FileManager.default.isExecutableFile(atPath: pythonURL.path) else {
    log("Python runtime is missing; run ./ds5 install in \(projectRoot)")
    exit(2)
}

let runtimeURL = projectURL.appendingPathComponent(".runtime", isDirectory: true)
let permissionStatusURL = runtimeURL.appendingPathComponent("native-permissions.json")
let application = NSApplication.shared
application.setActivationPolicy(.accessory)

let initialMicrophoneStatus = AVCaptureDevice.authorizationStatus(for: .audio)

@Sendable func microphoneStatusName(_ status: AVAuthorizationStatus) -> String {
    switch status {
    case .authorized: return "authorized"
    case .denied: return "denied"
    case .restricted: return "restricted"
    case .notDetermined: return "not_determined"
    @unknown default: return "unknown"
    }
}

@Sendable func writePermissionStatus(_ microphoneStatus: AVAuthorizationStatus) {
    let payload: [String: Any] = [
        "accessibility": AXIsProcessTrusted(),
        "microphone": microphoneStatusName(microphoneStatus),
        "updated_at": Date().timeIntervalSince1970,
    ]
    do {
        try FileManager.default.createDirectory(at: runtimeURL, withIntermediateDirectories: true)
        let data = try JSONSerialization.data(withJSONObject: payload, options: [.prettyPrinted, .sortedKeys])
        try data.write(to: permissionStatusURL, options: .atomic)
    } catch {
        log("could not write permission status: \(error)")
    }
}

let promptKey = kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String
let accessibilityTrusted = AXIsProcessTrustedWithOptions([promptKey: true] as CFDictionary)
log("accessibility=\(accessibilityTrusted ? "authorized" : "pending")")
writePermissionStatus(initialMicrophoneStatus)

if initialMicrophoneStatus == .notDetermined {
    log("requesting microphone permission")
    AVCaptureDevice.requestAccess(for: .audio) { granted in
        let microphoneStatus: AVAuthorizationStatus = granted ? .authorized : .denied
        log("microphone=\(granted ? "authorized" : "denied")")
        writePermissionStatus(microphoneStatus)
    }
} else {
    log("microphone=\(microphoneStatusName(initialMicrophoneStatus))")
}

let server = Process()
server.executableURL = pythonURL
server.arguments = [
    "-m", "vibe_controller.app",
    "--host", "127.0.0.1",
    "--port", "8765",
]
server.currentDirectoryURL = projectURL
var environment = ProcessInfo.processInfo.environment
let userLocalBin = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".local/bin").path
environment["PYTHONPATH"] = projectRoot
environment["PYTHONUNBUFFERED"] = "1"
environment["PATH"] = [userLocalBin, "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"].joined(separator: ":")
server.environment = environment
server.standardOutput = FileHandle.standardOutput
server.standardError = FileHandle.standardError

do {
    try server.run()
    log("server_pid=\(server.processIdentifier)")
} catch {
    log("failed to launch Python service: \(error)")
    exit(1)
}

signal(SIGTERM, SIG_IGN)
let terminationSource = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
terminationSource.setEventHandler {
    if server.isRunning {
        log("stopping server")
        server.terminate()
    }
}
terminationSource.resume()

while server.isRunning {
    RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.2))
}
server.waitUntilExit()
writePermissionStatus(AVCaptureDevice.authorizationStatus(for: .audio))
exit(server.terminationStatus)
