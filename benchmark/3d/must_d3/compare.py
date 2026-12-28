"""Generate a local HTML side-by-side reader from measured benchmark results."""
import argparse
from html import escape
from pathlib import Path
from urllib.parse import quote

from audit import read
from run import ORDER, dump


def number(value):
    return "—" if value is None else f"{value:,}"


def duration(value):
    minutes, seconds = divmod(round(value), 60)
    return f"{minutes} 分 {seconds:02} 秒"


def create(root):
    runs = []
    for agent in ORDER:
        logs = root / "records" / agent
        metric = read(logs / "metrics.json")
        if "cached" in metric:
            metric["uncached_input"] = metric["input_tokens"] - metric["cached"]
        runs.append((metric, read(logs / "audit.json")))
    data = {}
    rows = []
    for label, key in [("用时", "elapsed_seconds"), ("输入", "input_tokens"), ("缓存命中", "cached"),
                       ("未缓存输入", "uncached_input"),
                       ("输出", "output_tokens"), ("合计", "total"), ("未缓存输入 + 输出", "uncached_plus_output")]:
        values = [r[0].get(key) for r in runs]
        delta = None if None in values else round(values[0] - values[1], 3)
        pct = None if not values[1] or delta is None else round(100 * delta / values[1], 1)
        data[key] = dict(zip(ORDER, values), difference=delta, relative_to_codex_percent=pct)
        fmt = duration if key == "elapsed_seconds" else number
        diff = "—" if pct is None else f"{pct:+.1f}%"
        rows.append(f"<tr><th>{label}</th><td>{fmt(values[0])}</td><td>{fmt(values[1])}</td><td>{diff}</td></tr>")
    dump(root / "comparison.json", data)

    def link(path, label):
        if not path.is_file():
            return f"<span>{escape(label)}缺失</span>"
        return f'<a href="{quote(path.relative_to(root).as_posix())}">{escape(label)}</a>'

    columns = []
    for agent, (metric, audit) in zip(ORDER, runs):
        base = root / agent / "deliverables"
        logs = root / "records" / agent
        tag = "Tura" if agent == "tura" else "Codex"
        header = f'<h2>{tag} <small>{duration(metric["elapsed_seconds"])}</small></h2>'
        pics = [(k, str(i + 1).zfill(2)) for i, k in enumerate(sorted(k for k in audit if k.startswith("renders/")))]
        pics += [("plan.png", "平面"), ("viewport.png", "视口")]
        options = "".join(f'<button data-src="{quote((base/k).relative_to(root).as_posix())}" '
                          f'data-kind="{label}" type="button">{label}</button>'
                          for k, label in pics if k in audit)
        viewer = (f'<a class="screen" target="_blank"><img alt="{tag} 交付画面"></a>'
                  f'<div class="controls">{options}</div>') if options else '<p>尚无可预览画面</p>'
        links = [link(base / p, l) for p, l in [
            ("MUST-D3-260.blend", "工程"), ("MUST-Renders.zip", "效果图 ZIP"),
            ("MUST-Design.pdf", "方案 PDF"), ("MUST-Catering.pdf", "报价 PDF"), ("README.md", "说明")]]
        links += [link(logs / p, l) for p, l in [("metrics.json", "计量"), ("audit.json", "检查结果")]]
        scene = audit.get("blend", {})
        video = audit.get("tour", {})
        checks = audit["stills"]
        facts = [f'已解码 {checks["decoded"]} 张效果图，其中 {checks["at_target_size"]} 张为 2560 × 1440']
        if scene:
            facts.append(f'Blender 重开成功，{len(scene["scenes"])} 个场景，{len(scene["missing"])} 个缺失依赖')
        if video:
            facts.append(f'视频 {video["seconds"]} 秒，{video["frames"]} 帧，{video["distinct_samples"]} 个不同的亮度采样')
        facts += [f"检查失败 · {k}" for k in audit["errors"]]
        wide = "".join(f"<li>{escape(line)}</li>" for line in facts)
        clip = f'<video controls preload="metadata" src="{agent}/deliverables/tour.mp4"></video>' if video else ""
        if (logs / "tour-contact.png").is_file():
            clip += '<nav>' + link(logs / "tour-contact.png", "漫游取帧") + '</nav>'
        columns.append(f'<section>{header}{viewer}<ul>{wide}</ul><nav>{" ".join(links)}</nav>{clip}</section>')
    content = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>D3-260 · Tura 与 Codex</title>
