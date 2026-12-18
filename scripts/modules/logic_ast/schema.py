#!/usr/bin/env python3
"""Discourse Logic IR (`logic-ir-v0.2` · LLVM 语义逻辑块模型) 规范定义与防幻觉校验器."""

import re
from typing import Any, Dict, List, Optional, Set, Tuple


LOGIC_IR_VERSION = "logic-ir-v0.2"

VALID_PROP_ROLES = {
    "fact",
    "def",
    "problem",
    "gap",
    "assumption",
    "deduce",
    "method",
    "example",
    "prior",
    "claim",
}

VALID_TRANSITION_STATUS = {
    "smooth",
    "logic_leap",
    "scope_shift",
}

VALID_DEFECT_TYPES = {
    "NON_SEQUITUR",
    "SCOPE_SHIFT",
    "TAUTOLOGY",
    "BOGUS_PARALLELISM",
    "UNINTRODUCED_CONCEPT",
    "UNEXPLAINED_ASSERTION",
    "SYNONYM_CYCLING",
    "FRAGMENTED_HEADER",
}

VALID_INFO_GAINS = {
    "new_mechanism",
    "new_evidence",
    "new_scope",
    "restate",
    "slogan_only",
}


def _as_list(val: Any) -> List[Any]:
    return val if isinstance(val, list) else []


def _clean_str(val: Any) -> str:
    return str(val).strip() if val is not None else ""


