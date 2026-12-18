#!/usr/bin/env python3
"""纯矢量图件探测：PyMuPDF drawings → 空间聚类 → 题注关联 / 几何回退.

为什么需要:
    pdfimages / page.get_images 只统计位图（Raster）；TikZ / PGFPlots / matplotlib 矢量导出的
    曲线与示意图不含位图，black-box 的 bitmap_count 为 0 时会误判为“无实验图件”。本模块只输出
    可解释的结构证据（页号、题注、包围盒、曲线/斜线计数），不做语义判断。

判定流程:
    1. 过滤整页背景、通栏分隔线、页面边框等版式 path；
    2. 40pt 网格把邻近 path 并成图簇；
    3. 图簇与页面题注块（Figure / Table / Algorithm N）做水平重叠 + 垂直距离 <= 180pt 匹配，
       同一题注下的坐标轴/曲线/子图细簇先整组合并再判退化：
       - 最近题注是 Figure 且整组非退化 → 计 1 张矢量图；
       - 最近题注是 Table / Algorithm → 排除（表格线、算法框不计图）；
       - 附近无题注 → 仅当曲线 >= 2 或斜线段 >= 4、元素数 >= 5 且至少 2 条 path 时按几何回退计入；
         邻近已有题注图簇的无题注散簇（多子图分簇）会被吸收，不重复计数。
    4. 无 PyMuPDF 或打开失败 → available=False、count=0，调用方按原有逻辑运行。

CLI 自检（不需要 poppler）:
    python3 scripts/vector_figures.py paper.pdf [--debug]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

CAPTION_RE = re.compile(
    r"^\s*(Figure|Fig\.?|FIGURE|FIG\.?|Table|Tab\.?|TABLE|TAB\.?|Algorithm|ALGORITHM)"
    r"\s*[A-Z]?\.?\s*(\d+)\s*(?:[.:|\u2014\u2013]|\n|$)"
)

MAX_CAPTION_GAP = 180.0  # 曲线/坐标轴可能相距数十 pt；按最近题注整组合并后再判退化
CLUSTER_GAP = 12.0
GRID_CELL = 40.0
MERGE_RADIUS = 28.0
HORIZONTAL_PAD = 36.0
MIN_CAPTIONED_ITEMS = 3
MIN_CAPTIONED_W = 30.0
MIN_CAPTIONED_H = 20.0
MIN_GEOM_ITEMS = 5
MIN_GEOM_CURVES = 2
MIN_GEOM_DIAGS = 4
MIN_GEOM_W = 40.0
MIN_GEOM_H = 25.0
MAX_PATHS_PER_PAGE = 15000  # 单页 drawing path 超限时等步长抽样，防止巨型散点图/地图拖慢批扫


def _load_fitz():
    try:
        import pymupdf as fitz  # type: ignore
        return fitz
    except ImportError:
        pass
    try:
        import fitz  # type: ignore
        return fitz
    except ImportError:
        return None


def _xy(p: Any) -> Tuple[float, float]:
    if hasattr(p, "x"):
        return float(p.x), float(p.y)
    return float(p[0]), float(p[1])


def _caption_kind(label: str) -> str:
    low = label.lower()
    if low.startswith("fig"):
        return "figure"
    if low.startswith("tab"):
        return "table"
    return "algorithm"


def caption_blocks(page: Any, fitz: Any) -> List[Dict[str, Any]]:
    """返回页面顶部起始的图表题注块（Figure/Table/Algorithm + 数字 + 分隔符）."""
    out: List[Dict[str, Any]] = []
    try:
        blocks = page.get_text("blocks") or []
    except Exception:
        return out
    for b in blocks:
        if len(b) < 7 or b[6] != 0:
            continue
        txt = (b[4] or "").strip()
        m = CAPTION_RE.match(txt[:200])
        if not m:
            continue
        kind = _caption_kind(m.group(1))
        crect = fitz.Rect(b[:4])
        out.append({
            "rect": crect,
            "kind": kind,
            "label": f"{'Figure' if kind == 'figure' else ('Table' if kind == 'table' else 'Algorithm')} {m.group(2)}",
            "id": (kind, m.group(2), round(crect.x0), round(crect.y0)),
        })
    return out


def _path_features(d: Dict[str, Any], page_rect: Any, fitz: Any) -> Optional[Dict[str, Any]]:
    """单个 drawing path 的几何特征；整页背景 / 通栏线 / 退化路径返回 None."""
    r = d.get("rect")
    if r is None:
        return None
    r = fitz.Rect(r)
    if r.width < 1.0 and r.height < 1.0:
        return None
    if r.width >= page_rect.width * 0.93 and r.height >= page_rect.height * 0.85:
        return None  # 整页背景 / 水印底图
    items = d.get("items") or []
    if not items:
        return None
    n_curve = n_diag = n_lh = n_lv = n_rect = 0
    for it in items:
        op = it[0]
        if op == "c":
            n_curve += 1
        elif op in ("re", "qu"):
            n_rect += 1
        elif op == "l":
            x1, y1 = _xy(it[1])
            x2, y2 = _xy(it[2])
            dx, dy = abs(x2 - x1), abs(y2 - y1)
            if dx > 1.5 and dy > 1.5:
                n_diag += 1
            elif dx >= 3 and dy <= 1.2:
                n_lh += 1
            elif dy >= 3 and dx <= 1.2:
                n_lv += 1
    return {"r": r, "items": len(items), "c": n_curve, "diag": n_diag,
            "lh": n_lh, "lv": n_lv, "re": n_rect}


def _cluster_indices(objs: List[Dict[str, Any]]) -> List[List[int]]:
    """40pt 网格并查集：共享网格的 drawing 进入同一图簇（线性于 path 数 * 覆盖格数）."""
    n = len(objs)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    grid: Dict[Tuple[int, int], List[int]] = {}
    for i, o in enumerate(objs):
        r = o["r"]
        x0 = int((r.x0 - CLUSTER_GAP) // GRID_CELL)
        x1 = int((r.x1 + CLUSTER_GAP) // GRID_CELL)
        y0 = int((r.y0 - CLUSTER_GAP) // GRID_CELL)
        y1 = int((r.y1 + CLUSTER_GAP) // GRID_CELL)
        for gx in range(x0, x1 + 1):
            for gy in range(y0, y1 + 1):
                grid.setdefault((gx, gy), []).append(i)
    for ids in grid.values():
        if len(ids) > 1:
            first = ids[0]
            for j in ids[1:]:
                union(first, j)
    groups: Dict[int, List[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


def _analyse_page(page: Any, fitz: Any, debug: bool = False) -> List[Dict[str, Any]]:
    pr = page.rect
    try:
        paths = page.get_cdrawings()
    except Exception:
        try:
            paths = page.get_drawings()
        except Exception:
            return []
    raw_path_count = len(paths)
    if raw_path_count > MAX_PATHS_PER_PAGE:
        step = max(2, (raw_path_count + MAX_PATHS_PER_PAGE - 1) // MAX_PATHS_PER_PAGE)
        paths = paths[::step]
        if debug:
            print(f"  page {page.number + 1}: downsampled paths {raw_path_count} -> {len(paths)} (step={step})")
    objs = [f for f in (_path_features(d, pr, fitz) for d in paths) if f]
    if not objs:
        return []
    caps = caption_blocks(page, fitz)
    # 先把每个细簇归到最近的题注（整组再判退化）；无题注簇走几何回退
    captioned: Dict[Any, Dict[str, Any]] = {}
    caps_by_id: Dict[Any, Dict[str, Any]] = {}
    geom_items: List[Dict[str, Any]] = []
    for ids in _cluster_indices(objs):
        members = [objs[i] for i in ids]
        bbox = fitz.Rect(members[0]["r"])
        for o in members[1:]:
            bbox |= o["r"]
        feat = {k: sum(o[k] for o in members) for k in ("items", "c", "diag", "lh", "lv", "re")}
        best = None
        for cap in caps:
            crect = cap["rect"]
            x_overlap = min(bbox.x1, crect.x1) - max(bbox.x0, crect.x0)
            if x_overlap <= 0:
                cx = (crect.x0 + crect.x1) / 2.0
                if not (bbox.x0 - HORIZONTAL_PAD <= cx <= bbox.x1 + HORIZONTAL_PAD):
                    continue
            gap_y = max(0.0, crect.y0 - bbox.y1, bbox.y0 - crect.y1)
            if gap_y > MAX_CAPTION_GAP:
                continue
            if best is None or gap_y < best[0]:
                best = (gap_y, cap)
        if best is not None:
            gap_y, cap = best
            key = cap["id"]
            caps_by_id[key] = cap
            grp = captioned.setdefault(key, {
                "bbox": fitz.Rect(bbox), "feat": {k: 0 for k in ("items", "c", "diag", "lh", "lv", "re")},
                "paths": 0, "caption": "", "caption_id": key, "tag": "caption", "kind": cap["kind"],
                "gap": gap_y,
            })
            grp["bbox"] |= bbox
            grp["paths"] += len(ids)
            for k in grp["feat"]:
                grp["feat"][k] += feat[k]
            continue
        rich = ((feat["c"] >= MIN_GEOM_CURVES or feat["diag"] >= MIN_GEOM_DIAGS)
                and len(ids) >= 2  # 单 path 的圆角框/装饰图形不计为无题注图件
                and feat["items"] >= MIN_GEOM_ITEMS
                and bbox.width >= MIN_GEOM_W and bbox.height >= MIN_GEOM_H
                and bbox.y0 > pr.height * 0.05 and bbox.y1 < pr.height * 0.95)
        if rich:
            geom_items.append({"bbox": bbox, "feat": feat, "paths": len(ids),
                               "caption": "", "caption_id": None, "tag": "geometry"})
        elif debug:
            print(f"    skip uncaptioned cluster box={tuple(round(v, 1) for v in bbox)} {feat}")

    accepted: List[Dict[str, Any]] = []
    for key, grp in captioned.items():
        cap = caps_by_id[key]
        grp["caption"] = cap["label"]
        ok = (cap["kind"] == "figure"
              and grp["feat"]["items"] >= MIN_CAPTIONED_ITEMS
              and grp["bbox"].width >= MIN_CAPTIONED_W and grp["bbox"].height >= MIN_CAPTIONED_H)
        if ok:
            accepted.append({k: grp[k] for k in ("bbox", "feat", "paths", "caption", "caption_id", "tag")})
            if debug:
                print(f"    accept caption {cap['label']} box={tuple(round(v, 1) for v in grp['bbox'])} "
                      f"paths={grp['paths']} {grp['feat']}")
        elif debug:
            print(f"    skip {cap['label']} group box={tuple(round(v, 1) for v in grp['bbox'])} {grp['feat']}")

    # 无题注散簇若紧邻已有题注图簇（多子图分簇）则吸收，不重复计数
    uniq: Dict[Any, Dict[str, Any]] = {x["caption_id"]: x for x in accepted}
    for item in geom_items:
        b = item["bbox"]
        exp = fitz.Rect(b.x0 - MERGE_RADIUS, b.y0 - MERGE_RADIUS, b.x1 + MERGE_RADIUS, b.y1 + MERGE_RADIUS)
        if any(exp.intersects(c["bbox"]) for c in accepted):
            if debug:
                print(f"    absorb geometry cluster box={tuple(round(v, 1) for v in b)}")
            continue
        uniq[("geom", round(b.x0), round(b.y0), round(b.x1), round(b.y1))] = item
        if debug:
            print(f"    accept geometry box={tuple(round(v, 1) for v in b)} {item['feat']}")
    out = list(uniq.values())
    if debug:
        print(f"  page {page.number + 1}: paths={len(paths)} clusters={len(accepted)} captions={[c['label'] for c in caps]} figures={len(out)}")
    return out


def detect_vector_figures(pdf_path: str, debug: bool = False) -> Dict[str, Any]:
    """统计 PDF 中的纯矢量图件。永远返回 dict，不向外抛异常.

    返回:
        {"count": int, "pages": [{"page": 1-based, "count": int, "captions": [...],
                                  "boxes": [[x0, y0, x1, y1], ...]}],
         "available": bool, "skipped": str}
    """
    fitz = _load_fitz()
    if fitz is None:
        return {"count": 0, "pages": [], "available": False, "skipped": "pymupdf_not_installed"}
    try:
        doc = fitz.open(pdf_path)
    except Exception as exc:  # noqa: BLE001
        return {"count": 0, "pages": [], "available": False, "skipped": f"open_failed:{str(exc)[:160]}"}
    try:
        pages_out: List[Dict[str, Any]] = []
        total = 0
        for page in doc:
            try:
                figs = _analyse_page(page, fitz, debug=debug)
            except Exception as exc:  # noqa: BLE001
                if debug:
                    print(f"  page {page.number + 1}: skipped ({exc})")
                continue
            if figs:
                total += len(figs)
                pages_out.append({
                    "page": page.number + 1,
                    "count": len(figs),
                    "captions": [f["caption"] for f in figs if f["caption"]],
                    "boxes": [[round(v, 1) for v in f["bbox"]] for f in figs],
                })
        return {"count": total, "pages": pages_out, "available": True, "skipped": ""}
    finally:
        try:
            doc.close()
        except Exception:
            pass


def main() -> int:
    ap = argparse.ArgumentParser(description="Detect purely vector figures in a PDF (PyMuPDF drawings + captions)")
    ap.add_argument("pdf", nargs="+")
    ap.add_argument("--debug", action="store_true")
    args = ap.parse_args()
    for p in args.pdf:
        print(f"== {p}")
        print(json.dumps(detect_vector_figures(p, debug=args.debug), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
