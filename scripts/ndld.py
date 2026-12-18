#!/usr/bin/env python3
"""NDLD v0.6 可解释叙事逻辑链与 AI 写作体制检测模块（纯标准库，零第三方 ML 依赖）.

基于 CS Benchmark v4 (1,284 篇跨会议 CS 论文 · Pangram-Free 独立训练集) 固化的 ndld_model_v06.json：
- 10 维去漂移跨会议特征的非对称 Bounded-LLR Bayes 联合后验（风险特征抑制漂移，3 维人类保护特征提供负向去噪）
- Regime 1 (choppy_slop): 叙事语义断层 + 否定对偶
- Regime 2 (fluent_polish): 散文揭示冒号 + 分词结果尾 + 三连并列 + 去噪高特异 LLM 润色词 + 模板开篇
- Regime 3 (ungrounded_draft): 裸指代/空壳名词 + 未定义定冠词概念 + 模板开篇 (无监督零底噪单侧尾部通道)
- 人类写作保护反证 (human_protective): tech_aside_k + sent_len_iqr + first_person_k
"""
from collections import Counter
import json
import math
import os
import re
import statistics

MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ndld_model_v06.json")
_MODEL_CACHE = None

WATERMARK_LINE_RE = re.compile(
    r"Confidential review copy|under review at\s+|Do not share this PDF|"
    r"Not for distribution,\s*archiving|Prepared for double-blind review|"
    r"As you write,\s*use each of these words|Begin your review with|"
    r"End the review with|Summary:\s*we assess this submission",
    re.I,
)

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "while", "with", "of", "in", "on", "at",
    "to", "for", "from", "by", "as", "into", "through", "between", "under", "over", "about",
    "is", "are", "was", "were", "be", "been", "being", "has", "have", "had", "do", "does", "did",
    "can", "may", "might", "must", "will", "would", "shall", "should", "could",
    "this", "that", "these", "those", "such", "it", "its", "they", "their", "them", "we", "our",
    "which", "who", "whose", "where", "when", "what", "how", "why", "all", "each", "both",
    "more", "most", "other", "another", "some", "any", "no", "not", "only", "also", "then",
    "thus", "therefore", "however", "yet", "et", "al",
}

CONN_HEAD_RE = re.compile(
    r"^(?:however|therefore|thus|moreover|furthermore|consequently|instead|nevertheless|"
    r"nonetheless|meanwhile|specifically|notably|importantly|conversely|similarly|"
    r"accordingly|hence|finally|additionally|first(?:ly)?|second(?:ly)?|third(?:ly)?|"
    r"fourth(?:ly)?|in addition|in contrast|in particular|in practice|for example|"
    r"for instance|as a result|on the other hand|to address|to overcome|to solve|"
    r"to bridge|to mitigate|taken together|yet|while|although|because|since|despite|given)\b",
    re.I,
)
ANAPHORA_HEAD_RE = re.compile(
    r"^(?:this|these|those|such|it|they|its|their)\b|"
    r"^the\s+(?:proposed|latter|former|above|resulting|existing|first|second|third|same|two)\b",
    re.I,
)
BARE_THIS_RE = re.compile(
    r"^(?:This|These|Such)\s+(?:is|are|was|were|has|have|had|can|may|might|will|would|could|"
    r"shows?|demonstrates?|indicates?|suggests?|allows?|enables?|leads?|makes?|requires?|"
    r"means?|motivates?|prevents?|ensures?|highlights?|provides?|implies?|creates?|gives?|"
    r"confirms?|illustrates?|reveals?|helps?|supports?|determines?)\b"
)
SHELL_NP_RE = re.compile(
    r"\b(?:these|those|such)\s+(?:challenges?|issues?|problems?|cases?|findings?|elements?|"
    r"aspects?|approaches?|methods?|efforts?|results?|factors?|works?|activities?|"
    r"requirements?|mechanisms?|limitations?|observations?|developments?|settings?)\b|"
    r"\brelevant\s+(?:actions?|works?|terms?|provisions?|methods?|cases?)\b",
    re.I,
)
UNGROUNDED_DEF_RE = re.compile(
    r"\bthe\s+(?:proposed|complete|existing|underlying|resulting|relevant|associated|concrete)\s+"
    r"([a-z][a-z0-9\-]{2,}(?:\s+[a-z][a-z0-9\-]{2,})?)\b",
    re.I,
)

TIME_AUTHOR_RE = re.compile(
    r"^(?:"
    r"In\s+(?:19|20)\d{2}\b|"
    r"(?:Recently|Earlier|Later|Subsequently|Previously|Traditionally|Historically|Today|Nowadays),?\s+|"
    r"[A-Z][A-Za-z\-\u00c0-\u024f']+(?:\s+et\s+al\.?|\s+(?:and|&)\s+[A-Z][A-Za-z\-]+)?\s*\(\s*(?:19|20)\d{2}[a-z]?\s*\)|"
    r"\[\d+\]\s+[A-Z]|"
    r"(?:Earlier|Recent|Prior|Later|Subsequent|Several|Many|Previous)\s+(?:works?|studies|approaches|methods|tools|systems|efforts|researchers?)\b"
    r")"
)
SYSTEM_VERB_RE = re.compile(
    r"^(?:[A-Z][A-Za-z0-9\-³²]+\s+(?:proposes?|presents?|introduces?|develops?|extends?|uses?|focuses?|combines?|analyzes?|extracts?|summarizes?|adopts?|models?|builds?|designs?|studies?|investigates?|explores?|applies?|employs?|captures?|represents?|detects?|maps?|incorporates?|fine-tunes?|trains?|enables?|supports?|checks?|evaluates?|identifies?|traces?))\b"
)
DEMON_RE = re.compile(r"^(?:This|These|Those|Such|It|They)\b")
TRANS_PREP_RE = re.compile(
    r"^(?:However|Therefore|Thus|Hence|Moreover|Furthermore|Consequently|Instead|"
    r"Nevertheless|Nonetheless|Meanwhile|Specifically|Notably|Importantly|"
    r"Conversely|Similarly|Accordingly|Finally|Additionally|"
    r"First(?:ly)?|Second(?:ly)?|Third(?:ly)?|Fourth(?:ly)?|"
    r"In\s+(?:addition|contrast|particular|practice|turn|fact|this\s+(?:paper|work|study|section))|"
    r"For\s+(?:example|instance)|As\s+a\s+result|On\s+the\s+other\s+hand|"
    r"To\s+(?:address|overcome|solve|bridge|mitigate|achieve|capture|evaluate|further|this\s+end)|"
    r"Yet|While|Although|Though|Because|Since|Despite|Given|Under|With|Without|By|Across|Among|Within|Beyond|Through|After|Before)\b"
)
WE_RE = re.compile(r"^(?:We|Our)\b")
PART_LEAD_RE = re.compile(r"^[A-Z][a-z]+ing\b")
DEF_NP_RE = re.compile(r"^The\b")

