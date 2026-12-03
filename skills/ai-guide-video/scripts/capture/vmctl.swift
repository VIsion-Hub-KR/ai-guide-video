import Foundation
import CoreGraphics
import ApplicationServices

let args = CommandLine.arguments
func pos() -> CGPoint { CGEvent(source: nil)!.location }
let src = CGEventSource(stateID: .hidSystemState)
var last = pos()
let tol: CGFloat = 40  // UTM guest cursor corrections reached 19-23pt (2026-12-02)
func guardUser() {
    let p = pos()
    if abs(p.x - last.x) > tol || abs(p.y - last.y) > tol {
        FileHandle.standardError.write("ABORT user_moved from=\(last) to=\(p)\n".data(using: .utf8)!)
        exit(3)
    }
}
func post(_ t: CGEventType, _ p: CGPoint, _ b: CGMouseButton = .left) {
    CGEvent(mouseEventSource: src, mouseType: t, mouseCursorPosition: p, mouseButton: b)!.post(tap: .cghidEventTap)
}
func moveTo(_ to: CGPoint, _ dur: Double) {
    let from = pos(); last = from
    let steps = max(1, Int(dur * 60))
    for i in 1...steps {
        guardUser()
        let t = Double(i) / Double(steps)
        let e = t < 0.5 ? 2*t*t : 1 - pow(-2*t + 2, 2)/2
        let p = CGPoint(x: from.x + (to.x - from.x) * e, y: from.y + (to.y - from.y) * e)
        post(.mouseMoved, p); last = p
        usleep(useconds_t(1_000_000 / 60))
    }
}
func sleepGuard(_ s: Double) {
    var r = s
    while r > 0 { guardUser(); let d = min(0.1, r); usleep(useconds_t(d * 1_000_000)); r -= d }
}
func click(_ p: CGPoint) {
    post(.leftMouseDown, p); usleep(70_000); post(.leftMouseUp, p); last = p
}
func scroll(_ dy: Int32, _ n: Int, _ gap: Double, _ u: CGScrollEventUnit = .pixel) {
    for _ in 0..<n {
        guardUser()
        CGEvent(scrollWheelEvent2Source: src, units: u, wheelCount: 1, wheel1: dy, wheel2: 0, wheel3: 0)!.post(tap: .cghidEventTap)
        usleep(useconds_t(gap * 1_000_000))
    }
}
// US ANSI key codes. (code, needsShift)
let keymap: [Character: (CGKeyCode, Bool)] = {
    var m: [Character: (CGKeyCode, Bool)] = [:]
    let base: [(String, CGKeyCode)] = [("a",0),("s",1),("d",2),("f",3),("h",4),("g",5),("z",6),("x",7),("c",8),("v",9),("b",11),("q",12),("w",13),("e",14),("r",15),("y",16),("t",17),("1",18),("2",19),("3",20),("4",21),("6",22),("5",23),("=",24),("9",25),("7",26),("-",27),("8",28),("0",29),("]",30),("o",31),("u",32),("[",33),("i",34),("p",35),("l",37),("j",38),("'",39),("k",40),(";",41),("\\",42),(",",43),("/",44),("n",45),("m",46),(".",47),(" ",49),("`",50)]
    for (s, k) in base { m[Character(s)] = (k, false); if let u = s.uppercased().first, u != Character(s) { m[u] = (k, true) } }
    let shifted: [(String, CGKeyCode)] = [("!",18),("@",19),("#",20),("$",21),("%",23),("^",22),("&",26),("*",28),("(",25),(")",29),("_",27),("+",24),("{",33),("}",30),("|",42),(":",41),("\"",39),("<",43),(">",47),("?",44),("~",50)]
    for (s, k) in shifted { m[Character(s)] = (k, true) }
    return m
}()
// device bits (NX_DEVICEL*KEYMASK) tell a VM which physical modifier key is down
let modKeys: [String: (CGKeyCode, CGEventFlags)] = [
    "cmd": (55, CGEventFlags(rawValue: CGEventFlags.maskCommand.rawValue | 0x08)),
    "shift": (56, CGEventFlags(rawValue: CGEventFlags.maskShift.rawValue | 0x02)),
    "opt": (58, CGEventFlags(rawValue: CGEventFlags.maskAlternate.rawValue | 0x20)),
    "ctrl": (59, CGEventFlags(rawValue: CGEventFlags.maskControl.rawValue | 0x01))]
