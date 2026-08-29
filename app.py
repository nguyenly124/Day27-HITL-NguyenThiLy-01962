import json
import os
import streamlit as st
from datetime import datetime

from graph import build_graph, AUDIT_LOG_FILE
from models import AuditEntry

st.set_page_config(
    page_title="Customer Churn Risk - HITL Dashboard",
    page_icon="🛡️",
    layout="wide",
)

st.title("🛡️ Customer Churn Risk - Human-in-the-Loop Workflow")
st.caption("Hệ thống LangGraph kết hợp Agent Reasoning, Confidence Routing, Hard Policy Override và Streamlit Approval")

# Khởi tạo graph trong session_state để không bị khởi tạo lại mỗi lần rerun
if "graph" not in st.session_state:
    st.session_state.graph = build_graph()

if "thread_id" not in st.session_state:
    st.session_state.thread_id = "thread_cust_001"

if "last_status" not in st.session_state:
    st.session_state.last_status = None

# Sidebar cấu hình & kịch bản test
with st.sidebar:
    st.header("⚙️ Thiết lập & Kịch bản Test")
    st.write("Chọn kịch bản có sẵn để kiểm tra các rule hoặc nhập tùy chỉnh:")

    scenario = st.selectbox(
        "Kịch bản thử nghiệm:",
        [
            "1. Rule 2: Auto-Execute (send_email, conf=0.92)",
            "2. Rule 1: Policy Override (increase_credit_limit, conf=0.96)",
            "3. Rule 3: Escalate (send_email, conf=0.78)",
            "4. Tùy chỉnh (Custom Input)",
        ],
    )

    reviewer_id = st.text_input("Reviewer ID (Người duyệt):", value="operator_01")

    # Điền giá trị mặc định theo scenario
    if scenario.startswith("1."):
        default_cid = "CUST-LOWRISK-01"
        default_action = "send_email"
        default_conf = 0.92
        default_reasoning = "Khách hàng có khả năng rời bỏ trung bình (45%), không yêu cầu can thiệp tài chính rủi ro cao."
    elif scenario.startswith("2."):
        default_cid = "CUST-HIGHRISK-02"
        default_action = "increase_credit_limit"
        default_conf = 0.96
        default_reasoning = "Khách hàng VIP có nguy cơ rời bỏ cao (85%). Đề xuất tăng hạn mức tín dụng lên 50,000,000 VND để giữ chân."
    elif scenario.startswith("3."):
        default_cid = "CUST-ESCALATE-03"
        default_action = "send_email"
        default_conf = 0.78
        default_reasoning = "Tín hiệu hành vi khách hàng không đồng nhất, độ tin cậy của mô hình thấp hơn ngưỡng an toàn (0.85)."
    else:
        default_cid = "CUST-CUSTOM-99"
        default_action = "send_email"
        default_conf = 0.80
        default_reasoning = "Đánh giá tuỳ chỉnh từ người vận hành."

    cust_id = st.text_input("Customer ID:", value=default_cid)
    action_choice = st.selectbox(
        "Proposed Action:",
        ["send_email", "increase_credit_limit"],
        index=0 if default_action == "send_email" else 1,
    )
    conf_score = st.slider(
        "Confidence Score:",
        min_value=0.0,
        max_value=1.0,
        value=float(default_conf),
        step=0.01,
    )
    reasoning_text = st.text_area("Agent Reasoning:", value=default_reasoning)

    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        start_button = st.button("🚀 Khởi chạy Workflow", use_container_width=True, type="primary")
    with col_btn2:
        reset_button = st.button("🔄 Reset Graph State", use_container_width=True)

# Xử lý Reset
if reset_button:
    # Sinh thread mới để reset hoàn toàn memory của phiên
    st.session_state.thread_id = f"thread_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    st.session_state.last_status = "Đã làm mới phiên làm việc với Thread ID mới."
    st.rerun()

config = {"configurable": {"thread_id": st.session_state.thread_id}}

