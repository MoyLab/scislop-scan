#!/usr/bin/env python3
"""SciSlop Scan 统一分析与百分制打分脚本（结合 slop-probe.py 与 citation-audit.py 生成完整审计报告）.

用法:
    python3 scan.py <pdf_or_dir> [<pdf2> ...] [options]

选项:
    --paper-type {auto,empirical,theory,survey}  论文类型 (默认 auto; theory/survey 豁免实证图件扣分)
    --max-refs N                                 每篇核验参考文献条数上限 (默认 25)
    --all-refs                                   核验全部参考文献
    --no-cite                                    离线模式：跳过联网参考文献核验（按其余 80 分线性折算）
    --workers N                                  引用核验并发线程数 (默认 2)
    --out PATH                                   将 Markdown 报告同时写入指定文件
    --json                                       输出结构化 JSON（而非 Markdown 报告）
"""
import argparse
import importlib.util
import json
import os
import sys
from datetime import datetime


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def _load_module(name, filename):
    path = os.path.join(SCRIPT_DIR, filename)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def discover_pdfs(targets):
    """递归收集单篇 PDF 与目录中的所有 PDF，保持去重与确定性排序."""
    seen = set()
    pdfs = []
    for t in targets:
        if os.path.isdir(t):
            found = []
            for root, _, files in os.walk(t):
                for fn in files:
                    if fn.lower().endswith(".pdf"):
                        found.append(os.path.join(root, fn))
            for p in sorted(found):
                ap = os.path.abspath(p)
                if ap not in seen:
                    seen.add(ap)
                    pdfs.append(p)
        elif os.path.isfile(t):
            if t.lower().endswith(".pdf"):
                ap = os.path.abspath(t)
                if ap not in seen:
                    seen.add(ap)
                    pdfs.append(t)
            else:
                print(f"[WARN] 跳过非 PDF 文件: {t}", file=sys.stderr)
        else:
            print(f"[WARN] 路径不存在，跳过: {t}", file=sys.stderr)
    return pdfs


def grade_from_score(score):
    if score >= 90:
        return "A"
    if score >= 75:
        return "B"
    if score >= 60:
        return "C"
    if score >= 40:
        return "D"
    return "F"


def extract_paper_title(path, probe_res):
    """提取论文可读标题：优先有效的 PDF Title 元数据，否则读取第 1 页顶部最大字号行."""
    info = probe_res.get("pdfinfo") or {}
    meta_title = (info.get("Title") or "").strip()
    if (
        len(meta_title) >= 8
        and not any(k in meta_title.lower() for k in ("anonymous", "untitled", "microsoft word", ".tex", ".pdf", ".dvi"))
    ):
        return meta_title[:105]
    try:
        import fitz
        doc = fitz.open(path)
        if len(doc) == 0:
            doc.close()
            return ""
        page0 = doc[0]
        top_limit = page0.rect.height * 0.35
        cands = []
        for b in page0.get_text("dict").get("blocks", []):
            for ln in b.get("lines", []):
                bbox = ln.get("bbox", (0, 0, 0, 0))
                if bbox[1] > top_limit:
                    continue
                spans = [sp for sp in ln.get("spans", []) if (sp.get("text") or "").strip()]
                if not spans:
                    continue
                spans.sort(key=lambda sp: sp.get("bbox", (0, 0, 0, 0))[0])
                parts = [spans[0].get("text") or ""]
                for idx in range(1, len(spans)):
                    prev_sp, cur_sp = spans[idx - 1], spans[idx]
                    gap = cur_sp.get("bbox", (0, 0, 0, 0))[0] - prev_sp.get("bbox", (0, 0, 0, 0))[2]
                    sz_ref = max(prev_sp.get("size", 10.0), cur_sp.get("size", 10.0), 6.0)
                    cur_t = cur_sp.get("text") or ""
                    if gap > sz_ref * 0.15 and not parts[-1].endswith(" ") and not cur_t.startswith(" "):
                        parts.append(" ")
                    parts.append(cur_t)
                txt = " ".join("".join(parts).split())
                if len(txt) < 4 or txt.isdigit():
                    continue
                if any(txt.lower().startswith(x) for x in ("anonymous", "abstract", "under review", "preprint", "arxiv:")):
                    continue
                max_sz = max(sp.get("size", 0) for sp in spans)
                if max_sz >= 11.5:
                    cands.append((round(max_sz, 1), bbox[1], txt))
        doc.close()
        if cands:
            peak_sz = max(c[0] for c in cands)
            title_lines = [c for c in sorted(cands, key=lambda x: x[1]) if c[0] >= peak_sz - 1.5]
            joined = " ".join(c[2] for c in title_lines[:3])
            joined = joined.replace("- ", "-")
            if len(joined) >= 8:
                return joined[:105]
    except Exception:
        pass
    return ""


MIN_SCORABLE_WORDS = 300