REF_HEAD_RE = re.compile(
    r"(?:^|\n|\x0c)\s*(?:\d{1,2}\.?\s+|[IVX]{1,4}\.?\s+)?(?:References|REFERENCES|R\s*EFERENCES)\s*$",
    re.M,
)
CUTOFF_RE = re.compile(
    r"(?:^|\n|\x0c)\s*(?:\d{1,4}\s+)?(?:"
    r"Acknowledgments?|Acknowledgements?|Broader\s+Impact|Ethics\s+Statement|"
    r"Reproducibility\s+Statement|Appendix|Appendices|Supplementary"
    r")\b",
    re.I,
)

PROSE_AI_BUZZWORDS_RE = re.compile(
    r"\b(?:crucially|notably|importantly|ultimately|delve|delves|delving|tapestry|"
    r"underscore|underscores|pivotal|foster|fosters|leverage|leverages|leveraging|"
    r"seamlessly|seamless|holistic|intricate|nuanced|realm|myriad|multifaceted|"
    r"pervasive|indispensable|meticulously|paramount|cornerstone|bolster|bolsters|"
    r"compelling|testament|interplay)\b",
    re.I,
)
PROSE_PARTICIPLE_TAIL_RE = re.compile(
    r",\s+(?:making|leaving|limiting|undermining|weakening|raising|suggesting|"
    r"creating|ensuring|highlighting|demonstrating|resulting in|obscuring|"
    r"preventing|enabling|indicating|showing|yielding|exposing|curbing|"
    r"bridging|isolating|allowing|confirming)\b"
)
PROSE_NEG_PAR_RE = re.compile(
    r"\b(?:not\s+(?:only|merely|just)\b[^.?!]{3,80}\bbut\b|rather than\b|instead of\b|neither\b[^.?!]{3,60}\bnor\b)",
    re.I,
)
EMPTY_PROMO_RE = re.compile(
    r"\b(?:"
    r"pave(?:s|d)?\s+the\s+way|"
    r"bridge(?:s|d)?\s+(?:this|the)\s+gap|"
    r"play(?:s|ed)?\s+a\s+(?:crucial|pivotal|vital|critical|key)\s+role|"
    r"shed(?:s)?\s+light\s+on|"
    r"hold(?:s)?\s+(?:great\s+)?promise|"
    r"garnered\s+(?:significant|increasing|widespread|considerable)\s+attention|"
    r"in\s+recent\s+years|"
    r"paradigm\s+shift|"
    r"crucial\s+step\s+(?:forward|toward)|"
    r"remains?\s+(?:a\s+)?(?:critical|key|open|pressing|major)\s+challenge|"
    r"underscore(?:s|d)?\s+the\s+(?:importance|need|significance)|"
    r"opens?\s+up\s+(?:new\s+)?avenues?"
    r")\b",
    re.I,
)
PROSE_COLON_RE = re.compile(
    r"(?:^|[.!?]\s+|\n)([^.!?\n]{15,180}?):\s+([A-Za-z][A-Za-z0-9,\-\(\)\s]{8,})"
)
NON_PROSE_PREFIX_RE = re.compile(r"(?i)(?:https?|ftp|\bFig\.?|\bTable|\bEq\.?|\bSec\.?|\bAlgorithm|\bListing|\d)$")
RULE_OF_THREE_RE = re.compile(
    r"\b[a-z][a-z\-]{2,}(?:\s+[a-z][a-z\-]{2,}){0,2},\s+"
    r"[a-z][a-z\-]{2,}(?:\s+[a-z][a-z\-]{2,}){0,2},\s+and\s+"
    r"[a-z][a-z\-]{2,}(?:\s+[a-z][a-z\-]{2,}){0,2}\b"
)
CLAUDE_STYLE_RE = re.compile(
    r"(?i)\b(?:"
    r"operationaliz(?:e|es|ed|ing)|upshot|principled|systematically|comprehensive|"
    r"bridge\s+the\s+gap|paradigm|landscape|notably|importantly|critically|fundamentally|"
    r"interplay|nuanced|multifaceted|holistic|leverag(?:e|es|ing)|foster(?:s|ing)?|"
    r"underscor(?:e|es|ing)|bolster(?:s|ing)?|seamless(?:ly)?|intricate|pivotal|"
    r"compelling|realm|myriad|elucidat(?:e|es|ing)|delineat(?:e|es|ing)|substantiat(?:e|es|ing)"
    r")\b"
)
CLAUDE_STRICT_RE = re.compile(
    r"(?i)\b(?:"
    r"operationaliz(?:e|es|ed|ing)|upshot|bridge\s+the\s+gap|interplay|nuanced|"
    r"multifaceted|holistic|foster(?:s|ing)?|underscor(?:e|es|ing)|bolster(?:s|ing)?|"
    r"seamless(?:ly)?|intricate|pivotal|compelling|realm|myriad|"
    r"elucidat(?:e|es|ing)|delineat(?:e|es|ing)|substantiat(?:e|es|ing)|"
    r"delv(?:e|es|ing)|tapestry|cornerstone|indispensable|meticulously|paramount"
    r")\b"
)
TECH_ASIDE_RE = re.compile(
    r"(?i)\((?:e\.g\.|i\.e\.|cf\.|see\s+(?:sec\.|section|fig\.|figure|table|eq\.|appendix)|"
    r"respectively|hereafter|denoted\s+by|assuming|where\s+[a-z]\s*[=<>])"
)
FIRST_PERSON_RE = re.compile(r"(?i)\b(?:we|our|ours)\b")

# 风险维度元数据（不含人类保护维度，确保不混入 top_drivers 异常清单）
FEATURE_META = {
    "prose_colon_k": ("散文句中冒号揭示", "长从句后以冒号展开阐释的频次 (/1k词)", True),
    "adj_jaccard_low_ratio": ("相邻句话题断层率", "相邻句实词 Jaccard 重叠低于 0.08 的比例", True),
    "jump": ("叙事语义断层率", "相邻句既无实词重叠也无连接/回指词的比例", True),
    "rule_of_three_k": ("三连并列修辞密度", "`A, B, and C` 对称三元组短语密度 (/1k词)", True),
    "body_part_tail_k": ("逗号分词结果尾", "正文 `, making / , ensuring / , highlighting` (/1k词)", True),
    "body_neg_par_k": ("否定对偶模板", "正文 `not only...but / rather than / instead of` (/1k词)", True),
    "claude_style_strict_k": ("高特异 LLM 润色词密度", "正文去噪后 `operationalize / nuanced / interplay / delve...` (/1k词)", True),
    "claude_style_k": ("LLM 学术高频词密度(兼容)", "未去噪学术润色词总密度 (/1k词)", True),
    "ta": ("模板开篇占比", "Time/Author/System-Verb 开篇句占比", True),
    "vague": ("悬空裸指代密度", "This/These+动词 与 these issues 等空壳名词 (/1k词)", True),
    "undef": ("未定义概念密度", "首次出现未解释的 the proposed/complete... (/1k词)", True),
    "body_buzz_k": ("传统润色热词密度", "正文 `crucially / delve / leverage / seamlessly...` (/1k词)", True),
    "empty_promo_k": ("空洞宏大修辞", "叙事区 `pave the way / paradigm shift...` (/1k词)", True),
}

