import AVFoundation
import Flutter
import Security
import UIKit
import UniformTypeIdentifiers

@main
@objc class AppDelegate: FlutterAppDelegate, FlutterImplicitEngineDelegate, AVAudioPlayerDelegate {
  private let audioChannelName = "speaking_coach/audio"
  private let frameChannelName = "speaking_coach/audio_frames"
  private let credentialChannelName = "speaking_coach/credentials"
  private let fileChannelName = "speaking_coach/files"
  private let sampleRate = 16_000.0
  private let maxRecordBytes = 16_000 * 2 * 60
  private var audioChannel: FlutterMethodChannel?
  private var frameSink: FlutterEventSink?
  private var audioEngine: AVAudioEngine?
  private var audioConverter: AVAudioConverter?
  private var recordingData = Data()
  private var streaming = false
  private var recording = false
  private var audioPlayer: AVAudioPlayer?
  private var materialPickerDelegate: MaterialPickerDelegate?

  override func application(
    _ application: UIApplication,
    didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?
  ) -> Bool {
    return super.application(application, didFinishLaunchingWithOptions: launchOptions)
  }

  func didInitializeImplicitFlutterEngine(_ engineBridge: FlutterImplicitEngineBridge) {
    GeneratedPluginRegistrant.register(with: engineBridge.pluginRegistry)
    installChannels(engineBridge.applicationRegistrar.messenger())
  }

  private func installChannels(_ messenger: FlutterBinaryMessenger) {
    audioChannel = FlutterMethodChannel(name: audioChannelName, binaryMessenger: messenger)
    audioChannel?.setMethodCallHandler { [weak self] call, result in
      self?.handleAudio(call, result: result)
    }
    FlutterEventChannel(name: frameChannelName, binaryMessenger: messenger).setStreamHandler(
      FrameStreamHandler(owner: self)
    )
    FlutterMethodChannel(name: credentialChannelName, binaryMessenger: messenger).setMethodCallHandler {
      [weak self] call, result in
      self?.handleCredential(call, result: result)
    }
    FlutterMethodChannel(name: fileChannelName, binaryMessenger: messenger).setMethodCallHandler {
      [weak self] call, result in
      self?.handleFile(call, result: result)
    }
  }

  private func configureAudioSession() throws {
    let session = AVAudioSession.sharedInstance()
    try session.setCategory(
      .playAndRecord,
      mode: .voiceChat,
      options: [.allowBluetooth, .allowBluetoothA2DP, .defaultToSpeaker]
    )
    try session.setActive(true, options: .notifyOthersOnDeactivation)
  }

  private func handleAudio(_ call: FlutterMethodCall, result: @escaping FlutterResult) {
    switch call.method {
    case "startRecording":
      startRecording(streamFrames: false, result: result)
    case "startStreaming":
      startRecording(streamFrames: true, result: result)
    case "stopRecording":
      let data = stopRecording(discard: false)
      result(FlutterStandardTypedData(bytes: data))
    case "stopStreaming":
      _ = stopRecording(discard: true)
      result(nil)
    case "cancelRecording":
      _ = stopRecording(discard: true)
      result(nil)
    case "playRecording":
      guard let args = call.arguments as? [String: Any],
            let value = args["pcm"] as? FlutterStandardTypedData else {
        result(false)
        return
      }
      result(startPlayback(value.data))
    case "stopPlayback":
      stopPlayback(notify: true)
      result(nil)
    default:
      result(FlutterMethodNotImplemented)
    }
  }

  private func startRecording(streamFrames: Bool, result: @escaping FlutterResult) {
    if recording || audioPlayer != nil {
      result(false)
      return
    }
    let permission = AVAudioSession.sharedInstance().recordPermission
    if permission == .denied {
      result(false)
      return
    }
    let begin: (Bool) -> Void = { [weak self] granted in
      guard let self else { return }
      guard granted else {
        result(false)
        return
      }
      result(self.beginRecording(streamFrames: streamFrames))
    }
    if permission == .undetermined {
      AVAudioSession.sharedInstance().requestRecordPermission { granted in
        DispatchQueue.main.async { begin(granted) }
      }
    } else {
      begin(true)
    }
  }

