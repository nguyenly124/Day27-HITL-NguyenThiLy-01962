import os
import json
from datetime import datetime
from typing import Optional, TypedDict, List
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

from models import AuditEntry

AUDIT_LOG_FILE = os.path.join(os.path.dirname(__file__), "audit_log.json")


class GraphState(TypedDict, total=False):
    customer_id: str
    proposed_action: str
    confidence_score: float
    reasoning: str
    human_decision: Optional[str]
    # Helper fields for richer evaluation & review
    total_operating_income: Optional[float]
    churn_probability: Optional[float]
    final_action: Optional[str]
    reviewer_id: Optional[str]
    review_notes: Optional[str]


def log_audit_entry(entry: AuditEntry, filepath: str = AUDIT_LOG_FILE):
    """Lưu một bản ghi AuditEntry vào audit_log.json không ghi đè lịch sử cũ."""
    entries = []
    if os.path.exists(filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if content:
                    entries = json.loads(content)
        except Exception:
            entries = []

    entries.append(entry.model_dump())

    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)


def evaluate_customer(state: GraphState) -> GraphState:
    """
    Agent reasoning node:
    Đánh giá churn risk, đề xuất proposed_action, confidence_score và reasoning.
    Nếu state đã được truyền sẵn proposed_action và confidence_score (ví dụ từ test scenarios),
    nó sẽ ưu tiên giữ nguyên để phục vụ các bài kiểm thử chính xác.
    """
    proposed_action = state.get("proposed_action")
    confidence_score = state.get("confidence_score")
    reasoning = state.get("reasoning")
    
    churn_prob = state.get("churn_probability", 0.5)
    toi = state.get("total_operating_income", 50000000.0)

    if not proposed_action or confidence_score is None:
        # Giả lập logic tính toán dựa trên TOI và churn probability
        if churn_prob > 0.7 and toi >= 40000000.0:
            proposed_action = "increase_credit_limit"
            confidence_score = 0.94
            reasoning = f"Customer has high churn risk ({churn_prob:.0%}) and high TOI ({toi:,.0f} VND). High-value retention via credit limit increase is recommended."
        elif churn_prob > 0.4:
            proposed_action = "send_email"
            confidence_score = 0.91
            reasoning = f"Customer has moderate churn risk ({churn_prob:.0%}). Standard retention email campaign is suitable."
        else:
            proposed_action = "send_email"
            confidence_score = 0.78
            reasoning = f"Customer churn signals are ambiguous (churn probability {churn_prob:.0%}). Email campaign suggested with low confidence."

    return {
        **state,
        "proposed_action": proposed_action,
        "confidence_score": float(confidence_score),
        "reasoning": reasoning or "Agent evaluated customer profile.",
    }


def route_action(state: GraphState) -> str:
    """
    Conditional edge function cài đặt 3 quy tắc routing:
    - Rule 1 (Policy Override): proposed_action == 'increase_credit_limit' -> 'execute_high_risk_action'
    - Rule 2 (Auto-Execute): low-risk ('send_email') và confidence_score >= 0.85 -> 'execute_low_risk_action'
    - Rule 3 (Escalate/Suggest): confidence_score < 0.85 -> 'execute_high_risk_action'
    """
    action = state.get("proposed_action", "")
    confidence = float(state.get("confidence_score", 0.0))

    # Rule 1 - Policy Override
    if action == "increase_credit_limit":
        return "execute_high_risk_action"

    # Rule 2 - Auto-Execute (low-risk và confidence >= 0.85)
    if action == "send_email" and confidence >= 0.85:
        return "execute_low_risk_action"

    # Rule 3 - Escalate / Suggest (confidence < 0.85 hoặc action rủi ro khác)
    return "execute_high_risk_action"


def execute_low_risk_action(state: GraphState) -> GraphState:
    """
    Thực thi tự động hành động low-risk khi đáp ứng đủ ngưỡng tin cậy.
    """
    action = state.get("proposed_action", "send_email")
    print(f"[AUTO-EXECUTE] Executing low-risk action '{action}' for customer {state.get('customer_id')}")

    # Ghi log audit cho auto-execute để có đầy đủ vết kiểm toán
    entry = AuditEntry(
        timestamp=datetime.now().isoformat(),
        agent_id="churn-risk-agent",
        action=action,
        confidence=float(state.get("confidence_score", 0.0)),
        reviewer_id="system",
        decision="auto_execute",
        notes=f"Auto-executed low-risk action with confidence {state.get('confidence_score')}",
    )
    log_audit_entry(entry)

    return {
        **state,
        "final_action": action,
        "human_decision": "auto_execute",
    }


def execute_high_risk_action(state: GraphState) -> GraphState:
    """
    Thực thi sau khi human operator review (Approve, Reject, hoặc Edit).
    Lưu kết quả quyết định vào audit_log.json.
    """
    human_decision = state.get("human_decision", "approve")
    proposed_action = state.get("proposed_action", "")
    confidence = float(state.get("confidence_score", 0.0))
    reviewer_id = state.get("reviewer_id", "operator_01")
    notes = state.get("review_notes")

    final_action = proposed_action

    if human_decision == "approve":
        final_action = proposed_action
        print(f"[HITL APPROVED] Executing '{final_action}' for customer {state.get('customer_id')}")
    elif human_decision == "reject":
        final_action = "aborted"
        print(f"[HITL REJECTED] Action '{proposed_action}' was aborted for customer {state.get('customer_id')}")
    elif human_decision == "edit":
        # Lấy action đã chỉnh sửa nếu có trong state, ngược lại dùng final_action hiện thời
        final_action = state.get("final_action", proposed_action)
        print(f"[HITL EDITED] Executing edited action '{final_action}' for customer {state.get('customer_id')}")

    # Tạo bản ghi AuditEntry
    entry = AuditEntry(
        timestamp=datetime.now().isoformat(),
        agent_id="churn-risk-agent",
        action=final_action if human_decision != "reject" else proposed_action,
        confidence=confidence,
        reviewer_id=reviewer_id,
        decision=human_decision,
        notes=notes,
    )
    log_audit_entry(entry)

    return {
        **state,
        "final_action": final_action,
    }


def build_graph(memory: Optional[MemorySaver] = None):
    """
    Xây dựng và biên dịch LangGraph StateGraph với checkpointer và interrupt_before.
    """
    if memory is None:
        memory = MemorySaver()

    builder = StateGraph(GraphState)

    # Thêm các nodes
    builder.add_node("evaluate_customer", evaluate_customer)
    builder.add_node("execute_low_risk_action", execute_low_risk_action)
    builder.add_node("execute_high_risk_action", execute_high_risk_action)

    # Thêm edges
    builder.add_edge(START, "evaluate_customer")
    builder.add_conditional_edges(
        "evaluate_customer",
        route_action,
        {
            "execute_low_risk_action": "execute_low_risk_action",
            "execute_high_risk_action": "execute_high_risk_action",
        },
    )
    builder.add_edge("execute_low_risk_action", END)
    builder.add_edge("execute_high_risk_action", END)

    # Compile graph với interrupt_before tại execute_high_risk_action
    graph = builder.compile(
        checkpointer=memory,
        interrupt_before=["execute_high_risk_action"],
    )

    return graph
