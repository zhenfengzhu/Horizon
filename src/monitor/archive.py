"""Analytics derived from dated search snapshots, with missing days kept as gaps."""

from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from filelock import FileLock

from ..common.files import atomic_write_text
from ..dashboard.library import records, read_json, BEIJING
from ..services.social_daily import _text, render_html
from ..scrapers.socialdatax import METRICS
from .config import MonitorConfig, DOMESTIC

PLATFORMS = dict(
    douyin="抖音", xiaohongshu="小红书", github="GitHub", rss="RSS", twitter="X"
)


def valid_day(day):
    if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise ValueError("请选择有效日期")
    parsed = date.fromisoformat(day)
    if parsed.year < 2:
        raise ValueError("请选择有效日期")
    return parsed


def activity_file(data, day):
    valid_day(day)
    return data / "monitor" / (day + ".json")


def activity(data, day):
    return read_json(activity_file(data, day), {})


@contextmanager
def _edit(data, day):
    path = activity_file(data, day)
    path.parent.mkdir(exist_ok=True)
    with FileLock(str(path) + ".lock", timeout=10):
        state = activity(data, day)
        yield state
        atomic_write_text(path, json.dumps(state, ensure_ascii=False))


def update(data, day, uid, section, value):
    with _edit(data, day) as state:
        state.setdefault(uid, {})[section] = value


def _append(state, uid, metrics, at):
    row = state.setdefault(uid, {})
    history = row.setdefault("samples", [])
    if not any(v["at"] == at for v in history):
        history.append(dict(at=at, metrics=metrics))
        row["samples"] = history[-500:]


def preserve_baseline(data, day):
    """Keep the previous measurements before a same-day refresh replaces the snapshot."""
    if not (data / "social-daily" / (day + ".search.json")).is_file():
        return
    previous = records(data, day)
    times = {s["id"]: s.get("at") for s in previous["sources"]}
    with _edit(data, day) as state:
        for x in previous["items"]:
            if x["platform"] in DOMESTIC and x["metrics"] and times.get(x["platform"]):
                _append(state, x["id"], x["metrics"], times[x["platform"]])


def save_sample(data, day, uid, metrics, at):
    with _edit(data, day) as state:
        _append(state, uid, metrics, at)


def _days(data, end, n):
    last = valid_day(end)
    for ago in range(n - 1, -1, -1):
        day = (last - timedelta(days=ago)).isoformat()
        if (data / "social-daily" / (day + ".search.json")).exists() or (
            data / "creator-daily" / (day + ".overseas.json")
        ).exists():
            yield day, records(data, day)
        else:
            yield day, None


def _normalize(s):
    return re.sub(r"[^\w]+", "", s.casefold())


def _grams(s):
    return {s[i : i + 2] for i in range(len(s) - 1)}


def _version(s):
    return set(
        re.findall(r"(?i)(?:\bv\s*|版本\s*)?\d+(?:\.\d+)+|(?:\bv|版本)\s*\d+", s)
    )


def _url(row):
    p = urlsplit(row.get("url", ""))
    if not p.hostname or p.path in ("", "/"):
        return ""
    return (p.hostname, p.path.rstrip("/"), p.query if row["platform"] == "rss" else "")


