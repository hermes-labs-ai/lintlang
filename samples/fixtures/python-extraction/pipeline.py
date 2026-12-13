"""Static scanner fixture. Tool constructors are never executed."""

SYSTEM_PROMPT = "You are an assistant. Read the order details before responding. Read the order details before responding. Read the order details before responding. Read the order details before responding. Read the order details before responding. Return JSON."
BACKUP_PROMPT = "You are an assistant. Read the order details before responding. Read the order details before responding. Read the order details before responding. Read the order details before responding. Read the order details before responding. Keep trying until it works."

TOOLS = [
    {"name": "docs", "description": "Retrieve a particular document from the archive.", "parameters": {}},
    {"name": "docs.lookup", "description": "", "parameters": {"required": ["subject"]}},
    {"name": "docs.lookup", "description": "", "parameters": {}},
]

CONFIDENCE_THRESHOLD: float = 0.75
LABEL = "# calibrated on the development set"
USE_THRESHOLD = True
