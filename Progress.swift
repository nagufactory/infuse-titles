import AppKit

struct Snapshot: Decodable {
    let file, phase: String
    let done, total: Int64
    let started, updated: Double
}

// Draw exactly the same integer percentage as the label, without interpolation.
final class TransferBar: NSView {
    var value = 0 {
        didSet {
            needsDisplay = true
            setAccessibilityValue(NSNumber(value:value))
        }
    }

    override func draw(_ dirtyRect: NSRect) {
        let track = bounds.insetBy(dx:0, dy:4)
        let outline = NSBezierPath(roundedRect:track, xRadius:4, yRadius:4)
        NSColor.quaternaryLabelColor.setFill()
        outline.fill()
        guard value > 0 else { return }
        NSGraphicsContext.saveGraphicsState()
        defer { NSGraphicsContext.restoreGraphicsState() }
        outline.addClip()
        var fill = track
        fill.size.width = track.width * CGFloat(value) / 100
        NSColor.controlAccentColor.setFill()
        NSBezierPath(rect:fill).fill()
    }
}

final class Controls: NSObject {
    var folder: URL!
    @objc func cancel(_ sender:NSButton) {
        if FileManager.default.createFile(atPath:folder.appendingPathComponent("stop").path,contents:nil) {
            sender.isEnabled = false
            sender.title = "停止中…"
        }
    }
}

@objc(InfuseProgressController)
final class ProgressController: NSObject {
    @objc static func runCommand(_ command: String) -> NSArray {
        do {
            return try execute(command)
        } catch {
            return [false, error.localizedDescription]
        }
    }