META_FILLER_RE = re.compile(
    r"\b(?:"
    r"we\s+refer\s+to\s+this\s+[\w\s\-]{1,25}\s+as|"
    r"the\s+rest\s+of\s+(?:the|this)\s+paper\s+is\s+organized|"
    r"this\s+section\s+is\s+organized\s+around|"
    r"section\s+\d+(?:\.\d+)?\s+(?:answers|introduces|presents|describes|reports|discusses)\s+the|"
    r"appendix\s+[A-Z0-9\.]+\s+(?:gives|reports|lists|records|summarizes|details|shows|compares|contains)"
    r")\b",
    re.I,
)
INFLATED_SIG_RE = re.compile(
    r"\b(?:testament\s+to|pivotal\s+(?:role|moment|step|advance)|evolving\s+landscape|paradigm\s+shift|"
    r"paves?\s+the\s+way\s+for|setting\s+the\s+stage\s+for|indelible\s+mark|broader\s+(?:shift|implications|landscape)|"
    r"underscores?\s+the\s+(?:importance|significance|potential))\b",
    re.I,
)
COPULA_AVOID_RE = re.compile(
    r"\b(?:serves?|stands?|acts?)\s+as\s+(?:a|an|the)\b|"
    r"\b(?:constitutes?|represents?)\s+(?:a|an)\s+(?:crucial|key|major|fundamental|novel|unified|promising|effective|powerful|essential|critical)\b|"
    r"\b(?:boasts?|features?)\s+(?:a|an)\b",
    re.I,
)

REGIME_LABELS = {
    "choppy_slop": "断层批产型 (Choppy / Negative-Parallelism)",
    "fluent_polish": "光滑润色型 (Fluent LLM Polish)",
    "ungrounded_draft": "悬空指代草稿型 (Ungrounded / Template Draft)",
}

NON_ACRONYM = {
    "FIG", "FIGS", "EQ", "EQS", "SEC", "SECS", "TAB", "TABLE", "ALGO", "ALG",
    "IEEE", "ACM", "ICLR", "ICML", "NEURIPS", "NIPS", "CVPR", "ACL", "EMNLP", "AAAI", "WWW",
    "GPU", "CPU", "TPU", "RAM", "ROM", "SSD", "HDD", "API", "URL", "URI", "PDF", "HTML",
    "JSON", "XML", "CSV", "HTTP", "HTTPS", "SQL", "CUDA", "POSIX",
    "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII",
    "US", "UK", "EU", "CN", "USA", "ET", "AL", "EG", "IE", "VS", "CF", "NO", "NA",
    "MUST", "CAN", "CANNOT", "TRUE", "FALSE", "NULL", "NONE", "YES", "OR", "AND", "NOT",
    "MIT", "BSD", "GPL", "LGPL", "AGPL",
}
ACR_FUNC_WORDS = {"a", "an", "the", "of", "for", "and", "in", "on", "to", "with", "by", "from", "as", "at", "or"}
PAREN_ACR_RE = re.compile(r"\(([A-Z][A-Za-z0-9\-]{1,7})\)")

REGIME_EVIDENCE_ORDER = {
    "ungrounded_draft": [
        "ungrounded_def_np", "bare_anaphora_or_shell", "semantic_jump",
        "prose_colon", "participle_tail", "neg_parallelism",
    ],
    "fluent_polish": [
        "prose_colon", "participle_tail", "rule_of_three", "claude_style",
        "empty_promo", "bare_anaphora_or_shell", "ungrounded_def_np",
        "neg_parallelism", "semantic_jump",
    ],
    "choppy_slop": [
        "semantic_jump", "neg_parallelism", "prose_colon",
        "bare_anaphora_or_shell", "ungrounded_def_np", "participle_tail",
        "rule_of_three", "claude_style", "empty_promo",
    ],
}

EVIDENCE_FEATURE_MAP = {
    "ungrounded_def_np": "undef",
    "bare_anaphora_or_shell": "vague",
    "semantic_jump": "jump",
    "participle_tail": "body_part_tail_k",
    "empty_promo": "empty_promo_k",
    "neg_parallelism": "body_neg_par_k",
    "prose_colon": "prose_colon_k",
    "rule_of_three": "rule_of_three_k",
    "claude_style": "claude_style_strict_k",
}

REGIME_CORE_EVIDENCE = {
    "ungrounded_draft": {"ungrounded_def_np", "bare_anaphora_or_shell"},
    "fluent_polish": {"prose_colon", "participle_tail", "rule_of_three"},
    "choppy_slop": {"neg_parallelism", "semantic_jump"},
}


def _qtile(vals, q):
    s = sorted(vals)
    return s[min(len(s) - 1, max(0, int(math.floor(q * len(s)))))]


def load_model():
    """延迟加载固化模型参数 ndld_model_v06.json."""
    global _MODEL_CACHE
    if _MODEL_CACHE is None:
        with open(MODEL_PATH, "r", encoding="utf-8") as f:
            _MODEL_CACHE = json.load(f)
    return _MODEL_CACHE


def _clip_snippet(s, limit=180):
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= limit else s[: limit - 3].rstrip() + "..."


def _sigmoid(z):
    z = max(-30.0, min(30.0, z))
    return 1.0 / (1.0 + math.exp(-z))


def _weighted_kde_density(x, weighted_pts, bw):
    if not weighted_pts:
        return 1e-5
    inv_2bw2 = 0.5 / (bw * bw)
    norm = 1.0 / (bw * math.sqrt(2.0 * math.pi))
    acc = 0.0
    for xi, wi in weighted_pts:
        d = x - xi
        if d * d * inv_2bw2 < 35.0:
            acc += wi * math.exp(-d * d * inv_2bw2)
    return max(norm * acc, 1e-5)


def clean_pdf_text(raw):
    lines = [ln for ln in raw.splitlines() if not WATERMARK_LINE_RE.search(ln)]
    t = "\n".join(lines)
    t = re.sub(r"[-\u00ad\ufffd]\s*\n\s*", "", t)
    t = re.sub(r"[\u00ad\ufffd]", "", t)
    t = re.sub(r"(?m)^\s*\d{1,3}\s*$", "", t)
    return t


def strip_refs(raw_text):
    ref_m = re.search(
        r"(?:^|\n|\x0c)\s*(?:\d{1,4}\s+)?(?:References|REFERENCES|R\s*EFERENCES)\s*\n",
        raw_text,
    )
    body = raw_text[: ref_m.start()] if ref_m else raw_text
    cut_m = CUTOFF_RE.search(body)
    if cut_m:
        body = body[: cut_m.start()]
    body = re.sub(r"(?m)^\s*\d{1,4}\s+", "", body)
    body = re.sub(r"[-\u00ad\ufffd]\s*\n\s*", "", body)
    return re.sub(r"\s+", " ", body).strip()


_STRICT_REF_LINE_RE = re.compile(
    r"(?im)^\s*(?:[0-9IVX]+\.?\s+)?(?:references|bibliography|acknowledg(?:e)?ments?)\s*$"
)
_BRACKET_REF_START_RE = re.compile(r"(?m)^\s*\[1\]\s+[A-Z]")


