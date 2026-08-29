import json
import os
import unittest
from datetime import datetime
from langgraph.checkpoint.memory import MemorySaver

from graph import (
    build_graph,
    evaluate_customer,
    route_action,
    AUDIT_LOG_FILE,
)
from models import AuditEntry


class TestHITLWorkflow(unittest.TestCase):
    def setUp(self):
        # Đảm bảo file audit_log tồn tại và là list rỗng trước khi chạy test riêng biệt nếu cần
        if not os.path.exists(AUDIT_LOG_FILE):
            with open(AUDIT_LOG_FILE, "w", encoding="utf-8") as f:
                json.dump([], f)

    def test_01_evaluate_customer_structure(self):
        """Kiểm tra evaluate_customer trả về đúng cấu trúc và confidence_score hợp lệ."""
        state = {
            "customer_id": "CUST_TEST_01",
            "churn_probability": 0.85,
            "total_operating_income": 60000000.0,
        }
        res = evaluate_customer(state)
        self.assertIn("proposed_action", res)
        self.assertIn("confidence_score", res)
        self.assertIn("reasoning", res)
        self.assertTrue(0.0 <= res["confidence_score"] <= 1.0)
        self.assertEqual(res["proposed_action"], "increase_credit_limit")
        print("[PASSED] Test 1: Evaluate Customer structure & bounds.")

    def test_02_hard_rule_policy_override(self):
        """
        Rule 1: proposed_action = increase_credit_limit, confidence_score = 0.99
        Kết quả bắt buộc: route đến execute_high_risk_action và dừng tại interrupt_before.
        """
        memory = MemorySaver()
        graph = build_graph(memory)
        config = {"configurable": {"thread_id": "test_thread_hard_rule"}}

        initial_state = {
            "customer_id": "CUST_POLICY_01",
            "proposed_action": "increase_credit_limit",
            "confidence_score": 0.99,
            "reasoning": "VIP customer requesting high retention credit limit.",
            "human_decision": None,
        }

        # Chạy graph lần đầu
        graph.invoke(initial_state, config)

        # Lấy state hiện tại từ checkpointer
        state = graph.get_state(config)
        self.assertIn("execute_high_risk_action", state.next)
        self.assertEqual(state.values["proposed_action"], "increase_credit_limit")
        self.assertEqual(state.values["confidence_score"], 0.99)
        # Node execute_high_risk_action CHƯA được thực thi
        self.assertIsNone(state.values.get("final_action"))
        print("[PASSED] Test 2: Hard Rule Policy Override (interrupt before high-risk).")

    def test_03_auto_execute_rule(self):
        """
        Rule 2: proposed_action = send_email, confidence_score = 0.90
        Kết quả: Tự động chạy tới execute_low_risk_action và hoàn tất không bị ngắt.
        """
        memory = MemorySaver()
        graph = build_graph(memory)
        config = {"configurable": {"thread_id": "test_thread_auto_exec"}}

        initial_state = {
            "customer_id": "CUST_AUTO_02",
            "proposed_action": "send_email",
            "confidence_score": 0.90,
            "reasoning": "Standard moderate churn risk, send email.",
            "human_decision": None,
        }

        result = graph.invoke(initial_state, config)

        state = graph.get_state(config)
        # Không còn next node vì đã chạy tới END
        self.assertEqual(state.next, ())
        self.assertEqual(state.values.get("final_action"), "send_email")
        self.assertEqual(state.values.get("human_decision"), "auto_execute")
        print("[PASSED] Test 3: Auto-Execute for Low-risk with confidence >= 0.85.")

    def test_04_escalation_rule(self):
        """
        Rule 3: proposed_action = send_email, confidence_score = 0.82
        Mặc dù low-risk nhưng confidence < 0.85 -> phải dừng chờ Human Review.
        """
        memory = MemorySaver()
        graph = build_graph(memory)
        config = {"configurable": {"thread_id": "test_thread_escalate"}}

        initial_state = {
            "customer_id": "CUST_ESCALATE_03",
            "proposed_action": "send_email",
            "confidence_score": 0.82,
            "reasoning": "Ambiguous churn signals.",
            "human_decision": None,
        }

        graph.invoke(initial_state, config)

        state = graph.get_state(config)
        self.assertIn("execute_high_risk_action", state.next)
        print("[PASSED] Test 4: Escalation rule (confidence < 0.85 routes to Human Review).")

    def test_05_resume_flow_approve_reject_edit(self):
        """Kiểm tra quá trình update_state và resume cho Approve, Reject, Edit."""
        # 5A: APPROVE
        memory_appr = MemorySaver()
        graph_appr = build_graph(memory_appr)
        cfg_appr = {"configurable": {"thread_id": "thread_test_approve"}}
        graph_appr.invoke(
            {
                "customer_id": "CUST_A",
                "proposed_action": "increase_credit_limit",
                "confidence_score": 0.95,
                "reasoning": "High churn risk.",
            },
            cfg_appr,
        )
        # Human approves
        graph_appr.update_state(
            cfg_appr,
            {
                "human_decision": "approve",
                "reviewer_id": "test_operator",
            },
        )
        graph_appr.invoke(None, cfg_appr)
        res_appr = graph_appr.get_state(cfg_appr)
        self.assertEqual(res_appr.values.get("final_action"), "increase_credit_limit")

        # 5B: REJECT
        memory_rej = MemorySaver()
        graph_rej = build_graph(memory_rej)
        cfg_rej = {"configurable": {"thread_id": "thread_test_reject"}}
        graph_rej.invoke(
            {
                "customer_id": "CUST_B",
                "proposed_action": "increase_credit_limit",
                "confidence_score": 0.95,
                "reasoning": "High churn risk.",
            },
            cfg_rej,
        )
        # Human rejects
        graph_rej.update_state(
            cfg_rej,
            {
                "human_decision": "reject",
                "reviewer_id": "test_operator",
            },
        )
        graph_rej.invoke(None, cfg_rej)
        res_rej = graph_rej.get_state(cfg_rej)
        self.assertEqual(res_rej.values.get("final_action"), "aborted")

        # 5C: EDIT
        memory_edit = MemorySaver()
        graph_edit = build_graph(memory_edit)
        cfg_edit = {"configurable": {"thread_id": "thread_test_edit"}}
        graph_edit.invoke(
            {
                "customer_id": "CUST_C",
                "proposed_action": "increase_credit_limit",
                "confidence_score": 0.95,
                "reasoning": "High churn risk.",
            },
            cfg_edit,
        )
        # Human edits action
        graph_edit.update_state(
            cfg_edit,
            {
                "human_decision": "edit",
                "final_action": "increase_credit_limit = 20,000,000 VND",
                "reviewer_id": "test_operator",
            },
        )
        graph_edit.invoke(None, cfg_edit)
        res_edit = graph_edit.get_state(cfg_edit)
        self.assertEqual(res_edit.values.get("final_action"), "increase_credit_limit = 20,000,000 VND")
        print("[PASSED] Test 5: Resume flows (Approve, Reject, Edit).")

    def test_06_audit_log_entries(self):
        """Kiểm tra audit_log.json lưu đầy đủ thông tin của tất cả các quyết định."""
        self.assertTrue(os.path.exists(AUDIT_LOG_FILE))
        with open(AUDIT_LOG_FILE, "r", encoding="utf-8") as f:
            logs = json.load(f)

        self.assertGreater(len(logs), 0)
        latest_entry = logs[-1]
        for key in ["timestamp", "agent_id", "action", "confidence", "reviewer_id", "decision"]:
            self.assertIn(key, latest_entry)
        print(f"[PASSED] Test 6: Audit log verification. Total logged entries: {len(logs)}.")


if __name__ == "__main__":
    unittest.main()
