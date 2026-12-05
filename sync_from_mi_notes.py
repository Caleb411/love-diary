#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从本地小米笔记同步「恋爱日记」到 SOURCE.md 与 index.html。"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NOTE_SUBJECT = "恋爱日记"
DEFAULT_DB = Path(
    os.environ.get(
        "MI_NOTES_DB",
        Path.home() / "AppData/Local/MI/XiaoaiAgent/miclaw.sqlite",
    )
)

# 固定纪念标签（编号 → 展示文案）；新纪念日可改这里
SPECIAL_LABEL: dict[int, str] = {
    3: "表白 · 在一起",
    34: "恋爱 99 天",
    46: "情人节前夜",
    47: "情人节",
    48: "大年初一",
    65: "520",
    75: "文文生日",
    80: "七夕",
    84: "文文上门",
    85: "陈霖上门",
    87: "陈霖生日",
    88: "恋爱一周年",
    91: "父母见面",
    92: "国庆出游",
    97: "扬州周末",
    104: "薛之谦演唱会",
}

# 已有条目的 tags 尽量沿用旧值，避免每次同步抖动；仅对新编号做推断
WALK_KW = ["散步", "环线", "跑步"]
FOOD_KW = [
    "火锅", "烤肉", "寿司", "饭", "面", "饺", "汤", "鸡", "鸭", "牛", "羊", "蟹",
    "海鲜", "排档", "馆", "店", "餐", "寿喜", "烧麦", "面包", "咖啡", "冰激凌",
    "汉堡", "炸鸡", "牛排", "茶楼", "馄饨", "烧烤", "油茶", "酒酿", "烧饼",
    "龙虾", "早茶", "炒饭", "老鹅", "豆腐花", "海棠糕", "螃蟹", "栗子",
    "重阳糕", "面馆", "吃", "送花", "做脸", "ktv",
]
TRIP_KW = [
    "爬山", "爬惠山", "游", "公园", "博物馆", "乐园", "奥莱", "影视城", "古道",
    "徒步", "接站", "试驾", "电影", "游泳", "演唱会", "植物园", "老街", "穹窿",
    "扬州", "蚌埠", "南京", "苏州", "上海", "江阴", "常州", "森林", "湿地",
    "摩天轮", "栈道", "灯塔", "岛", "山",
]


def copy_sqlite(db: Path) -> Path:
    """复制库文件到临时目录，避免笔记应用占用导致读失败。"""
    if not db.is_file():
        raise FileNotFoundError(f"找不到小米笔记数据库：{db}")
    tmp = Path(tempfile.mkdtemp(prefix="mi_notes_sync_"))
    dest = tmp / db.name
    shutil.copy2(db, dest)
    for suf in ("-wal", "-shm"):
        side = Path(str(db) + suf)
        if side.is_file():
            shutil.copy2(side, Path(str(dest) + suf))
    return dest


def load_note_content(db: Path, subject: str) -> str:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        row = con.execute(
            "SELECT content FROM micloud_notes WHERE subject = ? AND (deleted_at IS NULL OR deleted_at = 0)",
            (subject,),
        ).fetchone()
        if not row or not row[0]:
            # 兼容无 deleted_at 过滤时的旧数据
            row = con.execute(
                "SELECT content FROM micloud_notes WHERE subject = ?",
                (subject,),
            ).fetchone()
        if not row or not row[0]:
            raise RuntimeError(f"数据库中没有笔记「{subject}」或内容为空")
        return row[0]
    finally:
        con.close()


def parse_entries(content: str) -> list[dict]:
    content = content.replace("\u200b", "").replace("\ufeff", "").strip()
    entries: list[dict] = []
    for m in re.finditer(r"(?m)^(\d+)\.(.*)$", content):
        n = int(m.group(1))
        raw = m.group(2).strip()
        if not raw:
            continue
        specials = re.findall(r"==([^=]+)==", raw)
        text = re.sub(r"==([^=]+)==", r"\1", raw)
        text = re.sub(r"\s+", " ", text).strip()
        entries.append({"n": n, "text": text, "specials": specials})
    if not entries:
        raise RuntimeError("未能解析出任何日记条目（期望格式：`1.内容`）")
    return entries