def _strip_refs_strict(text):
    """Strip trailing references/bibliography safely without cutting early body text."""
    L = len(text)
    cut = L
    for m in _STRICT_REF_LINE_RE.finditer(text):
        if m.start() > L * 0.45:
            cut = min(cut, m.start())
            break
    m2 = REF_HEAD_RE.search(text)
    if m2 and m2.start() > L * 0.45:
        cut = min(cut, m2.start())
    if cut == L:
        for m in _BRACKET_REF_START_RE.finditer(text):
            if m.start() > L * 0.55 and "[2]" in text[m.start() : m.start() + 1500]:
                cut = m.start()
                break
    return text[:cut]


def slice_narrative_section(cleaned):
    abs_m = re.search(r"(?:^|\n|\x0c)\s*(?:Abstract|ABSTRACT)\b", cleaned)
    if abs_m:
        start = abs_m.start()
    else:
        im = re.search(r"(?:^|\n|\x0c)\s*(?:1(?:\.0)?\s+|I\.\s+)(?:Introduction|INTRODUCTION)\b", cleaned)
        start = max(0, im.start() - 1200) if im else 0

    end_kw_re = re.compile(
        r"(?:^|\n|\x0c)\s*(?:\d{1,2}(?:\.\d+)?\.?\s+|[IVX]{1,4}\.\s+)?"
        r"(?:Task\s+and\s+Method|Methodology|Method|Proposed\s+(?:Method|Framework|Approach|System)|"
        r"System\s+(?:Design|Overview|Architecture|Model)|Approach|Framework|Problem\s+(?:Formulation|Statement|Setup)|"
        r"Preliminaries|Architecture|Experimental\s+Setup|Evaluation|Experiments|References|REFERENCES)\b",
        re.I,
    )
    sec3_re = re.compile(
        r"(?:^|\n|\x0c)\s*(?:3\.?|III\.?)\s+(?!(?:Related|Background)\b)[A-Z][A-Za-z0-9\-\s,:&]{2,55}$",
        re.M,
    )
    candidates = []
    for rx in (end_kw_re, sec3_re):
        for m in rx.finditer(cleaned, pos=start + 180):
            line_end = cleaned.find("\n", m.start())
            line = cleaned[m.start() : (line_end if line_end != -1 else m.start() + 80)].strip()
            if 3 <= len(line) <= 75 and not line.endswith("."):
                candidates.append(m.start())
                break
            elif 3 <= len(line) <= 65 and re.match(r"^(?:\d|I|Task|Method|Prelim|Problem|Approach)", line, re.I):
                candidates.append(m.start())
                break
    if candidates:
        end_pos = min(candidates)
    else:
        ref_m = REF_HEAD_RE.search(cleaned)
        cap = ref_m.start() if ref_m else len(cleaned)
        end_pos = start + int((cap - start) * 0.40)

    return cleaned[start:end_pos]


def split_sentences(text):
    t = re.sub(r"\n+", " ", text)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"(\d)\.(\d)", r"\1<DOT>\2", t)
    for abbr in (
        "et al", "Fig", "Figs", "Eq", "Eqs", "Sec", "Secs", "Table", "Tables",
        "e.g", "i.e", "vs", "No", "Inc", "Ltd", "Co", "v", "cf", "Dr", "Prof",
        "U.S", "St", "Art", "Vol", "pp", "al",
    ):
        t = re.sub(rf"\b({re.escape(abbr)})\.", r"\1<DOT>", t)
    t = re.sub(r"\b([A-Z])\.", r"\1<DOT>", t)
    raw_sents = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", t)
    sents = []
    for s in raw_sents:
        s_clean = s.replace("<DOT>", ".").strip()
        s_clean = re.sub(r"^(?:Abstract|Introduction|Background\s+and\s+Related\s+Work|Related\s+Work)\s+", "", s_clean)
        if len(re.findall(r"[A-Za-z]+", s_clean)) >= 5:
            sents.append(s_clean)
    return sents


def _content_words(s):
    return {w.lower() for w in re.findall(r"[A-Za-z][a-z\-]{2,}", s) if w.lower() not in STOPWORDS}


def _classify_opener(s):
    if TIME_AUTHOR_RE.search(s):
        return "TIME_AUTHOR_WORK"
    if SYSTEM_VERB_RE.search(s):
        return "SYSTEM_VERB"
    if WE_RE.search(s):
        return "WE_ACTION"
    if DEMON_RE.search(s):
        return "DEMONSTRATIVE"
    if TRANS_PREP_RE.search(s):
        return "TRANSITION_PREP"
    if PART_LEAD_RE.search(s):
        return "PARTICIPLE_LEAD"
    if DEF_NP_RE.search(s):
        return "DEF_NP"
    return "OTHER"


