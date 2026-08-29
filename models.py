from typing import Optional
from pydantic import BaseModel, Field


class AuditEntry(BaseModel):
    timestamp: str = Field(..., description="Thời điểm ghi nhận quyết định (ISO format)")
    agent_id: str = Field(..., description="ID của agent thực hiện đánh giá")
    action: str = Field(..., description="Hành động được quyết định hoặc đề xuất")
    confidence: float = Field(..., description="Độ tin cậy của đề xuất ban đầu (0.0 -> 1.0)")
    reviewer_id: str = Field(..., description="ID của reviewer (hoặc system nếu auto)")
    decision: str = Field(..., description="Quyết định: approve, reject, edit, hoặc auto_execute")
    notes: Optional[str] = Field(default=None, description="Ghi chú thêm nếu có")