def compare(data, day, rows, config):
    if not config.cross_day or not rows:
        return []
    past = (valid_day(day) - timedelta(days=1)).isoformat()
    keys = {}
    index = defaultdict(list)
    docs = []
    for stamp, pack in _days(data, past, config.window):
        if not pack:
            continue
        for x in pack["items"]:
            if not x["selected"]:
                continue
            title = _normalize(x["title"])
            grams = _grams(title)
            doc = (stamp, x, title, grams)
            for key in (x["id"], _url(x)):
                if key:
                    keys[key] = doc
            for gram in grams:
                index[gram].append(len(docs))
            docs.append(doc)
    matches = []
    for x in rows:
        best = keys.get(x["id"]) or keys.get(_url(x))
        reason = "同一作品"
        score = 100 if best else 0
        if not best:
            title = _normalize(x["title"])
            if len(title) < 7:
                continue
            grams = _grams(title)
            candidates = Counter(i for part in grams for i in index[part])
            for i, overlap in candidates.items():
                stamp, old, name, words = docs[i]
                similarity = round(200 * overlap / (len(grams) + len(words)))
                if similarity < max(score, config.similarity):
                    continue
                if _version(x["title"]) != _version(old["title"]):
                    continue
                # Same tool, different task: require close titles and related summaries.
                if title != name:
                    a, b = (_grams(_normalize(r.get("summary", ""))) for r in (old, x))
                    if a and b and len(a & b) / min(len(a), len(b)) < 0.15:
                        continue
                best = docs[i]
                reason = "相近主题"
                score = similarity
        if best:
            stamp, old, *_ = best
            changed = _version(x["title"]) != _version(old["title"])
            matches.append(
                dict(
                    id=x["id"],
                    day=stamp,
                    prior=old["title"],
                    url=old["url"],
                    score=score,
                    reason="版本更新" if changed else reason,
                    hide=not changed,
                )
            )
    return matches


def _growth(samples, now):
    result = []
    for uid, row in now.items():
        readings = samples.get(uid, {})
        if len(readings) < 2:
            continue
        ts = sorted(readings)
        start, end = ts[-2:]
        elapsed = (end - start).total_seconds() / 3600
        if elapsed <= 0:
            continue
        before, after = readings[start], readings[end]
        delta = {k: after[k] - before[k] for k in METRICS if k in before and k in after}
        if not delta:
            continue
        total = sum(delta.values())
        result.append(
            dict(
                id=uid,
                title=row["title"],
                platform=row["platform"],
                start=start.isoformat(),
                end=end.isoformat(),
                hours=round(elapsed, 3),
                delta=delta,
                total=total,
                per_hour=round(total / elapsed, 2),
                rates={
                    k: round(v * 100 / before[k], 1) if before[k] else None
                    for k, v in delta.items()
                },
                latest=after,
                observations=len(ts),
            )
        )
    return sorted(result, key=lambda x: -x["per_hour"])


def _moment(s):
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=BEIJING)


def overview(
    data: Path,
    day: str,
    days: int,
    config,
    platform="",
    query="",
    *,
    whole_period=False,
):
    if (
        days not in (7, 30, 90)
        or (platform and platform not in PLATFORMS)
        or len(query) > 80
    ):
        raise ValueError("请检查分析范围")
    series = []
    keywords = Counter()
    platforms = Counter()
    points = defaultdict(dict)
    current = []
    observed = {}
    results = activity(data, day)
    top = {}
    topics = {}
    for stamp, pack in _days(data, day, days):
        if not pack or not any(
            s["status"] != "failure" and (not platform or s["id"] == platform)
            for s in pack["sources"]
        ):
            series.append(dict(day=stamp, total=None, selected=None))
            continue
        active = results if stamp == day else activity(data, stamp)
        stamps = {s["id"]: s.get("at") for s in pack["sources"]}
        if stamp == day:
            current = pack["items"]
        n = count = 0
        for x in pack["items"]:
            uid = x["id"]
            if x["platform"] in DOMESTIC:
                observed[uid] = x
                at = stamps.get(x["platform"])
                if at and x["metrics"]:
                    points[uid][_moment(at)] = x["metrics"]
                for sample in active.get(uid, {}).get("samples", []):
                    points[uid][_moment(sample["at"])] = sample["metrics"]
            if platform and x["platform"] != platform:
                continue
            if (
                query
                and query.casefold()
                not in " ".join([x["title"], x["summary"], *x["keywords"]]).casefold()
            ):
                continue
            n += 1
            if not x["selected"]:
                continue
            count += 1
            platforms[x["platform"]] += 1
            keywords.update(set(x["keywords"]))
            if uid not in top or (x["score"] or 0) > (top[uid]["score"] or 0):
                top[uid] = dict(
                    day=stamp,
                    id=uid,
                    title=x["title"],
                    url=x["url"],
                    platform=x["platform"],
                    score=x["score"],
                    summary=x["summary"],
                )
        for t in pack["topics"]:
            if t["type"] != "local":
                topics[_normalize(t["title"])] = dict(
                    day=stamp, title=t["title"], plan=t["plan"]
                )
        series.append(dict(day=stamp, total=n, selected=count))
    return dict(
        series=series,
        available=sum(v["total"] is not None for v in series),
        keywords=[
            dict(name=k, count=v)
            for k, v in sorted(keywords.items(), key=lambda p: (-p[1], p[0]))
        ],
        platforms=dict(platforms),
        unique=len(top),
        best=sorted(top.values(), key=lambda r: -(r["score"] or 0))[:12],
        topics=list(topics.values())[-7:],
        growth=_growth(
            points, observed if whole_period else {x["id"]: x for x in current}
        ),
        results={
            k: {
                field: {key: value for key, value in v.items() if key != "job"}
                for field, v in rec.items()
                if field in ("comments", "video")
            }
            for k, rec in results.items()
            if "video" in rec or "comments" in rec
        },
        repeats=compare(data, day, [x for x in current if x["selected"]], config),
    )


