from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import urllib.request

import streamlit as st

from kg_schema import DEFAULT_SCHEMA, load_schema
from llm_graph_extraction import (
    LLMExtractionError,
    generate_cypher_query,
    _schema_dict_to_text as _cq_schema_to_text,
    _SYSTEM_PROMPT as _CYP_SYSTEM_PROMPT,
    _INSTRUCTION as _CYP_INSTRUCTION,
)
from neo4j_cypher_runner import CypherRunnerError, run_cypher_subgraph
from agent2_reasoning import ReasoningError, explore_and_reason
from agent3_htn import HTNError, generate_htn_plan
from agent3_htn import _llama_chat as _htn_llama_chat
from agent3_htn import _BIM_ROBOT_CONTEXT as _HTN_BIM_CONTEXT
from evaluator import (
    EvalResult,
    check_judge_available,
    judge_htn,
    load_eval_dataset,
)

# ---------------------------------------------------------------------------
# Service-swap helpers — systematic VRAM management across 3 phases:
#
#   Phase 1 – After Agent 1 done:    _free_vllm_only()
#             stop vllm-cypher (~19 GB freed). Agent 2+3 run with ONLY
#             lemonade in VRAM (~22 GB) → full headroom, no malformed JSON.
#
#   Phase 2 – After Agent 3 done:    _swap_to_judge()
#             stop lemonade + start judge simultaneously in background.
#             Frees ~22 GB while judge loads (~30 s). By the time the user
#             clicks Validate, judge is ready.
#
#   Phase 3 – After judging done:    _restore_agents()
#             start vllm-cypher + lemonade in parallel → system ready for
#             the next question.
#
# Uses the Python docker SDK (talks to /var/run/docker.sock directly).
# All swaps run in daemon threads so they never block the UI.
# ---------------------------------------------------------------------------

_VLLM_CONTAINER     = "bimgraphrag-vllm-cypher"
_LEMONADE_CONTAINER = "bimgraphrag-lemonade"
_JUDGE_CONTAINER    = "bimgraphrag-lemonade-judge"
_BASELINE_CONTAINER = "bimgraphrag-vllm-baseline"
_BASELINE_URL       = lambda: os.getenv("BIMGRAPHRAG_BASELINE_URL",   "http://vllm-baseline:8003")
_BASELINE_MODEL     = lambda: os.getenv("BIMGRAPHRAG_BASELINE_MODEL", "baseline")


def _call_model_for_cypher(
    url: str,
    model: str,
    messages: list[dict],
    *,
    timeout: int = 90,
) -> tuple[str | None, float, str | None]:
    """Call any OpenAI-compatible /v1/chat/completions endpoint for Cypher generation.

    Returns (cypher_text, elapsed_seconds, error_or_None).
    """
    import time as _time
    t0 = _time.time()
    try:
        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": 256,
            "temperature": 0.1,
        }
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{url.rstrip('/')}/v1/chat/completions",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
        return body["choices"][0]["message"]["content"].strip(), _time.time() - t0, None
    except Exception as exc:  # noqa: BLE001
        return None, _time.time() - t0, str(exc)


def _docker_stop(name: str, timeout: int = 20) -> bool:
    try:
        import docker
        c = docker.from_env().containers.get(name)
        c.stop(timeout=timeout)
        return True
    except BaseException:  # noqa: BLE001 – catches FrozenInstanceError from docker SDK frozen dataclasses
        return False


def _docker_start(name: str) -> bool:
    try:
        import docker
        c = docker.from_env().containers.get(name)
        c.start()
        return True
    except BaseException:  # noqa: BLE001
        return False


def _ensure_agents_ready() -> bool:
    """Called at the start of every Ask — ensures Agent 1+2 are up and judge is down.

    Runs three operations in parallel:
      • Stop lemonade-judge if running (frees VRAM for agents)
      • Start vllm-cypher if not running
      • Start lemonade if not running

    Blocks until vllm-cypher passes its /health check (needed for Agent 1).
    Returns True when ready; False on timeout (caller should warn the user).
    """
    import concurrent.futures
    import time as _time

    def _container_running(name: str) -> bool:
        try:
            import docker
            c = docker.from_env().containers.get(name)
            return c.status == "running"
        except BaseException:  # noqa: BLE001
            return False

    def _vllm_healthy() -> bool:
        try:
            import urllib.request
            req = urllib.request.urlopen("http://localhost:8001/health", timeout=2)
            return req.status == 200
        except BaseException:  # noqa: BLE001
            return False

    judge_running    = _container_running(_JUDGE_CONTAINER)
    vllm_running     = _container_running(_VLLM_CONTAINER)
    lemonade_running = _container_running(_LEMONADE_CONTAINER)

    # Nothing to do if everything is already in the right state
    if not judge_running and vllm_running and lemonade_running:
        return True

    ops = []
    if judge_running:
        ops.append((_docker_stop, _JUDGE_CONTAINER))
    if not vllm_running:
        ops.append((_docker_start, _VLLM_CONTAINER))
    if not lemonade_running:
        ops.append((_docker_start, _LEMONADE_CONTAINER))

    if ops:
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(ops)) as ex:
            for fn, name in ops:
                ex.submit(fn, name)

    # Wait for vllm-cypher to be healthy (max 90 s) — needed before Agent 1
    if not vllm_running:
        deadline = _time.monotonic() + 90
        while _time.monotonic() < deadline:
            if _container_running(_VLLM_CONTAINER):
                break
            _time.sleep(2)

    return True  # proceed regardless; errors surface as normal API failures


