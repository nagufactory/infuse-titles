import AppKit

struct Snapshot: Decodable {
    let file, phase: String
    let done, total: Int64
    let started, updated: Double
}

let folder = URL(fileURLWithPath: CommandLine.arguments[1])
let parentPID = getppid()
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let window = NSWindow(contentRect: NSRect(x:0,y:0,width:510,height:220),
                      styleMask:[.titled], backing:.buffered, defer:false)
window.title = "Infuse Titles　v" + CommandLine.arguments[2]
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
let bar = NSProgressIndicator(frame:NSRect(x:22,y:118,width:466,height:16))
bar.style = .bar
bar.maxValue = 1
view.addSubview(bar)
let amount = label(83,466,13)
let estimate = label(42,365,13)
let note = label(15,365,12)
note.textColor = .secondaryLabelColor
let stop = NSButton(title:"停止",target:nil,action:nil)
stop.frame = NSRect(x:398,y:17,width:94,height:32)
view.addSubview(stop)
final class Controls: NSObject {
    @objc func cancel(_ sender:NSButton) {
        if FileManager.default.createFile(atPath:folder.appendingPathComponent("stop").path,contents:nil) {
            sender.isEnabled = false
            sender.title = "停止中…"
        }
    }
}
let controls = Controls()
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
func refresh() {
    if getppid() != parentPID || !FileManager.default.fileExists(atPath:folder.path) {
        window.orderOut(nil)
        exit(0)
    }
    guard let raw = try? Data(contentsOf:folder.appendingPathComponent("state")),
          let s = try? JSONDecoder().decode(Snapshot.self,from:raw) else { return }
    let now = Date().timeIntervalSince1970
    let elapsed = max(0.001,now-s.started)
    let stalled = max(0,now-s.updated)
    file.stringValue = s.file
    file.toolTip = s.file
    stage.stringValue = s.phase
    bar.isIndeterminate = s.total <= 0
    if s.total <= 0 {
        bar.startAnimation(nil)
        amount.stringValue = "経過時間　" + duration(elapsed)
        percent.stringValue = ""
        estimate.stringValue = ""
    } else {
        bar.stopAnimation(nil)
        let progress = min(1,Double(s.done)/Double(s.total))
        bar.doubleValue = progress
        percent.stringValue = "\(Int(progress*100))%"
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
app.activate(ignoringOtherApps:true)
window.makeKeyAndOrderFront(nil)
window.orderFrontRegardless()
refresh()
let timer = Timer.scheduledTimer(withTimeInterval:0.25,repeats:true) { _ in refresh() }
app.run()