def parse_old_diaries(html: str) -> dict[int, dict]:
    old: dict[int, dict] = {}
    pattern = (
        r'\{ n: (\d+), text: "((?:\\.|[^"])*)", tags: \[([^\]]+)\]'
        r'(?:, tag: "((?:\\.|[^"])*)")? \}'
    )
    for m in re.finditer(pattern, html):
        n = int(m.group(1))
        tags = [t.strip().strip('"') for t in m.group(3).split(",") if t.strip()]
        old[n] = {"tags": tags, "tag": m.group(4)}
    return old


def infer_tags(n: int, text: str, specials: list[str], old: dict[int, dict]) -> tuple[list[str], str | None]:
    if n in old:
        tags = list(old[n]["tags"])
        tag = old[n].get("tag") or SPECIAL_LABEL.get(n)
        # 文本变长时，若旧条目缺 special 但有固定纪念标签，补上
        if n in SPECIAL_LABEL and "special" not in tags:
            tags = ["special", *[t for t in tags if t != "special"]]
        if n in SPECIAL_LABEL:
            tag = SPECIAL_LABEL[n]
        return tags, tag

    tags: list[str] = []
    if n in SPECIAL_LABEL or specials:
        tags.append("special")
    if any(k in text for k in WALK_KW):
        tags.append("walk")
    if any(k in text for k in FOOD_KW):
        tags.append("food")
    if any(k in text for k in TRIP_KW):
        tags.append("trip")
    # 去重保序
    seen: set[str] = set()
    out: list[str] = []
    for t in tags:
        if t not in seen:
            seen.add(t)
            out.append(t)
    if not out:
        out = ["food"]
    tag = SPECIAL_LABEL.get(n) or (specials[0] if specials else None)
    return out, tag


def build_source(entries: list[dict]) -> str:
    lines = ["# 恋爱日记", ""]
    for e in entries:
        lines.append(f"{e['n']}.{e['text']}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def build_diaries_js(entries: list[dict], old: dict[int, dict]) -> str:
    items: list[str] = []
    for e in entries:
        tags, tag = infer_tags(e["n"], e["text"], e["specials"], old)
        item = (
            f'      {{ n: {e["n"]}, text: {json.dumps(e["text"], ensure_ascii=False)}, '
            f"tags: {json.dumps(tags, ensure_ascii=False)}"
        )
        if tag:
            item += f', tag: {json.dumps(tag, ensure_ascii=False)}'
        item += " },"
        items.append(item)
    return "const diaries = [\n" + "\n".join(items) + "\n    ];"


def write_source(path: Path, text: str) -> None:
    if path.exists():
        try:
            path.chmod(path.stat().st_mode | 0o200)
        except OSError:
            pass
        # Windows 只读属性
        try:
            import ctypes

            FILE_ATTRIBUTE_NORMAL = 0x80
            ctypes.windll.kernel32.SetFileAttributesW(str(path), FILE_ATTRIBUTE_NORMAL)
        except Exception:
            pass
    path.write_text(text, encoding="utf-8")


def sync(db_path: Path | None = None) -> int:
    db_src = Path(db_path) if db_path else DEFAULT_DB
    print(f"数据库：{db_src}")
    tmp_db = copy_sqlite(db_src)
    tmp_dir = tmp_db.parent
    try:
        content = load_note_content(tmp_db, NOTE_SUBJECT)
        entries = parse_entries(content)
        html_path = ROOT / "index.html"
        source_path = ROOT / "SOURCE.md"
        html = html_path.read_text(encoding="utf-8")
        old = parse_old_diaries(html)
        old_count = len(old)
        new_count = len(entries)

        write_source(source_path, build_source(entries))
        new_block = build_diaries_js(entries, old)
        html2, nsub = re.subn(r"const diaries = \[[\s\S]*?\];", new_block, html, count=1)
        if nsub != 1:
            raise RuntimeError("未能在 index.html 中定位 diaries 数组")
        html_path.write_text(html2, encoding="utf-8")

        added = [e["n"] for e in entries if e["n"] not in old]
        print(f"已同步「{NOTE_SUBJECT}」：{old_count} → {new_count} 条")
        if added:
            print(f"新增编号：{', '.join(map(str, added))}")
        else:
            print("无新增编号（可能仅更新了已有条目文案）")
        print(f"已写入：{source_path.name}、{html_path.name}")
        return 0
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main(argv: list[str]) -> int:
    db = None
    if len(argv) > 1:
        db = Path(argv[1])
    try:
        return sync(db)
    except Exception as exc:
        print(f"同步失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