# Xử lý Khởi chạy Workflow
if start_button:
    st.session_state.last_status = None
    # Reset thread_id cho phiên mới để kiểm tra độc lập
    st.session_state.thread_id = f"thread_{cust_id}_{datetime.now().strftime('%M%S')}"
    config = {"configurable": {"thread_id": st.session_state.thread_id}}

    initial_state = {
        "customer_id": cust_id,
        "proposed_action": action_choice,
        "confidence_score": float(conf_score),
        "reasoning": reasoning_text,
        "human_decision": None,
        "reviewer_id": reviewer_id,
    }

    # Chạy graph lần đầu (sẽ ngắt nếu gặp interrupt_before)
    result = st.session_state.graph.invoke(initial_state, config)
    st.session_state.last_result = result
    st.rerun()

# Kiểm tra trạng thái hiện tại của Graph qua get_state
current_state = st.session_state.graph.get_state(config)
next_steps = current_state.next if current_state else ()

# ======================= MAIN CONTENT =======================
col_main, col_audit = st.columns([3, 2])

with col_main:
    st.subheader("📋 Trạng thái Xử lý Workflow")
    st.info(f"**Current Thread ID**: `{st.session_state.thread_id}` | **Next Node**: `{next_steps or 'Completed / Idle'}`")

    # Trường hợp 1: Graph bị INTERRUPT trước execute_high_risk_action -> CẦN HUMAN REVIEW
    if "execute_high_risk_action" in next_steps:
        st.warning("⚠️ **Workflow đã tạm dừng tại Checkpoint**: Hành động được đánh giá có rủi ro cao hoặc cần sự phê duyệt từ con người (HITL).")
        
        state_values = current_state.values
        proposed = state_values.get("proposed_action", "")
        confidence = state_values.get("confidence_score", 0.0)
        reasoning = state_values.get("reasoning", "")
        customer = state_values.get("customer_id", "")

        # Action Card
        with st.container(border=True):
            st.markdown(f"### 👤 Action Card - Khách hàng: `{customer}`")
            card_col1, card_col2 = st.columns([1, 1])
            with card_col1:
                st.markdown(f"**Proposed Action:** `{proposed}`")
                st.markdown(f"**Confidence Score:** `{confidence:.2f}` / 1.00")
            with card_col2:
                if proposed == "increase_credit_limit":
                    st.error("🛡️ **Lý do kích hoạt:** Hard Policy Override (bắt buộc duyệt tăng tín dụng)")
                else:
                    st.warning("⚠️ **Lý do kích hoạt:** Confidence Score < 0.85 (ngưỡng an toàn)")
            
            st.markdown(f"**Agent Reasoning:** *{reasoning}*")

        st.markdown("### 🧑‍💼 Human Operator Review:")
        decision_tab1, decision_tab2, decision_tab3 = st.tabs(["✅ Phê duyệt (Approve)", "❌ Từ chối (Reject)", "✏️ Chỉnh sửa (Edit)"])

        # TAB 1: APPROVE
        with decision_tab1:
            st.write("Bạn đồng ý thực thi hành động được đề xuất bởi agent:")
            if st.button("Xác nhận APPROVE", key="btn_approve", type="primary"):
                st.session_state.graph.update_state(
                    config,
                    {
                        "human_decision": "approve",
                        "reviewer_id": reviewer_id,
                        "review_notes": "Operator approved proposed action.",
                    },
                )
                # Resume graph
                res = st.session_state.graph.invoke(None, config)
                st.success(f"✅ Đã phê duyệt và thực thi hành động: `{proposed}`!")
                st.rerun()

        # TAB 2: REJECT
        with decision_tab2:
            st.write("Từ chối thực thi hành động được đề xuất:")
            reject_reason = st.text_input("Lý do từ chối:", value="Hành động không phù hợp với hồ sơ tín dụng hiện tại.", key="input_reject")
            if st.button("Xác nhận REJECT", key="btn_reject"):
                st.session_state.graph.update_state(
                    config,
                    {
                        "human_decision": "reject",
                        "reviewer_id": reviewer_id,
                        "review_notes": reject_reason,
                    },
                )
                # Resume graph
                res = st.session_state.graph.invoke(None, config)
                st.error(f"🛑 Đã từ chối hành động `{proposed}`. Hành động đã bị huỷ bỏ!")
                st.rerun()

        # TAB 3: EDIT
        with decision_tab3:
            st.write("Chỉnh sửa hành động trước khi thực thi:")
            edit_action = st.selectbox(
                "Hành động thay thế / điều chỉnh:",
                [
                    "increase_credit_limit = 20,000,000 VND",
                    "increase_credit_limit = 30,000,000 VND",
                    "send_email (Personalized VIP Voucher)",
                    "send_email (Standard Retention)",
                ],
                key="edit_action_select",
            )
            edit_notes = st.text_area("Ghi chú chỉnh sửa:", value="Operator đã điều chỉnh lại hạn mức/hình thức tiếp cận để giảm thiểu rủi ro.", key="edit_notes")
            if st.button("Xác nhận EDIT & Thực thi", key="btn_edit"):
                st.session_state.graph.update_state(
                    config,
                    {
                        "human_decision": "edit",
                        "final_action": edit_action,
                        "reviewer_id": reviewer_id,
                        "review_notes": edit_notes,
                    },
                )
                # Resume graph
                res = st.session_state.graph.invoke(None, config)
                st.success(f"✏️ Đã cập nhật và thực thi hành động chỉnh sửa: `{edit_action}`!")
                st.rerun()

    # Trường hợp 2: Đã hoàn tất hoặc Auto-Execute
    elif current_state and current_state.values:
        vals = current_state.values
        decision = vals.get("human_decision")
        final_action = vals.get("final_action", vals.get("proposed_action"))
        cid = vals.get("customer_id", "")
        conf = vals.get("confidence_score", 0.0)

        with st.container(border=True):
            st.markdown(f"### 🎉 Kết quả Xử lý - Khách hàng: `{cid}`")
            if decision == "auto_execute":
                st.success(f"⚡ **Tự động thực thi (Auto-Execute)**: `{final_action}` (Confidence: {conf:.2f} >= 0.85)")
            elif decision == "approve":
                st.success(f"✅ **Đã duyệt bởi con người (Approved)**: `{final_action}`")
            elif decision == "reject":
                st.error(f"🛑 **Bị từ chối bởi con người (Rejected)**: Đã huỷ bỏ hành động đề xuất ban đầu.")
            elif decision == "edit":
                st.info(f"✏️ **Đã chỉnh sửa và thực thi (Edited)**: `{final_action}`")
            else:
                st.write(f"Trạng thái: `{vals}`")
            
            st.write(f"**Reasoning:** {vals.get('reasoning')}")
    else:
        st.write("👉 Chọn kịch bản từ sidebar và bấm **🚀 Khởi chạy Workflow** để bắt đầu.")

