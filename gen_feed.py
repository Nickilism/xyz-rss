#!/usr/bin/env python3
"""把小宇宙播客的公开网页数据转成标准播客 RSS。

背景：2026-11-21 前后，小宇宙官方 feed 域名 feed.xyzfm.space 加了 IP 白名单，
Castro 等第三方客户端抓不到。本脚本从小宇宙网页版公开页（__NEXT_DATA__）
取最新 15 集，生成 RSS，音频直链 media.xyzcdn.net（支持 Range）。
"""
import hashlib
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

UA = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
}

# slug -> 小宇宙 pid
SHOWS = {
    "guaidongxi": "6931553f9b4b1a003186ac06",  # 怪东西Weird History
    "zhixingxiaojuguan": "6013f9f58e2f7ee375cf4216",  # 知行小酒馆
    "xixifugaosu": "665c17db078f60650296f455",  # 西西弗高速
    "yixi": "5e285326418a84a04627343f",  # 一席
    "mianji": "6388760f22567e8ea6ad070f",  # 面基
    "yanzhonghuashu": "625635587bfca4e73e990703",  # 岩中花述
    "wurenzhixiao": "611719d3cb0b82e1df0ad29e",  # 无人知晓
    "daofengshijian": "6080e239fe8a3b1818eb857b",  # 刀锋时间
    "zaichangzhengming": "629d87ad1d0ab157aaf262bf",  # 在场证明
    "jibenwuhai": "5eae66d1418a84a046472b4d",  # 基本无害 Mostly Harmless
    "huzuohuyou": "5e4ee557418a84a0466737b7",  # 忽左忽右
    "luoyonghao": "68981df29e7bcd326eb91d88",  # 罗永浩的十字路口
    "zhenxiangbilu": "644b64c1306513184c9fce34",  # 真相壁炉
}

ROOT = Path(__file__).resolve().parent
FEEDS_DIR = ROOT / "feeds"


def fetch_podcast(pid: str) -> dict:
    url = f"https://www.xiaoyuzhoufm.com/podcast/{pid}"
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        html = r.read().decode("utf-8", "replace")
    m = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        html,
        re.S,
    )
    if not m:
        raise RuntimeError(f"__NEXT_DATA__ not found for pid={pid}")
    data = json.loads(m.group(1))
    return data["props"]["pageProps"]["podcast"]


def rfc822(iso: str) -> str:
    dt = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc)
    return format_datetime(dt)


def desc_html(text: str) -> str:
    paras = [p.strip() for p in (text or "").split("\n") if p.strip()]
    return "".join(f"<p>{escape(p)}</p>" for p in paras)


def render_rss(pod: dict) -> str:
    title = pod["title"]
    author = pod.get("author") or title
    brief = pod.get("brief") or ""
    description = pod.get("description") or brief
    cover = (pod.get("image") or {}).get("picUrl", "")
    link = f"https://www.xiaoyuzhoufm.com/podcast/{pod['pid']}"

    items = []
    for ep in pod.get("episodes", []):
        media = ep.get("media") or {}
        audio_url = (ep.get("enclosure") or {}).get("url") or (
            (media.get("source") or {}).get("url", "")
        )
        if not audio_url:
            continue
        size = media.get("size", 0)
        mime = media.get("mimeType", "audio/mp4")
        duration = ep.get("duration", 0)
        desc = ep.get("description") or ""
        items.append(
            f"""    <item>
      <title>{escape(ep['title'])}</title>
      <link>https://www.xiaoyuzhoufm.com/episode/{ep['eid']}</link>
      <guid isPermaLink="false">{ep['eid']}</guid>
      <pubDate>{rfc822(ep['pubDate'])}</pubDate>
      <description><![CDATA[{desc_html(desc)}]]></description>
      <enclosure url="{escape(audio_url, {'"': '&quot;'})}" length="{size}" type="{mime}"/>
      <itunes:duration>{duration}</itunes:duration>
      <itunes:episodeType>full</itunes:episodeType>
    </item>"""
        )

    last_build = format_datetime(datetime.now(timezone.utc))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>{escape(title)}</title>
    <link>{link}</link>
    <description>{escape(description)}</description>
    <language>zh-CN</language>
    <lastBuildDate>{last_build}</lastBuildDate>
    <itunes:author>{escape(author)}</itunes:author>
    <itunes:summary>{escape(brief)}</itunes:summary>
    <itunes:image href="{escape(cover, {'"': '&quot;'})}"/>
    <itunes:category text="History"/>
{chr(10).join(items)}
  </channel>
</rss>
"""


def main() -> int:
    FEEDS_DIR.mkdir(exist_ok=True)
    changed = []
    for slug, pid in SHOWS.items():
        pod = fetch_podcast(pid)
        rss = render_rss(pod)
        out = FEEDS_DIR / f"{slug}.xml"
        # lastBuildDate 每次都变，比较时剔除，避免无意义的更新
        def norm(s: str) -> str:
            return re.sub(r"<lastBuildDate>.*?</lastBuildDate>", "", s)

        old = out.read_text(encoding="utf-8") if out.exists() else ""
        if norm(old) != norm(rss):
            out.write_text(rss, encoding="utf-8")
            changed.append(slug)
        eps = pod.get("episodes", [])
        print(
            f"{slug}: {pod['title']} | {len(eps)} eps | "
            f"latest: {eps[0]['title'] if eps else '-'} | "
            f"{'UPDATED' if slug in changed else 'unchanged'}"
        )
    print("changed:", ",".join(changed) if changed else "(none)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
