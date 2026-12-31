"""컴시간 알리미 시간표 조회기
실행: python comcigan_app.py  →  http://127.0.0.1:5000
"""
import os
import re
import threading
import time
from pathlib import Path

from flask import Flask, render_template_string, request
from playwright.sync_api import TimeoutError as PWTimeout, sync_playwright

URL = "http://comci.net:4082/st"

# 교시 칸(td.교시)이 있는 행만 읽고(제목 행 제외), td.변경은 따로 표시
TABLE_JS = r"""t => [...t.rows]
  .filter(row => row.querySelector('td.교시'))
  .map(row => [...row.cells].map(c => ({
    lines: c.innerText.split('\n').map(s => s.trim()).filter(Boolean),
    changed: c.classList.contains('변경')
  })))"""

app = Flask(__name__)


def fetch_timetable(school, grade, cls, pick=None):
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
        page = browser.new_page()
        page.set_default_timeout(30000)
        page.on("dialog", lambda d: d.accept())
        try:
            # 접속하자마자 나가는 XHR까지 끝나기를 기다림
            page.goto(URL, wait_until="networkidle", timeout=60000)

            # 1) 학교 검색 (sc2_search 실행)
            page.fill("#sc", school)
            page.click("#학교찾기 input[value='검색']")

            # 2) 이름이 완전히 일치하는 <a> 클릭 (onclick="sc_disp(학교코드)")
            links = page.locator("#학교명단검색").get_by_role("link", name=school, exact=True)
            try:
                links.first.wait_for()
            except PWTimeout:
                raise RuntimeError(f"'{school}'과 정확히 일치하는 학교가 없습니다.")
            if links.count() > 1 and pick is None:  # 동명 학교는 사용자가 선택
                return {"choices": [links.nth(i).evaluate("a => a.closest('tr').innerText")
                                    for i in range(links.count())]}
            links.nth(pick or 0).click()

            # 3) 기본 시간표가 뜬 뒤 학년-반 선택
            tables = page.locator("table:has(td.교시)")
            tables.last.wait_for()
            page.select_option("#ba", f"{grade}-{cls}")

            # 4) 제목이 선택한 반과 일치하는 표 읽기
            title = re.compile(rf"제\s*{grade}\s*학년\s*{cls}\s*반\s*시간표")
            table = tables.filter(has_text=title).last
            table.wait_for()
            return {"rows": table.evaluate(TABLE_JS)}
        except Exception:
            # 문제 분석용 화면과 HTML 저장
            try:
                page.screenshot(path="debug.png", full_page=True)
                Path("debug.html").write_text(page.content(), encoding="utf-8")
            except Exception:
                pass
            raise
        finally:
            browser.close()


CACHE, LOCK = {}, threading.Lock()


def cached_timetable(*key):
    """브라우저는 한 번에 하나만 띄우고, 같은 조회 결과는 10분간 재사용"""
    with LOCK:
        hit = CACHE.get(key)
        if hit and time.time() - hit[0] < 600:
            return hit[1]
        data = fetch_timetable(*key)
        CACHE[key] = (time.time(), data)
        return data


HTML = """<!doctype html>
<html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>우리 반 시간표</title>
<style>
 body{font-family:'Pretendard','Malgun Gothic',sans-serif;background:#eef2ee;color:#17261f;
      max-width:760px;margin:auto;padding:24px 14px}
 h1{background:#1f4d3a;color:#fff;padding:18px;border-bottom:8px solid #b98a52;margin:0 0 16px}
 input,button{font:inherit;padding:10px;border:1px solid #9bb0a4;border-radius:6px}
 input[type=number]{width:70px} button{background:#1f4d3a;color:#fff;cursor:pointer}
 .wait{display:none} .busy .wait{display:block}
 .scroll{overflow-x:auto}
 table{width:100%;border-collapse:collapse;background:#fff;margin-top:16px;text-align:center}
 td{border:1px solid #cbd8d0;padding:9px 5px;min-width:52px}
 tr:first-child td,tr td:first-child{background:#dfe9e2} td.changed{background:#ffe766}
 caption{text-align:left;font-weight:bold;margin-top:16px}
 td b{display:block} td small{display:block;color:#5c6f65}
</style>
<h1>우리 반 시간표</h1>
<form onsubmit="this.classList.add('busy')">
 <input name="school" placeholder="정확한 학교명" value="{{ a.school }}" required>
 <input name="grade" type="number" min="1" placeholder="학년" value="{{ a.grade }}" required>
 <input name="cls" type="number" min="1" placeholder="반" value="{{ a.cls }}" required>
 <button>시간표 보기</button>
 <p class="wait">컴시간에서 불러오는 중입니다…</p>
 {% if data.choices %}<p>같은 이름의 학교가 있습니다. 하나를 고르세요.</p>
  {% for c in data.choices %}<p><button name="pick" value="{{ loop.index0 }}">{{ c }}</button></p>{% endfor %}
 {% endif %}
</form>
{% if error %}<p role="alert">{{ error }}</p>{% endif %}
{% if data.rows %}<div class="scroll"><table>
 <caption>{{ a.grade }}학년 {{ a.cls }}반 시간표</caption>
 {% for row in data.rows %}<tr>
  {% for c in row %}<td class="{{ 'changed' if c.changed }}">
   {% for line in c.lines %}{% if loop.first %}<b>{{ line }}</b>{% else %}<small>{{ line }}</small>{% endif %}{% endfor %}
  </td>{% endfor %}
 </tr>{% endfor %}
</table></div>{% endif %}
</html>"""


@app.get("/")
def index():
    args = request.args
    data, error = {}, None
    school = args.get("school", "").strip()
    if school:
        try:
            data = cached_timetable(school, args.get("grade", type=int),
                                   args.get("cls", type=int), args.get("pick", type=int))
        except Exception as e:
            error = f"가져오지 못했습니다: {e}"
    return render_template_string(HTML, a=args, data=data, error=error)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