def score_paper(probe_res, cite_res=None, paper_type="auto"):
    """按 references/scoring-rubric.md 对单篇论文做前置安全门禁 + 五维百分制打分，返回完整评分结构."""
    tm = probe_res.get("text_metrics") or {}
    ss = tm.get("scislop_struct") or {}
    st = tm.get("stat_consistency") or {}
    tp = tm.get("tortured_phrases") or {}
    pi = probe_res.get("prompt_injection") or {}
    flags = probe_res.get("quick_flags") or []
    info = probe_res.get("pdfinfo") or {}
    errs = probe_res.get("errors") or []
    has_parse_err = bool(errs)

    figs = tm.get("distinct_figures", 0) or 0
    bitmaps = probe_res.get("bitmap_count", 0) or 0
    # 纯矢量图（TikZ / PGFPlots / matplotlib PDF）不计入 bitmap_count，但与位图同为图件资产
    vector_figs = probe_res.get("vector_figure_count", 0) or 0
    eff_figs = max(figs, vector_figs)
    pm = tm.get("plus_minus_count", 0) or 0
    seeds = tm.get("seeds_mentions", 0) or 0
    qual = tm.get("qualitative_mentions", 0) or 0
    refs_est = tm.get("ref_count_est", 0) or 0
    words = tm.get("word_count", 0) or 0
    is_short_text = (not has_parse_err) and (words < MIN_SCORABLE_WORDS)

    red_flags = []
    action_items = []
    dims = []

    # --- 1. 实验与图件完备度 (20 分) ---
    is_non_empirical = paper_type in ("theory", "survey")
    d1_max = 20
    abs_nums = tm.get("abstract_num_count", 0) or 0
    if has_parse_err:
        d1 = None
        d1_max_eff = 0
        d1_ev = f"PDF 解析失败，跳过本维评分: {'; '.join(errs)}"
        d1_status = "N/A"
    elif is_short_text and figs == 0 and bitmaps == 0 and vector_figs == 0:
        d1 = None
        d1_max_eff = 0
        d1_ev = f"正文字数不足 {MIN_SCORABLE_WORDS} 词({words}词)且无图件，样本不足以评估实证资产"
        d1_status = "N/A"
    elif is_non_empirical:
        d1 = 20 if (eff_figs >= 1 or words >= 1500) else 18
        d1_max_eff = d1_max
        d1_ev = f"已按 {paper_type} 类型豁免位图与实验曲线扣分"
        d1_status = "PASS"
    else:
        d1 = 20
        d1_max_eff = d1_max
        reasons1 = []
        if bitmaps == 0 and vector_figs == 0 and ("zero_bitmaps_and_few_figures" in flags or figs > 0 or seeds > 0):
            d1 -= 10
            reasons1.append("位图数为 0（如属纯 TikZ/PGFPlots 矢量图或纯理论文章可核实豁免）")
            action_items.append(
                "[实验与图件] 正文存在实证迹象但位图计数为 0：请渲染关键图表页确认是否为真实实验曲线/示意图。"
            )
        if eff_figs <= 2 and qual == 0 and ("few_figures" in flags or words >= 2500):
            d1 -= 6
            reasons1.append(f"图表较少(figs={eff_figs})且无定性/曲线关键词(qual={qual})")
            action_items.append(
                f"[实验与图件] 仅检测到 {eff_figs} 张独立图且缺乏曲线/可视化术语：核查是否缺少训练动态与对比图。"
            )
        elif eff_figs <= 2:
            d1 -= 2
            reasons1.append(f"图表数量偏少(figs={eff_figs})")
        if abs_nums >= 3 and eff_figs <= 1 and bitmaps == 0 and vector_figs == 0:
            reasons1.append("摘要包含量化实验数字但正文缺实验图件/章节")
            action_items.append(
                "[实验完整性] 摘要报告了多项实验数字，但正文仅检测到 <=1 张图且零位图：核实是否遗漏或删去了实验章节。"
            )
        if "seeds_claim_vs_zero_variance" in flags or (seeds > 0 and pm == 0):
            d1 -= 5
            reasons1.append(f"提及多轮/随机种子(seeds={seeds})但全文 ±=0")
            action_items.append(
                f"[实验与图件] 提及多次/随机种子运行(seeds={seeds})却未报告 ± 方差或标准差：向作者索要多种子原始日志。"
            )
        d1 = max(0, d1)
        if d1 <= 6 and bitmaps == 0 and vector_figs == 0 and (seeds > 0 and pm == 0):
            red_flags.append("MISSING_EMPIRICAL_ASSETS: 实证声明下同时存在零位图与零方差声明矛盾")
        if vector_figs > 0:
            reasons1.append(f"已识别 {vector_figs} 张纯矢量图（bitmaps={bitmaps}），按图件资产计")
        d1_ev = "；".join(reasons1) if reasons1 else "图件、位图及误差报告齐全"
        d1_status = "PASS" if d1 >= 16 else ("WATCH" if d1 >= 10 else "ALERT")

    dims.append({
        "key": "empirical_assets",
        "name": "实验与图件完备度",
        "score": d1,
        "max_score": d1_max_eff,
        "metrics": f"figs={eff_figs}, bitmaps={bitmaps}, vector_figs={vector_figs}, qual={qual}, ±={pm}, seeds={seeds}",
        "evidence": d1_ev,
        "status": d1_status,
    })

    # --- 2. 统计与数值自洽性 (20 分) ---
    d2_max = 20
    checked = st.get("checked", 0) or 0
    consistent = st.get("consistent", 0) or 0
    inconsistent = st.get("inconsistent", 0) or 0
    abs_nums = tm.get("abstract_num_count", 0) or 0
    if has_parse_err:
        d2 = None
        d2_max_eff = 0
        d2_ev = f"PDF 解析失败，跳过本维评分: {'; '.join(errs)}"
        d2_status = "N/A"
    elif is_short_text and checked == 0 and inconsistent == 0:
        d2 = None
        d2_max_eff = 0
        d2_ev = f"正文字数不足 {MIN_SCORABLE_WORDS} 词({words}词)且未提取到统计表达，不参与评分"
        d2_status = "N/A"
    elif inconsistent >= 1:
        d2 = 8 if inconsistent == 1 else 2
        d2_max_eff = d2_max
        inc_samples = "; ".join(str(x) for x in (st.get("inconsistencies") or [])[:2])
        d2_ev = f"检测到 {inconsistent}/{checked} 处检验统计量或均值粒度数学矛盾: {inc_samples}"
        d2_status = "ALERT"
        red_flags.append(f"STAT_INCONSISTENCY: 检出 {inconsistent} 处统计学/GRIM 数学矛盾")
        action_items.append(
            f"[统计自洽] 回原文复算不一致统计式（{inc_samples[:120]}），核实是否为四舍五入、单双尾差异或数据编造。"
        )
    elif checked > 0:
        d2 = 20
        d2_max_eff = d2_max
        d2_ev = f"{consistent}/{checked} 处检验统计量与自由度/p值/效应量复算自洽（强正向反证）"
        d2_status = "PASS"
    else:
        d2 = 17
        d2_max_eff = d2_max
        notes2 = ["未提取到标准 t/F/chi2/r 检验表达(stat=0/0，如纯均值±标准差表格属正常覆盖盲区)"]
        if "seeds_claim_vs_zero_variance" in flags or (not is_non_empirical and seeds > 0 and pm == 0):
            d2 -= 6
            notes2.append(f"声称多次/随机种子运行(seeds={seeds})却全篇零 ± 不确定度报告")
        elif abs_nums >= 8 and pm == 0:
            d2 -= 3
            notes2.append(f"摘要数字密集({abs_nums}处)而正文缺乏 ± 不确定度")
        d2 = max(0, d2)
        d2_ev = "；".join(notes2)
        d2_status = "PASS" if d2 >= 16 else ("WATCH" if d2 >= 10 else "ALERT")

    dims.append({
        "key": "stat_consistency",
        "name": "统计与数值自洽性",
        "score": d2,
        "max_score": d2_max_eff,
        "metrics": f"stat={consistent}/{checked}, incon={inconsistent}, abs_nums={abs_nums}",
        "evidence": d2_ev,
        "status": d2_status,
    })

    # --- 3. 文献真实性与规范性 (20 分; 离线跳过或内容不足时标记 N/A) ---
    d3_max = 20
    cite_enabled = cite_res is not None
    try:
        page_cnt = int(info.get("Pages", 0) or 0)
    except Exception:
        page_cnt = 0
    if has_parse_err:
        d3 = None
        d3_max_eff = 0
        d3_metrics = f"refs=-, PDF解析失败"
        d3_ev = f"PDF 解析失败，跳过本维评分: {'; '.join(errs)}"
        d3_status = "N/A"
    elif cite_enabled:
        cc = cite_res.get("counts") or {}
        audited = cite_res.get("audited_count", 0) or 0
        parsed_cnt = max(cite_res.get("total_refs_parsed", 0) or 0, refs_est)
        if is_short_text and parsed_cnt == 0 and audited == 0:
            d3 = None
            d3_max_eff = 0
            d3_metrics = "refs=0, audited=0"
            d3_ev = f"正文字数不足 {MIN_SCORABLE_WORDS} 词({words}词)且未解析到参考文献，不参与评分"
            d3_status = "N/A"
        else:
            ver = cc.get("VERIFIED", 0)
            ym = cc.get("YEAR_MISMATCH", 0)
            lc = cc.get("LOW_CONFIDENCE", 0)
            unv = cc.get("UNVERIFIED", 0)
            ret = cc.get("RETRACTED", 0)
            non_p = cc.get("NON_PAPER_REF", 0)
            lf = cc.get("LOOKUP_FAILED", 0)
            eff_audited = max(1, audited - non_p - lf)

            d3 = 20
            d3_max_eff = d3_max
            reasons3 = []
            if ret >= 1:
                d3 -= 15
                reasons3.append(f"包含 {ret} 篇 OpenAlex 标记已撤稿文献")
                red_flags.append(f"RETRACTED_CITATION: 参考文献含 {ret} 篇撤稿论文")
                ret_ids = [f"#{r['idx']}" for r in cite_res.get("results", []) if r.get("status") == "RETRACTED"]
                action_items.append(f"[文献核验] 立即要求作者核查并移除/替换已撤稿文献 {', '.join(ret_ids)}。")
            if unv >= 1:
                pen_unv = min(12, unv * 3) if eff_audited <= 12 else min(12, unv * 2)
                d3 -= pen_unv
                unv_ids = [f"#{r['idx']}" for r in cite_res.get("results", []) if r.get("status") == "UNVERIFIED"][:5]
                reasons3.append(f"{unv}/{eff_audited} 篇学术文献未能高置信匹配公开库({', '.join(unv_ids)})")
                action_items.append(
                    f"[文献核验] 核对未验证条目 {', '.join(unv_ids)}：确认是刚发表论文/专著拼写问题，还是虚构文献。"
                )
            if lf >= 1:
                # 限流/超时/5xx 只说明没查成，不算「查无此文」，因此不扣分只提示重跑
                reasons3.append(f"{lf} 条因网络/限流未完成核验(未计入未验证)")
                if lf * 2 >= max(1, audited):
                    action_items.append(
                        f"[文献核验] {lf}/{audited} 条核验因限流或网络失败：降低 --workers 或提高超时后重跑，"
                        f"必要时先用 --no-cite 出离线报告。"
                    )
            if ym >= 1:
                d3 -= min(4, ym * 2)
                ym_ids = [f"#{r['idx']}" for r in cite_res.get("results", []) if r.get("status") == "YEAR_MISMATCH"][:4]
                reasons3.append(f"{ym} 条存在>=2年年份偏差({', '.join(ym_ids)})")
            if lc >= 1:
                d3 -= min(3, lc)
                reasons3.append(f"{lc} 条标题仅中等相似度匹配")
            if parsed_cnt < 12 and page_cnt >= 4:
                d3 -= 8
                reasons3.append(f"参考文献总量极低(refs={parsed_cnt}<12)")
                action_items.append(f"[文献核验] 全文仅解析出 {parsed_cnt} 条参考文献（远低于常规学术论文 20–80 条）：核查文献综述完备度。")
            elif parsed_cnt < 15:
                d3 -= 5
                reasons3.append(f"引用总数偏低(refs={parsed_cnt})")
            elif parsed_cnt < 20:
                d3 -= 2
                reasons3.append(f"引用数偏少(refs={parsed_cnt})")

            cp = cite_res.get("citation_profile") or {}
            pre_cnt = cp.get("preprint_count", 0) or 0
            acad_cnt = cp.get("total_academic", 0) or 0
            pre_self_cnt = cp.get("preprint_self_cite_count", 0) or 0
            if cp.get("preprint_self_cite_risk"):
                d3 -= 2
                cp_reason = cp.get("risk_reason") or "未同行评审预印本或自引占比过高"
                reasons3.append(f"预印本自引/密集预印本背书风险({cp_reason})")
                action_items.append(
                    f"[预印本自引核查] {cp_reason}：请复核核心理论/实验方法是否过度依赖未经同行评审的自引或同作者簇预印本。"
                )

            d3 = max(0, d3)
            cp_extra = f", preprint={pre_cnt}/{acad_cnt}" if acad_cnt > 0 else ""
            if pre_self_cnt > 0:
                cp_extra += f", self_preprint={pre_self_cnt}"
            d3_metrics = f"refs={parsed_cnt}, audited={audited}, VER={ver}, YM={ym}, UNV={unv}, RET={ret}, NON={non_p}, LF={lf}{cp_extra}"
            d3_ev = "；".join(reasons3) if reasons3 else f"抽检 {audited} 条全部核验通过且引文量充足"
            d3_status = "PASS" if d3 >= 16 else ("WATCH" if d3 >= 10 else "ALERT")
            if lf >= 1 and lf * 2 >= max(1, audited) and d3_status == "PASS":
                d3_status = "WATCH"
    else:
        d3 = None
        d3_max_eff = 0
        d3_metrics = f"refs~{refs_est}, 未联网审计(--no-cite)"
        d3_ev = "离线模式跳过联网文献核验，本维标记 N/A 并按其余可评维度线性折算"
        d3_status = "N/A"

    dims.append({
        "key": "citation_integrity",
        "name": "文献真实性与规范性",
        "score": d3,
        "max_score": d3_max_eff,
        "metrics": d3_metrics,
        "evidence": d3_ev,
        "status": d3_status,
    })

    nd_raw = tm.get("narrative_ndld") or {}
    nd_out = nd_raw if (isinstance(nd_raw, dict) and nd_raw and not nd_raw.get("skipped") and not has_parse_err) else None

    mf_raw = probe_res.get("math_fingerprint") or {}
    mf_out = None
    if isinstance(mf_raw, dict) and mf_raw and not has_parse_err:
        try:
            mf_mod = _load_module("math_fingerprint", os.path.join("modules", "math_fingerprint.py"))
            nd_tier_val = (nd_out or {}).get("risk_tier", "")
            mf_out = mf_mod.evaluate_math_signals(mf_raw, ndld_tier=nd_tier_val)
        except Exception:
            mf_out = mf_raw
    math_double_resonance = bool(
        isinstance(mf_out, dict)
        and (mf_out.get("double_resonance") or (
            mf_out.get("risk_tier") in ("WATCH", "HIGH_HINT")
            and (nd_out or {}).get("risk_tier") in ("REVIEW", "HIGH")
        ))
    )

    # --- 4. 结构连贯与非冗余性 (15 分) ---
    d4_max = 15
    redund = ss.get("macro_redundancy")
    endo = ss.get("endophoric_ref_per_1k")
    orphan = ss.get("orphan_section_ratio")
    cite_iso = ss.get("citation_isolation_ratio")
    struct_missing = redund is None and endo is None and orphan is None and cite_iso is None
    if has_parse_err:
        d4 = None
        d4_max_eff = 0
        d4_ev = f"PDF 解析失败，跳过本维评分: {'; '.join(errs)}"
        d4_status = "N/A"
    elif is_short_text or struct_missing:
        d4 = None
        d4_max_eff = 0
        d4_ev = f"正文字数不足 {MIN_SCORABLE_WORDS} 词或章节结构信号全为空，不参与评分"
        d4_status = "N/A"
    else:
        d4 = 15
        d4_max_eff = d4_max
        reasons4 = []
        if isinstance(redund, (int, float)):
            if redund >= 0.45:
                d4 -= 7
                reasons4.append(f"跨节 4-gram 复读极高(redund={redund:.2f})")
                action_items.append(f"[结构冗余] 跨节复读率高达 {redund:.2f}：核查后文是否在反复换词复述摘要与引言结论。")
            elif redund >= 0.35:
                d4 -= 4
                reasons4.append(f"跨节 4-gram 复读偏高(redund={redund:.2f}>=0.35)")
                action_items.append(f"[结构冗余] 跨节复读率 {redund:.2f}：检查是否存在非定理重述的模板化重复段落。")
            elif redund >= 0.28:
                d4 -= 1
                reasons4.append(f"跨节复读率轻度偏高(redund={redund:.2f})")
        if isinstance(endo, (int, float)) and endo < 1.5 and words >= 2000:
            d4 -= 3
            reasons4.append(f"内指互引稀疏(endo={endo:.2f}/1k<1.5)")
        if isinstance(orphan, (int, float)) and orphan > 0.60:
            d4 -= 2
            reasons4.append(f"孤岛小节偏多(orphan={orphan:.2f})")
        if isinstance(cite_iso, (int, float)) and cite_iso > 0.72:
            d4 -= 2
            reasons4.append(f"孤立/块状堆砌引用占比高(cite_iso={cite_iso:.2f})")
        if math_double_resonance:
            mf_tier = (mf_out or {}).get("risk_tier", "")
            mf_pen = 5 if mf_tier == "HIGH_HINT" else 3
            mf_sigs_str = ", ".join((mf_out or {}).get("signals") or [])
            d4 -= mf_pen
            reasons4.append(f"叙事与公式结构双共振异常(NDLD+Math:{mf_tier}, -{mf_pen}分)")
            action_items.append(
                f"[公式深度核查] 叙事分布与形式化特征双重异常（`{mf_sigs_str}`）：运行 `scripts/modules/method_grounding/cli.py extract` + `method-grounding-auditor` 核查定理前提与实验基底一致性。"
            )

        d4 = max(0, d4)
        d4_ev = "；".join(reasons4) if reasons4 else "章节衔接与内指互引正常，未见明显空转复读"
        d4_status = "PASS" if d4 >= 12 else ("WATCH" if d4 >= 8 else "ALERT")

    dims.append({
        "key": "structural_coherence",
        "name": "结构连贯与非冗余性",
        "score": d4,
        "max_score": d4_max_eff,
        "metrics": f"redund={redund if redund is not None else '-'}, endo={endo if endo is not None else '-'}/1k, orphan={orphan if orphan is not None else '-'}, cite_iso={cite_iso if cite_iso is not None else '-'}",
        "evidence": d4_ev,
        "status": d4_status,
    })

    # --- 5. 语言自然度与原创措辞 (25 分) ---
    d5_max = 25
    tp_cnt = tp.get("count", 0) or 0
    stop = tm.get("stopword_ratio")
    long_w = tm.get("long_word_ratio")
    p1 = tm.get("first_person_per_1k")
    ps = tm.get("prose_slop") or {}
    ps_sigs = ps.get("signals") or []
    prose_slop_warning = False
    prose_warning_label = ""
    nd_active = False
    nd_tier = None
    nd_prob = None
    lang_signals_missing = tp_cnt == 0 and stop is None and long_w is None and not ps_sigs

    if has_parse_err:
        d5 = None
        d5_max_eff = 0
        d5_ev = f"PDF 解析失败，跳过本维评分: {'; '.join(errs)}"
        d5_status = "N/A"
    elif (is_short_text and tp_cnt == 0) or lang_signals_missing:
        d5 = None
        d5_max_eff = 0
        d5_ev = f"正文字数不足 {MIN_SCORABLE_WORDS} 词({words}词)或文本统计信号缺失，不参与语言自然度评分"
        d5_status = "N/A"
    else:
        d5 = 25
        d5_max_eff = d5_max
        reasons5 = []
        if tp_cnt >= 3:
            d5 -= 22
            hits_str = ", ".join(f"{h.get('phrase')}({h.get('count')})" for h in (tp.get("hits") or [])[:4])
            reasons5.append(f"命中 {tp_cnt} 类 PPS 机器改写短语: {hits_str}")
            red_flags.append(f"TORTURED_PHRASES: 命中 {tp_cnt} 种 paper-mill 机器改写短语 ({hits_str})")
            action_items.append(f"[措辞与改写] 正文出现异常同义词替换（{hits_str}）：询问作者是否使用了洗稿/机器同义替换工具。")
        elif tp_cnt >= 1:
            d5 -= 15
            hits_str = ", ".join(f"{h.get('phrase')}({h.get('count')})" for h in (tp.get("hits") or [])[:3])
            reasons5.append(f"命中 {tp_cnt} 类 PPS 机器改写短语: {hits_str}")
            red_flags.append(f"TORTURED_PHRASES: 命中机器改写短语 ({hits_str})")
            action_items.append(f"[措辞与改写] 核查正文出现的机器改写短语：{hits_str}。")

        if "low_stopword_and_low_first_person" in flags:
            d5 -= 6
            reasons5.append(f"停用词占比过低且第一人称缺失(stop={stop:.3f}, p1={p1}/1k，高度压缩写作风格)")
        elif isinstance(stop, (int, float)) and stop < 0.27 and words >= 1000:
            d5 -= 3
            reasons5.append(f"英文功能词占比偏低(stop={stop:.3f}<0.27，呈高度压缩风格)")
        if isinstance(long_w, (int, float)) and long_w > 0.25:
            d5 -= 3
            reasons5.append(f"长词占比偏高(long10={long_w:.3f})")

        # 现代 LLM 学术润色腔（Prose Slop）与 NDLD v0.3 协同计分（去除分号/冒号噪声，合并上限 15 分）
        ps_pen = 0
        ps_notes = []
        if "ai_buzzwords_high" in ps_sigs:
            ps_pen += 5
            ex_str = ", ".join(ps.get("ai_buzzwords_examples") or [])
            ps_notes.append(f"LLM润色热词偏高({ps.get('ai_buzzwords_per_1k')}/1k: {ex_str})")
        if "participle_tail_high" in ps_sigs:
            ps_pen += 4
            pt_ex = ", ".join(ps.get("participle_tail_examples") or [])
            ps_notes.append(f"逗号分词结果尾偏高({ps.get('participle_tail_per_1k')}/1k: {pt_ex})")
        if "neg_parallelism_high" in ps_sigs:
            ps_pen += 3
            ps_notes.append(f"否定对偶模板偏高({ps.get('neg_parallelism_per_1k')}/1k)")
        if "hyphen_stacking_high" in ps_sigs:
            ps_pen += 4
            ps_notes.append(f"连字符前置定语堆叠({ps.get('hyphen_compound_per_1k')}/1k)")

        nd = tm.get("narrative_ndld") or {}
        nd_active = isinstance(nd, dict) and bool(nd) and not nd.get("skipped")
        nd_tier = nd.get("risk_tier", "LOW") if nd_active else None
        nd_prob = float(nd.get("risk_prob", 0.0) or 0.0) if nd_active else None

        nd_pen = 0
        if nd_active:
            if nd_tier == "HIGH":
                nd_pen = round(10 + 5 * min(1.0, max(0.0, (nd_prob - 0.80) / 0.20)))
            elif nd_tier == "REVIEW":
                nd_pen = 3 if nd_prob >= 0.50 else 1

        combined_slop_pen = min(15, max(nd_pen, ps_pen)) if nd_active else min(15, ps_pen)
        if combined_slop_pen > 0:
            d5 -= combined_slop_pen
            reasons5.extend(ps_notes)
        if len(ps_sigs) >= 3:
            prose_slop_warning = True
            prose_warning_label = "正文存在明显 LLM 润色腔，建议去 AI 味精修"
            ex_list = ", ".join(ps.get("ai_buzzwords_examples") or [])
            action_items.append(
                f"[行文润色腔] 命中多项 LLM 学术润色腔指标({', '.join(ps_sigs)}；热词样例: {ex_list or 'none'}；"
                f"分词结果尾 {ps.get('participle_tail_count', 0)} 处；否定对偶 {ps.get('neg_parallelism_count', 0)} 处)："
                f"建议对正文逐句去 AI 味精修（拆解分词结果尾与套话词），实证数据本身不受影响。"
            )

        if nd_active and nd_tier == "HIGH":
            prose_slop_warning = True
            dom_obj = nd.get("dominant_regime") or {}
            dom_key = dom_obj.get("key", "")
            dom_lbl = dom_obj.get("label_zh", "-")
            if dom_key == "ungrounded_draft":
                prose_warning_label = "正文存在严重悬空指代与概念未落地问题"
            elif dom_key == "choppy_slop":
                prose_warning_label = "正文存在明显叙事断层与否定对偶模板化问题"
            else:
                prose_warning_label = "正文存在明显 LLM 润色腔，建议去 AI 味精修"
            top_drvs = ", ".join(
                f"{d.get('label_zh', d['feature'])}={d['value']}(P{d['human_percentile']}, P90={d['human_p90']})"
                for d in (nd.get("top_drivers") or [])[:2]
            )
            reasons5.append(f"NDLD叙事分析 HIGH(p={nd_prob:.2f}, {dom_lbl}; {top_drvs})")
            adv = (nd.get("actionable_advice") or ["核对摘要与引言逻辑衔接及指代规范"])[0]
            first_ev = ""
            for k_ev, snips in (nd.get("evidence_snippets") or {}).items():
                if snips:
                    first_ev = f"；例句[{k_ev}]: {snips[0]}"
                    break
            action_items.append(f"[叙事逻辑与指代] NDLD HIGH(p={nd_prob:.2f}, {dom_lbl})：{adv}{first_ev}（仅作写作精修提示，实证真实性另见他维）")
        elif nd_active and nd_tier == "REVIEW":
            dom_lbl = (nd.get("dominant_regime") or {}).get("label_zh", "-")
            reasons5.append(f"NDLD叙事复核提示 REVIEW(p={nd_prob:.2f}, {dom_lbl})")

        d5 = max(0, d5)
        d5_ev = "；".join(reasons5) if reasons5 else "未命中 PPS 洗稿词库与现代 LLM 润色腔阈值，措辞自然"
        d5_status = "PASS" if d5 >= 19 else ("WATCH" if d5 >= 12 else "ALERT")

    nd_metric_str = f", ndld={nd_tier}({nd_prob:.2f})" if nd_active else ""
    dims.append({
        "key": "linguistic_originality",
        "name": "语言自然度与原创措辞",
        "score": d5,
        "max_score": d5_max_eff,
        "metrics": (
            f"tortured={tp_cnt}, ai_w={ps.get('ai_buzzwords_per_1k', '-')}/1k, "
            f"part={ps.get('participle_tail_per_1k', '-')}/1k, neg={ps.get('neg_parallelism_per_1k', '-')}/1k, "
            f"hyph={ps.get('hyphen_compound_per_1k', '-')}/1k, stop={stop if stop is not None else '-'}{nd_metric_str}"
        ),
        "evidence": d5_ev,
        "status": d5_status,
    })

    # --- 前置安全门禁（Security Gate：不计入 100 分，检出即触发高危预警） ---
    has_pi = bool(pi.get("has_alert"))
    pi_vecs = [
        k for k in (
            "injection_phrases", "white_text", "tiny_text",
            "offpage_text", "zero_width_chars", "invisible_render_or_ocg", "metadata_injection"
        ) if pi.get(k)
    ]
    pages = info.get("Pages", "-")
    fonts_cnt = probe_res.get("font_count", "-")
    partial = probe_res.get("probe_partial") or []
    if has_parse_err:
        err_str = "; ".join(errs)
        red_flags.insert(0, f"UNREADABLE_PDF: PDF 解析失败 ({err_str})")
        action_items.insert(
            0,
            f"[文件解析] PDF 无法解析（{err_str}）：请确认文件未损坏、未加密或并非 0 字节空文件。",
        )
        security_gate = {
            "status": "ALERT",
            "vectors": [],
            "snippet": "",
            "pages": pages,
            "fonts": fonts_cnt,
            "partial_signals": partial,
            "evidence": f"PDF 解析失败，无法完成安全门禁检测: {err_str}",
        }
    elif has_pi:
        snip = ""
        for k in pi_vecs:
            val = pi.get(k)
            if val:
                snip = str(val[0])[:110]
                break
        red_flags.insert(0, f"SECURITY_GATE_ALERT: 检出隐藏文字/指令注入向量({', '.join(pi_vecs)})")
        action_items.insert(
            0,
            f"[安全门禁 ALERT] 检出隐藏提示词或隐形文本({', '.join(pi_vecs)})，样例: {snip} —— 确认是会议平台防 AI 官方水印还是非正常隐藏文本。",
        )
        security_gate = {
            "status": "ALERT",
            "vectors": pi_vecs,
            "snippet": snip,
            "pages": pages,
            "fonts": fonts_cnt,
            "partial_signals": partial,
            "evidence": f"检出隐藏文字/指令向量({', '.join(pi_vecs)})，需区分是投稿平台统一防 AI 水印还是异常夹带",
        }
    else:
        security_gate = {
            "status": "PASS",
            "vectors": [],
            "snippet": "",
            "pages": pages,
            "fonts": fonts_cnt,
            "partial_signals": partial,
            "evidence": "未见隐藏注入指令、零宽隐写或异常不可见图层",
        }

    # 按评分报告展示顺序重排 5 大维度（25+20+20+20+15 = 100）
    dim_order = (
        "linguistic_originality",
        "empirical_assets",
        "stat_consistency",
        "citation_integrity",
        "structural_coherence",
    )
    dims = [d for k in dim_order for d in dims if d["key"] == k]

    # --- 汇总总分（支持 --no-cite 与覆盖率地板折算；无有效维度时不给虚高分） ---
    non_pi_flags = [f for f in flags if f != "hidden_text_or_prompt_injection"]
    if len(non_pi_flags) >= 4:
        red_flags.append(f"MULTI_LAYER_SLOP_RESONANCE: 多维指标共振异常 ({', '.join(non_pi_flags[:4])})")

    raw_sum = sum(d["score"] for d in dims if d["score"] is not None)
    raw_max = sum(d["max_score"] for d in dims if d["score"] is not None)
    if has_parse_err:
        total_score = None
        grade = "N/A"
        score_status = "UNREADABLE"
    elif raw_max > 0:
        total_score = round(raw_sum * 100 / raw_max)
        grade = grade_from_score(total_score)
        score_status = "SCORED"
    else:
        total_score = None
        grade = "N/A"
        score_status = "INSUFFICIENT_TEXT"
        action_items.insert(
            0,
            f"[文本不足] 仅提取到 {words} 词且缺少可评估信号：可能是纯图片扫描件、封面页或极短骨架稿，请先 OCR 或补充正文后再扫描。",
        )

    # 结合安全门禁、硬红旗、实证资产重度缺失与现代 LLM 润色腔确定最终风险档位
    if has_parse_err or has_pi:
        risk_level = "ALERT"
    elif total_score is None:
        risk_level = "WATCH"
    elif (
        total_score < 60
        or len(red_flags) >= 2
        or any(rf.startswith("MULTI_LAYER_SLOP_RESONANCE") for rf in red_flags)
    ):
        risk_level = "ALERT"
    elif (
        total_score < 75
        or len(red_flags) == 1
        or prose_slop_warning
        or math_double_resonance
        or (not is_non_empirical and d1 is not None and d1 <= 6)
        or (not is_non_empirical and abs_nums >= 3 and eff_figs <= 1 and bitmaps == 0 and vector_figs == 0)
    ):
        risk_level = "WATCH"
    else:
        risk_level = "CLEAR"

    # 双轨拆解：实证与真实性轨 (20+20+20=60，离线40) vs 行文与原创轨 (15+25=40)
    emp_keys = {"empirical_assets", "stat_consistency", "citation_integrity"}
    prose_keys = {"structural_coherence", "linguistic_originality"}
    emp_score = sum(d["score"] for d in dims if d["key"] in emp_keys and d["score"] is not None)
    emp_max = sum(d["max_score"] for d in dims if d["key"] in emp_keys and d["score"] is not None)
    prose_score = sum(d["score"] for d in dims if d["key"] in prose_keys and d["score"] is not None)
    prose_max = sum(d["max_score"] for d in dims if d["key"] in prose_keys and d["score"] is not None)
    dual_track = {
        "empirical_score": emp_score,
        "empirical_max": emp_max,
        "empirical_pct": round(emp_score * 100 / emp_max) if emp_max else None,
        "prose_score": prose_score,
        "prose_max": prose_max,
        "prose_pct": round(prose_score * 100 / prose_max) if prose_max else None,
        "prose_slop_warning": prose_slop_warning,
        "prose_warning_label": prose_warning_label,
    }

    # 四查正向反证汇总
    four_checks = {
        "stat_consistency": (
            f"已核实自洽 ({consistent}/{checked})"
            if checked > 0 and inconsistent == 0
            else (f"发现 {inconsistent} 处矛盾需核实" if inconsistent > 0 else "未检出标准 t/F/chi2/r 式，需人工核查表内数值")
        ),
        "negative_results": "待人工翻阅实验与消融章节核实（排查是否如实报告非显著或劣势设定）",
        "honest_limitations": "待人工核实 Limitations/Assumptions 章节声明边界",
        "citation_and_baselines": (
            f"已联网核验 {cite_res.get('audited_count', 0)} 条（VERIFIED={cite_res.get('counts', {}).get('VERIFIED', 0)}, UNVERIFIED={cite_res.get('counts', {}).get('UNVERIFIED', 0)}, RETRACTED={cite_res.get('counts', {}).get('RETRACTED', 0)}"
            + (f", LOOKUP_FAILED={cite_res.get('counts', {}).get('LOOKUP_FAILED', 0)}" if cite_res.get("counts", {}).get("LOOKUP_FAILED", 0) else "")
            + "）"
            if cite_enabled and not has_parse_err
            else ("PDF 解析失败，未核验参考文献" if has_parse_err else "离线跳过联网核验（建议使用完整模式或单独运行 citation-audit.py）")
        ),
    }

    return {
        "file": probe_res.get("path", ""),
        "filename": os.path.basename(probe_res.get("path", "")),
        "paper_title": extract_paper_title(probe_res.get("path", ""), probe_res),
        "paper_type": paper_type,
        "cite_audited": cite_enabled,
        "score_status": score_status,
        "raw_score": raw_sum,
        "raw_max": raw_max,
        "total_score": total_score,
        "grade": grade,
        "risk_level": risk_level,
        "security_gate": security_gate,
        "dual_track": dual_track,
        "narrative_ndld": nd_out,
        "math_fingerprint": mf_out,
        "dimensions": dims,
        "red_flags": red_flags,
        "four_checks": four_checks,
        "action_items": action_items,
        "probe": probe_res,
        "citation_audit": cite_res,
    }