def validate_logic_ir(
    ir_data: Any,
    slice_packet: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], List[str]]:
    """校验并规范化 `logic-ir-v0.2` 数据，清理不存在的 `sent_id` / `block_id` 与无依据断层。

    返回 `(normalized_ir, warnings)`。
    """
    warnings: List[str] = []
    if not isinstance(ir_data, dict):
        raise ValueError("Logic IR 顶层必须为 JSON 对象 (dict)")

    sent_map: Dict[str, Dict[str, Any]] = {}
    valid_sids: Optional[Set[str]] = None
    if isinstance(slice_packet, dict) and isinstance(slice_packet.get("sentences"), list):
        for item in slice_packet["sentences"]:
            if isinstance(item, dict) and item.get("id"):
                sid = str(item["id"]).strip()
                sent_map[sid] = item
        valid_sids = set(sent_map.keys())

    def sid_ok(sid: str) -> bool:
        if not sid:
            return False
        if valid_sids is not None:
            return sid in valid_sids
        return bool(re.match(r"^S\d+$", sid))

    # 1. blocks & propositions
    norm_blocks: List[Dict[str, Any]] = []
    valid_block_ids: Set[str] = set()
    valid_prop_ids: Set[str] = set()

    for b_idx, raw_b in enumerate(_as_list(ir_data.get("blocks"))):
        if not isinstance(raw_b, dict):
            warnings.append(f"blocks[{b_idx}]: 跳过非字典条目")
            continue
        bid = _clean_str(raw_b.get("block_id") or raw_b.get("id")) or f"bb{b_idx}"
        if bid in valid_block_ids:
            warnings.append(f"blocks: 重复 block_id={bid!r}，已跳过")
            continue

        raw_sids = [_clean_str(x) for x in _as_list(raw_b.get("sent_ids"))]
        kept_sids: List[str] = []
        for s in raw_sids:
            if sid_ok(s):
                if s not in kept_sids:
                    kept_sids.append(s)
            elif s:
                warnings.append(f"blocks[{bid}]: 剔除无效 sent_id={s!r}")

        norm_props: List[Dict[str, Any]] = []
        for p_idx, raw_p in enumerate(_as_list(raw_b.get("propositions"))):
            if not isinstance(raw_p, dict):
                warnings.append(f"blocks[{bid}].propositions[{p_idx}]: 跳过非字典条目")
                continue
            sid = _clean_str(raw_p.get("sent_id"))
            if not sid_ok(sid):
                warnings.append(f"blocks[{bid}].propositions[{p_idx}]: 剔除无效 sent_id={sid!r}")
                continue
            pid = _clean_str(raw_p.get("prop_id") or raw_p.get("id")) or f"p_{bid}_{p_idx}"
            role = _clean_str(raw_p.get("role")).lower()
            if role not in VALID_PROP_ROLES:
                warnings.append(f"propositions[{pid}]: 非法 role={role!r}，已回退为 'fact'")
                role = "fact"
            deps = [d for d in (_clean_str(x) for x in _as_list(raw_p.get("depends_on"))) if d]
            raw_ig = raw_p.get("info_gain")
            if raw_ig in (None, ""):
                info_gain = "new_scope"
            else:
                info_gain = _clean_str(raw_ig).lower()
                if info_gain not in VALID_INFO_GAINS:
                    warnings.append(f"propositions[{pid}]: 非法 info_gain={info_gain!r}，已回退为 'new_scope'")
                    info_gain = "new_scope"

            par_items = [x for x in (_clean_str(item) for item in _as_list(raw_p.get("parallel_items"))) if x]
            raw_pg = raw_p.get("parallel_grounded")
            par_grounded = True if raw_pg is None else bool(raw_pg)

            norm_props.append(
                {
                    "prop_id": pid,
                    "sent_id": sid,
                    "scope": _clean_str(raw_p.get("scope")),
                    "claim": _clean_str(raw_p.get("claim")),
                    "depends_on": deps,
                    "role": role,
                    "info_gain": info_gain,
                    "parallel_items": par_items,
                    "parallel_grounded": par_grounded,
                }
            )
            valid_prop_ids.add(pid)
            if sid not in kept_sids:
                kept_sids.append(sid)

        if not kept_sids and not norm_props:
            warnings.append(f"blocks[{bid}]: 无有效句子或命题，已跳过")
            continue

        sec = _clean_str(raw_b.get("section")).lower()
        if kept_sids and kept_sids[0] in sent_map:
            sec = _clean_str(sent_map[kept_sids[0]].get("section")).lower() or sec

        norm_blocks.append(
            {
                "block_id": bid,
                "section": sec or "unknown",
                "goal": _clean_str(raw_b.get("goal")),
                "sent_ids": kept_sids,
                "propositions": norm_props,
            }
        )
        valid_block_ids.add(bid)

    # 第二遍清理 depends_on 中的幻觉 prop_id（允许引用同一 IR 内已定义 prop_id 或合法 sent_id）
    for b in norm_blocks:
        for p in b["propositions"]:
            clean_deps = []
            for d in p["depends_on"]:
                if d in valid_prop_ids or sid_ok(d):
                    clean_deps.append(d)
                else:
                    warnings.append(f"propositions[{p['prop_id']}]: 剔除无效 depends_on={d!r}")
            p["depends_on"] = clean_deps

    # 2. transitions
    norm_transitions: List[Dict[str, Any]] = []
    for idx, raw_t in enumerate(_as_list(ir_data.get("transitions"))):
        if not isinstance(raw_t, dict):
            warnings.append(f"transitions[{idx}]: 跳过非字典条目")
            continue
        src_b = _clean_str(raw_t.get("src_block"))
        dst_b = _clean_str(raw_t.get("dst_block"))
        from_s = _clean_str(raw_t.get("from_sent"))
        to_s = _clean_str(raw_t.get("to_sent"))
        if src_b not in valid_block_ids or dst_b not in valid_block_ids:
            warnings.append(f"transitions[{idx}]: 剔除无效 block 引用 src_block={src_b!r}, dst_block={dst_b!r}")
            continue
        if not sid_ok(from_s) or not sid_ok(to_s):
            warnings.append(f"transitions[{idx}]: 剔除无效端点 from_sent={from_s!r}, to_sent={to_s!r}")
            continue

        status = _clean_str(raw_t.get("status")).lower()
        if status not in VALID_TRANSITION_STATUS:
            warnings.append(f"transitions[{src_b}->{dst_b}]: 非法 status={status!r}，回退为 'smooth'")
            status = "smooth"
        bridge = _clean_str(raw_t.get("missing_bridge"))
        if status != "smooth" and not bridge:
            warnings.append(
                f"transitions[{src_b}->{dst_b}]: status={status!r} 缺少 missing_bridge，已按防幻觉规则降级为 'smooth'"
            )
            status = "smooth"

        norm_transitions.append(
            {
                "src_block": src_b,
                "dst_block": dst_b,
                "from_sent": from_s,
                "to_sent": to_s,
                "status": status,
                "missing_bridge": bridge,
            }
        )

    # 3. semantic_defects
    norm_defects: List[Dict[str, Any]] = []
    for idx, raw_d in enumerate(_as_list(ir_data.get("semantic_defects"))):
        if not isinstance(raw_d, dict):
            warnings.append(f"semantic_defects[{idx}]: 跳过非字典条目")
            continue
        dtype = _clean_str(raw_d.get("defect_type")).upper()
        if dtype not in VALID_DEFECT_TYPES:
            warnings.append(f"semantic_defects[{idx}]: 剔除非法 defect_type={dtype!r}")
            continue
        raw_sids = [_clean_str(x) for x in _as_list(raw_d.get("sent_ids"))]
        kept_sids = []
        for s in raw_sids:
            if sid_ok(s):
                if s not in kept_sids:
                    kept_sids.append(s)
            elif s:
                warnings.append(f"semantic_defects[{idx}]: 剔除无效 sent_id={s!r}")
        if not kept_sids:
            warnings.append(f"semantic_defects[{idx}]: 剔除无有效 sent_ids 的缺陷条目 ({dtype})")
            continue

        bid = _clean_str(raw_d.get("block_id"))
        if bid and bid not in valid_block_ids:
            warnings.append(f"semantic_defects[{idx}]: block_id={bid!r} 不存在，已置空")
            bid = ""

        reason = _clean_str(raw_d.get("reason"))
        if not reason:
            warnings.append(f"semantic_defects[{idx}]: ({dtype}) 缺少 reason 说明，已跳过")
            continue

        norm_defects.append(
            {
                "defect_type": dtype,
                "sent_ids": kept_sids,
                "block_id": bid,
                "evidence_span": _clean_str(raw_d.get("evidence_span")),
                "reason": reason,
            }
        )

    normalized = {
        "schema_version": LOGIC_IR_VERSION,
        "paper_id": _clean_str(ir_data.get("paper_id") or (slice_packet or {}).get("paper_id")),
        "blocks": norm_blocks,
        "transitions": norm_transitions,
        "semantic_defects": norm_defects,
    }
    return normalized, warnings


