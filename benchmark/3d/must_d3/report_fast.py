"""Create an offline five-run reader from the reviewed evidence. No web server needed."""
import argparse
import csv
import html
import json
from pathlib import Path
from urllib.parse import quote

from run import dump


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def clock(seconds):
    m, s = divmod(round(seconds), 60)
    return f"{m}:{s:02d}"


def export(root):
    rows = []
    items = []
    metrics = []
    for j in range(1, 6):
        name = f"r{j}"
        src = root / name
        logs = src / "records/tura"
        t = read(logs / "trace.json")
        a = read(logs / "audit.json")
        d = read(src / "decision.json")
        state = read(src / "state.json")
        if state["active"] != d["kept"]:
            raise ValueError("Missing version verification")
        pages = [a.get(k, {}).get("pages", 0) for k in ("MUST-Design.pdf", "MUST-Catering.pdf")]
        outcome = "保留" if d["keep"] else "回滚"
        metrics.append(dict(round=name, reference=d["parent"], decision=outcome,
                            **{k:t[k] for k in ("seconds","starts","measured","commands","multi_step","command_errors",
                            "input","cached","uncached","hit","output","reasoning","total","usd")},
                            delta_seconds=d["changes"]["seconds"], delta_usd=d["changes"].get("usd"),
                            renders=a["stills"]["at_target_size"], video_frames=a.get("tour",{}).get("frames",0),
                            design_pages=pages[0], catering_pages=pages[1],
                            checks=all(d["tests"].values()) and not d["failed"]))
        values = [name.upper(), d["parent"].upper(), clock(t["seconds"]), f'${t["usd"]:.3f}',
                  f'{t["starts"]} / {t["commands"]}', f'{t["total"]:,}',f'{t["uncached"]:,}',f'{t["hit"]:.2%}',
                  f'{d["changes"]["seconds"]:+.1%}', f'{d["changes"]["usd"]:+.1%}', outcome]
        cells = ''.join(f'<td>{s}</td>' for s in values)
        rows.append(f'<tr data-idx="{j-1}">{cells}</tr>')
        with (logs / "calls.csv").open(encoding="utf-8-sig") as f:
            calls = list(csv.DictReader(f))
        images = [k for k in sorted(a) if k.startswith("renders/")]
        pics = [(src / "tura/deliverables" / k, str(i+1)) for i, k in enumerate(images)]
        pics += [(src / "tura/deliverables" / key, label) for key, label in
                 [("plan.png","平面"),("viewport.png","视口")]]
        pics += [(logs / key, label) for key, label in
                 [("renders-review.jpg","全览"),("tour-contact.png","漫游"),("design-review.jpg","方案"),("quote-review.jpg","餐饮")]]
        links = [(src / "tura/deliverables" / fn, label) for fn, label in
                 [("MUST-D3-260.blend","工程"),("MUST-Design.pdf","方案 PDF"),("MUST-Catering.pdf","报价 PDF"),
                  ("MUST-Renders.zip","效果图 ZIP"),("tour.mp4","播放漫游"),("README.md","交付说明")]]
        links += [(logs / f, k) for f, k in [("calls.csv","逐次请求"),("audit.json","独立验收"),("trace.json","缓存"),
                 ("metrics.json","计量"),("answer.md","最终回复")]]
        links += [(src / "candidate.diff","改动"),(src / "decision.json","决策"),(src / "state.json","回滚校验")]
        def urls(pairs):
            return [[quote(p.relative_to(root).as_posix()),label] for p,label in pairs if p.is_file()]
        items.append(dict(name=name.upper(), decision=outcome, note=d["review"], pics=urls(pics), links=urls(links),
                          calls=[[c["call"], c["input"], c["cached"], c["uncached"], c["chain"], c["status"],
                                  c["append_only"], c["failures"]] for c in calls],
                          summary=f'{a["stills"]["at_target_size"]} 张高清图 · {a.get("tour",{}).get("frames",0)} 帧 · '
                                  f'两份 PDF 共 {sum(pages)} 页 · {t["multi_step"]} 个多步请求 · {t["command_errors"]} 项命令错误'))
    with (root / "summary.csv").open("w", encoding="utf-8-sig", newline="") as out:
        w = csv.DictWriter(out, fieldnames=metrics[0])
        w.writeheader()
        w.writerows(metrics)
    totals = {k:sum(m[k] for m in metrics) for k in ("starts","measured","commands","multi_step","seconds","total",
              "input","cached","uncached","output","usd","checks","renders","video_frames","design_pages","catering_pages")}
    totals["hit"] = totals["cached"]/totals["input"]
    dump(root / "summary.json", dict(rounds=metrics, totals=totals, selected=d["kept"]))
    print(totals, d["kept"])
    subtitle = (f'当前保留 {d["kept"].upper()}　·　{totals["checks"]} / 5 轮交付通过　·　'
                f'总用时 {clock(totals["seconds"])}（分:秒）　·　等价费用 ${totals["usd"]:.2f}')
    template = (Path(__file__).parent / "fast.html").read_text(encoding="utf8")
    page = template.replace("@@TABLE@@","".join(rows)).replace("@@SUBTITLE@@",html.escape(subtitle))
    page = page.replace("@@SELECTED@@",str(int(d["kept"][1:])-1))
    page = page.replace("@@DATA@@",json.dumps(items,ensure_ascii=False).replace("<",r"\u003c"))
    (root / "index.html").write_text(page, encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    export(parser.parse_args().root.resolve())
