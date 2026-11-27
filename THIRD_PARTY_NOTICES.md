# Third-Party Notices

This repository includes or interacts with the following third-party software and interfaces:

- **Dear ImGui v1.89.4** (MIT License) — Vendored core UI headers/sources under `deps/imgui/` (`LICENSE.txt` preserved alongside sources) for rendering the in-game F1 Desktop UI status panel bound via `GakuLoader`'s `gakuloader.desktop-ui` host context.
- **GakuLoader Plugin SDK** (MIT License) — `include/GakuPlugin.h`, `include/GakuPluginMetadata.h`, `include/GakuPaths.h`, `include/GakuPaths.hpp`, `include/GakuLifecycle.h`
- **GakuMotion Interop Contract** (MIT License) — `include/GakuMotionClock.h`, `include/GakuMotionControl.h`, `include/GakuMotionActor.h`, `include/GakuMotionSceneNodes.h`, `include/GakuPhysicsDiagnostics.h`, `include/GakuFaceDiagnostics.h`, `src/GkJsonLite.hpp`
- **ScreenshotManager Interop Contract** (MIT License) — `include/GakuScreenshot.h`
- **Microsoft Windows SDK & Runtime Libraries** — Win32 Windowing/GDI (`user32.lib`, `gdi32.lib`), Winsock2 (`ws2_32.lib`), and dynamic D3D12/DXGI (`d3d12.dll`, `dxgi.dll`) loaded at runtime when lazy Present capture is active.
- **Python Standard Library Only** (`python/`) — `python/client.py`, `python/gaku_mcp_server.py`, `python/doctor.py`, `python/repro_bundle.py`, `python/action_trace.py`, `python/flow_runner.py`, `python/flow_export.py`, and `python/probe_m0.py` require zero third-party packages (`numpy`, `Pillow`, and `cv2` are optional accelerators only).
