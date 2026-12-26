"""Quarterly Apple Music client and private HTML receipt."""
from collections import Counter
from html import escape
import json
from pathlib import Path
import sys
import webbrowser

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).with_name("music_server.py")


def report(folder, name, data, message, preview=False):
    rows = data["rows"]
    counts = Counter(row["status"] for row in rows)
    summary = " · ".join(f"{s} {n}" for s, n in counts.items())
    page = folder / ("apple-preview.html" if preview else "apple-music.html")
    title = escape(name)
    body = [f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · 导入核对</title>
<style>
body{{background:#f6f5f0;color:#163940;font:16px/1.65 system-ui;margin:4% auto;width:92%;max-width:1200px}}
header{{border-top:5px solid #126561;padding-top:18px}}h1{{font-size:clamp(24px,4vw,44px);margin:.3em 0}}
a{{color:#056960}}p{{padding:14px;background:#fff0cf}}section{{overflow:auto;max-height:70vh}}
table{{border-collapse:collapse;width:100%;font-size:14px;background:white}}
th,td{{text-align:left;padding:10px;border-bottom:1px solid #dde6e5}}th{{position:sticky;top:0;background:#173f46;color:white}}
small{{display:block;color:#45605d}}input,select{{padding:9px;margin:10px 0;font:inherit;max-width:95%}}
</style><header>Apple Music · {escape(data.get('region','').upper())} · {escape(data.get('pid') or '新歌单')}
<h1>{title}</h1><a href="index.html">查看季度来源清单</a></header>
<p>{escape(message)}</p><strong>{escape(summary)}</strong><br>
<input placeholder="搜索作品、歌名或歌手" id="q"> <select id="status"><option value="">全部状态</option>"""]
    body.extend(f"<option>{escape(status)}</option>" for status in counts)
    body.append("</select><section><table><thead><tr><th>序号</th><th>状态</th><th>作品 / 用途</th>"
                "<th>歌曲 / 艺人</th><th>专辑 / 录音</th><th>目录 ID</th></tr></thead><tbody>")
    for i, row in enumerate(rows, 1):
        cid = row.get("id", "")
        link = (f'<a href="https://music.apple.com/{data["region"]}/song/{cid}">{cid}</a>'
                if cid.isascii() and cid.isdigit() and data.get("region", "").isalpha() else "—")
        seconds = row.get("ms", 0) // 1000
        length = f"{seconds//60}:{seconds%60:02}" if seconds else ""
        body.append(f"""<tr><td>{i}</td><td>{escape(row['status'])}</td><td>{escape(row['work'])}</td>
<td>{escape(row['title'])}<small>{escape(row['artist'])}</small></td>
<td>{escape(row.get('album',''))}<small>{escape(row.get('isrc',''))} {length}</small></td><td>{link}</td></tr>""")
    body.append("""</tbody></table></section><script>
const q=document.querySelector('#q'),s=document.querySelector('#status');
q.oninput=s.onchange=()=>document.querySelectorAll('tbody tr').forEach(r=>{
r.hidden=(s.value && r.cells[1].textContent!==s.value)||!r.textContent.toLowerCase().includes(q.value.toLowerCase())
})
</script></html>""")
    tmp = page.with_suffix(".tmp")
    tmp.write_text("".join(body), encoding="utf8")
    tmp.replace(page)
    print(message, summary, page, sep="\n")
    return page


async def sync(folder, name, show, server=SERVER):
    songs = json.loads((folder / "songs.json").read_text(encoding="utf8"))["songs"]
    rows = [dict(title=s["title"], artist=s["artist"],
                 work=" / ".join(u["work"]+" "+u["role"] for u in s["uses"]),
                 status="未完成匹配") for s in songs]
    data = {"rows": rows}
    writing = False
    success = False
    message = "匹配中断，未能核实。请检查网络或授权。"
    print(f"Apple Music · {name} · 正在匹配 {len(rows)} 首歌曲，请稍候。", flush=True)
    params = StdioServerParameters(command=sys.executable, args=[str(server)])
    try:
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()

            async def call(tool, args):
                result = await client.call_tool(tool, args)
                if result.isError:
                    raise RuntimeError()
                return json.loads(result.content[0].text)

            preview = await call("preview", {"name": name, "songs": rows})
            if "error" in preview:
                message = preview["error"]
                if preview.get("recovery"):
                    data = preview["recovery"]
                    writing = True
            else:
                data = preview
                pending = [r for r in data["rows"] if r["status"] == "待导入"]
                if data.get("verified"):
                    message = "上次操作已经回读核实，本次未发送新请求。"
                    success = True
                elif not pending:
                    message = "没有可新增的歌曲，未改动歌单。"
                    success = True
                else:
                    target = "追加到 "+data["pid"] if data["pid"] else "新建歌单"
                    page = report(folder, name, data, f"{target} · 以下为预览，尚未写入。", preview=True)
                    print(f"{name}（{data['region']}）· {target} · 将加入 {len(pending)} 首。")
                    print("有序目录 ID", " ".join(r["id"] for r in pending))
                    if show:
                        webbrowser.open(page.as_uri())
                    answer = input("核对预览后输入 YES 确认这次导入，直接回车取消 > ") if sys.stdin.isatty() else ""
                    if answer.strip() != "YES":
                        message = "未确认，本次没有写入。"
                        success = True
                    else:
                        writing = True
                        message = "结果未知，请先回读核实，勿重复提交。"
                        result = await call("commit", {"approval": data["approval"]})
                        if result.get("verified"):
                            data = result
                            message = "已导入，回读的全部目录 ID 和顺序与计划一致。"
                            success = True
                        else:
                            message = result.get("error", message)
    except Exception:
        pass  # Keep the stage-specific message; never log SDK errors containing credentials.
    finally:
        for row in data["rows"]:
            if row["status"] == "待导入":
                row["status"] = "已回读核实" if data.get("verified") else ("待核实" if writing else "未写入")
        page = report(folder, name, data, message)
        if show:
            webbrowser.open(page.as_uri())
    return 0 if success else 1
