"""用实际系统的 buildCar 模型批量渲染车辆 3D 图。

前置：
1. `render/actual.js` 已由 render/actual.ts 打包；
2. 在项目根目录启动 `python -m http.server 8123`；
3. 运行本脚本。
"""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "vehicles-3d"
BASE = "http://127.0.0.1:8123/render/actual.html?code="
CODES = ["MINI-EV", "BYD-DOLPHIN", "TESLA-M3", "BYD-HAN", "NIO-ET5", "LI-MEGA"]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="msedge", headless=True,
            args=["--enable-unsafe-swiftshader", "--hide-scrollbars"],
        )
        page = browser.new_page(viewport={"width": 1600, "height": 900},
                                device_scale_factor=1)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        for i, code in enumerate(CODES, 1):
            page.goto(BASE + code, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_function("window.__ready === true", timeout=20000)
            page.wait_for_timeout(500)
            path = OUT / f"{i:02d}-{code.lower()}.png"
            page.screenshot(path=str(path), full_page=True)
            print("rendered", path)
        print("errors", errors[:5])
        browser.close()


if __name__ == "__main__":
    main()