let namedKeys: [String: CGKeyCode] = ["return": 36, "tab": 48, "space": 49, "delete": 51, "esc": 53, "left": 123, "right": 124, "down": 125, "up": 126]
func keyEvent(_ k: CGKeyCode, _ down: Bool, _ flags: CGEventFlags) {
    let e = CGEvent(keyboardEventSource: src, virtualKey: k, keyDown: down)!
    e.flags = flags; e.post(tap: .cghidEventTap)
}
func modEvent(_ k: CGKeyCode, _ flags: CGEventFlags) {
    let e = CGEvent(keyboardEventSource: src, virtualKey: k, keyDown: !flags.isEmpty)!
    e.type = .flagsChanged; e.flags = flags; e.post(tap: .cghidEventTap)
}
// press key with modifiers held (modifier key events are sent too, so a VM sees them)
func press(_ k: CGKeyCode, _ mods: [String]) {
    var flags: CGEventFlags = []
    // modifier keys go out as flagsChanged events; a VM (UTM) reads modifier state from them
    for m in mods { let (mk, mf) = modKeys[m]!; flags.insert(mf); modEvent(mk, flags); usleep(40_000) }
    keyEvent(k, true, flags); usleep(60_000); keyEvent(k, false, flags); usleep(40_000)
    for m in mods.reversed() { let (mk, mf) = modKeys[m]!; flags.remove(mf); modEvent(mk, flags); usleep(30_000) }
}
func typeText(_ s: String, _ gap: Double) {
    for ch in s {
        guardUser()
        guard let (k, sh) = keymap[ch] else { FileHandle.standardError.write("no key for \(ch)\n".data(using: .utf8)!); exit(2) }
        press(k, sh ? ["shift"] : [])
        sleepGuard(gap)
    }
}
// Script mode: lines of commands from a file
// move x y dur | click x y dur | hover x y dur secs | wait secs | scroll dy n gap
func run(_ line: String) {
    let f = line.split(separator: " ").map(String.init)
    guard let c = f.first, !c.hasPrefix("#") else { return }
    func d(_ i: Int) -> Double { Double(f[i])! }
    switch c {
    case "move": moveTo(CGPoint(x: d(1), y: d(2)), d(3))
    case "click": moveTo(CGPoint(x: d(1), y: d(2)), d(3)); sleepGuard(0.25); click(CGPoint(x: d(1), y: d(2)))
    case "hover": moveTo(CGPoint(x: d(1), y: d(2)), d(3)); sleepGuard(d(4))
    case "wait": sleepGuard(d(1))
    case "dclick":
        let p = CGPoint(x: d(1), y: d(2)); moveTo(p, d(3)); sleepGuard(0.25)
        for n in 1...2 {
            let dn = CGEvent(mouseEventSource: src, mouseType: .leftMouseDown, mouseCursorPosition: p, mouseButton: .left)!
            dn.setIntegerValueField(.mouseEventClickState, value: Int64(n)); dn.post(tap: .cghidEventTap); usleep(50_000)
            let up = CGEvent(mouseEventSource: src, mouseType: .leftMouseUp, mouseCursorPosition: p, mouseButton: .left)!
            up.setIntegerValueField(.mouseEventClickState, value: Int64(n)); up.post(tap: .cghidEventTap); usleep(90_000)
        }
        last = p
    case "drag":
        let a = CGPoint(x: d(1), y: d(2)), b = CGPoint(x: d(3), y: d(4)); let dur = d(5)
        moveTo(a, 0.4); sleepGuard(0.2)
        post(.leftMouseDown, a); usleep(120_000)
        let steps = max(1, Int(dur * 60))
        for i in 1...steps {
            let t = Double(i) / Double(steps)
            let q = CGPoint(x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t)
            post(.leftMouseDragged, q); last = q; usleep(useconds_t(1_000_000 / 60))
        }
        usleep(120_000); post(.leftMouseUp, b); last = b
    case "key":
        let k = CGKeyCode(Int(f[1])!)
        let n = f.count > 2 ? Int(f[2])! : 1
        let gap = f.count > 3 ? d(3) : 0.3
        for _ in 0..<n {
            guardUser()
            CGEvent(keyboardEventSource: src, virtualKey: k, keyDown: true)!.post(tap: .cghidEventTap); usleep(60_000)
            CGEvent(keyboardEventSource: src, virtualKey: k, keyDown: false)!.post(tap: .cghidEventTap)
            sleepGuard(gap)
        }
    // type <gap> <text...> : US layout ASCII only (guest input source must be ABC)
    case "type":
        let rest = line.split(separator: " ", maxSplits: 2, omittingEmptySubsequences: false)
        typeText(rest.count > 2 ? String(rest[2]) : "", d(1))
    // combo cmd+shift+a | combo return | combo cmd+space
    case "combo":
        let parts = f[1].split(separator: "+").map(String.init)
        let keyName = parts.last!, mods = Array(parts.dropLast())
        let k: CGKeyCode
        if let n = namedKeys[keyName] { k = n } else if let (c, _) = keymap[Character(keyName)] { k = c } else { FileHandle.standardError.write("bad key \(keyName)\n".data(using: .utf8)!); exit(2) }
        guardUser(); press(k, mods)
    case "scroll": scroll(Int32(f[1])!, Int(f[2])!, d(3))
    case "lscroll": scroll(Int32(f[1])!, Int(f[2])!, d(3), .line)
    case "say": print(f.dropFirst().joined(separator: " ")); fflush(stdout)
    default: FileHandle.standardError.write("bad cmd \(line)\n".data(using: .utf8)!); exit(2)
    }
}
switch args[1] {
case "pos": let p = pos(); print("\(Int(p.x)) \(Int(p.y))")
case "preflight": print("post=\(CGPreflightPostEventAccess()) ax=\(AXIsProcessTrusted())")
case "script":
    let txt = try! String(contentsOfFile: args[2], encoding: .utf8)
    last = pos()
    for l in txt.split(separator: "\n") { run(String(l)) }
    print("DONE")
default: run(args.dropFirst().joined(separator: " ")); print("DONE")
}
