from enum import StrEnum


class RoutingStatus(StrEnum):
    SPECIALIST_ONLY = "specialist_only"
    APPROVER_REQUIRED = "approver_required"
    DUPLICATE = "duplicate"


class WorkflowStatus(StrEnum):
    PENDING_SPECIALIST = "pending_specialist"
    PENDING_APPROVER = "pending_approver"
    APPROVED = "approved"
    REJECTED = "rejected"
    DUPLICATE = "duplicate"


class ApproverRole(StrEnum):
    QUOTE_SPECIALIST = "quote_specialist"
    REGIONAL_MANAGER = "regional_manager"
    SALES_OPERATIONS_DIRECTOR = "sales_operations_director"
    VP_SALES = "vp_sales"