def weekly(data, day):
    report = overview(data, day, 7, MonitorConfig(cross_day=False), whole_period=True)
    available = report["available"]
    if not available:
        raise ValueError("这七天没有可汇总的缓存")
    total = sum(x["total"] or 0 for x in report["series"])
    selected = sum(x["selected"] or 0 for x in report["series"])
    lines = [
        f"# 五平台周报　{report['series'][0]['day']} 至 {day}",
        f"覆盖 {available}/7 天，累计采集 {total} 条，入选 {selected} 条，按作品 ID 合并后有 {report['unique']} 条。缺少快照的日期不计为零。",
        "## 平台入选统计",
        "　·　".join(
            f"{v} {report['platforms'].get(k, 0)} 条" for k, v in PLATFORMS.items()
        ),
        "## 每日记录",
        "| 日期 | 采集 | 入选 |\n| --- | --- | --- |\n"
        + "\n".join(
            f"| {r['day']} | {r['total']} | {r['selected']} |"
            if r["total"] is not None
            else f"| {r['day']} | — | — |"
            for r in report["series"]
        ),
    ]
    if report["keywords"]:
        lines.extend(
            [
                "## 国内入选关键词",
                "　·　".join(
                    f"{_text(k['name'])} {k['count']}" for k in report["keywords"][:12]
                ),
            ]
        )
    if report["best"]:
        lines.append("## 本周高分内容")
    for x in report["best"]:
        title = _text(x["title"])
        if x["url"]:
            from ..ai.summarizer import _safe_url

            link = _safe_url(x["url"])
            if link:
                title = f"[{title}]({link})"
        lines.append(
            f"- **{PLATFORMS.get(x['platform'], '其他')} · {x['day']} · {x['score']} 分** {title}　{_text(x['summary'])}"
        )
    if report["topics"]:
        lines.append("## 跨平台选题")
    for t in report["topics"]:
        lines.extend([f"### {t['day']}　{_text(t['title'])}", _text(t["plan"])])
    if report["growth"]:
        lines.append("## 互动增长（最近两次采样）")
    for g in report["growth"][:5]:
        lines.append(
            f"- {_text(g['title'])}　{g['hours']} 小时内互动 {g['total']:+d} 次，每小时 {g['per_hour']:+g} 次"
        )
    notes = []
    for r in report["series"]:
        for item in activity(data, r["day"]).values():
            for need in item.get("comments", {}).get("needs", []):
                notes.append(
                    f"- {r['day']}　{_text(need['need'])} · {need['count']} 条样本　{_text(need['idea'])}"
                )
    if notes:
        lines.extend(["## 评论区需求", *notes[:12]])
    digest = "\n\n".join(lines) + "\n"
    folder = data / "weekly"
    folder.mkdir(exist_ok=True)
    path = folder / (day + ".html")
    atomic_write_text(path.with_suffix(".md"), digest)
    atomic_write_text(path, render_html(digest, combined=True))
    return path