def export_ir_skeleton(
    ir_data: Dict[str, Any],
    slice_packet: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """将完整的 logic-ir-v0.2 剥离修辞与冗余，导出为供独立 Verifier 审查的纯命题骨架."""
    ir, _ = validate_logic_ir(ir_data, slice_packet=slice_packet)

    noisy_sids: Set[str] = set()
    if isinstance(slice_packet, dict) and isinstance(slice_packet.get("sentences"), list):
        for s in slice_packet["sentences"]:
            if isinstance(s, dict) and s.get("extraction_noisy") and s.get("id"):
                noisy_sids.add(str(s["id"]).strip())

    skel_blocks: List[Dict[str, Any]] = []
    for blk in ir["blocks"]:
        skel_props = []
        for p in blk["propositions"]:
            skel_props.append(
                {
                    "prop_id": p["prop_id"],
                    "sent_id": p["sent_id"],
                    "role": p["role"],
                    "scope": p["scope"],
                    "claim": p["claim"],
                    "depends_on": list(p.get("depends_on") or []),
                    "parallel_items": list(p.get("parallel_items") or []),
                    "extraction_noisy": p["sent_id"] in noisy_sids,
                }
            )
        skel_blocks.append(
            {
                "block_id": blk["block_id"],
                "section": blk["section"],
                "goal": blk["goal"],
                "sent_ids": list(blk["sent_ids"]),
                "propositions": skel_props,
            }
        )

    adj_transitions: List[Dict[str, Any]] = []
    for i in range(len(skel_blocks) - 1):
        b1, b2 = skel_blocks[i], skel_blocks[i + 1]
        from_s = b1["sent_ids"][-1] if b1["sent_ids"] else ""
        to_s = b2["sent_ids"][0] if b2["sent_ids"] else ""
        from_scope = b1["propositions"][-1]["scope"] if b1["propositions"] else ""
        to_scope = b2["propositions"][0]["scope"] if b2["propositions"] else ""
        adj_transitions.append(
            {
                "src_block": b1["block_id"],
                "dst_block": b2["block_id"],
                "from_sent": from_s,
                "to_sent": to_s,
                "src_section": b1["section"],
                "dst_section": b2["section"],
                "from_scope": from_scope,
                "to_scope": to_scope,
                "involves_noisy": (from_s in noisy_sids or to_s in noisy_sids),
            }
        )

    return {
        "schema_version": "logic-skeleton-v0.1",
        "paper_id": ir["paper_id"],
        "noisy_sent_ids": sorted(noisy_sids),
        "blocks": skel_blocks,
        "adjacent_transitions": adj_transitions,
    }


def merge_verifier_patch(
    base_ir: Dict[str, Any],
    patch_data: Dict[str, Any],
    slice_packet: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """将独立对抗式 Verifier 的补丁 JSON（transitions / semantic_defects / proposition_updates）合并回 base_ir 并重新校验."""
    merged, _ = validate_logic_ir(base_ir, slice_packet=slice_packet)
    if not isinstance(patch_data, dict):
        return merged

    # 1. 可选 proposition_updates 覆盖（如修正 parallel_grounded 或 info_gain）
    updates_by_pid: Dict[str, Dict[str, Any]] = {}
    for upd in _as_list(patch_data.get("proposition_updates")):
        if isinstance(upd, dict) and upd.get("prop_id"):
            updates_by_pid[str(upd["prop_id"]).strip()] = upd
    if updates_by_pid:
        for blk in merged["blocks"]:
            for prop in blk["propositions"]:
                u = updates_by_pid.get(prop["prop_id"])
                if not u:
                    continue
                if "info_gain" in u and u["info_gain"] is not None:
                    prop["info_gain"] = u["info_gain"]
                if "parallel_grounded" in u and u["parallel_grounded"] is not None:
                    prop["parallel_grounded"] = bool(u["parallel_grounded"])
                if isinstance(u.get("parallel_items"), list):
                    prop["parallel_items"] = u["parallel_items"]

    # 2. transitions 按 (src_block, dst_block) 合并更新
    trans_by_pair: Dict[Tuple[str, str], Dict[str, Any]] = {
        (t["src_block"], t["dst_block"]): dict(t) for t in merged["transitions"]
    }
    ordered_pairs: List[Tuple[str, str]] = [(t["src_block"], t["dst_block"]) for t in merged["transitions"]]
    for tr in _as_list(patch_data.get("transitions")):
        if not isinstance(tr, dict):
            continue
        pair = (_clean_str(tr.get("src_block")), _clean_str(tr.get("dst_block")))
        if not pair[0] or not pair[1]:
            continue
        if pair not in trans_by_pair:
            ordered_pairs.append(pair)
            trans_by_pair[pair] = dict(tr)
        else:
            # 覆盖状态与桥梁说明，若补丁缺端点则沿用 base_ir 端点
            updated = dict(trans_by_pair[pair])
            for fld in ("from_sent", "to_sent", "status", "missing_bridge"):
                if tr.get(fld) not in (None, ""):
                    updated[fld] = tr[fld]
            if updated.get("status") == "smooth" and tr.get("status") == "smooth":
                updated["missing_bridge"] = ""
            trans_by_pair[pair] = updated
    merged["transitions"] = [trans_by_pair[p] for p in ordered_pairs]

    # 3. semantic_defects 合并去重
    existing_defects: List[Dict[str, Any]] = list(merged["semantic_defects"])
    seen_keys: Set[Tuple[str, Tuple[str, ...]]] = {
        (d["defect_type"], tuple(sorted(d["sent_ids"]))) for d in existing_defects
    }
    for df in _as_list(patch_data.get("semantic_defects")):
        if not isinstance(df, dict):
            continue
        dtype = _clean_str(df.get("defect_type")).upper()
        sids = tuple(sorted(_clean_str(x) for x in _as_list(df.get("sent_ids")) if _clean_str(x)))
        if (dtype, sids) in seen_keys:
            continue
        seen_keys.add((dtype, sids))
        existing_defects.append(df)
    merged["semantic_defects"] = existing_defects

    clean_merged, _ = validate_logic_ir(merged, slice_packet=slice_packet)
    return clean_merged