    private static func execute(_ command: String) throws -> NSArray {
        let fm = FileManager.default
        let folder = fm.temporaryDirectory.appendingPathComponent("InfuseProgress-" + UUID().uuidString)
        try fm.createDirectory(at:folder, withIntermediateDirectories:false, attributes:[.posixPermissions:0o700])
        defer { try? fm.removeItem(at:folder) }
        let output = folder.appendingPathComponent("report")
        try Data().write(to:output)
        let log = try FileHandle(forWritingTo:output)
        defer { log.closeFile() }
        let task = Process()
        task.executableURL = URL(fileURLWithPath:"/bin/sh")
        task.arguments = ["-c",command]
        var env = ProcessInfo.processInfo.environment
        env["INFUSE_PROGRESS_DIR"] = folder.path
        task.environment = env
        task.standardOutput = log
        task.standardError = log
        task.standardInput = FileHandle.nullDevice
        let app = NSApplication.shared
        let window = NSWindow(contentRect: NSRect(x:0,y:0,width:510,height:220),
                              styleMask:[.titled], backing:.buffered, defer:false)
        window.title = "Infuse Titles　v" + (Bundle.main.object(forInfoDictionaryKey:"CFBundleShortVersionString") as? String ?? "")
        let view = window.contentView!
        func label(_ y: Int, _ width: Int, _ size: CGFloat, _ bold: Bool = false) -> NSTextField {
            let l = NSTextField(labelWithString:"")
            l.frame = NSRect(x:22,y:y,width:width,height:24)
            l.font = bold ? .systemFont(ofSize:size,weight:.semibold) : .monospacedDigitSystemFont(ofSize:size,weight:.regular)
            l.lineBreakMode = .byTruncatingMiddle
            view.addSubview(l)
            return l
        }
        let file = label(173,466,13)
        file.textColor = .secondaryLabelColor
        let stage = label(141,390,16,true)
        let percent = label(141,72,16,true)
        percent.setFrameOrigin(NSPoint(x:416,y:141))
        percent.alignment = .right
        percent.textColor = .controlAccentColor
        let bar = TransferBar(frame:NSRect(x:22,y:118,width:466,height:16))
        bar.setAccessibilityElement(true)
        bar.setAccessibilityRole(.progressIndicator)
        bar.setAccessibilityMinValue(0)
        bar.setAccessibilityMaxValue(100)
        bar.isHidden = true
        view.addSubview(bar)
        let busy = NSProgressIndicator(frame:bar.frame)
        busy.style = .bar
        busy.isIndeterminate = true
        view.addSubview(busy)
        busy.startAnimation(nil)
        func showPercent(_ value: Int) {
            if !busy.isHidden {
                busy.stopAnimation(nil)
                busy.isHidden = true
            }
            bar.isHidden = false
            bar.value = value
            percent.stringValue = "\(value)%"
        }
        let amount = label(83,466,13)
        let estimate = label(42,365,13)
        let note = label(15,365,12)
        note.textColor = .secondaryLabelColor
        let stop = NSButton(title:"停止",target:nil,action:nil)
        stop.frame = NSRect(x:398,y:17,width:94,height:32)
        view.addSubview(stop)
        let controls = Controls()
        controls.folder = folder
        stop.target = controls
        stop.action = #selector(Controls.cancel(_:))
        func bytes(_ n:Double) -> String {
            let i = n >= 1e9 ? 3 : n >= 1e6 ? 2 : n >= 1e3 ? 1 : 0
            return String(format:"%.2f", n / pow(1000.0,Double(i))) + " " + ["B","KB","MB","GB"][i]
        }
        func duration(_ seconds:Double) -> String {
            let s = Int(ceil(seconds))
            if s >= 3600 { return "\(s/3600)時間\(s/60%60)分" }
            return s >= 60 ? "\(s/60)分\(s%60)秒" : "\(s)秒"
        }
        func snapshot(_ name: String) -> Snapshot? {
            guard let raw = try? Data(contentsOf:folder.appendingPathComponent(name)) else { return nil }
            return try? JSONDecoder().decode(Snapshot.self,from:raw)
        }
        func render(_ s: Snapshot) {
            let now = Date().timeIntervalSince1970
            let elapsed = max(0.001,(s.total > 0 && s.done == s.total ? s.updated : now)-s.started)
            let stalled = max(0,now-s.updated)
            file.stringValue = s.file
            file.toolTip = s.file
            stage.stringValue = s.phase
            if s.total <= 0 {
                bar.isHidden = true
                if busy.isHidden {
                    busy.isHidden = false
                    busy.startAnimation(nil)
                }
                amount.stringValue = "経過時間　" + duration(elapsed)
                percent.stringValue = ""
                estimate.stringValue = ""
            } else {
                let value = s.done >= s.total ? 100 : min(99, Int(100 * Double(s.done) / Double(s.total)))
                showPercent(value)
                let speed = Double(s.done)/elapsed
                let rate = s.done == 0 ? "計測中" : bytes(speed)+"/秒"
                amount.stringValue = bytes(Double(s.done))+" / "+bytes(Double(s.total))+"　　 平均速度　"+rate
                let eta = speed > 0 && stalled < 5 ? "約"+duration(Double(max(0,s.total-s.done))/speed) : "計算中"
                estimate.stringValue = "残り時間　"+eta
            }
            note.stringValue = !stop.isEnabled ? "現在の読み書きが終わり次第、停止します" :
                stalled >= 5 ? "応答待ち　最後の更新から\(Int(stalled))秒" : ""
        }
        stage.stringValue = "準備中"
        window.center()
        window.collectionBehavior = [.moveToActiveSpace]
        window.animationBehavior = .none
        try task.run()
        let observer = NotificationCenter.default.addObserver(
            forName:NSApplication.didBecomeActiveNotification, object:app, queue:nil
        ) { _ in window.makeKeyAndOrderFront(nil) }
        var lastCompletion: Double?
        var holdUntil = 0.0
        var closeAt: Double?
        let timer = Timer(timeInterval:0.1,repeats:true) { _ in
            let tick = ProcessInfo.processInfo.systemUptime
            if let deadline = closeAt {
                if tick >= deadline { app.stopModal() }
                return
            }
            if !task.isRunning {
                guard task.terminationStatus == 0,
                      fm.fileExists(atPath:folder.appendingPathComponent("saved").path)
                else { app.stopModal(); return }
                stop.isEnabled = false
                if let final = snapshot("completed") {
                    render(final)
                    note.stringValue = ""
                    if final.phase == "NASの保存内容を照合中" {
                        if lastCompletion != final.updated {
                            lastCompletion = final.updated
                            holdUntil = tick + 0.4
                        }
                        if tick < holdUntil { return }
                    }
                }
                showPercent(100)
                stage.stringValue = "保存完了"
                estimate.stringValue = ""
                note.stringValue = ""
                window.displayIfNeeded()
                closeAt = tick + 0.8
                return
            }
            if tick < holdUntil && stop.isEnabled { return }
            if let end = snapshot("completed"), end.updated != lastCompletion && stop.isEnabled {
                lastCompletion = end.updated
                render(end)
                holdUntil = tick + 0.4
            } else if let current = snapshot("state") {
                render(current)
            }
        }
        RunLoop.main.add(timer, forMode:.modalPanel)
        defer {
            timer.invalidate()
            NotificationCenter.default.removeObserver(observer)
            window.orderOut(nil)
        }
        app.activate(ignoringOtherApps:true)
        window.makeKeyAndOrderFront(nil)
        withExtendedLifetime(controls) {
            repeat { app.runModal(for:window) } while task.isRunning
        }
        let report = try String(contentsOf:output, encoding:.utf8).trimmingCharacters(in:.newlines)
        return [task.terminationStatus == 0, report]
    }
}