def _extract_features_and_evidence(raw_text):
    cleaned = clean_pdf_text(raw_text)
    narr_txt = slice_narrative_section(cleaned)
    body_txt = strip_refs(raw_text)

    narr_sents = split_sentences(narr_txt)
    body_sents = split_sentences(body_txt)

    words_n = sum(len(re.findall(r"[A-Za-z]+", s)) for s in narr_sents)
    narr_word_cnt = max(len(re.findall(r"[A-Za-z]+", narr_txt)), 100)
    body_word_cnt = max(len(re.findall(r"[A-Za-z]+", body_txt)), 200)
    n_k_sent = max(words_n / 1000.0, 0.1)
    nk = narr_word_cnt / 1000.0
    bk = body_word_cnt / 1000.0

    # 1. 语义断层跳变 + 相邻话题失连 + 例句
    jumps = 0
    low_jac = 0
    jump_examples = []
    for a, b in zip(narr_sents, narr_sents[1:]):
        ca_w, cb_w = _content_words(a), _content_words(b)
        if ca_w and cb_w:
            jacc = len(ca_w & cb_w) / len(ca_w | cb_w)
        else:
            jacc = 0.0
        if jacc < 0.08:
            low_jac += 1
        if ca_w and cb_w and jacc < 0.06 and not CONN_HEAD_RE.search(b) and not ANAPHORA_HEAD_RE.search(b):
            jumps += 1
            if len(jump_examples) < 2:
                jump_examples.append(f"\"{_clip_snippet(a, 78)}\" -> \"{_clip_snippet(b, 85)}\"")
    jump = round(jumps / max(1, len(narr_sents) - 1), 3)
    adj_jaccard_low_ratio = round(low_jac / max(1, len(narr_sents) - 1), 3)

    # 2. 句首结构熵 & 模板开篇占比
    slots = [_classify_opener(s) for s in narr_sents]
    cnt = Counter(slots)
    ent = -sum((c / len(slots)) * math.log2(c / len(slots)) for c in cnt.values() if c > 0)
    ent_norm = round(ent / math.log2(8), 3)
    inv_ent = round(1.0 - ent_norm, 4)
    ta_sys_flags = [sl in ("TIME_AUTHOR_WORK", "SYSTEM_VERB") for sl in slots]
    ta = round(sum(ta_sys_flags) / max(len(slots), 1), 3)

    # 3. 裸指代 / 空壳名词 & 未定义定冠词概念 + 例句
    bare_shell_examples = []
    bare_cnt = 0
    shell_cnt = 0
    for s in narr_sents:
        is_bare = bool(BARE_THIS_RE.search(s))
        sh_hits = SHELL_NP_RE.findall(s)
        if is_bare:
            bare_cnt += 1
        shell_cnt += len(sh_hits)
        if (is_bare or sh_hits) and len(bare_shell_examples) < 3:
            tag = "[Bare-This]" if is_bare else f"[{sh_hits[0]}]"
            bare_shell_examples.append(f"{tag} {_clip_snippet(s)}")
    vague = round((bare_cnt + shell_cnt) / n_k_sent, 2)

    intro_half = narr_sents[: max(8, int(len(narr_sents) * 0.5))]
    seen_phrases = set()
    ungrounded_cnt = 0
    ungrounded_examples = []
    for idx, s in enumerate(intro_half):
        for gm in UNGROUNDED_DEF_RE.finditer(s):
            phrase = gm.group(0).lower()
            head = gm.group(1).lower().split()[-1]
            if phrase in seen_phrases or len(head) <= 3:
                continue
            seen_phrases.add(phrase)
            prev_txt = " ".join(intro_half[max(0, idx - 2) : idx]).lower()
            if not re.search(rf"\b{re.escape(head[:5])}", prev_txt):
                ungrounded_cnt += 1
                if len(ungrounded_examples) < 3:
                    ungrounded_examples.append(f"[{gm.group(0)}] {_clip_snippet(s)}")
    undef = round(ungrounded_cnt / n_k_sent, 2)

    # 4. 正文润色腔 + 叙事区空洞修辞 + v0.5 跨源修辞/结构特征 + 例句
    part_cnt = len(PROSE_PARTICIPLE_TAIL_RE.findall(body_txt))
    neg_cnt = len(PROSE_NEG_PAR_RE.findall(body_txt))
    buzz_cnt = len(PROSE_AI_BUZZWORDS_RE.findall(body_txt))
    promo_cnt = len(EMPTY_PROMO_RE.findall(narr_txt))

    body_clean = strip_refs(cleaned)
    bk_clean = max(len(re.findall(r"[A-Za-z]+", body_clean)), 200) / 1000.0
    rule3_hits = list(RULE_OF_THREE_RE.finditer(body_clean))
    claude_hits = list(CLAUDE_STYLE_RE.finditer(body_clean))
    claude_strict_hits = list(CLAUDE_STRICT_RE.finditer(body_clean))

    body_raw = _strip_refs_strict(cleaned)
    bk_raw = max(len(re.findall(r"[A-Za-z]+", body_raw)), 200) / 1000.0
    body_one = re.sub(r"\s+", " ", body_raw)
    prose_colon_cnt = 0
    prose_colon_examples = []
    for m in PROSE_COLON_RE.finditer(body_one):
        left = m.group(1).strip()
        right = m.group(2).strip()
        if NON_PROSE_PREFIX_RE.search(left):
            continue
        if len(re.findall(r"[A-Za-z]+", left)) >= 4 and len(re.findall(r"[A-Za-z]+", right)) >= 3:
            prose_colon_cnt += 1
            if len(prose_colon_examples) < 2:
                prose_colon_examples.append(_clip_snippet(m.group(0)))

    tech_aside_k = round(len(TECH_ASIDE_RE.findall(body_raw)) / bk_raw, 3)
    first_person_k = round(len(FIRST_PERSON_RE.findall(body_raw)) / bk_raw, 3)
    narr_wc = [len(re.findall(r"[A-Za-z]+", s)) for s in narr_sents]
    sent_len_iqr = round(float(_qtile(narr_wc, 0.75) - _qtile(narr_wc, 0.25)), 2) if narr_wc else 0.0

    body_part_tail_k = round(part_cnt / bk, 3)
    body_neg_par_k = round(neg_cnt / bk, 3)
    body_buzz_k = round(buzz_cnt / bk, 3)
    empty_promo_k = round(promo_cnt / nk, 3)
    prose_colon_k = round(prose_colon_cnt / bk_raw, 3)
    rule_of_three_k = round(len(rule3_hits) / bk_clean, 3)
    claude_style_k = round(len(claude_hits) / bk_clean, 3)
    claude_style_strict_k = round(len(claude_strict_hits) / bk_clean, 3)

    body_sents_ge6 = [s for s in body_sents if len(re.findall(r"[A-Za-z]+", s)) >= 6]
    sent_lens = [len(re.findall(r"[A-Za-z]+", s)) for s in body_sents_ge6]
    if len(sent_lens) >= 10:
        mean_l = sum(sent_lens) / len(sent_lens)
        cv = statistics.pstdev(sent_lens) / max(mean_l, 1.0)
        sent_len_uniformity = round(1.0 - cv, 4)
    else:
        sent_len_uniformity = 0.0

    part_examples = []
    neg_examples = []
    rule3_examples = []
    claude_examples = []
    for s in body_sents:
        if len(part_examples) < 2 and PROSE_PARTICIPLE_TAIL_RE.search(s):
            part_examples.append(_clip_snippet(s))
        if len(neg_examples) < 2 and PROSE_NEG_PAR_RE.search(s):
            neg_examples.append(_clip_snippet(s))
        if len(rule3_examples) < 2 and RULE_OF_THREE_RE.search(s):
            rule3_examples.append(_clip_snippet(s))
        if len(claude_examples) < 2 and CLAUDE_STRICT_RE.search(s):
            claude_examples.append(_clip_snippet(s))
    if not claude_examples:
        for s in body_sents:
            if len(claude_examples) < 2 and CLAUDE_STYLE_RE.search(s):
                claude_examples.append(_clip_snippet(s))

    promo_examples = []
    for s in narr_sents:
        if len(promo_examples) < 2 and EMPTY_PROMO_RE.search(s):
            promo_examples.append(_clip_snippet(s))

    feats = {
        "prose_colon_k": prose_colon_k,
        "adj_jaccard_low_ratio": adj_jaccard_low_ratio,
        "jump": jump,
        "inv_ent": inv_ent,
        "ta": ta,
        "vague": vague,
        "undef": undef,
        "rule_of_three_k": rule_of_three_k,
        "body_part_tail_k": body_part_tail_k,
        "body_neg_par_k": body_neg_par_k,
        "claude_style_strict_k": claude_style_strict_k,
        "claude_style_k": claude_style_k,
        "body_buzz_k": body_buzz_k,
        "empty_promo_k": empty_promo_k,
        "sent_len_uniformity": sent_len_uniformity,
        "tech_aside_k": tech_aside_k,
        "sent_len_iqr": sent_len_iqr,
        "first_person_k": first_person_k,
    }
    evidence = {}
    if bare_shell_examples:
        evidence["bare_anaphora_or_shell"] = bare_shell_examples
    if ungrounded_examples:
        evidence["ungrounded_def_np"] = ungrounded_examples
    if prose_colon_examples:
        evidence["prose_colon"] = prose_colon_examples
    if part_examples:
        evidence["participle_tail"] = part_examples
    if rule3_examples:
        evidence["rule_of_three"] = rule3_examples
    if claude_examples:
        evidence["claude_style"] = claude_examples
    if neg_examples:
        evidence["neg_parallelism"] = neg_examples
    if promo_examples:
        evidence["empty_promo"] = promo_examples
    if jump_examples:
        evidence["semantic_jump"] = jump_examples

    return feats, evidence, words_n, len(narr_sents)