# ======================= AUDIT TRAIL =======================
with col_audit:
    st.subheader("📜 Audit Trail (Vết kiểm toán)")
    st.caption(f"Đọc từ file `{os.path.basename(AUDIT_LOG_FILE)}`")

    entries = []
    if os.path.exists(AUDIT_LOG_FILE):
        try:
            with open(AUDIT_LOG_FILE, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if content:
                    entries = json.loads(content)
        except Exception as e:
            st.error(f"Lỗi đọc file audit: {e}")

    if entries:
        # Hiển thị các bản ghi mới nhất lên trước
        rev_entries = list(reversed(entries))
        st.write(f"Tổng số bản ghi: **{len(entries)}**")
        
        # Bảng dữ liệu rút gọn
        table_data = []
        for e in rev_entries:
            table_data.append({
                "Thời gian": e.get("timestamp", "")[:19].replace("T", " "),
                "Reviewer": e.get("reviewer_id"),
                "Quyết định": e.get("decision"),
                "Action": e.get("action"),
                "Confidence": f"{e.get('confidence', 0):.2f}",
            })
        st.dataframe(table_data, use_container_width=True)

        with st.expander("🔍 Xem chi tiết JSON raw logs"):
            st.json(rev_entries)
    else:
        st.info("Chưa có bản ghi audit nào.")
