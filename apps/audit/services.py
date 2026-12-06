from apps.audit.models import AuditLog


def log_audit(
    *,
    company,
    action: str,
    user=None,
    branch=None,
    target_model: str = "",
    target_id: str = "",
    device_info: str = "",
    metadata: dict | None = None,
) -> AuditLog:
    """Create an immutable audit log record."""
    return AuditLog.objects.create(
        company=company,
        branch=branch,
        user=user,
        action=action,
        target_model=target_model,
        target_id=str(target_id) if target_id else "",
        device_info=device_info[:255] if device_info else "",
        metadata=metadata or {},
    )
