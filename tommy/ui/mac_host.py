"""The orb's window on macOS. Run by ``Overlay`` as ``python -m tommy.ui.mac_host``.

A borderless, see-through panel at the bottom of the screen, above other apps and on
every Space. It never takes keyboard focus, and only the orb itself catches clicks:
everything around it clicks through to the app below. Drawing happens in ``orb.html``.

stdin: one JSON ``OrbFrame`` per line, plus an optional "snapshot" path to save a PNG.
stdout: ``click`` when the orb is clicked.
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path
from typing import Any

import AppKit
import objc
import WebKit
from Foundation import NSURL, NSMakeRect, NSObject
from PyObjCTools import AppHelper

PAGE = Path(__file__).with_name("orb.html")
WIDTH, HEIGHT = 460, 360
BOTTOM_MARGIN = 12
ORB_CENTER = (WIDTH / 2, 120.0)  # from the window's bottom-left; matches orb.html
ORB_CLICK_RADIUS = 72.0
POINTER_TICK_S = 1 / 30


class OrbView(WebKit.WKWebView):  # type: ignore[misc]
    def acceptsFirstMouse_(self, event: Any) -> bool:
        return True  # react to the first click even though another app is active

    def mouseDown_(self, event: Any) -> None:
        print("click", flush=True)


class Host(NSObject):  # type: ignore[misc]
    def init(self) -> Any:
        self = objc.super(Host, self).init()
        self.loaded = False
        self.active = False
        self.latest: str | None = None

        screen = AppKit.NSScreen.mainScreen().visibleFrame()
        x = screen.origin.x + (screen.size.width - WIDTH) / 2
        y = screen.origin.y + BOTTOM_MARGIN
        panel = AppKit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(x, y, WIDTH, HEIGHT),
            AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel,
            AppKit.NSBackingStoreBuffered,
            False,
        )
        panel.setOpaque_(False)
        panel.setBackgroundColor_(AppKit.NSColor.clearColor())
        panel.setHasShadow_(False)
        panel.setHidesOnDeactivate_(False)
        panel.setIgnoresMouseEvents_(True)
        panel.setLevel_(AppKit.NSStatusWindowLevel)
        panel.setCollectionBehavior_(
            AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
            | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
            | AppKit.NSWindowCollectionBehaviorStationary
        )
        view = OrbView.alloc().initWithFrame_configuration_(
            NSMakeRect(0, 0, WIDTH, HEIGHT), WebKit.WKWebViewConfiguration.alloc().init()
        )
        view.setValue_forKey_(False, "drawsBackground")
        view.setNavigationDelegate_(self)
        url = NSURL.fileURLWithPath_(str(PAGE))
        view.loadFileURL_allowingReadAccessToURL_(url, url)
        panel.setContentView_(view)
        self.panel, self.view = panel, view
        return self

    def webView_didFinishNavigation_(self, view: Any, navigation: Any) -> None:
        self.loaded = True
        # Only now: a window shown while the app is still launching makes macOS activate
        # it, which takes the keyboard away from whatever the user is typing in.
        self.panel.orderFrontRegardless()
        if self.latest:
            self.update(self.latest)

    @objc.python_method  # type: ignore[untyped-decorator]
    def update(self, line: str) -> None:
        self.latest = line
        if not self.loaded:
            return
        frame = json.loads(line)
        was, self.active = self.active, frame["state"] != "idle"
        # json.dumps output is valid JavaScript, so captions can't inject code.
        self.view.evaluateJavaScript_completionHandler_(f"orb.update({json.dumps(frame)})", None)
        if self.active and not was:
            self.trackPointer()
        if frame.get("snapshot"):
            self.snapshot(frame["snapshot"])

    @objc.python_method  # type: ignore[untyped-decorator]
    def snapshot(self, path: str) -> None:
        def save(image: Any, error: Any) -> None:
            if image is None:
                print(f"snapshot failed: {error}", file=sys.stderr)
                return
            bitmap = AppKit.NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
            png = bitmap.representationUsingType_properties_(AppKit.NSBitmapImageFileTypePNG, {})
            png.writeToFile_atomically_(path, True)

        self.view.takeSnapshotWithConfiguration_completionHandler_(None, save)

    @objc.python_method  # type: ignore[untyped-decorator]
    def trackPointer(self) -> None:
        """While visible: catch clicks only over the orb, and let it lean to the pointer."""
        if not self.active:
            self.panel.setIgnoresMouseEvents_(True)
            return
        mouse, origin = AppKit.NSEvent.mouseLocation(), self.panel.frame().origin
        dx = mouse.x - origin.x - ORB_CENTER[0]
        dy = mouse.y - origin.y - ORB_CENTER[1]
        over = dx * dx + dy * dy < ORB_CLICK_RADIUS**2
        self.panel.setIgnoresMouseEvents_(not over)
        script = f"orb.pointer({dx:.0f},{dy:.0f},{str(over).lower()})"
        self.view.evaluateJavaScript_completionHandler_(script, None)
        AppHelper.callLater(POINTER_TICK_S, self.trackPointer)


def main() -> None:
    app = AppKit.NSApplication.sharedApplication()
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)  # no Dock icon
    host = Host.alloc().init()

    def read() -> None:
        for line in sys.stdin:
            AppHelper.callAfter(host.update, line)
        AppHelper.callAfter(app.terminate_, None)

    threading.Thread(target=read, daemon=True).start()
    app.run()  # not AppHelper.runEventLoop(): that one takes focus from the user's app


if __name__ == "__main__":
    main()