def render_markdown(report_bundle):
    papers = report_bundle["papers"]
    n = len(papers)
    scores = [p["total_score"] for p in papers if p.get("total_score") is not None]
    avg_score = round(sum(scores) / len(scores), 1) if scores else None
    unscored_cnt = n - len(scores)
    c_clear = sum(1 for p in papers if p["risk_level"] == "CLEAR")
    c_watch = sum(1 for p in papers if p["risk_level"] == "WATCH")
    c_alert = sum(1 for p in papers if p["risk_level"] == "ALERT")
    c_sg_alert = sum(1 for p in papers if (p.get("security_gate") or {}).get("status") == "ALERT")

    if avg_score is not None:
        score_summary = f"**{avg_score}/100**（最高 {max(scores)} / 最低 {min(scores)}）"
        if unscored_cnt > 0:
            score_summary += f"（另 {unscored_cnt} 篇无法解析或内容不足未计入均分）"
    else:
        score_summary = "**N/A**（无有效可评分稿件：文档无法解析或有效正文不足）"

    lines = [
        "## SciSlop 论文质量与 AI Slop 体检报告",
        "",
        "### Summary",
        f"- 扫描文档数：{n} 篇（检测时间：{report_bundle['generated_at']}，论文类型设定：`{report_bundle['paper_type']}`）",
        f"- 平均健康度评分：{score_summary}",
        f"- 风险分布：`CLEAR` {c_clear} 篇 · `WATCH` {c_watch} 篇 · `ALERT` {c_alert} 篇（前置安全门禁触发：`{c_sg_alert}` 篇）",
        f"- 引用核验模式：{report_bundle['cite_mode_desc']}",
        "",
    ]

    if n >= 2 and report_bundle.get("cross_paper"):
        cc = report_bundle["cross_paper"]
        lines.extend([
            "### 批量同源交叉检查（Cross-Paper Signals）",
            "| 检查项 | 实测结果 | 说明 |",
            "| :--- | :--- | :--- |",
            f"| PDF Producer 完全一致 | `{cc.get('producer_identical')}` | 若为期刊/会议服务器转档软件（如 PDFlib+PDI）属正常环境噪声 |",
            f"| 字体子集前缀重合数 | `{cc.get('font_subset_overlap_count')}` | 偏高提示同一排版工程或批量模板导出 |",
            f"| 编译时间戳间隔（秒） | `{cc.get('creation_gaps_seconds')}` | 极短间隔且同作者群外无关稿件需留意 |",
            "",
        ])

    for i, p in enumerate(papers, 1):
        title_str = f"{p['paper_title']} (`{p['filename']}`)" if p.get("paper_title") else p["filename"]
        if p.get("total_score") is None:
            head_score = f"**Score: N/A ({p.get('score_status', 'UNSCORABLE')} · {p['risk_level']})**"
        else:
            scale_note = ""
            if not p["cite_audited"]:
                scale_note = f"（离线模式按 {p['raw_score']}/{p['raw_max']} 线性折算）"
            elif p.get("raw_max", 100) < 100:
                scale_note = f"（按可评维度 {p['raw_score']}/{p['raw_max']} 线性折算）"
            head_score = f"**Score: {p['total_score']}/100 (Grade: {p['grade']} · {p['risk_level']})**{scale_note}"

        dt = p.get("dual_track") or {}
        sg = p.get("security_gate") or {}
        sg_status = sg.get("status", "PASS")
        if sg_status == "ALERT" and sg.get("vectors"):
            sg_vecs = ", ".join(sg.get("vectors") or [])
            sg_line = (
                f"> **Security Gate: `ALERT`** — 检出隐藏文字/指令向量 (`{sg_vecs}`) · "
                f"pages={sg.get('pages', '-')}, fonts={sg.get('fonts', '-')}（**不计入 100 分，发现即触发高危预警**）"
            )
        elif sg_status == "ALERT":
            sg_line = (
                f"> **Security Gate: `ALERT`** — {sg.get('evidence', 'PDF 解析失败，无法完成安全门禁检测')} · "
                f"pages={sg.get('pages', '-')}, fonts={sg.get('fonts', '-')}"
            )
        else:
            sg_line = (
                f"> **Security Gate: `PASS`** — 未见隐藏提示词注入或异常隐形图层 · "
                f"pages={sg.get('pages', '-')}, fonts={sg.get('fonts', '-')}"
            )
        if sg.get("partial_signals"):
            sg_line += f"（**探测降级**：未取到 {', '.join(sg['partial_signals'])} 信号，相关维度评估与跨稿核对可能失真）"

        emp_max = dt.get("empirical_max", 0) or 0
        prose_max = dt.get("prose_max", 0) or 0
        emp_str = (
            f"**{dt.get('empirical_score', 0)}/{emp_max} ({dt.get('empirical_pct')}%)**"
            if emp_max > 0 and dt.get("empirical_pct") is not None
            else "**N/A**"
        )
        prose_str = (
            f"**{dt.get('prose_score', 0)}/{prose_max} ({dt.get('prose_pct')}%)**"
            if prose_max > 0 and dt.get("prose_pct") is not None
            else "**N/A**"
        )
        track_note = ""
        warn_lbl = dt.get("prose_warning_label") or "正文存在明显 LLM 润色腔"
        if dt.get("prose_slop_warning") and (dt.get("empirical_pct") or 0) >= 75:
            track_note = f"（**`PROSE_SLOP_WARNING`**：实证基础稳健，但{warn_lbl}）"
        elif dt.get("prose_slop_warning"):
            track_note = f"（**`PROSE_SLOP_WARNING`**：{warn_lbl}）"

        lines.extend([
            f"### {i}. {title_str}",
            head_score,
            sg_line,
            f"> 双轨拆解：实证与真实性 {emp_str} · 行文与原创度 {prose_str}{track_note}",
            "",
            "| 评估维度 | 得分 | 关键实测指标 | 扣分/状态依据 |",
            "| :--- | :---: | :--- | :--- |",
        ])
        for d in p["dimensions"]:
            sc_str = "N/A" if d["score"] is None else f"{d['score']}/{d['max_score']}"
            lines.append(f"| {d['name']} | {sc_str} | `{d['metrics']}` | {d['evidence']} |")
        lines.append("")

        nd = p.get("narrative_ndld")
        if nd and nd.get("risk_tier") in ("HIGH", "REVIEW"):
            regs = nd.get("regimes") or {}
            dom = nd.get("dominant_regime") or {}
            lines.extend([
                f"**叙事逻辑与语言自然度可解释分析（`{nd.get('risk_tier')}` · 风险概率 `p={nd.get('risk_prob')}`）**",
                f"- 主导写作体制：**{dom.get('label_zh', '-')}**（断层批产 `{regs.get('choppy_slop', 0):.3f}` · 光滑润色 `{regs.get('fluent_polish', 0):.3f}` · 悬空指代 `{regs.get('ungrounded_draft', 0):.3f}`）",
                "",
                "| 异常驱动维度 | 实测值 | 人类 CS P50 | 人类 CS P90 | 人类基线百分位 |",
                "| :--- | :---: | :---: | :---: | :---: |",
            ])
            for drv in (nd.get("top_drivers") or [])[:4]:
                lines.append(
                    f"| {drv.get('label_zh', drv['feature'])} (`{drv['feature']}`) | `{drv['value']}` | `{drv['human_p50']}` | `{drv['human_p90']}` | `P{drv['human_percentile']}` |"
                )
            lines.append("")
            ev = nd.get("evidence_snippets") or {}
            ev_lines = []
            for k_ev, snips in ev.items():
                for snip in snips[:2]:
                    ev_lines.append(f"  - `{k_ev}`：{snip}")
                    if len(ev_lines) >= 4:
                        break
                if len(ev_lines) >= 4:
                    break
            if ev_lines:
                lines.append("- 原文定位证据片段：")
                lines.extend(ev_lines)
            for adv in (nd.get("actionable_advice") or [])[:2]:
                lines.append(f"- 改进建议：{adv}")
            hp = nd.get("human_protective") or {}
            if hp:
                lines.append(
                    f"- 人类写作保护反证（供防误杀参考）：`tech_aside_k={hp.get('tech_aside_k', 0):.2f}` (人类 P50={hp.get('human_p50', 0.65):.2f})"
                    f" · `sent_len_iqr={hp.get('sent_len_iqr', 0):.1f}` (P50={hp.get('sent_len_iqr_p50', 15.0):.1f})"
                    f" · `first_person_k={hp.get('first_person_k', 0):.2f}/1k` (P50={hp.get('first_person_p50', 18.2):.2f})"
                )
            lines.append("")

        hyg = (nd or {}).get("acronym_hygiene") if isinstance(nd, dict) else None
        meta_f = (nd or {}).get("metadiscourse_fillers") if isinstance(nd, dict) else None
        rhet = (nd or {}).get("rhetorical_hygiene") if isinstance(nd, dict) else None
        inf_sig = (rhet or {}).get("inflated_significance") or {}
        cop_av = (rhet or {}).get("copula_avoidance") or {}
        has_acr = bool(hyg and hyg.get("redefined_in_body"))
        has_meta = bool(meta_f and meta_f.get("flagged"))
        has_inf = bool(inf_sig.get("flagged"))
        has_cop = bool(cop_av.get("flagged"))
        if has_acr or has_meta or has_inf or has_cop:
            lines.append("**写作规范自查（Writing Hygiene · 不扣分）**")
            if has_acr:
                for item in (hyg.get("redefined_in_body") or [])[:4]:
                    tag = "强提示·疑似分节重复定义" if item.get("severity") == "high" else "轻提示"
                    ex_str = " / ".join(item.get("snippets") or [])
                    lines.append(
                        f"- 缩略词正文重复定义 `{item['acronym']}` [{tag}]（纯正文内共 `Full (ACR)` 括注 {item['count']} 次：{ex_str}）"
                    )
            if has_meta:
                lines.append(
                    f"- 冗余元话语/导读口水句偏高（`{meta_f['per_1k']}/1k`，共 {meta_f['count']} 处，人类 P90=`{meta_f['human_p90']}`）："
                )
                for sn in (meta_f.get("snippets") or [])[:4]:
                    lines.append(f"  - {sn}")
            if has_inf:
                lines.append(
                    f"- 宏大意义修辞偏多（`{inf_sig['per_1k']}/1k`，共 {inf_sig['count']} 处，Pre-2023 P90=`{inf_sig['human_p90']}`）：建议删去 `paradigm shift / underscores the importance / paves the way for` 等空洞表述，改为具体机制或数值对比："
                )
                for sn in (inf_sig.get("snippets") or [])[:3]:
                    lines.append(f"  - {sn}")
            if has_cop:
                lines.append(
                    f"- 系动词回避表达偏密（`{cop_av['per_1k']}/1k`，共 {cop_av['count']} 处，Pre-2023 P90=`{cop_av['human_p90']}`）：建议将高频 `serves as / acts as / constitutes a crucial ...` 简化为直接的 `is / are`："
                )
                for sn in (cop_av.get("snippets") or [])[:3]:
                    lines.append(f"  - {sn}")
            lines.append("> 注：以上排版、缩略词、导读啰嗦与修辞精简提示仅作写作规范自查参考，不计入 AI 风险扣分。")
            lines.append("")

        mf = p.get("math_fingerprint")
        if isinstance(mf, dict) and mf.get("risk_tier") in ("WATCH", "HIGH_HINT"):
            sigs_str = ", ".join(mf.get("signals") or [])
            mf_note = "已联动计入结构维扣分并触发 WATCH" if mf.get("double_resonance") else "仅作提示，不扣分，供触发二道防线参考"
            lines.append(
                f"**公式与形式化结构指纹（Math Fingerprint · `{mf.get('risk_tier')}` · {mf_note}）**"
            )
            stat_parts = []
            if mf.get("unique_sub_sym_per_1k") is not None:
                stat_parts.append(f"`unique_sub_sym={mf['unique_sub_sym_per_1k']}/1k`")
            if mf.get("complex_sub_per_1k") is not None:
                stat_parts.append(f"`complex_sub={mf['complex_sub_per_1k']}/1k`")
            if mf.get("unique_greek_per_10p") is not None:
                stat_parts.append(f"`greek={mf['unique_greek_per_10p']}/10p`")
            if mf.get("eq_orphan_strict_ratio") is not None:
                stat_parts.append(f"`orphan_eq={mf['eq_orphan_strict_ratio']}`")
            if mf.get("thm_title_buzz_ratio") is not None and mf.get("named_thm_ratio") is not None:
                stat_parts.append(f"`named_thm={mf['named_thm_ratio']}` / `buzz={mf['thm_title_buzz_ratio']}`")
            if mf.get("eq_where_grounded_ratio") is not None:
                stat_parts.append(f"`where_eq={mf['eq_where_grounded_ratio']}`")
            if mf.get("math_symbol_exp_retention") is not None:
                stat_parts.append(f"`exp_sym_ret={mf['math_symbol_exp_retention']}`")
            if mf.get("chain_step_growth_ratio") is not None and (mf.get("eq_chain_block_cnt") or 0) >= 3:
                stat_parts.append(f"`chain_growth={mf['chain_step_growth_ratio']}`")
            lines.append(f"- 命中共振信号（{mf.get('signal_count', 0)} 项）：`{sigs_str}` · 关键实测：{' · '.join(stat_parts)}")
            samps = mf.get("samples") or {}
            if samps.get("complex_subs"):
                lines.append(f"- 长下标样例：`{', '.join((samps.get('complex_subs') or [])[:4])}`")
            if samps.get("orphan_eqs"):
                lines.append(f"- 未引用编号公式样例：{' ; '.join((samps.get('orphan_eqs') or [])[:2])}")
            if samps.get("buzz_theorems"):
                lines.append(f"- 冠名定理样例：{' ; '.join((samps.get('buzz_theorems') or [])[:2])}")
            if samps.get("bloat_chains"):
                lines.append(f"- 膨胀展开公式链样例：{' ; '.join((samps.get('bloat_chains') or [])[:2])}")
            if mf.get("recommend_method_grounding"):
                lines.append("- 建议联动：运行 `scripts/modules/method_grounding/cli.py extract` + `method-grounding-auditor` 核查定理前提与实验基底一致性及空降术语。")
            lines.append("")

        lines.append("**Red Flags（红旗熔断项）**")
        if p["red_flags"]:
            for rf in p["red_flags"]:
                lines.append(f"- `{rf}`")
        else:
            lines.append("- None")
        lines.append("")

        fc = p["four_checks"]
        lines.extend([
            "**四查正向反证（防误杀校准）**",
            f"- 统计自洽性：{fc['stat_consistency']}",
            f"- 负面或非显著结果：{fc['negative_results']}",
            f"- 局限性诚实声明：{fc['honest_limitations']}",
            f"- 引用与基准活跃度：{fc['citation_and_baselines']}",
            "",
        ])

        lines.append("**建议与作者/学生逐条核对清单**")
        if p["action_items"]:
            for j, act in enumerate(p["action_items"], 1):
                lines.append(f"{j}. {act}")
        else:
            lines.append("1. 当前自动化定量指标未见明显异常，按常规科研指导或投稿前检查即可。")
        lines.append("")

        deep_audits = p.get("deep_audits") or []
        if deep_audits:
            lines.append("**v2 深度语义审计附表（独立诊断模块，不影响 100 分制）**")
            deep_rows = []
            for da in deep_audits:
                mod_name = da.get("module") or "deep"
                st = da.get("status") or "UNKNOWN"
                sm = da.get("summary") or ""
                lines.append(f"- **`{mod_name}`** (`{st}`): {sm}")
                for f in (da.get("findings") or []):
                    loc = ", ".join(f.get("sent_ids") or []) or f.get("section") or "-"
                    deep_rows.append((
                        mod_name,
                        f.get("severity") or "MEDIUM",
                        f.get("rule_id") or "-",
                        loc,
                        str(f.get("message") or "").replace("|", "\\|"),
                    ))
            if deep_rows:
                lines.extend([
                    "",
                    "| 模块 | 严重度 | 规则 | 位置 | 诊断说明 |",
                    "|---|---|---|---|---|",
                ])
                for mod_name, sev, rule_id, loc, msg in deep_rows[:25]:
                    lines.append(f"| `{mod_name}` | `{sev}` | `{rule_id}` | `{loc}` | {msg} |")
            lines.append("")

    lines.extend([
        "---",
        "> 注：本报告基于工程元数据、结构化文本统计、数学自洽复算与公开数据库元数据进行客观预筛，不作为学术不端认定依据；高风险线索请结合原始训练日志、代码与文献原文进一步确认。",
    ])
    return "\n".join(lines)


