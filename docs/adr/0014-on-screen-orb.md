# ADR 0014: On-screen orb

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Tommy gave no visual sign of what it was doing: only a beep and terminal logs. The user
asked for a breathing visual while it listens and an interactive one while it speaks.
Windows is the planned main platform, so the visual shouldn't be tied to the Mac.

## Decision
1. **Looks:** listening is teal, breathing on a 4.5 s cycle and following the mic level;
   thinking is violet and swirling; speaking is coral, with its edge bent by the low,
   middle and high parts of Tommy's actual voice. Captions show what was heard and said.
2. **Interaction:** a click interrupts Tommy while it speaks (then it listens), and cancels
   while it listens or thinks. The orb leans towards the pointer. Only the orb catches
   clicks; the area around it clicks through.
3. **Its own process.** macOS needs the main thread for windows, and the voice loop must
   never wait for drawing. A thread samples the loop 30 times a second and writes JSON
   lines to the orb's stdin; clicks come back on stdout. If the orb dies, Tommy carries on.
4. **Drawing is a web page** (`orb.html`, WebGL) in a thin native window (`mac_host.py`,
   PyObjC). A Windows host can load the same page in WebView2.

## Alternatives
- **pywebview:** cross-platform, but can't easily make a window that never takes focus.
- **Qt:** a large dependency, and the visual would be harder to build and reuse.
- **SwiftUI:** best native fit, but Mac-only and a second toolchain.

## Consequences
- The window must be shown only after the app has launched, or macOS gives it keyboard focus.
- Captions are paced by an estimated speaking rate, so they can drift from the voice.
- About 33% of one CPU core while visible, none while idle; about 160 MB of memory.
- Reduced motion (macOS setting) turns off breathing, rings and edge movement.