  private func beginRecording(streamFrames: Bool) -> Bool {
    do {
      try configureAudioSession()
      let engine = AVAudioEngine()
      let input = engine.inputNode
      let inputFormat = input.inputFormat(forBus: 0)
      guard let outputFormat = AVAudioFormat(
        commonFormat: .pcmFormatInt16,
        sampleRate: sampleRate,
        channels: 1,
        interleaved: true
      ), let converter = AVAudioConverter(from: inputFormat, to: outputFormat) else {
        return false
      }
      audioConverter = converter
      recordingData.removeAll(keepingCapacity: true)
      streaming = streamFrames
      recording = true
      audioEngine = engine
      input.installTap(onBus: 0, bufferSize: 1024, format: inputFormat) {
        [weak self] buffer, _ in
        self?.receiveAudio(buffer, outputFormat: outputFormat)
      }
      try engine.start()
      return true
    } catch {
      _ = stopRecording(discard: true)
      return false
    }
  }

  private func receiveAudio(_ buffer: AVAudioPCMBuffer, outputFormat: AVAudioFormat) {
    guard recording, let converter = audioConverter else { return }
    let ratio = outputFormat.sampleRate / buffer.format.sampleRate
    let capacity = AVAudioFrameCount(ceil(Double(buffer.frameLength) * ratio)) + 1
    guard let converted = AVAudioPCMBuffer(pcmFormat: outputFormat, frameCapacity: capacity) else { return }
    var conversionError: NSError?
    var provided = false
    converter.convert(to: converted, error: &conversionError) { _, status in
      if provided {
        status.pointee = .noDataNow
        return nil
      }
      provided = true
      status.pointee = .haveData
      return buffer
    }
    guard conversionError == nil,
          converted.frameLength > 0,
          let channel = converted.int16ChannelData else { return }
    let data = Data(bytes: channel[0], count: Int(converted.frameLength) * 2)
    if streaming {
      frameSink?(FlutterStandardTypedData(bytes: data))
    } else if recordingData.count < maxRecordBytes {
      recordingData.append(data.prefix(maxRecordBytes - recordingData.count))
      if recordingData.count >= maxRecordBytes {
        recording = false
      }
    }
  }

  @discardableResult
  private func stopRecording(discard: Bool) -> Data {
    recording = false
    streaming = false
    if let engine = audioEngine {
      engine.inputNode.removeTap(onBus: 0)
      engine.stop()
    }
    audioEngine = nil
    audioConverter = nil
    let result = discard ? Data() : recordingData
    recordingData.removeAll(keepingCapacity: true)
    return result
  }

  private func startPlayback(_ pcm: Data) -> Bool {
    stopPlayback(notify: false)
    guard !pcm.isEmpty else { return false }
    do {
      try configureAudioSession()
      let player = try AVAudioPlayer(data: wavData(for: pcm))
      player.delegate = self
      player.prepareToPlay()
      audioPlayer = player
      return player.play()
    } catch {
      audioPlayer = nil
      return false
    }
  }

  private func stopPlayback(notify: Bool) {
    guard audioPlayer != nil else { return }
    audioPlayer?.stop()
    audioPlayer = nil
    if notify { audioChannel?.invokeMethod("playbackStopped", arguments: nil) }
  }

