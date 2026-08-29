# Hướng dẫn Vận hành Hệ thống LangGraph HITL (Day 27)

Tài liệu này cung cấp hướng dẫn cài đặt, cấu hình và vận hành hệ thống Human-in-the-Loop (HITL) cho bài toán đánh giá Churn Risk của khách hàng.

---

## 1. Cấu trúc Dự án
```
Day27-HITL-NguyenThiLy-01962/
├── app.py                    # Giao diện Streamlit cho Human Reviewer
├── graph.py                  # LangGraph Workflow (State, Nodes, Routing, Interrupt)
├── models.py                 # Pydantic Schema (AuditEntry)
├── test_workflow.py          # Bộ kiểm thử tự động toàn diện
├── audit_log.json            # Vết kiểm toán (Audit Trail)
├── reflection_answers.md     # Giải đáp 3 câu hỏi tư duy (Reflection Questions)
├── requirements.txt          # Danh sách thư viện phụ thuộc
├── USER_GUIDE.md             # Hướng dẫn sử dụng
```

---

## 2. Cài đặt Phụ thuộc

Yêu cầu môi trường: **Python 3.10+**.

Cài đặt các gói thư viện qua terminal:
```bash
pip install -r requirements.txt
```

Hoặc kích hoạt virtual environment:
```bash
# Windows
.\.venv\Scripts\activate
pip install -r requirements.txt
```

Các thư viện nòng cốt:
- `langgraph`: Khung xây dựng stateful workflow, checkpointer và interrupt.
- `langchain-core`: Cung cấp primitives cho AI agent workflow.
- `streamlit`: Giao diện web dashboard cho Human Operator.
- `pydantic`: Validation và định nghĩa schema cho Audit log.

---

## 3. Quy tắc Định tuyến (Routing Logic) & Ngưỡng Tin cậy

Hệ thống kết hợp giữa suy luận của agent, ngưỡng tin cậy và chính sách nghiệp vụ cứng:

1. **Ngưỡng tin cậy (Confidence Threshold)**: `0.85`
2. **Hard Policy Rule (Rule 1 - Policy Override)**:
   - Nếu hành động là `increase_credit_limit` (tăng hạn mức tín dụng - hành động rủi ro tài chính cao), workflow **bắt buộc dừng lại để con người phê duyệt**, bất kể điểm tin cậy đạt bao nhiêu (kể cả 0.99).
3. **Auto-Execute (Rule 2)**:
   - Nếu hành động là low-risk (`send_email`) VÀ `confidence_score >= 0.85`, hệ thống tự động thực thi và ghi nhận log mà không cần làm phiền con người.
4. **Escalation / Suggest (Rule 3)**:
   - Nếu hành động có `confidence_score < 0.85` (dù là `send_email`), hệ thống coi là không đủ độ tin cậy và chuyển sang chờ con người phê duyệt.

---

## 4. Cách chạy và Kiểm thử Hệ thống

### A. Kiểm thử Tự động (Automated Tests)
Chạy bộ test suite bao gồm toàn bộ các kịch bản (Policy Override, Auto-Execute, Escalation, Approve, Reject, Edit, Audit Log persistence):
```bash
python test_workflow.py
```
*(Nếu dùng venv: `.\.venv\Scripts\python.exe test_workflow.py`)*

### B. Khởi chạy Giao diện Streamlit UI
Khởi chạy web app:
```bash
streamlit run app.py
```
*(Nếu dùng venv: `.\.venv\Scripts\streamlit.exe run app.py`)*

Sau khi khởi chạy, truy cập trình duyệt tại địa chỉ: `http://localhost:8501`.

---

## 5. Hướng dẫn Thao tác trên Giao diện Streamlit

1. **Chọn kịch bản (Scenario)** ở Sidebar bên trái:
   - *Kịch bản 1*: `send_email` với confidence `0.92` -> Bấm "Khởi chạy" sẽ thấy hệ thống **Auto-Execute**.
   - *Kịch bản 2*: `increase_credit_limit` với confidence `0.96` -> Graph tạm dừng trước `execute_high_risk_action` do **Hard Policy Override**.
   - *Kịch bản 3*: `send_email` với confidence `0.78` -> Graph tạm dừng do **Confidence < 0.85**.
   - *Kịch bản 4*: Tự nhập ID khách hàng, hành động và số điểm bất kỳ.
2. **Thao tác Phê duyệt (Action Card)**:
   - Khi graph tạm dừng tại checkpoint, Action Card sẽ hiển thị chi tiết: Customer ID, Proposed Action, Confidence Score, Agent Reasoning.
   - **Tab Approve (Phê duyệt)**: Đồng ý thực thi đề xuất gốc của agent. Nhấn nút "Xác nhận APPROVE".
   - **Tab Reject (Từ chối)**: Từ chối hành động, nhập lý do từ chối. Nhấn "Xác nhận REJECT" để huỷ bỏ hoàn toàn đề xuất.
   - **Tab Edit (Chỉnh sửa)**: Lựa chọn hành động thay thế an toàn hơn (ví dụ hạ hạn mức tín dụng xuống 20M VND hoặc chuyển sang gửi voucher) và nhập ghi chú. Nhấn "Xác nhận EDIT & Thực thi".
3. **Xem Vết kiểm toán (Audit Trail)**:
   - Cột bên phải hiển thị danh sách tất cả các quyết định (thời gian, người duyệt, loại quyết định, action, confidence).
   - Mở rộng rộng mục *"Xem chi tiết JSON raw logs"* để xem toàn bộ payload JSON.

---

## 6. Vị trí Lưu trữ Audit Log
Tất cả các bản ghi quyết định của Agent và Human Reviewer được lưu tuần tự vào file:
```
./audit_log.json
```
Mỗi bản ghi tuân thủ nghiêm ngặt schema `AuditEntry`:
```json
{
  "timestamp": "2026-08-29T19:50:00.123456",
  "agent_id": "churn-risk-agent",
  "action": "increase_credit_limit",
  "confidence": 0.96,
  "reviewer_id": "operator_01",
  "decision": "approve",
  "notes": "Operator approved proposed action."
}
```
Lịch sử audit luôn được append và không bị ghi đè khi có các quyết định mới.
