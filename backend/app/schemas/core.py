import uuid


def generate_trace_id() -> str:
    """Identificador único usado em `request_id` das respostas de erro."""
    return str(uuid.uuid4())