def _human_percentile(val, sorted_vals, human_p50):
    if not sorted_vals:
        return 50
    if val <= 0.0 and human_p50 <= 0.0:
        return 0
    le_cnt = sum(1 for x in sorted_vals if x <= val)
    return int(round(100.0 * le_cnt / len(sorted_vals)))


def _strip_figures_tables_for_acronyms(raw_text):
    """清理行号并过滤 Figure/Table 标题及其邻近短框图/单元格行，减少排版提前出现导致的误报."""
    lines = raw_text.splitlines()
    kept = []
    skip_table_block = False
    short_buf = []

    def _flush_short_buf():
        nonlocal short_buf
        # 连续 >= 2 行短标签且均无句末标点，判为框图/表格内部文字并丢弃
        if len(short_buf) == 1:
            kept.append(short_buf[0])
        short_buf = []

    for ln in lines:
        s = ln.strip()
        if not s:
            _flush_short_buf()
            skip_table_block = False
            continue
        if re.fullmatch(r"\d{1,4}", s):
            continue
        ln2 = re.sub(r"^\s*\d{3,4}\s+", "", ln)
        ln2 = re.sub(r"\s+\d{3,4}\s*$", "", ln2).strip()
        if not ln2:
            continue

        # Figure X: ... 在框图之后，丢弃紧邻的 short_buf 及整行 Figure caption
        if re.match(r"^(?:Figure|Fig\.?|Algorithm)\s+\d+\s*[:\.]", ln2, re.I):
            short_buf = []
            skip_table_block = False
            continue
        # Table X: ... 在表格之前，丢弃表标题及后续无正常句末标点的短表格行
        if re.match(r"^Table\s+\d+\s*[:\.]", ln2, re.I):
            _flush_short_buf()
            skip_table_block = True
            continue
        if skip_table_block:
            if len(re.findall(r"[A-Za-z]+", ln2)) >= 11 and ln2.endswith("."):
                skip_table_block = False
            else:
                continue

        # 判断是否为无句末标点且不似章节标题的短标签碎片行
        is_heading = bool(re.match(r"^(?:\d+(?:\.\d+)*|[IVX]+|[A-Z](?:\.\d+)?)\s+[A-Z]", ln2))
        w_cnt = len(re.findall(r"[A-Za-z]+", ln2))
        if not is_heading and w_cnt <= 5 and not re.search(r"[.!?;:,]$", ln2):
            short_buf.append(ln2)
        else:
            _flush_short_buf()
            kept.append(ln2)

    _flush_short_buf()
    t = "\n".join(kept)
    return re.sub(r"[-\u00ad\ufffd]\s*\n\s*", "", t)


def _match_schwartz_hearst(acr, left_ctx):
    seg = re.split(r"[.!?;:\[\]()]", left_ctx)[-1]
    seg = re.sub(r"\s+", " ", seg).strip(" ,-\"'")
    if not seg:
        return None
    words = seg.split()
    if len(words) < 2:
        return None
    window = words[-min(len(words), len(acr) + 4) :]

    acr_clean = re.sub(r"[^A-Za-z0-9]", "", acr)
    if len(acr_clean) < 2 or sum(1 for c in acr_clean if c.isupper()) < 2:
        return None
    if acr_clean.upper() in NON_ACRONYM:
        return None

    def _align(acr_s):
        w_idx = len(window) - 1
        c_idx = len(acr_s) - 1
        matched_words = []
        while c_idx >= 0 and w_idx >= 0:
            w = re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9]+$", "", window[w_idx])
            wl = w.lower()
            if not wl:
                w_idx -= 1
                continue
            ch = acr_s[c_idx].lower()
            if wl[0] == ch:
                matched_words.append(w_idx)
                c_idx -= 1
                w_idx -= 1
            elif c_idx > 0 and ch in wl[1:] and (not matched_words or matched_words[-1] != w_idx):
                pos = wl.rfind(ch)
                matched_words.append(w_idx)
                c_idx -= 1
                while c_idx >= 0 and pos > 0:
                    prev_ch = acr_s[c_idx].lower()
                    npos = wl.rfind(prev_ch, 0, pos)
                    if npos >= 0:
                        pos = npos
                        c_idx -= 1
                    else:
                        break
                w_idx -= 1
            elif wl in ACR_FUNC_WORDS and matched_words:
                w_idx -= 1
            else:
                return None
        if c_idx >= 0 or not matched_words:
            return None
        start_idx = matched_words[-1]
        first_w = re.sub(r"^[^A-Za-z0-9]+", "", window[start_idx]).lower()
        if not first_w or first_w[0] != acr_s[0].lower():
            return None
        span_len = len(window) - start_idx
        if span_len > len(acr_s) + 3 or span_len < 2:
            return None
        return " ".join(window[start_idx:])

    res = _align(acr_clean)
    if res is None and acr_clean.endswith("s") and len(acr_clean) >= 3:
        res = _align(acr_clean[:-1])
    return res


def check_acronym_hygiene(raw_text):
    """零扣分缩略词正文重复定义自查（严格剥离参考文献/图表/Abstract）."""
    if not raw_text:
        return {"preused_in_prose": [], "redefined_in_body": []}

    cleaned = _strip_figures_tables_for_acronyms(raw_text)
    main_txt = _strip_refs_strict(cleaned)
    app_m = re.search(
        r"(?:^|\n|\x0c)\s*(?:Acknowledgments?|Acknowledgements?|Appendix\s+[A-Z]|A\s+AI\s+Application|A\s+ADDITIONAL)\b",
        main_txt,
    )
    if app_m and app_m.start() > len(main_txt) * 0.45:
        main_txt = main_txt[: app_m.start()]

    intro_m = re.search(
        r"(?i)(?:^|\n|\x0c)\s*(?:(?:1(?:\.0)?|I)\.?\s+)?I\s*N\s*T\s*R\s*O\s*D\s*U\s*C\s*T\s*I\s*O\s*N\b",
        main_txt,
    )
    if intro_m and intro_m.start() < len(main_txt) * 0.35:
        body_txt = main_txt[intro_m.end() :]
    else:
        body_txt = main_txt
    body_one = re.sub(r"\s+", " ", body_txt)

    by_norm = {}
    for m in PAREN_ACR_RE.finditer(body_one):
        acr = m.group(1)
        left = body_one[max(0, m.start() - 120) : m.start()]
        lf = _match_schwartz_hearst(acr, left)
        if not lf:
            continue
        norm = acr[:-1] if (acr.endswith("s") and len(acr) >= 4 and acr[:-1].isupper()) else acr
        by_norm.setdefault(norm, []).append({
            "acr": acr,
            "long_form": lf,
            "pos": m.start(),
            "snippet": _clip_snippet(body_one[max(0, m.start() - 55) : min(len(body_one), m.end() + 45)], 140),
        })

    redefined = []
    for norm, ds in by_norm.items():
        if len(ds) >= 3:
            redefined.append({
                "acronym": norm,
                "count": len(ds),
                "severity": "high" if len(ds) >= 4 else "watch",
                "snippets": [d["snippet"] for d in ds[:3]],
            })

    redefined.sort(key=lambda x: x["count"], reverse=True)
    return {
        "preused_in_prose": [],
        "redefined_in_body": redefined[:5],
    }