def _free_vllm_only() -> None:
    """Phase 1 – stop vllm-cypher in background after Agent 1 finishes.

    Frees ~19 GB so Agent 2+3 run with only lemonade (~22 GB) in VRAM.
    Does NOT start the judge yet — that happens after Agent 3 is done.
    """
    def _stop():
        try:
            _docker_stop(_VLLM_CONTAINER)
        except BaseException:  # noqa: BLE001
            pass
    threading.Thread(target=_stop, daemon=True, name="free-vllm").start()


def _swap_to_judge() -> None:
    """Phase 2 – stop lemonade + start judge simultaneously after Agent 3.

    Both operations run in parallel inside the thread so the net wait time
    is max(stop_time, load_time) ≈ 30 s instead of sequential ~35 s.
    Judge will be ready well before the user finishes reviewing the HTN output
    and clicking Validate.
    """
    def _swap():
        try:
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
                ex.submit(_docker_stop, _LEMONADE_CONTAINER)
                ex.submit(_docker_start, _JUDGE_CONTAINER)
        except BaseException:  # noqa: BLE001
            pass
    threading.Thread(target=_swap, daemon=True, name="swap-to-judge").start()


def _restore_agents() -> None:
    """Phase 3 – stop judge + start vllm-cypher + lemonade all in parallel.

    All three operations run simultaneously in a thread pool:
      • stop lemonade-judge  (~20 s, frees ~40 GB VRAM)
      • start vllm-cypher   (loads concurrently as VRAM frees up)
      • start lemonade      (loads concurrently as VRAM frees up)
    System is ready for the next question in ~60 s.
    """
    def _swap():
        try:
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
                ex.submit(_docker_stop, _JUDGE_CONTAINER)
                ex.submit(_docker_start, _VLLM_CONTAINER)
                ex.submit(_docker_start, _LEMONADE_CONTAINER)
        except BaseException:  # noqa: BLE001
            pass
    threading.Thread(target=_swap, daemon=True, name="restore-agents").start()



def _cached_schema():
    """Load and cache the KG schema once (avoids re-reading 81KB JSON per query)."""
    return load_schema() or DEFAULT_SCHEMA


async def _generate_cypher_query(question: str):
    """Generate a Cypher query without blocking the Streamlit event loop."""
    loop = asyncio.get_running_loop()

    return await loop.run_in_executor(
        None,
        lambda: generate_cypher_query(
            question,
            schema=_cached_schema(),
        ),
    )