def _load_deep_audit_items(json_path):
    if not json_path:
        return []
    with open(json_path, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    if isinstance(raw, dict):
        return [raw]
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    return []


def attach_deep_audits(scored_papers, deep_items):
    """将可选 v2 深度模块 JSON 结果挂载到对应论文条目上（不改动任何 100 分制分数）。"""
    if not scored_papers or not deep_items:
        return
    if len(scored_papers) == 1:
        single_matched = []
        stem = os.path.splitext(scored_papers[0].get("filename") or os.path.basename(scored_papers[0].get("file") or ""))[0]
        for item in deep_items:
            pid = str((item.get("meta") or {}).get("paper_id") or "").strip()
            if not pid or pid == stem or len(deep_items) <= 3:
                single_matched.append(item)
        if single_matched:
            scored_papers[0]["deep_audits"] = single_matched
        return

    by_stem = {}
    for p in scored_papers:
        fname = p.get("filename") or os.path.basename(p.get("file") or "")
        stem = os.path.splitext(fname)[0]
        if stem:
            by_stem[stem] = p

    for item in deep_items:
        pid = str((item.get("meta") or {}).get("paper_id") or "").strip()
        target = by_stem.get(pid)
        if target is not None:
            target.setdefault("deep_audits", []).append(item)


def main():
    ap = argparse.ArgumentParser(description="SciSlop Scan unified analyzer, 100-point scorer, and report generator")
    ap.add_argument("targets", nargs="+", help="One or more PDF paths or directories containing PDFs")
    ap.add_argument("--paper-type", choices=("auto", "empirical", "theory", "survey"), default="auto")
    ap.add_argument("--max-refs", type=int, default=25)
    ap.add_argument("--all-refs", action="store_true")
    ap.add_argument("--no-cite", action="store_true", help="Skip online citation verification")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--logic-json", help="Optional logic_ast ModuleResult JSON to merge into the report")
    ap.add_argument("--method-json", help="Optional method_grounding ModuleResult JSON to merge into the report")
    ap.add_argument("--claim-json", help="Optional claim_evidence ModuleResult JSON to merge into the report")
    ap.add_argument("--out", help="Write Markdown report to file path")
    ap.add_argument("--json", action="store_true", help="Output structured JSON to stdout")
    args = ap.parse_args()

    pdfs = discover_pdfs(args.targets)
    if not pdfs:
        print("未找到任何有效 PDF 文件。", file=sys.stderr)
        sys.exit(1)

    probe_mod = _load_module("slop_probe", "slop-probe.py")
    cite_mod = None if args.no_cite else _load_module("citation_audit", "citation-audit.py")

    raw_probes = []
    for path in pdfs:
        r = probe_mod.probe_pdf(path)
        r["quick_flags"] = probe_mod.quick_flags(r)
        raw_probes.append(r)

    cc = probe_mod.cross_compare(raw_probes) if len(raw_probes) >= 2 else None

    scored_papers = []
    for r in raw_probes:
        cite_res = None
        if cite_mod is not None and not r.get("errors"):
            txt = cite_mod.extract_pdf_text(r["path"])
            cite_res = cite_mod.audit_text(
                txt, r["path"], max_refs=args.max_refs, audit_all=args.all_refs, workers=args.workers
            )
        scored_papers.append(
            score_paper(r, cite_res=cite_res, paper_type=args.paper_type)
        )

    deep_items = (
        _load_deep_audit_items(args.logic_json)
        + _load_deep_audit_items(args.method_json)
        + _load_deep_audit_items(args.claim_json)
    )
    attach_deep_audits(scored_papers, deep_items)

    cite_desc = (
        "离线跳过联网核验（其余 80 分线性折算至 100 分）"
        if args.no_cite
        else ("全量参考文献（OpenAlex + Crossref + arXiv）" if args.all_refs else f"每篇至多前 {args.max_refs} 条（OpenAlex + Crossref + arXiv）")
    )
    bundle = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "paper_type": args.paper_type,
        "cite_mode_desc": cite_desc,
        "cross_paper": cc,
        "papers": scored_papers,
    }

    md = render_markdown(bundle)
    if args.out:
        out_dir = os.path.dirname(os.path.abspath(args.out))
        if out_dir and not os.path.exists(out_dir):
            os.makedirs(out_dir, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(md + "\n")

    if args.json:
        print(json.dumps(bundle, ensure_ascii=False, indent=2))
    else:
        print(md)


if __name__ == "__main__":
    main()