def check_metadiscourse_fillers(raw_text):
    """零扣分冗余元话语/导读口水句检测（References 之前，与人类 P90=0.272/1k 对照）."""
    if not raw_text:
        return {"flagged": False, "count": 0, "per_1k": 0.0, "human_p90": 0.272, "snippets": []}
    body_txt = strip_refs(raw_text)
    body_words = max(len(re.findall(r"[A-Za-z]+", body_txt)), 200)
    bk = body_words / 1000.0
    hits = list(META_FILLER_RE.finditer(body_txt))
    per_1k = round(len(hits) / bk, 3)
    snippets = []
    for m in hits[:4]:
        ctx = body_txt[max(0, m.start() - 35) : min(len(body_txt), m.end() + 75)]
        snippets.append(f"[{m.group(0)}] {_clip_snippet(ctx, 145)}")
    return {
        "flagged": (len(hits) >= 3 and per_1k >= 0.8),
        "count": len(hits),
        "per_1k": per_1k,
        "human_p90": 0.272,
        "snippets": snippets,
    }


def _collect_hygiene_hits(body_txt, pattern, bk, min_count, min_per_1k, human_p90):
    """统计零扣分写作规范命中次数、千词密度及上下文片段."""
    hits = list(pattern.finditer(body_txt))
    per_1k = round(len(hits) / bk, 3)
    snippets = []
    for m in hits[:3]:
        ctx = body_txt[max(0, m.start() - 35) : min(len(body_txt), m.end() + 75)]
        snippets.append(f"[{m.group(0)}] {_clip_snippet(ctx, 145)}")
    return {
        "flagged": (len(hits) >= min_count and per_1k >= min_per_1k),
        "count": len(hits),
        "per_1k": per_1k,
        "human_p90": human_p90,
        "snippets": snippets,
    }


def check_rhetorical_hygiene(raw_text):
    """零扣分宏大修辞与系动词回避自查（严格不参与评分，仅作精修提示）."""
    empty_sig = {"flagged": False, "count": 0, "per_1k": 0.0, "human_p90": 0.0, "snippets": []}
    empty_cop = {"flagged": False, "count": 0, "per_1k": 0.0, "human_p90": 0.187, "snippets": []}
    if not raw_text:
        return {"inflated_significance": empty_sig, "copula_avoidance": empty_cop}
    body_txt = strip_refs(clean_pdf_text(raw_text))
    body_words = max(len(re.findall(r"[A-Za-z]+", body_txt)), 200)
    bk = body_words / 1000.0
    return {
        "inflated_significance": _collect_hygiene_hits(
            body_txt, INFLATED_SIG_RE, bk, min_count=2, min_per_1k=0.35, human_p90=0.0
        ),
        "copula_avoidance": _collect_hygiene_hits(
            body_txt, COPULA_AVOID_RE, bk, min_count=4, min_per_1k=0.8, human_p90=0.187
        ),
    }


def check_writing_hygiene(raw_text):
    """汇总缩略词一致性、冗余元话语与宏大修辞自查（均严格不扣分）."""
    acr = check_acronym_hygiene(raw_text)
    meta = check_metadiscourse_fillers(raw_text)
    rhet = check_rhetorical_hygiene(raw_text)
    return {
        "preused_in_prose": acr.get("preused_in_prose") or [],
        "redefined_in_body": acr.get("redefined_in_body") or [],
        "metadiscourse_fillers": meta,
        "rhetorical_hygiene": rhet,
    }


def _build_advice(dom_key, drivers):
    over_p90 = {d["feature"] for d in drivers if d["value"] > d["human_p90"]}
    advice_map = {
        "ungrounded_draft": (
            "指代与概念接地：检查句首裸指代（This shows / These issues）并补全核心名词所指对象；"
            "首次使用 `the proposed/complete ...` 等定冠词短语前先给出显式定义或来源锚点。"
        ),
        "fluent_polish": (
            "去润色套话精修：拆解高频 `, making / , ensuring / , highlighting` 逗号分词结果尾，"
            "删除 `crucially / delve / pave the way / paradigm shift` 等空洞修辞并打破匀速句长连排，改写为具体的因果、机制或数值对比句。"
        ),
        "choppy_slop": (
            "叙事连贯与句式节奏：为词汇断层处补充显式逻辑连接词（however / therefore / specifically）或实体衔接；"
            "减少成堆的 `not only...but / rather than` 对偶排比与单一句首模板开篇。"
        ),
    }
    needed = [dom_key]
    if over_p90 & {"vague", "undef"} and "ungrounded_draft" not in needed:
        needed.append("ungrounded_draft")
    if over_p90 & {"prose_colon_k", "body_part_tail_k", "rule_of_three_k", "claude_style_strict_k", "claude_style_k", "body_buzz_k", "empty_promo_k"} and "fluent_polish" not in needed:
        needed.append("fluent_polish")
    if over_p90 & {"jump", "adj_jaccard_low_ratio", "body_neg_par_k"} and "choppy_slop" not in needed:
        needed.append("choppy_slop")
    return [advice_map[k] for k in needed[:3]]