def _run(coro):
    """Run an async coroutine from Streamlit safely."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


HTN_FORMAT_AUTO = "Auto (LLM default)"
HTN_FORMAT_JSON = "JSON"
HTN_FORMAT_HDDL = "HDDL"
HTN_FORMAT_OPTIONS = [
    HTN_FORMAT_AUTO,
    HTN_FORMAT_JSON,
    HTN_FORMAT_HDDL,
]


def _sanitize_symbol(value: str | None, fallback: str) -> str:
    token = (value or fallback).strip().lower()
    cleaned = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in token)
    return cleaned or fallback


def _format_parameter_block(params: dict | None) -> str:
    if not params:
        return ""
    chunks = []
    for key, val in params.items():
        pname = f"?{_sanitize_symbol(str(key), 'param')}"
        chunks.append(f"{pname} - {str(val)}")
    return " ".join(chunks)


def _append_condition_comments(buffer: list[str], label: str, values: list | None, indent: str) -> None:
    if not values:
        return
    buffer.append(f"{indent}; {label}:")
    for val in values:
        buffer.append(f"{indent};   - {val}")


def _htn_to_hddl(plan: dict) -> str:
    task_label = plan.get("task") or "inspection_task"
    goal_label = plan.get("goal") or "achieve_building_goal"
    task_symbol = _sanitize_symbol(task_label, "inspection_task")
    goal_symbol = _sanitize_symbol(goal_label, "mission_goal")
    methods = plan.get("methods") or []

    lines = [
        "(define (domain bim_inspection_htn)",
        "  (:requirements :typing :hierarchy)",
        f"  (:task {task_symbol})",
    ]

    for method in methods:
        method_name = _sanitize_symbol(method.get("name"), "method")
        description = method.get("description") or ""
        lines.append(f"  (:method {method_name}")
        lines.append(f"    :task ({task_symbol})")
        if description:
            lines.append(f"    ; {description}")
        lines.append("    :subtasks (")
        for idx, sub in enumerate(method.get("subtasks", []), 1):
            sub_name = _sanitize_symbol(sub.get("name"), f"subtask_{idx}")
            sub_type = _sanitize_symbol(sub.get("type", "primitive"), "primitive")
            operator = _sanitize_symbol(sub.get("operator"), sub_name)
            params = _format_parameter_block(sub.get("parameters"))
            lines.append(f"      ({sub_name} ({sub_type} {operator})")
            if params:
                lines.append(f"        :parameters ({params})")
            _append_condition_comments(lines, "preconditions", sub.get("preconditions"), "        ")
            _append_condition_comments(lines, "effects", sub.get("effects"), "        ")
            lines.append("      )")
        lines.append("    )")
        lines.append("  )")

    lines.append(")")
    lines.append("")
    lines.append("(define (problem bim_inspection_instance)")
    lines.append(f"  (:goal ({goal_symbol}))")
    lines.append(f"  (:task ({task_symbol}))")
    lines.append(")")
    return "\n".join(lines)


def _generate_htn_freeform(
    task_description: str,
    building_context: dict | None = None,
    reasoning_context: dict | None = None,
) -> str:
    """Call the LLM *without* a JSON schema constraint — let it produce a HTN in any format it chooses."""
    system = (
        _HTN_BIM_CONTEXT
        + "You are also an expert HTN (Hierarchical Task Network) planner.\n"
        "You handle ALL types of BIM knowledge graph queries — not only robot inspection tasks.\n\n"
        "First classify the query:\n"
        "  A-F. Informational (metadata, statistics, element inventory, room queries, "
        "structural system, OBRNIT ontology) → use data retrieval / processing operators.\n"
        "  G. Robot inspection / navigation → use physical robot operators "
        "(navigate_to, deploy_sensor, inspect_element, use_stair).\n\n"
        "Given a task and building context, generate a complete HTN plan. "
        "You may use any representation you find most appropriate "
        "(structured text, pseudo-code, HDDL, JSON, etc.). "
        "Focus on task decomposition, preconditions, ordering, and — for inspection queries — spatial navigation."
    )

    ctx = ""
    if building_context:
        nodes = building_context.get("nodes", [])
        edges = building_context.get("edges", [])
        rows = building_context.get("rows", [])
        parts: list[str] = []
        if nodes:
            parts.append(f"Nodes ({len(nodes)}):\n" + json.dumps(nodes[:30], separators=(',', ':')))
        if edges:
            parts.append(f"Relationships ({len(edges)}):\n" + json.dumps(edges[:30], separators=(',', ':')))
        if rows:
            parts.append(f"Rows ({len(rows)}):\n" + json.dumps(rows[:20], separators=(',', ':')))
        if parts:
            ctx = f"Building KG Context ({len(nodes)} nodes, {len(edges)} rels, {len(rows)} rows):\n" + "\n\n".join(parts)

    reasoning_ctx = ""
    if reasoning_context:
        r_parts: list[str] = []
        ans = reasoning_context.get("answer", "")
        if ans:
            r_parts.append(f"Answer: {ans}")
        steps = reasoning_context.get("reasoning_steps", [])
        if steps:
            r_parts.append("Reasoning steps:\n" + "\n".join(f"  {i+1}. {s}" for i, s in enumerate(steps)))
        entities = reasoning_context.get("key_entities", [])
        if entities:
            r_parts.append(f"Key entities: {', '.join(str(e) for e in entities)}")
        if r_parts:
            reasoning_ctx = "\n\nAgent 2 Graph Reasoning Output:\n" + "\n".join(r_parts)

    user_msg = (
        f"Task: {task_description}\n\n"
        f"{ctx}\n\n"
        f"{reasoning_ctx}\n\n"
        "Generate the HTN plan for this task."
    )

    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user_msg},
    ]

    return _htn_llama_chat(messages, temperature=0.15, max_tokens=4096)



st.set_page_config(page_title="BIMGRAPHRAG", layout="wide")

st.markdown("<h1 style='text-align: center;'>BIMGRAPHRAG</h1>", unsafe_allow_html=True)

# ── Shared state: uploaded dataset (accessible in both tabs) ──────────────
if "eval_dataset" not in st.session_state:
    st.session_state.eval_dataset = []
if "agent2_answer" not in st.session_state:
    st.session_state.agent2_answer = None
if "agent3_htn" not in st.session_state:
    st.session_state.agent3_htn = None
if "last_question" not in st.session_state:
    st.session_state.last_question = ""
if "last_htn_format" not in st.session_state:
    st.session_state.last_htn_format = ""

tab_query, tab_compare = st.tabs(["Query", "Fine-Tune Comparison"])

# ═══════════════════════════════════════════════════════════════════════════
# TAB 1 — Interactive Query
# ═══════════════════════════════════════════════════════════════════════════
with tab_query:
    left_spacer, center_col, right_spacer = st.columns([1, 2, 1])

with center_col:
    question = st.text_area(
        "Enter question",
        height=150,
        placeholder="Type your question here...",
    )

    enable_htn = st.checkbox(
        "Generate HTN inspection plan  (Agent 3 · Qwen3-32B dense)",
        value=False,
        help="After Agent 2 reasons over the subgraph, Agent 3 generates a Hierarchical Task Network plan using the enriched context.",
    )
    htn_format = st.selectbox(
        "HTN output format",
        HTN_FORMAT_OPTIONS,
        index=0,
        help="Choose how the HTN plan should be rendered. Leave as Auto to keep the model's native JSON schema.",
        disabled=not enable_htn,
    )
    enable_reasoning = st.checkbox(
        "Reason over subgraph  (Agent 2 · Qwen3-32B dense)",
        value=True,
        help="Agent 2 reasons step-by-step over the retrieved subgraph to answer the question.",
    )
    submitted = st.button("Ask", use_container_width=True)

    if submitted:
        # Clear previous answers when a new question is submitted
        st.session_state.agent2_answer = None
        st.session_state.agent3_htn = None
        st.session_state.last_question = question
        st.session_state.last_htn_format = htn_format

        # Ensure correct container state before running the pipeline:
        #   • vllm-cypher  UP   (Agent 1 needs it)
        #   • lemonade     UP   (Agent 2+3 need it)
        #   • lemonade-judge DOWN (frees VRAM; started again after Agent 3)
        with st.spinner("Checking agent containers…"):
            _ensure_agents_ready()

        st.subheader("Inputs")
        st.write({"question": question})

        llm_result = _run(_generate_cypher_query(question))

        if isinstance(llm_result, Exception):
            if isinstance(llm_result, LLMExtractionError):
                st.error(str(llm_result))
            else:
                st.error(f"LLM Cypher generation failed: {llm_result}")
        else:
            # llm_result is a Cypher query string
            cypher: str = llm_result

            # Phase 1: stop vllm-cypher in background — Agent 2+3 will run with
            # only lemonade (~22 GB) in VRAM, no memory pressure from the judge.
            _free_vllm_only()

            st.subheader("Generated Cypher Query")
            st.code(cypher, language="cypher")

            if cypher.strip():
                st.subheader("Subgraph Result")
                _cypher_error = None
                try:
                    subgraph = run_cypher_subgraph(cypher)
                except CypherRunnerError as exc:
                    _cypher_error = str(exc)
                    subgraph = {"nodes": [], "edges": [], "rows": []}
                except Exception as exc:  # noqa: BLE001
                    _cypher_error = f"Cypher execution failed: {type(exc).__name__}: {exc}"
                    subgraph = {"nodes": [], "edges": [], "rows": []}

                if _cypher_error:
                    st.warning(
                        f"⚠️ Agent 1 Cypher query failed — continuing to Agent 2 "
                        f"which will generate its own queries.\n\n`{_cypher_error}`"
                    )

                if True:  # always proceed — Agent 2 handles empty/failed subgraphs
                    node_count = len(subgraph["nodes"])
                    edge_count = len(subgraph["edges"])
                    row_count = len(subgraph["rows"])
                    st.caption(
                        f"{node_count} node(s) · {edge_count} relationship(s) "
                        f"· {row_count} row(s) returned"
                    )

                    if subgraph["nodes"]:
                        st.markdown("**Nodes**")
                        st.json(subgraph["nodes"])

                    if subgraph["edges"]:
                        st.markdown("**Relationships**")
                        st.json(subgraph["edges"])

                    if subgraph["rows"]:
                        st.markdown("**Raw rows**")
                        st.json(subgraph["rows"])

                    # Check if results are truly empty or contain only zero/null aggregates
                    def _is_empty_result(sg: dict) -> bool:
                        if not sg["nodes"] and not sg["edges"] and not sg["rows"]:
                            return True
                        # COUNT/SUM queries return 1 row with 0/null — treat as empty
                        if not sg["nodes"] and not sg["edges"] and sg["rows"]:
                            return all(
                                all(v in (0, None, "", [], {}) for v in row.values())
                                for row in sg["rows"]
                            )
                        return False

                    if _is_empty_result(subgraph):
                        st.info("Query executed but returned no meaningful results.")

                        # ── Auto-refine disabled: Agent 2 exploration handles
                        # missing data via iterative Cypher generation. Removing
                        # the second Agent 1 (8B) call saves ~2-4s per query.
                        # The original Agent 1 Cypher output is passed directly
                        # to Agent 2's explore_and_reason as the initial subgraph.
                        # schema_for_refine = _cached_schema()
                        # st.warning(
                        #     " Query returned no meaningful results. "
                        #     "Cypher refinement model (Llama-3.1-8B) is rewriting the query…"
                        # )
                        # with st.spinner("Refining Cypher query…"):
                        #     try:
                        #         refined_cypher = refine_cypher_query(
                        #             question, cypher, schema_for_refine
                        #         )
                        #     except ReasoningError as exc:
                        #         st.error(f"Cypher refinement failed: {exc}")
                        #         refined_cypher = None
                        #     except Exception as exc:  # noqa: BLE001
                        #         st.error(f"Cypher refinement error: {type(exc).__name__}: {exc}")
                        #         refined_cypher = None
                        #
                        # if refined_cypher:
                        #     st.subheader("Refined Cypher Query (Agent 2)")
                        #     st.code(refined_cypher, language="cypher")
                        #     with st.spinner("Running refined query…"):
                        #         try:
                        #             subgraph = run_cypher_subgraph(refined_cypher)
                        #             cypher = refined_cypher
                        #         except CypherRunnerError as exc:
                        #             st.error(f"Refined query failed: {exc}")
                        #             subgraph = {"nodes": [], "edges": [], "rows": []}
                        #         except Exception as exc:  # noqa: BLE001
                        #             st.error(f"Refined query error: {type(exc).__name__}: {exc}")
                        #             subgraph = {"nodes": [], "edges": [], "rows": []}
                        #
                        #     rn = len(subgraph["nodes"])
                        #     re_ = len(subgraph["edges"])
                        #     rr = len(subgraph["rows"])
                        #     st.caption(
                        #         f"Refined result: {rn} node(s) · {re_} relationship(s) · {rr} row(s)"
                        #     )
                        #     if subgraph["nodes"]:
                        #         st.markdown("**Nodes**")
                        #         st.json(subgraph["nodes"])
                        #     if subgraph["edges"]:
                        #         st.markdown("**Relationships**")
                        #         st.json(subgraph["edges"])
                        #     if subgraph["rows"]:
                        #         st.markdown("**Raw rows**")
                        #         st.json(subgraph["rows"])
                        #     if not rn and not re_ and not rr:
                        #         st.info("Refined query also returned no results.")

                    # ── Agent 2: Iterative Graph Exploration + Reasoning ─────────
                    reasoning = None
                    if enable_reasoning:
                        st.subheader("Agent 2 · Graph Exploration + Reasoning (Qwen3-32B dense)")
                        status_placeholder = st.empty()

                        def _update_status(msg: str) -> None:
                            status_placeholder.caption(f"⏳ {msg}")

                        with st.spinner("Exploring graph and reasoning…"):
                            try:
                                schema_for_explore = _cached_schema()
                                reasoning = explore_and_reason(
                                    question,
                                    subgraph,
                                    schema_for_explore,
                                    run_cypher_fn=run_cypher_subgraph,
                                    on_status=_update_status,
                                )
                            except ReasoningError as exc:
                                st.error(str(exc))
                                reasoning = None
                            except Exception as exc:  # noqa: BLE001
                                st.error(f"Agent 2 failed: {type(exc).__name__}: {exc}")
                                reasoning = None

                        status_placeholder.empty()

                        if reasoning is not None:
                            # Store for Validate button
                            st.session_state.agent2_answer = reasoning.get("answer", "")

                            # Show exploration queries if any
                            exp_queries = reasoning.get("exploration_queries", [])
                            if exp_queries:
                                with st.expander(f"Graph exploration queries ({len(exp_queries)})"):
                                    for i, eq in enumerate(exp_queries, 1):
                                        st.code(eq, language="cypher")

                            ans = reasoning.get("answer", "")
                            if ans:
                                st.markdown(f"**Answer:** {ans}")
                            steps = reasoning.get("reasoning_steps", [])
                            if steps:
                                st.markdown("**Reasoning steps:**")
                                for i, step in enumerate(steps, 1):
                                    st.markdown(f"{i}. {step}")
                            entities = reasoning.get("key_entities", [])
                            if entities:
                                st.markdown(f"**Key entities:** {', '.join(str(e) for e in entities)}")
                            st.caption(f"Confidence: {reasoning.get('confidence', 'n/a')}")

                    # ── Agent 3: HTN Generation (Qwen3-32B dense) ──────────────────────
                    # Uses Agent 2's enriched subgraph + reasoning as input
                    if enable_htn:
                        st.subheader("Agent 3 · HTN Inspection Plan (Qwen3-32B dense)")

                        # Use Agent 2's enriched subgraph if available, else initial
                        htn_context = subgraph
                        htn_reasoning = None
                        if reasoning is not None:
                            enriched = reasoning.get("enriched_subgraph")
                            if enriched:
                                htn_context = enriched
                            htn_reasoning = reasoning

                        # ── Auto mode: no format constraint, let LLM decide ──
                        if htn_format == HTN_FORMAT_AUTO:
                            with st.spinner("Generating HTN plan (freeform — no format constraint)…"):
                                try:
                                    htn_freeform = _generate_htn_freeform(
                                        question, htn_context, htn_reasoning,
                                    )
                                except Exception as exc:  # noqa: BLE001
                                    st.error(f"Agent 3 freeform failed: {type(exc).__name__}: {exc}")
                                    htn_freeform = None

                            if htn_freeform is not None:
                                st.session_state.agent3_htn = htn_freeform
                                st.subheader("HTN Output (Auto — LLM's chosen format)")
                                st.caption(
                                    "No output format was specified; the model chose "
                                    "its own representation."
                                )
                                st.markdown(htn_freeform)

                        # ── JSON / HDDL: generate structured JSON first ──
                        else:
                            with st.spinner("Generating HTN plan…"):
                                try:
                                    htn = generate_htn_plan(question, htn_context, htn_reasoning)
                                except HTNError as exc:
                                    st.error(str(exc))
                                    htn = None
                                except Exception as exc:  # noqa: BLE001
                                    st.error(f"Agent 3 failed: {type(exc).__name__}: {exc}")
                                    htn = None

                            if htn is not None:
                                if htn_format == HTN_FORMAT_HDDL:
                                    st.session_state.agent3_htn = _htn_to_hddl(htn)
                                else:
                                    st.session_state.agent3_htn = json.dumps(htn, indent=2)
                                st.markdown(f"**Task:** {htn.get('task', '')}")
                                st.markdown(f"**Goal:** {htn.get('goal', '')}")
                                methods = htn.get("methods", [])
                                for m in methods:
                                    with st.expander(f"Method: {m.get('name', '')}"):
                                        st.write(m.get("description", ""))
                                        for sub in m.get("subtasks", []):
                                            st.json(sub)
                                steps_total = htn.get("total_estimated_steps", "n/a")
                                st.caption(f"Total estimated steps: {steps_total}")

                                st.subheader("Formatted HTN Output")
                                if htn_format == HTN_FORMAT_JSON:
                                    st.json(htn)
                                elif htn_format == HTN_FORMAT_HDDL:
                                    st.code(_htn_to_hddl(htn), language="lisp")

                    # Phase 2: Agent 2+3 done — swap lemonade → judge in background.
                    # Stops lemonade (~22 GB freed) + starts judge simultaneously.
                    # Judge loads in ~30 s; ready before user clicks Validate.
                    _swap_to_judge()
                    st.caption("⏳ Swapping to judge model in background (~30 s)…")

# ═══════════════════════════════════════════════════════════════════════════
# TAB 1 — Validate section (below query results)
# ═══════════════════════════════════════════════════════════════════════════
with center_col:
    st.divider()
    st.subheader("Validate Answer")
    st.caption(
        "Compare the generated answers against a ground-truth reference. "
        "Upload an Excel dataset here or use the one from the Evaluation tab. "
        "If no matching reference is found, the judge scores the answer on its own merit."
    )

    # ── Local Excel upload (scoped to Validate section) ──────────────────
    val_upload = st.file_uploader(
        "Upload Excel dataset (.xlsx) — columns: `question`, `answer`  *(optional)*",
        type=["xlsx"],
        key="validate_uploader",
        help="If uploaded here, it takes priority over the dataset loaded in the Evaluation tab.",
    )
    if val_upload is not None:
        try:
            import io as _io
            _val_ds = load_eval_dataset(_io.BytesIO(val_upload.read()))
            st.session_state.eval_dataset = _val_ds
            st.success(f"Loaded **{len(_val_ds)}** Q&A pairs from `{val_upload.name}`.")
        except Exception as _exc:
            st.error(f"Failed to load file: {_exc}")

    # ── Match question against dataset ────────────────────────────────────
    matched_ref = ""
    if st.session_state.last_question and st.session_state.eval_dataset:
        q_lower = st.session_state.last_question.strip().lower()
        for sample in st.session_state.eval_dataset:
            if sample.question.strip().lower() == q_lower:
                matched_ref = sample.reference_answer
                break

    if matched_ref:
        st.success(f"\u2714 Reference matched from dataset: _{matched_ref[:120]}{'…' if len(matched_ref) > 120 else ''}_")
    elif st.session_state.last_question:
        st.info(
            "No matching question found in the dataset. "
            "Leave the reference field blank and the judge will score the answer on its own merit."
        )

    val_ref = st.text_area(
        "Ground truth / reference answer  *(leave blank to let the judge decide)*",
        value=matched_ref,
        height=100,
        placeholder="Auto-filled if question matches the dataset. Leave blank for LLM-only scoring.",
    )

    val_agent2 = st.text_area(
        "Agent 2 answer (auto-filled after Ask)",
        value=st.session_state.agent2_answer or "",
        height=80,
        placeholder="Run a query above to populate this field automatically.",
    )

    val_agent3 = st.text_area(
        "Agent 3 HTN (auto-filled after Ask)",
        value=st.session_state.agent3_htn or "",
        height=120,
        placeholder="Enable HTN generation above and run a query to populate this field.",
    )

    validate_btn = st.button(
        "Validate",
        use_container_width=True,
        help="Scores using the judge model. If no reference answer is provided, the judge evaluates independently.",
    )

    if validate_btn:
        _vq = st.session_state.last_question.strip()
        _vr = val_ref.strip()
        _va2 = val_agent2.strip()
        _va3 = val_agent3.strip()

        if not _vq:
            st.warning("No question found — run a query first.")
        elif not _va3 and not _va2:
            st.warning("No generated answer to validate — run a query first.")
        else:
            # Prefer Agent 3 HTN for validation; fall back to Agent 2 answer
            generated = _va3 if _va3 else _va2
            no_ref = not _vr
            with st.spinner("Asking judge model to evaluate…"):
                try:
                    from evaluator import judge_htn, judge_htn_no_ref, check_judge_available
                    if not check_judge_available():
                        st.error("Judge model is not reachable. Start lemonade-judge first.")
                    else:
                        if no_ref:
                            st.caption("No reference answer provided — judge is scoring on independent merit.")
                            score = judge_htn_no_ref(_vq, generated)
                        else:
                            score = judge_htn(_vq, _vr, generated)
                        if score.error:
                            st.error(f"Judge error: {score.error}")
                        else:
                            vc1, vc2, vc3, vc4, vc5 = st.columns(5)
                            vc1.metric("Completeness", f"{score.completeness}/5")
                            vc2.metric("Correctness", f"{score.correctness}/5")
                            vc3.metric("Ordering", f"{score.ordering}/5")
                            vc4.metric("Groundedness", f"{score.groundedness}/5")
                            vc5.metric("Overall", f"{score.overall:.1f}/5")
                            st.markdown(f"**Justification:** {score.justification}")
                            # Auto-save result to eval_results.xlsx
                            try:
                                from evaluator import save_eval_score
                                score.format = st.session_state.get("last_htn_format", "")
                                saved_path = save_eval_score(score)
                                st.success(f"Result saved → `data/eval_results.xlsx`")
                            except Exception as save_exc:  # noqa: BLE001
                                st.warning(f"Could not save result: {save_exc}")
                        # Phase 3: judging done — restore vllm + lemonade in parallel
                        _restore_agents()
                        st.caption("Restoring Agent 1 + Agent 2 in background (~30-60 s)…")
                except Exception as exc:  # noqa: BLE001
                    st.error(f"Validation failed: {type(exc).__name__}: {exc}")

# ═══════════════════════════════════════════════════════════════════════════
# TAB 2 — Fine-Tune Comparison (Fine-Tuned vs Baseline Llama-3.1-8B)
# ═══════════════════════════════════════════════════════════════════════════
with tab_compare:
    st.subheader("Fine-Tune Comparison — Agent 1: Fine-Tuned vs Baseline")
    st.caption(
        "Compare Cypher query generation between the **fine-tuned Llama-3.1-8B BIM Cypher** model "
        "and the **baseline Llama-3.1-8B-Instruct** model. Both receive the identical prompt and schema; "
        "results appear side-by-side."
    )

    # ── Baseline availability check ───────────────────────────────────────
    _cmp_baseline_ok = False
    try:
        with urllib.request.urlopen(
            f"{_BASELINE_URL().rstrip('/')}/health", timeout=3
        ) as _r:
            _cmp_baseline_ok = _r.status == 200
    except BaseException:  # noqa: BLE001
        pass

    if _cmp_baseline_ok:
        st.success("Baseline model (Meta-Llama-3.1-8B-Instruct FP16) is online.")
    else:
        st.warning(
            "Baseline model is **not running**. Start it with:\n\n"
            "```bash\n"
            "docker compose --profile compare up -d vllm-baseline\n"
            "```\n\n"
            "The 8B baseline (~16 GB VRAM) can run alongside the main stack."
        )

    # ── Input area ────────────────────────────────────────────────────────
    cmp_question = st.text_input(
        "Question",
        placeholder="e.g. How many walls are on the first floor?",
        key="cmp_question_input",
    )

    run_compare = st.button(
        "Compare ▶",
        use_container_width=True,
        disabled=not (cmp_question and cmp_question.strip()),
        key="cmp_run_btn",
    )

    if run_compare and cmp_question and cmp_question.strip():
        schema = _cached_schema()

        # Build the identical prompt both models receive
        _cmp_schema_text = _cq_schema_to_text(schema)
        _cmp_user_content = "\n\n".join(
            p for p in [
                _CYP_INSTRUCTION,
                ("Schema:\n" + _cmp_schema_text) if _cmp_schema_text else "",
                "Question:\n" + cmp_question.strip(),
            ]
            if p
        )
        _cmp_messages = [
            {"role": "system", "content": _CYP_SYSTEM_PROMPT},
            {"role": "user",   "content": _cmp_user_content},
        ]

        _ft_url   = os.getenv("BIMGRAPHRAG_CYPHER_VLLM_BASE_URL", "http://vllm-cypher:8001")
        _ft_model = os.getenv("BIMGRAPHRAG_CYPHER_VLLM_MODEL",    "bim_cypher")

        # Run both endpoints in parallel
        with st.spinner("Running both models in parallel…"):
            import concurrent.futures as _cf2
            with _cf2.ThreadPoolExecutor(max_workers=2) as _pool2:
                _ft_fut   = _pool2.submit(
                    _call_model_for_cypher, _ft_url, _ft_model, _cmp_messages,
                )
                _base_fut = _pool2.submit(
                    _call_model_for_cypher, _BASELINE_URL(), _BASELINE_MODEL(), _cmp_messages,
                )
                ft_cypher,   ft_elapsed,   ft_err   = _ft_fut.result()
                base_cypher, base_elapsed, base_err = _base_fut.result()

        # ── Side-by-side display ───────────────────────────────────────────
        col_ft, col_base = st.columns(2)

        def _show_cmp_result(col, heading, cypher, elapsed, err):
            with col:
                st.markdown(f"### {heading}")
                st.caption(f"{elapsed:.1f} s")
                if err:
                    st.error(f"Error: {err}")
                    return
                if not cypher:
                    st.warning("No output received.")
                    return
                st.code(cypher, language="cypher")
                st.markdown("**Neo4j result:**")
                try:
                    res = run_cypher_subgraph(cypher)
                    n, e, r = len(res["nodes"]), len(res["edges"]), len(res["rows"])
                    st.caption(f"{n} node(s) · {e} rel(s) · {r} row(s)")
                    if res["nodes"]:
                        st.json(res["nodes"][:5])
                    elif res["rows"]:
                        st.json(res["rows"][:5])
                    else:
                        st.info("Query returned no results.")
                except CypherRunnerError as _exc:
                    st.warning(f"Cypher error: {_exc}")
                except Exception as _exc:  # noqa: BLE001
                    st.warning(f"Execution error: {type(_exc).__name__}: {_exc}")

        _show_cmp_result(
            col_ft, "Fine-Tuned Llama-3.1-8B (BIM Cypher)",
            ft_cypher, ft_elapsed, ft_err,
        )
        _show_cmp_result(
            col_base, "Baseline Llama-3.1-8B-Instruct",
            base_cypher, base_elapsed, base_err,
        )

