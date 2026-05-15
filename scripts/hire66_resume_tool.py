#!/usr/bin/env python3
"""Download, extract, score, and summarize resumes from a Hire66 share URL."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

API_BASE = "https://a.hire66.com"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"
)


DEFAULT_CONFIG: dict[str, Any] = {
    "profile_name": "Product operations / AI product operations",
    "strong_recommend_threshold": 88,
    "recommend_threshold": 78,
    "interview_threshold": 65,
    "dimensions": [
        {
            "id": "ai",
            "name": "AI/大模型/智能体/DataAgent经验",
            "max_points": 20,
            "target_hits": 6,
            "keywords": [
                "AI",
                "人工智能",
                "大模型",
                "智能体",
                "Agent",
                "DataAgent",
                "ChatBI",
                "Dify",
                "MLOps",
                "DataOps",
                "AIGC",
                "算力",
            ],
        },
        {
            "id": "tob_gtm",
            "name": "ToB/GTM/商业化/ARR/签单/收入指标",
            "max_points": 20,
            "target_hits": 7,
            "keywords": [
                "ToB",
                "B端",
                "GTM",
                "商业化",
                "ARR",
                "签单",
                "收入",
                "营收",
                "客单价",
                "续费",
                "售卖",
                "销售额",
                "PMF",
                "MVP",
                "GA",
                "解决方案",
            ],
            "regex": [
                r"签单[^，。；;]{0,20}\d+",
                r"ARR[^，。；;]{0,20}\d+",
                r"营收[^，。；;]{0,20}\d+",
                r"\d+\s*[wW万]\+",
            ],
        },
        {
            "id": "product_ops",
            "name": "产品运营核心能力",
            "max_points": 20,
            "target_hits": 8,
            "keywords": [
                "产品运营",
                "产品规划",
                "版本",
                "需求",
                "PRD",
                "上线",
                "迭代",
                "用户体验",
                "功能",
                "平台运营",
                "产品经理",
                "产品化",
                "SOP",
                "知识库",
            ],
        },
        {
            "id": "growth_data",
            "name": "增长/数据/AB实验/漏斗/用户分层",
            "max_points": 15,
            "target_hits": 7,
            "keywords": [
                "增长",
                "数据",
                "AB",
                "A/B",
                "漏斗",
                "转化",
                "留存",
                "活跃",
                "DAU",
                "MAU",
                "画像",
                "分层",
                "埋点",
                "看板",
                "ROI",
                "CTR",
                "PV",
                "UV",
            ],
        },
        {
            "id": "collaboration",
            "name": "跨部门项目推进/交付/售前协同",
            "max_points": 10,
            "target_hits": 5,
            "keywords": [
                "跨部门",
                "协同",
                "项目管理",
                "交付",
                "售前",
                "客户成功",
                "产研",
                "研发",
                "测试",
                "培训",
                "赋能",
                "实施",
                "PMP",
            ],
        },
        {
            "id": "quantified_results",
            "name": "量化成果密度",
            "max_points": 10,
            "target_hits": 8,
            "regex": [
                r"\d+\s*[%％]",
                r"\d+\s*[wW万]\+",
                r"\d+\s*\+",
                r"\d+\s*家",
                r"\d+\s*场",
                r"\d+\s*人",
                r"\d+\s*支",
                r"\d+\s*亿",
            ],
        },
        {
            "id": "background",
            "name": "学历/行业/公司背景补充",
            "max_points": 5,
            "target_hits": 4,
            "keywords": [
                "硕士",
                "本科",
                "统招",
                "双一流",
                "华为",
                "帆软",
                "科大讯飞",
                "阿里",
                "腾讯",
                "字节",
                "互联网",
                "云计算",
                "软件",
                "IT服务",
            ],
        },
    ],
}


@dataclass
class RunLog:
    entries: list[dict[str, str]] = field(default_factory=list)

    def add(self, level: str, message: str, **extra: Any) -> None:
        row = {
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "level": level.upper(),
            "message": message,
        }
        row.update({k: str(v) for k, v in extra.items()})
        self.entries.append(row)
        print(f"[{row['level']}] {message}", file=sys.stderr)

    def save(self, path: Path) -> None:
        lines = []
        for item in self.entries:
            extra = " ".join(f"{k}={v}" for k, v in item.items() if k not in {"time", "level", "message"})
            suffix = f" {extra}" if extra else ""
            lines.append(f"{item['time']} [{item['level']}] {item['message']}{suffix}")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def http_json(path: str, params: dict[str, Any], log: RunLog) -> dict[str, Any]:
    url = f"{API_BASE}{path}?{urlencode(params, doseq=True)}"
    log.add("info", "GET JSON", url=url)
    try:
        with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=40) as resp:
            body = resp.read().decode("utf-8")
    except (HTTPError, URLError, TimeoutError) as exc:
        raise RuntimeError(f"API request failed: {url}: {exc}") from exc
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"API returned non-JSON body: {url}: {body[:300]}") from exc
    return data


def download_file(url: str, path: Path, log: RunLog) -> bool:
    log.add("info", "Download resume", path=path.name)
    try:
        with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=90) as resp:
            path.write_bytes(resp.read())
        return True
    except (HTTPError, URLError, TimeoutError) as exc:
        log.add("warning", "Resume download failed", url=url, error=exc)
        return False


def parse_hire66_url(url: str) -> dict[str, str]:
    parsed = urlparse(url)
    params: dict[str, str] = {}
    for source in [parsed.query, parsed.fragment.split("?", 1)[1] if "?" in parsed.fragment else ""]:
        for key, values in parse_qs(source).items():
            if values:
                params[key] = values[0]
    if "ding_shared_id" in params and "ding_share_id" not in params:
        params["ding_share_id"] = params["ding_shared_id"]
    if "operator_ids" in params and "ding_share_id" not in params:
        params["ding_share_id"] = params["operator_ids"]
    if "selectOperId" in params and "ding_share_id" not in params:
        params["ding_share_id"] = params["selectOperId"]
    if "share_id" in params and "mark" not in params:
        params["mark"] = params["share_id"]
    if "status" not in params:
        params["status"] = "2"
    required = ["enterprise_id", "operator_id", "ding_share_id", "mark", "status"]
    missing = [key for key in required if not params.get(key)]
    if missing:
        raise ValueError(f"Hire66 URL missing required query fields: {', '.join(missing)}")
    return params


def safe_filename(value: str) -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff.-]+", "_", value.strip())
    return cleaned[:80] or "unknown"


def extract_pdf_text(pdf_path: Path, ocr_mode: str, min_text_chars: int, log: RunLog) -> tuple[str, str]:
    text = ""
    method = "none"
    if ocr_mode != "always":
        try:
            import pdfplumber  # type: ignore

            chunks = []
            with pdfplumber.open(str(pdf_path)) as pdf:
                for page in pdf.pages:
                    chunks.append(page.extract_text() or "")
            text = "\n".join(chunks).strip()
            method = "pdfplumber"
        except Exception as exc:  # noqa: BLE001
            log.add("warning", "pdfplumber extraction failed", file=pdf_path.name, error=exc)
    if ocr_mode == "never" or (ocr_mode == "auto" and len(compact_text(text)) >= min_text_chars):
        return text, method
    ocr_text = run_ocr(pdf_path, log)
    if ocr_text:
        return ocr_text, "ocr"
    return text, method


def run_ocr(pdf_path: Path, log: RunLog) -> str:
    if shutil.which("tesseract") is None:
        log.add("warning", "OCR skipped because tesseract is not installed", file=pdf_path.name)
        return ""
    try:
        import fitz  # type: ignore
    except Exception as exc:  # noqa: BLE001
        log.add("warning", "OCR skipped because PyMuPDF/fitz is unavailable", file=pdf_path.name, error=exc)
        return ""
    chunks: list[str] = []
    with tempfile.TemporaryDirectory(prefix="hire66_ocr_") as tmp:
        doc = fitz.open(str(pdf_path))
        for index, page in enumerate(doc, start=1):
            image_path = Path(tmp) / f"page_{index}.png"
            page.get_pixmap(matrix=fitz.Matrix(2.5, 2.5), alpha=False).save(str(image_path))
            cmd = ["tesseract", str(image_path), "stdout", "-l", "chi_sim+eng", "--psm", "6"]
            try:
                result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=90)
                if result.returncode == 0:
                    chunks.append(f"--- page {index} ---\n{result.stdout.strip()}")
                else:
                    log.add("warning", "Tesseract page OCR failed", file=pdf_path.name, page=index, error=result.stderr)
            except Exception as exc:  # noqa: BLE001
                log.add("warning", "Tesseract invocation failed", file=pdf_path.name, page=index, error=exc)
    return "\n\n".join(chunks).strip()


def compact_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def load_config(config_path: str | None) -> dict[str, Any]:
    if not config_path:
        return DEFAULT_CONFIG
    with open(config_path, "r", encoding="utf-8") as fh:
        loaded = json.load(fh)
    merged = dict(DEFAULT_CONFIG)
    merged.update(loaded)
    if "dimensions" not in loaded:
        merged["dimensions"] = DEFAULT_CONFIG["dimensions"]
    return merged


def score_candidate(user: dict[str, Any], text: str, config: dict[str, Any]) -> tuple[int, str, list[dict[str, Any]]]:
    haystack = compact_text(" ".join([json.dumps(user, ensure_ascii=False), text]))
    breakdown: list[dict[str, Any]] = []
    total = 0.0
    for dim in config["dimensions"]:
        keywords = dim.get("keywords", [])
        regexes = dim.get("regex", [])
        keyword_hits = [kw for kw in keywords if kw.lower() in haystack.lower()]
        regex_hits: list[str] = []
        for pattern in regexes:
            regex_hits.extend(re.findall(pattern, haystack, flags=re.IGNORECASE))
        hit_count = len(set(keyword_hits)) + min(len(set(regex_hits)), int(dim.get("target_hits", 5)))
        target = max(1, int(dim.get("target_hits") or max(1, min(5, len(keywords) + len(regexes)))))
        points = min(float(dim["max_points"]), float(dim["max_points"]) * hit_count / target)
        points = round(points, 1)
        total += points
        evidence = keyword_hits[:8] + regex_hits[:5]
        breakdown.append(
            {
                "id": dim["id"],
                "name": dim["name"],
                "max_points": dim["max_points"],
                "points": points,
                "hit_count": hit_count,
                "evidence": evidence,
            }
        )
    score = int(round(min(100, total)))
    priority = priority_for_score(score, config)
    return score, priority, breakdown


def priority_for_score(score: int, config: dict[str, Any]) -> str:
    if score >= int(config.get("strong_recommend_threshold", 88)):
        return "强推荐"
    if score >= int(config.get("recommend_threshold", 78)):
        return "推荐"
    if score >= int(config.get("interview_threshold", 65)):
        return "可面试"
    return "暂缓"


def split_sentences(text: str) -> list[str]:
    text = compact_text(text)
    parts = re.split(r"(?<=[。；;.!?？])\s*|[\n\r]+", text)
    return [part.strip() for part in parts if len(part.strip()) >= 12]


def summarize_candidate(user: dict[str, Any], text: str, breakdown: list[dict[str, Any]]) -> dict[str, str]:
    company = value(user.get("work_place"))
    role = value(user.get("work_position"))
    education = value(user.get("education"))
    school = value(user.get("graduate"))
    base = f"{education}，{school}，最近/当前：{company} - {role}。"
    dims = sorted(breakdown, key=lambda item: item["points"], reverse=True)[:3]
    direction = " / ".join(item["name"].split("/")[0] for item in dims)
    sentences = split_sentences(text)
    quantitative = [s for s in sentences if re.search(r"\d+\s*[%％万wW+家场人支亿]", s)]
    ai_or_product = [
        s
        for s in sentences
        if any(kw.lower() in s.lower() for kw in ["AI", "产品运营", "商业化", "GTM", "增长", "数据", "智能体", "ToB"])
    ]
    highlights = "；".join((quantitative[:3] or ai_or_product[:3] or sentences[:3]))[:500]
    risk = "需面试核实简历时间线、本人主责范围及量化成果真实性。"
    if len(compact_text(text)) < 300:
        risk = "简历文本提取不足，需人工查看原始PDF；" + risk
    summary = (base + " 匹配方向：" + direction + "。")[:400]
    action = "优先沟通岗位匹配度、代表项目、指标口径和可到岗/薪资预期。"
    return {"direction": direction, "summary": summary, "highlights": highlights, "risk": risk, "action": action}


def value(raw: Any) -> str:
    return "暂无" if raw is None or raw == "" else str(raw)


def sex_label(raw: Any) -> str:
    return "男" if raw == 1 else "女" if raw == 2 else "未披露"


def build_outputs(args: argparse.Namespace, log: RunLog) -> dict[str, Any]:
    params = parse_hire66_url(args.url)
    out_dir = Path(args.out).expanduser().resolve()
    resumes_dir = out_dir / "resumes"
    out_dir.mkdir(parents=True, exist_ok=True)
    resumes_dir.mkdir(parents=True, exist_ok=True)
    config = load_config(args.config)

    share_ids_resp = http_json(
        "/apiweb/shareResume/getShareIds",
        {"ding_shared_id": params["ding_share_id"], "mark": params["mark"]},
        log,
    )
    share_ids = share_ids_resp.get("data") or []
    if not share_ids:
        raise RuntimeError("No share IDs returned. The link may be expired, unauthorized, or already processed.")
    log.add("info", "Fetched share IDs", count=len(share_ids))

    batch_resp = http_json(
        "/apiweb/shareResume/batchIndex",
        {
            "enterprise_id": params["enterprise_id"],
            "operator_id": params["operator_id"],
            "share_ids": ",".join(map(str, share_ids)),
            "ding_shared_id": params["ding_share_id"],
            "type": params["status"],
        },
        log,
    )
    batch_list = (batch_resp.get("data") or {}).get("list") or []
    batch_by_id = {int(item["id"]): item for item in batch_list if item.get("id") is not None}

    candidates = []
    for share_id in share_ids:
        share_id = int(share_id)
        detail_resp = http_json(
            "/apiweb/shareResume/detail",
            {"id": share_id, "interviewer_id": params["ding_share_id"]},
            log,
        )
        if detail_resp.get("status_code") != 200:
            log.add("warning", "Detail API failed", share_id=share_id, message=detail_resp.get("message"))
            continue
        detail = detail_resp["data"]
        user = detail.get("user") or {}
        name = value(user.get("name"))
        pdf_path = resumes_dir / f"{share_id}_{safe_filename(name)}.pdf"
        txt_path = resumes_dir / f"{share_id}_{safe_filename(name)}.txt"
        resume_url = user.get("resume_url") or user.get("img_full_url") or ""
        download_ok = False
        extract_method = "none"
        text = ""
        if resume_url:
            download_ok = download_file(resume_url, pdf_path, log)
            if download_ok:
                text, extract_method = extract_pdf_text(pdf_path, args.ocr, args.min_text_chars, log)
                txt_path.write_text(text, encoding="utf-8")
                if not args.keep_pdf:
                    pdf_path.unlink(missing_ok=True)
        else:
            log.add("warning", "No resume URL in detail response", share_id=share_id, name=name)

        score, priority, breakdown = score_candidate(user, text, config)
        summary = summarize_candidate(user, text, breakdown)
        candidate = {
            "share_id": share_id,
            "batch": batch_by_id.get(share_id, {}),
            "detail": detail,
            "user": user,
            "download_ok": download_ok,
            "extract_method": extract_method,
            "pdf_path": str(pdf_path) if download_ok and args.keep_pdf else "",
            "text_path": str(txt_path) if text else "",
            "text_excerpt": compact_text(text)[:12000],
            "score": score,
            "priority": priority,
            "score_breakdown": breakdown,
            **summary,
        }
        candidates.append(candidate)

    result = {
        "source_url": args.url,
        "parsed_params": params,
        "config_profile": config.get("profile_name", ""),
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "candidate_count": len(candidates),
        "candidates": sorted(candidates, key=lambda item: item["score"], reverse=True),
        "log": log.entries,
    }
    if args.format in {"json", "both"}:
        (out_dir / "hire66_candidates.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.format in {"xlsx", "both"}:
        write_excel(result, out_dir / "hire66_candidates.xlsx", log)
    log.save(out_dir / "run_log.txt")
    return result


def write_excel(result: dict[str, Any], path: Path, log: RunLog) -> None:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except Exception as exc:  # noqa: BLE001
        log.add("warning", "Excel export skipped because openpyxl is unavailable", error=exc)
        return

    wb = Workbook()
    ws_overview = wb.active
    ws_overview.title = "总览"
    ws_detail = wb.create_sheet("候选人明细")
    ws_scores = wb.create_sheet("评分拆解")
    ws_text = wb.create_sheet("简历文本摘录")
    ws_log = wb.create_sheet("运行日志")

    candidates = result["candidates"]
    counts = Counter(item["priority"] for item in candidates)
    overview_rows = [
        ["易招聘候选人汇总", "", "", "", ""],
        ["生成时间", result["generated_at"], "", "", ""],
        ["候选人数", len(candidates), "", "", ""],
        ["强推荐", counts.get("强推荐", 0), "", "", ""],
        ["推荐", counts.get("推荐", 0), "", "", ""],
        ["可面试", counts.get("可面试", 0), "", "", ""],
        ["暂缓", counts.get("暂缓", 0), "", "", ""],
        [],
        ["Top候选人", "评分", "优先级", "适合方向", "摘要"],
    ]
    for item in candidates[:10]:
        overview_rows.append([display_name(item), item["score"], item["priority"], item["direction"], item["summary"]])
    append_rows(ws_overview, overview_rows)

    detail_headers = [
        "share_id",
        "姓名",
        "性别",
        "年龄",
        "学历",
        "毕业院校",
        "专业",
        "最近/当前公司",
        "最近职位",
        "应聘岗位",
        "来源",
        "评分",
        "优先级",
        "适合方向",
        "综合摘要",
        "关键亮点/量化成果",
        "风险与待核实",
        "建议动作",
        "下载状态",
        "提取方式",
        "简历链接",
        "PDF路径",
        "文本路径",
    ]
    ws_detail.append(detail_headers)
    for item in candidates:
        user = item["user"]
        ws_detail.append(
            [
                item["share_id"],
                value(user.get("name")),
                sex_label(user.get("sex")),
                value(user.get("age_num")),
                value(user.get("education")),
                value(user.get("graduate")),
                value(user.get("major")),
                value(user.get("work_place")),
                value(user.get("work_position")),
                value(user.get("position_name")),
                value(user.get("channels_name")),
                item["score"],
                item["priority"],
                item["direction"],
                item["summary"],
                item["highlights"],
                item["risk"],
                item["action"],
                "成功" if item["download_ok"] else "失败/无链接",
                item["extract_method"],
                user.get("resume_url") or "",
                item["pdf_path"],
                item["text_path"],
            ]
        )

    ws_scores.append(["share_id", "姓名", "维度ID", "评分维度", "得分", "满分", "命中数", "命中依据"])
    for item in candidates:
        for dim in item["score_breakdown"]:
            ws_scores.append(
                [
                    item["share_id"],
                    value(item["user"].get("name")),
                    dim["id"],
                    dim["name"],
                    dim["points"],
                    dim["max_points"],
                    dim["hit_count"],
                    "、".join(map(str, dim.get("evidence") or [])),
                ]
            )

    ws_text.append(["share_id", "姓名", "提取方式", "简历文本/OCR摘录"])
    for item in candidates:
        ws_text.append([item["share_id"], value(item["user"].get("name")), item["extract_method"], item["text_excerpt"]])

    ws_log.append(["time", "level", "message", "extra"])
    for entry in result["log"]:
        extra = json.dumps({k: v for k, v in entry.items() if k not in {"time", "level", "message"}}, ensure_ascii=False)
        ws_log.append([entry.get("time"), entry.get("level"), entry.get("message"), extra])

    for sheet in [ws_overview, ws_detail, ws_scores, ws_text, ws_log]:
        style_sheet(sheet, get_column_letter, Alignment, Font, PatternFill)
    ws_overview.merge_cells("A1:E1")
    widths = {
        "总览": [18, 12, 12, 28, 70],
        "候选人明细": [10, 10, 8, 8, 10, 18, 16, 20, 20, 12, 12, 8, 10, 28, 55, 55, 45, 45, 12, 12, 38, 32, 32],
        "评分拆解": [10, 10, 16, 28, 10, 10, 10, 55],
        "简历文本摘录": [10, 10, 12, 120],
        "运行日志": [20, 10, 45, 90],
    }
    for sheet in wb.worksheets:
        for idx, width in enumerate(widths.get(sheet.title, []), start=1):
            sheet.column_dimensions[get_column_letter(idx)].width = width
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
    wb.save(path)
    log.add("info", "Excel exported", path=path)


def append_rows(sheet: Any, rows: list[list[Any]]) -> None:
    for row in rows:
        sheet.append(row)


def display_name(item: dict[str, Any]) -> str:
    return f"{value(item['user'].get('name'))}({item['share_id']})"


def style_sheet(sheet: Any, get_column_letter: Any, Alignment: Any, Font: Any, PatternFill: Any) -> None:
    header_fill = PatternFill("solid", fgColor="1F4E78")
    header_font = Font(color="FFFFFF", bold=True)
    for cell in sheet[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for row in sheet.iter_rows():
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    for idx in range(1, sheet.max_column + 1):
        letter = get_column_letter(idx)
        if sheet.column_dimensions[letter].width is None:
            sheet.column_dimensions[letter].width = 18


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="Hire66 shareList/notice URL")
    parser.add_argument("--out", required=True, help="Output directory")
    parser.add_argument("--config", help="Optional scoring config JSON")
    parser.add_argument("--ocr", choices=["auto", "always", "never"], default="auto")
    parser.add_argument("--format", choices=["xlsx", "json", "both"], default="both")
    parser.add_argument("--keep-pdf", dest="keep_pdf", action="store_true", default=True)
    parser.add_argument("--no-keep-pdf", dest="keep_pdf", action="store_false")
    parser.add_argument("--min-text-chars", type=int, default=300)
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    log = RunLog()
    try:
        result = build_outputs(args, log)
    except Exception as exc:  # noqa: BLE001
        log.add("error", str(exc))
        out = Path(args.out).expanduser()
        out.mkdir(parents=True, exist_ok=True)
        log.save(out / "run_log.txt")
        return 1
    out_dir = Path(args.out).expanduser().resolve()
    print(json.dumps({"out": str(out_dir), "candidate_count": result["candidate_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