  func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
    if audioPlayer === player { audioPlayer = nil }
    audioChannel?.invokeMethod(flag ? "playbackCompleted" : "playbackStopped", arguments: nil)
  }

  private func wavData(for pcm: Data) -> Data {
    var data = Data("RIFF".utf8)
    var fileSize = UInt32(36 + pcm.count).littleEndian
    var wave = Data("WAVEfmt ".utf8)
    var fmtSize = UInt32(16).littleEndian
    var format = UInt16(1).littleEndian
    var channels = UInt16(1).littleEndian
    var rate = UInt32(sampleRate).littleEndian
    var byteRate = UInt32(sampleRate * 2).littleEndian
    var blockAlign = UInt16(2).littleEndian
    var bits = UInt16(16).littleEndian
    var dataTag = Data("data".utf8)
    var dataSize = UInt32(pcm.count).littleEndian
    data.append(Data(bytes: &fileSize, count: 4))
    data.append(wave)
    data.append(Data(bytes: &fmtSize, count: 4))
    data.append(Data(bytes: &format, count: 2))
    data.append(Data(bytes: &channels, count: 2))
    data.append(Data(bytes: &rate, count: 4))
    data.append(Data(bytes: &byteRate, count: 4))
    data.append(Data(bytes: &blockAlign, count: 2))
    data.append(Data(bytes: &bits, count: 2))
    data.append(dataTag)
    data.append(Data(bytes: &dataSize, count: 4))
    data.append(pcm)
    return data
  }

  private func handleCredential(_ call: FlutterMethodCall, result: @escaping FlutterResult) {
    let args = call.arguments as? [String: Any]
    let provider = args?["provider"] as? String
    guard let provider, !provider.isEmpty else {
      result(FlutterError(code: "INVALID_CREDENTIAL", message: "供应商不能为空", details: nil))
      return
    }
    switch call.method {
    case "hasCredential":
      result(keychainValue(provider) != nil)
    case "saveCredential":
      guard let key = args?["key"] as? String, !key.isEmpty, key.count <= 4096 else {
        result(FlutterError(code: "INVALID_CREDENTIAL", message: "密钥不能为空或过长", details: nil))
        return
      }
      result(saveKeychainValue(key, provider: provider))
    case "deleteCredential":
      result(deleteKeychainValue(provider))
    default:
      result(FlutterMethodNotImplemented)
    }
  }

  private func handleFile(_ call: FlutterMethodCall, result: @escaping FlutterResult) {
    guard call.method == "pickMaterial" else {
      result(FlutterMethodNotImplemented)
      return
    }
    guard let presenter = topViewController() else {
      result(nil)
      return
    }
    let picker = UIDocumentPickerViewController(
      forOpeningContentTypes: [.plainText, .pdf],
      asCopy: true
    )
    let delegate = MaterialPickerDelegate { value in result(value) }
    materialPickerDelegate = delegate
    picker.delegate = delegate
    presenter.present(picker, animated: true)
  }

  private func topViewController() -> UIViewController? {
    let scenes = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
    let window = scenes.flatMap(\.windows).first(where: { $0.isKeyWindow })
    var controller = window?.rootViewController
    while let presented = controller?.presentedViewController { controller = presented }
    return controller
  }

  private func keychainQuery(_ provider: String) -> [String: Any] {
    [
      kSecClass as String: kSecClassGenericPassword,
      kSecAttrService as String: "speaking_coach",
      kSecAttrAccount as String: provider,
    ]
  }

  private func keychainValue(_ provider: String) -> String? {
    var query = keychainQuery(provider)
    query[kSecReturnData as String] = true
    var result: AnyObject?
    guard SecItemCopyMatching(query as CFDictionary, &result) == errSecSuccess,
          let data = result as? Data else { return nil }
    return String(data: data, encoding: .utf8)
  }

  private func saveKeychainValue(_ value: String, provider: String) -> Bool {
    _ = deleteKeychainValue(provider)
    var query = keychainQuery(provider)
    query[kSecValueData as String] = Data(value.utf8)
    return SecItemAdd(query as CFDictionary, nil) == errSecSuccess
  }

  private func deleteKeychainValue(_ provider: String) -> Bool {
    let status = SecItemDelete(keychainQuery(provider) as CFDictionary)
    return status == errSecSuccess || status == errSecItemNotFound
  }

  override func applicationDidEnterBackground(_ application: UIApplication) {
    _ = stopRecording(discard: true)
    stopPlayback(notify: false)
    super.applicationDidEnterBackground(application)
  }
}

private final class FrameStreamHandler: NSObject, FlutterStreamHandler {
  weak var owner: AppDelegate?

  init(owner: AppDelegate) {
    self.owner = owner
  }

  func onListen(withArguments arguments: Any?, eventSink events: @escaping FlutterEventSink) -> FlutterError? {
    owner?.frameSink = events
    return nil
  }

  func onCancel(withArguments arguments: Any?) -> FlutterError? {
    owner?.frameSink = nil
    return nil
  }
}

private final class MaterialPickerDelegate: NSObject, UIDocumentPickerDelegate {
  private let completion: (Any?) -> Void

  init(completion: @escaping (Any?) -> Void) {
    self.completion = completion
  }

  func documentPicker(_ controller: UIDocumentPickerViewController, didPickDocumentsAt urls: [URL]) {
    guard let url = urls.first, let data = try? Data(contentsOf: url) else {
      completion(nil)
      return
    }
    completion([
      "name": url.lastPathComponent,
      "bytes": FlutterStandardTypedData(bytes: data),
    ])
  }

  func documentPickerWasCancelled(_ controller: UIDocumentPickerViewController) {
    completion(nil)
  }
}
