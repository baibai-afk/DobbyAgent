"""豆包登录辅助脚本 (Playwright headless).
用法: python doubao_login.py <action>
action:
  send_code  -> 打开登录页, 输入手机号, 点击下一步(触发/确认发送验证码), 截图当前页面
  submit_code <code> -> 打开登录页, 输入手机号, 下一步, 输入验证码, 完成登录
"""
import asyncio
import os
import sys
from playwright.async_api import async_playwright

PHONE = "17301482523"
BASE = "https://www.doubao.com/"
USER_DATA = os.path.abspath(".agent/doubao_profile")

async def open_login(page):
    await page.goto(BASE, wait_until="domcontentloaded")
    await page.wait_for_timeout(2500)
    ph = page.locator("input[placeholder='请输入手机号']")
    if await ph.count() == 0:
        # 尝试多种方式点击"登录"
        clicked = False
        try:
            await page.get_by_role("button", name="登录", exact=False).first.click(timeout=4000)
            clicked = True
        except Exception:
            pass
        if not clicked:
            try:
                await page.locator("text=登录").first.click(timeout=4000)
                clicked = True
            except Exception:
                pass
        await page.wait_for_timeout(1500)
    return page.locator("input[placeholder='请输入手机号']")

async def fill_phone_and_next(page):
    # 先处理协议弹窗(同意)
    try:
        for _ in range(3):
            b = page.get_by_role("button", name="同意", exact=True)
            if await b.count() > 0 and await b.first.is_visible():
                await b.first.click(timeout=2500)
                print("clicked 同意", flush=True)
                await page.wait_for_timeout(1000)
            else:
                break
    except Exception:
        pass
    ph = page.locator("input[placeholder='请输入手机号']")
    if await ph.count() == 0:
        ph = page.locator("input[placeholder*='手机号']").first
    await ph.fill(PHONE, timeout=5000)
    print("phone value:", await ph.input_value(), flush=True)
    await page.wait_for_timeout(300)
    # 点击下一步
    try:
        await page.get_by_role("button", name="下一步", exact=True).click(timeout=6000)
    except Exception:
        await page.locator("text=下一步").first.click(timeout=6000)
    await page.wait_for_timeout(2000)
    # 再处理可能出现的协议弹窗
    for txt in ["同意", "下一步"]:
        try:
            b = page.get_by_role("button", name=txt, exact=True)
            if await b.count() > 0 and await b.first.is_visible():
                await b.first.click(timeout=2500)
                print("clicked:", txt, flush=True)
                await page.wait_for_timeout(1200)
        except Exception:
            pass
    await page.wait_for_timeout(1200)

async def dump_state(page, tag):
    body = await page.inner_text("body")
    print(f"===== STATE ({tag}) =====")
    print(body[:2000])
    inputs = page.locator("input")
    n = await inputs.count()
    print("===== INPUTS =====")
    for i in range(n):
        el = inputs.nth(i)
        print(f"input[{i}] ph={await el.get_attribute('placeholder')!r} type={await el.get_attribute('type')!r}")
        try:
            print(f"        value={await el.input_value()!r}")
        except Exception:
            pass

ACTION = sys.argv[1] if len(sys.argv) > 1 else "send_code"
CODE = sys.argv[2] if len(sys.argv) > 2 else None

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch_persistent_context(
            USER_DATA, headless=True, viewport={"width": 1280, "height": 900}
        )
        page = browser.pages[0] if browser.pages else await browser.new_page()
        if ACTION == "send_code":
            ph = await open_login(page)
            await fill_phone_and_next(page)
            await dump_state(page, "after next / send code")
            await page.screenshot(path=".agent/browser/screenshots/doubao_after_next.png", full_page=True)
        elif ACTION == "submit_code":
            ph = await open_login(page)
            # 填手机号
            await ph.fill(PHONE)
            await page.wait_for_timeout(300)
            # 勾选协议 label
            try:
                await page.evaluate("""() => {
                    const l = Array.from(document.querySelectorAll('label')).find(x => (x.innerText||'').includes('已阅读并同意'));
                    if(l) l.click();
                }""")
            except Exception:
                pass
            await page.wait_for_timeout(400)
            # 点"下一步" (DIV)
            await page.evaluate("""() => {
                const el = Array.from(document.querySelectorAll('*')).find(x => x.childNodes.length===1 && x.childNodes[0].nodeType===3 && (x.innerText||'').trim()==='下一步');
                const btn = el && (el.closest('button')||el.parentElement);
                if(btn) btn.click();
            }""")
            await page.wait_for_timeout(2500)
            # 找验证码输入框 (6位)
            code_input = page.locator("input[placeholder*='验证码'], input[maxlength='6'], input[autocomplete='one-time-code'], input[type='tel']").first
            if await code_input.count() == 0:
                code_input = page.locator("input").nth(0)  # 验证码界面通常第一个 input
            await code_input.fill(str(CODE)[:6])
            await page.wait_for_timeout(400)
            filled = await code_input.input_value()
            print("code value entered:", filled, flush=True)
            # 提交: 找"下一步/登录/确定"按钮，或直接按回车
            submitted = False
            for txt in ["登录", "确定", "验证", "下一步", "立即登录"]:
                try:
                    b = page.get_by_role("button", name=txt, exact=False).first
                    if await b.count() > 0 and await b.is_visible():
                        await b.click(timeout=3000)
                        print("clicked submit:", txt, flush=True)
                        submitted = True
                        break
                except Exception:
                    continue
            if not submitted:
                await page.keyboard.press("Enter")
                print("pressed Enter", flush=True)
            await page.wait_for_timeout(4000)
            await dump_state(page, "after submit code")
            await page.screenshot(path=".agent/browser/screenshots/doubao_after_login.png", full_page=True)
        await browser.close()

asyncio.run(main())

