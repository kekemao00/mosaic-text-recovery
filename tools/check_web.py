#!/usr/bin/env python3
"""用真正的浏览器检查单文件版，拒绝计算过程中出现任何网络请求。"""

import argparse
import json
import sys
import tempfile
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def check(expectation, message):
    if not expectation:
        raise RuntimeError(message)


def export(page, folder):
    with page.expect_download() as capture:
        page.locator("#download").click()
    destination = folder / "result.json"
    capture.value.save_as(destination)
    return json.loads(destination.read_text(encoding="utf-8"))


def check_switches(page, folder):
    # 同图两行，确认手工调整、重新定位和来回切换不会丢掉另一行的草稿。
    path = folder / "两行 合成.png"
    with Image.open(ROOT / "web/demo.png") as demo:
        image = Image.new(demo.mode, (demo.width, 2 * demo.height))
        image.paste(demo)
        image.paste(demo, (0, demo.height))
        image.save(path)
    page.locator("#picture").set_input_files(path)
    expect(page.locator("#regions option")).to_have_count(2)
    page.locator("#candidates").fill("第一行")
    page.locator("#regions").select_option("1")
    expect(page.locator("#candidates")).to_have_value("")
    page.locator("#candidates").fill("第二行")
    page.locator("#adjust summary").click()
    page.locator("#apply").click()
    expect(page.locator("#regions")).to_be_enabled()
    expect(page.locator("#regions")).to_have_value("1")
    page.locator("#detect").click()
    expect(page.locator("#regions")).to_be_enabled()
    expect(page.locator("#candidates")).to_have_value("第二行")
    page.locator("#regions").select_option("0")
    expect(page.locator("#candidates")).to_have_value("第一行")
    # 在同一个事件循环中取消，避免运行时间受 CPU 快慢影响。
    page.evaluate("document.querySelector('#search').click(); document.querySelector('#cancel').click()")
    expect(page.locator("#status")).to_contain_text("已停止")
    expect(page.locator("#result")).to_be_hidden()
    expect(page.locator("#verify")).to_be_enabled()
    page.locator("#advanced summary").click()
    page.locator("#font").set_input_files(ROOT / "assets/NotoSansSC-Regular.otf")
    expect(page.locator("#face")).to_be_enabled()
    page.locator("#face").fill("1")
    page.locator("#picture").set_input_files(ROOT / "web/demo.png")
    expect(page.locator("#status")).to_contain_text("已定位")
    expect(page.locator("#fontName")).to_have_text("NotoSansSC-Regular.otf")
    expect(page.locator("#face")).to_have_value("1")
    expect(page.locator("#candidates")).to_have_value("")
    page.locator("#candidates").fill("今天有风明天有风")
    page.locator("#verify").click()
    expect(page.locator("#status")).to_contain_text("无法打开字体", timeout=60000)
    page.locator("#face").fill("0")
    page.locator("#verify").click()
    expect(page.locator("#status")).to_contain_text("已完成", timeout=60000)
    data = export(page, folder)
    check(data["region"]["options"]["font"] == "external", "未使用本地字体")
    check("NotoSansSC-Regular.otf" not in str(data), "导出包含本机文件名")
    page.locator("#clear").click()
    expect(page.locator("#fontName")).to_have_text("Noto Sans SC")
    expect(page.locator("#face")).to_be_disabled()
    expect(page.locator("#candidates")).to_have_value("")
    expect(page.locator("#result")).to_be_hidden()


def exercise(browser, path, folder, width):
    context = browser.new_context(
        viewport={"width": width, "height": 900}, has_touch=width <= 430, offline=True
    )
    page = context.new_page()
    page.set_default_timeout(60000)
    errors, requests = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda r: requests.append(r.url) if r.url.startswith(("http:", "https:")) else None)
    page.goto(path.as_uri())
    expect(page.locator("#verify")).to_be_enabled()
    expect(page.locator("#sample")).to_be_visible()
    check(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "窄屏出现横向溢出")
    check(
        page.locator("#image").evaluate(
            "e => Math.abs(e.clientWidth / e.clientHeight - e.width / e.height) < .03"
        ),
        "预览比例失真",
    )
    page.locator("#verify").click()
    expect(page.locator("#cancel")).to_be_hidden(timeout=60000)
    expect(page.locator("#status")).to_contain_text("已完成")
    expect(page.locator("#report .choices button")).to_have_count(4)
    data = export(page, folder)["region"]
    check(data["verification"]["candidates"][0]["text"] == "今天有风明天有风", "合成示例首选不符")
    check(
        data["tests"][0]["starts"] == [3, 7] and len(data["tests"][0]["results"]) == 3, "未完成单独和联合替换"
    )
    check(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "结果表超出屏幕")
    page.locator(".choices button").last.click()
    expect(page.locator(".choices button").last).to_have_attribute("aria-pressed", "true")
    page.locator("#candidates").fill("<img onerror=alert(1)>")
    expect(page.locator("#result")).to_be_hidden()
    page.locator("#word").fill("")
    page.locator("#search").click()
    expect(page.locator("#cancel")).to_be_hidden(timeout=60000)
    expect(page.locator("#status")).to_contain_text("独立搜词已完成")
    result = export(page, folder)["region"]
    check(result["blind"]["windows"] and result["options"]["candidates"] == [], "独立检索读取了候选")
    page.locator("#picture").set_input_files(ROOT / "examples/input/weekend.png")
    expect(page.locator("#status")).to_contain_text("已定位")
    expect(page.locator("#candidates")).to_have_value("")
    page.locator("#adjust summary").click()
    page.locator("#block").fill("0")
    expect(page.locator("#search")).to_be_disabled()
    page.locator("#apply").click()
    expect(page.locator("#status")).to_contain_text("选择一行")
    page.locator("#detect").click()
    expect(page.locator("#status")).to_contain_text("已定位")
    page.locator("#apply").click()
    expect(page.locator("#status")).to_contain_text("已定位")
    page.locator("#candidates").fill("周末一起爬山\n周末一起登山")
    page.locator("#verify").click()
    expect(page.locator("#cancel")).to_be_hidden(timeout=60000)
    expect(page.locator("#status")).to_contain_text("已完成")
    check(export(page, folder)["region"]["source"] == "manual", "手动网格没有生效")
    page.locator("#clear").click()
    expect(page.locator("#verify")).to_be_disabled()
    expect(page.locator("#image")).to_be_hidden()
    check_switches(page, folder)
    check(not errors, "浏览器错误 " + str(errors))
    check(not requests, "意外网络请求 " + str(requests))
    context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="在断网浏览器中验证构建的 HTML")
    parser.add_argument("path", type=Path)
    parser.add_argument("--browser", choices=["chromium", "firefox", "webkit", "chrome"], default="chromium")
    args = parser.parse_args()
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    with sync_playwright() as p, tempfile.TemporaryDirectory() as temp:
        app = (
            p.chromium.launch(channel="chrome")
            if args.browser == "chrome"
            else getattr(p, args.browser).launch()
        )
        try:
            for pixels in (1280, 390):
                exercise(app, args.path.resolve(), Path(temp), pixels)
                print(args.browser, pixels, "离线计算与导出通过，无外部网络请求", flush=True)
        finally:
            app.close()