<style>
*{box-sizing:border-box}body{background:#eeeae2;color:#1c2626;font-family:"Segoe UI","Microsoft Yahei",sans-serif;margin:0}
main{max-width:1560px;padding:clamp(16px,3vw,54px);margin:auto}header{border-top:5px solid #172525;padding-top:18px}
h1{font-size:clamp(30px,4.3vw,70px);line-height:1.1;letter-spacing:-.035em;margin:12px 0 18px}
p,ul,nav{font-size:15px;line-height:1.75}small{font-weight:500;color:#566762;font-size:15px}
b{color:#ab3924;letter-spacing:.12em}a{color:#115f5d;text-underline-offset:4px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:24px;margin:24px 0}
section{min-width:0;border-top:1px solid #83918b}h2{display:flex;justify-content:space-between;align-items:baseline}
.screen{display:grid;grid-template-columns:minmax(0,1fr);grid-template-rows:minmax(0,1fr);background:#172223;aspect-ratio:16/9;overflow:hidden}
.lead{font-size:clamp(17px,1.5vw,23px);font-weight:600;max-width:65em}.notes td{text-align:left;vertical-align:top;line-height:1.65}.notes th{width:15%;vertical-align:top}.notes td{width:42.5%}.notes{font-size:clamp(13px,1.2vw,16px)}.notes thead th{text-align:left}section h2{margin:12px 0}
img,video{width:100%;height:100%;object-fit:contain;min-height:0}
video{height:auto;display:block;margin-top:20px}.controls,nav{display:flex;flex-wrap:wrap;gap:7px;margin-top:12px}
button{font:inherit;font-size:14px;padding:7px 9px;color:#243530;background:none;border:1px solid #abb4ac;cursor:pointer}
button[aria-pressed=true],button:hover{background:#145c58;color:white;border-color:#145c58}ul{padding-left:1.15em}
nav{gap:16px}table{width:100%;border-collapse:collapse;font-size:clamp(13px,1.3vw,18px);font-variant-numeric:tabular-nums}
td,th{border-bottom:1px solid #bfc6bf;text-align:right;padding:12px 4px}th:first-child{text-align:left}thead{color:#145c58}
@media(max-width:780px){.grid{grid-template-columns:1fr}nav{gap:10px}}
</style><main><header><b>KEY 2027　/　D3-260</b><h1>同一个展台，两套方案</h1>
<p>GPT-6.3 Astra　·　high　·　单题单次　·　8 m × 5 m 四面开放展位</p>
<p>点击序号可同时查看两边对应编号的图。各自选定机位，序号相同不代表角度相同。点击大图可查看原尺寸。</p></header>"""
    review = read(root / "review.json") if (root / "review.json").exists() else {}
    if review:
        content += '<p class="lead">' + escape(review["summary"]) + '</p>'
    content += '<div class="grid">' + "".join(columns) + "</div>"
    content += '<p><button type="button" id="both">从头同步播放漫游</button></p>'
    if review:
        content += '<h2>交付评审</h2><table class="notes"><thead><tr><th>项目</th><th>Tura</th><th>Codex</th></tr></thead><tbody>'
        for category, left, right in review["notes"]:
            content += f'<tr><th>{escape(category)}</th><td>{escape(left)}</td><td>{escape(right)}</td></tr>'
        content += '</tbody></table><p>' + escape(review["limits"]) + '</p>'
    content += """<h2>用时与 token</h2><table><thead><tr><th>指标</th><th>Tura</th><th>Codex</th>
<th>Tura 相对 Codex</th></tr></thead><tbody>""" + "".join(rows) + """</tbody></table>
<p>合计为输入加输出。缓存命中属于输入，推理属于输出，均只计一次。未缓存输入加输出仅供观察缓存影响，不能换算为账单。
用时从启动命令到进程退出，包括工具调用和渲染，排除构建、预检、复制资料和独立验收。单次结果受机位、渲染方案和缓存影响。</p>
<nav><a href="task.md">任务书</a><a href="manifest.json">输入校验</a><a href="comparison.json">原始差值</a></nav>
</main><script>
function select(section,button){
  if(!button)return
  section.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b===button)))
  const a=section.querySelector('.screen')
  a.href=button.dataset.src
  a.firstElementChild.src=a.href
}
document.querySelectorAll('section').forEach(s=>{
  select(s,s.querySelector('button'))
  s.querySelectorAll('button').forEach(b=>b.onclick=()=>{
    document.querySelectorAll('section').forEach(t=>select(t,[...t.querySelectorAll('button')].find(x=>x.dataset.kind===b.dataset.kind)))
  })
})
const both=document.getElementById('both')
const videos=[...document.querySelectorAll('video')]
both.hidden=videos.length!==2
both.onclick=()=>{
  if(videos.some(v=>!v.paused)){
    videos.forEach(v=>v.pause())
    both.textContent='从头同步播放漫游'
  }else{
    videos.forEach(v=>{v.currentTime=0;v.muted=true;v.play()})
    both.textContent='暂停两边'
  }
}
videos.forEach(v=>v.onended=()=>both.textContent='从头同步播放漫游')
</script></html>"""
    if review:
        content = content.replace('<nav><a href="task.md">', '<nav><a href="REPORT.md">完整报告</a><a href="task.md">')
    (root / "compare.html").write_text(content, encoding="utf8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run", type=Path)
    create(ap.parse_args().run.resolve())
