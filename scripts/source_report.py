"""Local report. No scripts or assets from remote servers."""
from html import escape


def render(s,rows,exceptions,works):
    title = s["period"].replace("-winter"," 冬").replace("-spring"," 春").replace("-summer"," 夏").replace("-fall"," 秋")
    body = [f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · 动画主题曲</title>
<style>
body{{background:#f6f5f0;color:#1c3038;margin:auto;max-width:1160px;padding:36px 4%;font:15px/1.6 system-ui}}
h1{{font-size:clamp(27px,4vw,46px);letter-spacing:-1px;margin:8px 0}}a,b{{color:#036c69}}
header{{border-top:4px solid #126561;padding-top:18px}}nav{{display:flex;gap:20px;flex-wrap:wrap}}
section{{display:flex;gap:24px;flex-wrap:wrap;margin:20px 0}}strong{{font-size:28px;display:block}}
aside{{background:#f5e8cf;padding:12px 18px}}small{{display:block;color:#52676b}}
table{{border-collapse:collapse;background:white;width:100%;font-size:14px}}
th{{text-align:left;background:#173f46;color:white;position:sticky;top:0}}
td,th{{padding:10px;vertical-align:top;overflow-wrap:anywhere;border-bottom:1px solid #dfe7e7}}
tr:hover{{background:#edf6f4}}input,select{{padding:10px;font:inherit;max-width:100%;border:1px solid #98aaa8;border-radius:6px}}
input{{width:45%}}.op{{color:#006964}}.ed{{color:#974024}}.scroll{{overflow:auto;max-height:73vh}}
summary{{cursor:pointer;font-weight:bold}}details{{margin:16px 0}}@media(max-width:720px){{table{{min-width:740px}}}}
</style><header><b>日本动画　 /　 季度主题曲清单</b><h1>{title}季 · OP 与 ED</h1>
<nav><a href="season.csv">季度总表 CSV</a><a href="songs.csv">去重歌曲 CSV</a><a href="uses.csv">全部用途 CSV</a><a href="works.csv">作品核查</a>
<a href="exceptions.csv">未收与待核</a><a href="evidence.json">原始证据</a><a href="validation.json">验收统计</a></nav></header>
<section><div><strong>{s["unique_queries"]}</strong>歌名与演唱组合</div>
<div><strong>{s["usage_rows"]}</strong>作品用途</div><div><strong>{s["works_with_songs"]}</strong>已收作品</div>
<div><strong>{s["multi_source"]}</strong>多来源用途</div><div><strong>{s["without_charts"]}</strong>三份季表外补入</div></section>
<aside>覆盖尚待核实。{s["single_source"]} 条用途只有一个来源。多来源表示同一作品、用途和曲名有多处记录，演唱署名可能不同。主表与部分播出资料可能同源。</aside>
<p>同曲兼任 OP 和 ED 时共用歌曲编号。连续半年番归首播季。集数沿用来源编号，可能分别按全系列或单季计数。</p>
<p><input id="q" placeholder="搜索作品、歌名或艺人" aria-label="搜索"><select id="role" aria-label="用途"><option value="">全部用途</option><option>OP</option><option>ED</option></select>
<select id="mode" aria-label="筛选"><option value="">全部来源</option><option value="single">仅单源</option><option value="extra">季表外补入</option></select> <b id="n"></b></p>
<div class="scroll"><table><thead><tr><th>编号</th><th>作品</th><th>用途</th><th>歌名与演唱</th><th>集数</th><th>来源</th></tr></thead><tbody>''']
    missing = [x for x in exceptions if x["reason"]=="待核歌手"]
    for r in rows:
        tags = ("single " if len(r["sites"])==1 else "")+("extra" if not set(r["sites"]) & {"atlas","ranking","anishima"} else "")
        links = " ".join(f'<a href="{escape(url)}" rel="noreferrer">{i}</a>' for i,url in enumerate(r["urls"],1) if url.startswith("https://"))
        body.append(f'''<tr data-role="{r["role"]}" data-tags="{tags}"><td>{r["song"]}</td><td>{escape(r["work"])}<small>{r["ownership"]}</small></td>
<td class="{r["role"].lower()}">{r["role"]}</td><td>{escape(r["title"])}<small>{escape(r["artist"])}</small></td>
<td>{escape(" / ".join(r["episodes"]) or "未注明")}</td><td>{links}<small>{escape(" · ".join(r["sites"]))}</small></td></tr>''')
    body.append('''</tbody></table></div><script>
const get=id=>document.getElementById(id), rows=[...document.querySelectorAll("tbody tr")];
function update(){let n=0;for(const r of rows){r.hidden=!(r.textContent.toLowerCase().includes(get("q").value.trim().toLowerCase()) &&
r.dataset.role.includes(get("role").value) && r.dataset.tags.includes(get("mode").value));if(!r.hidden)n++}
get("n").textContent=n+" 条"}
for(const k of ["q","role","mode"])get(k).oninput=update;update()
</script>''')
    if missing:
        body.append('<h2>另有曲名，演唱待核</h2><p>以下项目保留在季度总表中，暂不计入检索清单。</p><ul>')
        for t in missing:
            body.append(f'<li>{escape(t["work"])} · {t["role"]} {escape(t["note"])} · {escape(t["title"])} <a href="{escape(t["url"])}">资料</a></li>')
        body.append("</ul>")
    body.append(f'<h2>核查范围</h2><p>{s["raw"]} 条来源记录均有去向。{s["linked"]} 条支持主清单，另有 {s["pending_records"]} 条原始记录待核，同一首歌可能出现多次。</p>')
    body.append(f'<details><summary>未进入清单的作品或特别篇 · {len(s["works_without_rows"])}</summary><ul>')
    for i in s["works_without_rows"]:
        w=works[i]
        body.append(f'<li>{escape(w["work"])} · {escape(w["owner"])} · {escape(w["status"])}</li>')
    body.append('</ul></details></html>')
    return "".join(body)