def analyze_narrative_discourse(raw_text, model=None):
    """运行可解释 NDLD v0.6 非对称 Bounded-LLR Bayes 三体制叙事检测，返回概率、分级与原文定位证据."""
    if not raw_text:
        return {"skipped": True, "skip_reason": "empty_text", "model_version": "ndld-v0.6"}

    cjk_cnt = len(re.findall(r"[\u4e00-\u9fff]", raw_text[:4000]))
    if cjk_cnt > 120:
        return {"skipped": True, "skip_reason": "non_english_primary", "model_version": "ndld-v0.6"}

    total_alpha = len(re.findall(r"[A-Za-z]+", raw_text))
    if total_alpha < 300:
        return {
            "skipped": True,
            "skip_reason": f"insufficient_text({total_alpha}w<300)",
            "model_version": "ndld-v0.6",
        }

    feats, evidence, narr_words, narr_sents = _extract_features_and_evidence(raw_text)
    if narr_words < 120 or narr_sents < 6:
        return {
            "skipped": True,
            "skip_reason": f"insufficient_narrative({narr_words}w,{narr_sents}s)",
            "model_version": "ndld-v0.6",
        }

    if model is None:
        model = load_model()

    # 非对称 Bounded-LLR Bayes 联合后验（免疫单维 outlier 与年代漂移，同时吸收人类保护反证）
    bayes_cfg = model["bayes"]
    tau_pos = bayes_cfg["tau_pos"]
    tau_neg = bayes_cfg["tau_neg"]
    feat_bounds = bayes_cfg.get("feature_bounds") or {}
    alpha = bayes_cfg["alpha"]
    feature_llrs = {}
    z_total = 0.0
    for f in model["feats"]:
        x = feats[f]
        bw = bayes_cfg["bandwidths"][f]
        neg_pts = [(v, 1.0 / len(bayes_cfg["neg_samples"][f])) for v in bayes_cfg["neg_samples"][f]]
        p_h = _weighted_kde_density(x, neg_pts, bw)
        p_a = _weighted_kde_density(x, bayes_cfg["pos_samples"][f], bw)
        lo, hi = feat_bounds.get(f, (-tau_neg, tau_pos))
        llr = max(lo, min(hi, math.log(p_a / p_h)))
        feature_llrs[f] = round(llr, 4)
        z_total += llr

    p_bayes = _sigmoid(alpha * z_total)
    pos_c = sum(max(0.0, feature_llrs.get(f, 0.0)) for f in ("jump", "adj_jaccard_low_ratio", "body_neg_par_k"))
    pos_f = sum(
        max(0.0, feature_llrs.get(f, 0.0))
        for f in ("prose_colon_k", "body_part_tail_k", "rule_of_three_k", "claude_style_strict_k", "claude_style_k", "ta")
    )
    if pos_c + pos_f > 0.0:
        p1 = p_bayes * (pos_c / (pos_c + pos_f))
        p2 = p_bayes * (pos_f / (pos_c + pos_f))
    else:
        p1 = 0.5 * p_bayes
        p2 = 0.5 * p_bayes

    # Regime 3: 零底噪单侧指代悬空通道
    r3_cfg = model["r3"]
    z_tot = 0.0
    for f in r3_cfg["feats"]:
        st = r3_cfg["stats"][f]
        z_tot += min(r3_cfg["z_cap"], max(0.0, (feats[f] - st["q90"]) / st["scale"]))
    if z_tot <= r3_cfg["max_neg_z3"]:
        p3 = 0.0
    else:
        raw_sig = _sigmoid(r3_cfg["slope"] * (z_tot - r3_cfg["c3"]))
        p3 = max(0.0, min(1.0, (raw_sig - r3_cfg["floor"]) / (1.0 - r3_cfg["floor"])))

    risk_prob = round(1.0 - (1.0 - p_bayes) * (1.0 - p3), 4)
    th = model["thresholds"]
    if risk_prob >= th["high"]:
        risk_tier = "HIGH"
    elif risk_prob >= th["review"]:
        risk_tier = "REVIEW"
    else:
        risk_tier = "LOW"

    regimes = {
        "choppy_slop": round(p1, 4),
        "fluent_polish": round(p2, 4),
        "ungrounded_draft": round(p3, 4),
    }
    dom_key = max(regimes, key=lambda k: regimes[k])

    # Top drivers（按正向 LLR + 超人类 P90 排序，确保高驱动因素排在前面）
    drivers = []
    href = model["human_ref"]
    for f, (lbl_zh, desc_zh, _) in FEATURE_META.items():
        val = feats[f]
        ref = href[f]
        pct = _human_percentile(val, ref["sorted_vals"], ref["p50"])
        ratio_p90 = round(val / ref["p90"], 2) if ref["p90"] > 0 else (2.0 if val > 0 else 0.0)
        drivers.append({
            "feature": f,
            "label_zh": lbl_zh,
            "desc": desc_zh,
            "value": val,
            "human_p50": ref["p50"],
            "human_p90": ref["p90"],
            "human_percentile": pct,
            "ratio_to_p90": ratio_p90,
            "llr": feature_llrs.get(f, 0.0),
        })
    drivers.sort(
        key=lambda d: (d["llr"] > 0.3, d["value"] > d["human_p90"], d["llr"], d["human_percentile"], d["ratio_to_p90"]),
        reverse=True,
    )
    over_p90 = [d for d in drivers if d["value"] > d["human_p90"]]
    if len(over_p90) >= 3:
        top_drivers = over_p90[:4]
    else:
        seen_f = {d["feature"] for d in over_p90}
        extra = [d for d in drivers if d["feature"] not in seen_f and d["value"] > 0 and d["human_percentile"] >= 55]
        top_drivers = (over_p90 + extra)[:3]
        if len(top_drivers) < 3:
            top_drivers = drivers[:3]

    # 按主导体制排序 evidence_snippets，并过滤掉未超人类 P90 的非核心噪音例句
    over_p90_feats = {d["feature"] for d in over_p90}
    core_evs = REGIME_CORE_EVIDENCE.get(dom_key, set())
    ordered_keys = REGIME_EVIDENCE_ORDER.get(dom_key, list(evidence.keys()))
    filtered_evidence = {}
    for ev_k in ordered_keys:
        snips = evidence.get(ev_k)
        if not snips:
            continue
        mapped_feat = EVIDENCE_FEATURE_MAP.get(ev_k)
        if (mapped_feat in over_p90_feats) or (ev_k in core_evs):
            filtered_evidence[ev_k] = snips
    if not filtered_evidence:
        for ev_k in ordered_keys:
            if evidence.get(ev_k):
                filtered_evidence[ev_k] = evidence[ev_k]

    hygiene = check_writing_hygiene(raw_text)
    ta_ref = href.get("tech_aside_k") or {}
    iqr_ref = href.get("sent_len_iqr") or {}
    fp_ref = href.get("first_person_k") or {}
    return {
        "skipped": False,
        "model_version": model["version"],
        "narr_words": narr_words,
        "narr_sents": narr_sents,
        "risk_prob": risk_prob,
        "risk_tier": risk_tier,
        "thresholds": th,
        "regimes": regimes,
        "dominant_regime": {
            "key": dom_key,
            "label_zh": REGIME_LABELS[dom_key],
            "prob": regimes[dom_key],
        },
        "features": feats,
        "feature_llrs": feature_llrs,
        "human_protective": {
            "tech_aside_k": feats.get("tech_aside_k", 0.0),
            "human_p50": ta_ref.get("p50", 0.65),
            "is_high_human_aside": feats.get("tech_aside_k", 0.0) >= ta_ref.get("p50", 0.65),
            "sent_len_iqr": feats.get("sent_len_iqr", 0.0),
            "sent_len_iqr_p50": iqr_ref.get("p50", 15.0),
            "first_person_k": feats.get("first_person_k", 0.0),
            "first_person_p50": fp_ref.get("p50", 18.2),
        },
        "top_drivers": top_drivers,
        "evidence_snippets": filtered_evidence,
        "actionable_advice": _build_advice(dom_key, drivers),
        "acronym_hygiene": {
            "preused_in_prose": hygiene["preused_in_prose"],
            "redefined_in_body": hygiene["redefined_in_body"],
        },
        "metadiscourse_fillers": hygiene["metadiscourse_fillers"],
        "rhetorical_hygiene": hygiene["rhetorical_hygiene"],
    }
