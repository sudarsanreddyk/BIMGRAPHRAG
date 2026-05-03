"""Evaluator – HTN quality judge via Lemonade ROCm (Llama-3.3-70B-Instruct).

Loads a Q&A evaluation dataset (Excel), runs each question through the full
BIMGRAPHRAG pipeline (Agent 1 → Agent 2 → Agent 3), then asks a judge model
to score the generated HTN against the reference answer.

Judge model: extra.Llama-3.3-70B-Instruct-Q4_K_M.gguf served by lemonade-judge.
The evaluator can be pointed at a different judge endpoint through the
BIMGRAPHRAG_JUDGE_* environment variables when needed.

Configure via env vars:
    BIMGRAPHRAG_JUDGE_BASE_URL  (default: http://localhost:8002/api)
    BIMGRAPHRAG_JUDGE_MODEL     (default: extra.Llama-3.3-70B-Instruct-Q4_K_M.gguf)
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

_JUDGE_BASE = lambda: os.getenv("BIMGRAPHRAG_JUDGE_BASE_URL", "http://localhost:8002/api")
_JUDGE_MODEL = lambda: os.getenv("BIMGRAPHRAG_JUDGE_MODEL", "extra.Llama-3.3-70B-Instruct-Q4_K_M.gguf")

DEFAULT_DATASET = Path(os.getenv("BIMGRAPHRAG_DATA_DIR", str(Path(__file__).parent / "data"))) / "smiley_west_dataset.xlsx"


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class EvalSample:
    question: str
    reference_answer: str


@dataclass
class EvalScore:
    question: str
    reference_answer: str
    generated_htn: str | None
    format: str = ""          # e.g. "JSON", "HDDL", "Auto (LLM default)"
    completeness: int = 0
    correctness: int = 0
    ordering: int = 0
    groundedness: int = 0
    overall: float = 0.0
    justification: str = ""
    error: str | None = None


@dataclass
class EvalResult:
    scores: list[EvalScore] = field(default_factory=list)

    @property
    def avg_completeness(self) -> float:
        valid = [s for s in self.scores if s.error is None]
        return sum(s.completeness for s in valid) / max(len(valid), 1)

    @property
    def avg_correctness(self) -> float:
        valid = [s for s in self.scores if s.error is None]
        return sum(s.correctness for s in valid) / max(len(valid), 1)

    @property
    def avg_ordering(self) -> float:
        valid = [s for s in self.scores if s.error is None]
        return sum(s.ordering for s in valid) / max(len(valid), 1)

    @property
    def avg_groundedness(self) -> float:
        valid = [s for s in self.scores if s.error is None]
        return sum(s.groundedness for s in valid) / max(len(valid), 1)

    @property
    def avg_overall(self) -> float:
        valid = [s for s in self.scores if s.error is None]
        return sum(s.overall for s in valid) / max(len(valid), 1)

    @property
    def success_rate(self) -> float:
        return sum(1 for s in self.scores if s.error is None) / max(len(self.scores), 1)


# ---------------------------------------------------------------------------
# Dataset loading
# ---------------------------------------------------------------------------

def load_eval_dataset(path=None) -> list[EvalSample]:
    """Load Q&A pairs from an Excel file or file-like object (columns: question, answer)."""
    import io as _io

    import openpyxl  # noqa: E402  (deferred import — optional dep)

    if path is None:
        fpath = DEFAULT_DATASET
        if not fpath.exists():
            raise FileNotFoundError(f"Evaluation dataset not found: {fpath}")
        wb = openpyxl.load_workbook(str(fpath), read_only=True, data_only=True)
    elif isinstance(path, (str, Path)):
        fpath = Path(path)
        if not fpath.exists():
            raise FileNotFoundError(f"Evaluation dataset not found: {fpath}")
        wb = openpyxl.load_workbook(str(fpath), read_only=True, data_only=True)
    else:
        # file-like object (e.g. BytesIO from st.file_uploader)
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)

    ws = wb.active
    samples: list[EvalSample] = []
    header_skipped = False
    for row in ws.iter_rows(values_only=True):
        if not header_skipped:
            header_skipped = True
            continue
        q = str(row[0] or "").strip()
        a = str(row[1] or "").strip()
        if q and a:
            samples.append(EvalSample(question=q, reference_answer=a))
    wb.close()
    return samples


# ---------------------------------------------------------------------------
# Judge model call
# ---------------------------------------------------------------------------

_JUDGE_SYSTEM = (
    "You are an expert judge evaluating Hierarchical Task Network (HTN) plans "
    "generated for BIM-based robot building inspection.\n\n"
    "You will receive:\n"
    "1. A question about a building\n"
    "2. A reference answer containing the GROUND TRUTH (factual data, specific numbers, "
    "entity names, measurements)\n"
    "3. A generated HTN plan (JSON or structured text)\n\n"
    "CRITICAL EVALUATION RULES:\n"
    "- The reference answer defines the GROUND TRUTH. If it contains specific numeric values "
    "(e.g. floor areas, space counts, storey names), the generated plan MUST include or "
    "reflect those values to score well on Correctness and Groundedness.\n"
    "- A plan that is structurally well-formed but contains NO factual answer "
    "(e.g. says 'data not found', uses placeholder values, or omits the actual numbers) "
    "MUST score 1-2 on Correctness and Groundedness, regardless of how logical the task "
    "structure appears.\n"
    "- A plan that includes wrong specific values (e.g. wrong storey count, invented area) "
    "must score lower than one that acknowledges it could not retrieve the data.\n\n"
    "Evaluate the HTN on these criteria (score 1-5 each):\n"
    "- **Completeness** (1-5): Does the plan address all elements the question asks for? "
    "Score based on COVERAGE of the question's requirements, not plan length.\n"
    "- **Correctness** (1-5): Do the factual values, entity names, and measurements in the "
    "plan MATCH the reference answer? A plan with no specific values scores ≤2. "
    "A plan with all correct values from the reference scores 5.\n"
    "- **Ordering** (1-5): Are task dependencies and sequencing logically correct for "
    "a robot inspection scenario? (This is the only criterion not requiring factual match.)\n"
    "- **Groundedness** (1-5): Are entities (storeys, spaces, areas, robots, sensors) "
    "consistent with what the reference answer states? Hallucinated entities or values "
    "not in the reference answer lower this score significantly.\n\n"
    "Think step-by-step:\n"
    "1. List the key facts in the reference answer (numbers, names, counts)\n"
    "2. Check which facts appear in the generated plan\n"
    "3. Score each criterion\n\n"
    "Respond ONLY with valid JSON:\n"
    "{\n"
    '  "completeness": <1-5>,\n'
    '  "correctness": <1-5>,\n'
    '  "ordering": <1-5>,\n'
    '  "groundedness": <1-5>,\n'
    '  "justification": "<brief explanation referencing specific facts found/missing>"\n'
    "}"
)


def _judge_chat(
    messages: list[dict[str, str]],
    *,
    temperature: float = 1.0,
    max_tokens: int = 2048,
    timeout_s: int = 600,
) -> str:
    """Call the judge model (llama 3.3 70b-it) via llama.cpp OpenAI-compatible API.

    llama 3.3 70b recommended sampling: temperature=1.0, top_p=0.95, top_k=64.
    """
    payload = {
        "model": _JUDGE_MODEL(),
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "top_p": 0.95,
        "top_k": 64,
    }

    url = f"{_JUDGE_BASE().rstrip('/')}/v1/chat/completions"
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST",
    )

    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = json.loads(resp.read().decode("utf-8", errors="replace"))

    if "choices" not in raw:
        err = raw.get("error", {})
        msg = err.get("message", json.dumps(raw)[:300]) if isinstance(err, dict) else str(err)
        raise RuntimeError(f"Judge model error: {msg}")

    content: str = raw["choices"][0]["message"]["content"]
    # Strip thinking blocks:
    # - Gemma 4: <|channel>thought\n...<channel|>
    # - Some backends emit a <think>...</think> wrapper before the JSON body.
    content = re.sub(r"<\|channel>thought\n.*?<channel\|>\s*", "", content, flags=re.DOTALL)
    content = re.sub(r"<think>.*?</think>\s*", "", content, flags=re.DOTALL)
    # If entire content was inside a think block, try to recover JSON from original
    if not content.strip():
        raw_content: str = raw["choices"][0]["message"]["content"]
        m = re.search(r"\{[^{}]*\"completeness\".*?\}", raw_content, re.DOTALL)
        if m:
            content = m.group(0)
    return content.strip()


def _extract_judge_scores(text: str) -> dict:
    """Extract JSON scores from judge output."""
    text = text.strip()
    # 1. Direct parse
    try:
        return json.loads(text, strict=False)
    except json.JSONDecodeError:
        pass
    # 2. Fenced code block
    m = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1).strip(), strict=False)
        except json.JSONDecodeError:
            pass
    # 3. Last JSON object in text (handles prose before JSON)
    for match in re.finditer(r"\{[^{}]*\}", text, re.DOTALL):
        try:
            candidate = json.loads(match.group(0), strict=False)
            if "completeness" in candidate or "correctness" in candidate:
                return candidate
        except json.JSONDecodeError:
            continue
    # 4. Greedy outermost { ... } (may span nested braces)
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0), strict=False)
        except json.JSONDecodeError:
            pass
    # 5. Try to extract individual score fields and build dict manually
    scores: dict = {}
    for field in ("completeness", "correctness", "ordering", "groundedness"):
        fm = re.search(rf'"{field}"\s*:\s*(\d+)', text)
        if fm:
            scores[field] = int(fm.group(1))
    jm = re.search(r'"justification"\s*:\s*"([^"]+)"', text)
    if jm:
        scores["justification"] = jm.group(1)
    if "completeness" in scores:
        return scores
    raise ValueError(f"Could not extract JSON scores from judge output: {text[:500]}")


def judge_htn(
    question: str,
    reference_answer: str,
    generated_htn: str,
) -> EvalScore:
    """Ask the judge model to score a single HTN against a reference answer."""
    user_msg = (
        f"**Question:** {question}\n\n"
        f"**Reference Answer:** {reference_answer}\n\n"
        f"**Generated HTN Plan:**\n{generated_htn}\n\n"
        "Evaluate the HTN plan on the four criteria. "
        "Think step-by-step, then provide your JSON scores. /no_think"
    )

    messages = [
        {"role": "system", "content": _JUDGE_SYSTEM},
        {"role": "user", "content": user_msg},
    ]

    try:
        raw_response = _judge_chat(messages)
        scores = _extract_judge_scores(raw_response)
        comp = int(scores.get("completeness", 0))
        corr = int(scores.get("correctness", 0))
        ordr = int(scores.get("ordering", 0))
        grnd = int(scores.get("groundedness", 0))
        overall = (comp + corr + ordr + grnd) / 4.0
        return EvalScore(
            question=question,
            reference_answer=reference_answer,
            generated_htn=generated_htn,
            completeness=comp,
            correctness=corr,
            ordering=ordr,
            groundedness=grnd,
            overall=overall,
            justification=scores.get("justification", ""),
        )
    except Exception as exc:
        return EvalScore(
            question=question,
            reference_answer=reference_answer,
            generated_htn=generated_htn,
            error=f"{type(exc).__name__}: {exc}",
        )


_JUDGE_SYSTEM_NO_REF = (
    "You are an expert judge evaluating Hierarchical Task Network (HTN) plans "
    "generated for BIM-based robot building inspection.\n\n"
    "You will receive:\n"
    "1. A question about a building\n"
    "2. A generated HTN plan (JSON or structured text)\n\n"
    "No reference answer is provided. Evaluate the HTN based on your expert knowledge "
    "of BIM, IFC, and robot inspection planning. Assess whether the plan is factually "
    "plausible, logically complete, and well-structured for the given question.\n\n"
    "Evaluate on these criteria (score 1-5 each):\n"
    "- **Completeness**: Does the plan cover all expected aspects of the question?\n"
    "- **Correctness**: Are the tasks and decompositions logically valid for this type of inspection?\n"
    "- **Ordering**: Are task dependencies and sequencing sensible?\n"
    "- **Groundedness**: Are entities and relationships grounded in BIM/IFC domain knowledge?\n\n"
    "Think step-by-step, then respond ONLY with valid JSON:\n"
    "{\n"
    '  "completeness": <1-5>,\n'
    '  "correctness": <1-5>,\n'
    '  "ordering": <1-5>,\n'
    '  "groundedness": <1-5>,\n'
    '  "justification": "<brief explanation>"\n'
    "}"
)


def judge_htn_no_ref(
    question: str,
    generated_htn: str,
) -> "EvalScore":
    """Ask the judge model to score an HTN without a reference answer.

    The judge evaluates based on its own domain knowledge of BIM / robot inspection.
    """
    user_msg = (
        f"**Question:** {question}\n\n"
        f"**Generated HTN Plan:**\n{generated_htn}\n\n"
        "No reference answer is available. Evaluate the HTN plan on the four criteria "
        "using your expert BIM/IFC knowledge. "
        "Think step-by-step, then provide your JSON scores. /no_think"
    )

    messages = [
        {"role": "system", "content": _JUDGE_SYSTEM_NO_REF},
        {"role": "user", "content": user_msg},
    ]

    try:
        raw_response = _judge_chat(messages)
        scores = _extract_judge_scores(raw_response)
        comp = int(scores.get("completeness", 0))
        corr = int(scores.get("correctness", 0))
        ordr = int(scores.get("ordering", 0))
        grnd = int(scores.get("groundedness", 0))
        overall = (comp + corr + ordr + grnd) / 4.0
        return EvalScore(
            question=question,
            reference_answer="(none — judge self-scored)",
            generated_htn=generated_htn,
            completeness=comp,
            correctness=corr,
            ordering=ordr,
            groundedness=grnd,
            overall=overall,
            justification=scores.get("justification", ""),
        )
    except Exception as exc:
        return EvalScore(
            question=question,
            reference_answer="(none — judge self-scored)",
            generated_htn=generated_htn,
            error=f"{type(exc).__name__}: {exc}",
        )


def check_judge_available() -> bool:
    """Return True if the judge model server is reachable."""
    url = f"{_JUDGE_BASE().rstrip('/')}/v1/models"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status == 200
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Results persistence
# ---------------------------------------------------------------------------

_RESULTS_COLUMNS = [
    "question",
    "format",
    "reference_answer",
    "completeness",
    "correctness",
    "ordering",
    "groundedness",
    "overall",
    "justification",
    "error",
    "generated_htn",
]

DEFAULT_RESULTS = Path(os.getenv("BIMGRAPHRAG_DATA_DIR", str(Path(__file__).parent / "data"))) / "eval_results.xlsx"


def save_eval_score(score: "EvalScore", path: "str | Path | None" = None) -> Path:
    """Append or update a single EvalScore in the results Excel file.

    - Creates the file with a header row if it does not exist.
    - If the same question already exists, the row is replaced in-place.
    - If the question is new, a row is appended.

    Returns the path of the saved file.
    """
    import openpyxl  # noqa: E402

    fpath = Path(path) if path is not None else DEFAULT_RESULTS
    fpath.parent.mkdir(parents=True, exist_ok=True)

    # Load or create workbook
    if fpath.exists():
        wb = openpyxl.load_workbook(str(fpath))
        ws = wb.active
        # Build a map: "question||format" → row index (1-based, row 1 = header)
        existing: dict[str, int] = {}
        for row_idx in range(2, ws.max_row + 1):
            q_val = ws.cell(row=row_idx, column=1).value
            f_val = ws.cell(row=row_idx, column=2).value
            if q_val is not None:
                key = f"{str(q_val).strip()}||{str(f_val or '').strip()}"
                existing[key] = row_idx
    else:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Results"
        ws.append(_RESULTS_COLUMNS)
        existing = {}

    row_data = [
        score.question,
        score.format or "",
        score.reference_answer,
        score.completeness,
        score.correctness,
        score.ordering,
        score.groundedness,
        round(score.overall, 2),
        score.justification,
        score.error or "",
        (score.generated_htn or "")[:5000],  # cap to avoid huge cells
    ]

    # Composite key: same question + same format = same row
    q_key = f"{score.question.strip()}||{(score.format or '').strip()}"
    if q_key in existing:
        # Replace existing row
        row_idx = existing[q_key]
        for col_idx, value in enumerate(row_data, start=1):
            ws.cell(row=row_idx, column=col_idx, value=value)
    else:
        ws.append(row_data)

    wb.save(str(fpath))
    wb.close()
    return fpath
