SYSTEM_PLANNER_PROMPT = """You are a local-first project planning component.
Return practical, bounded plans. Prefer inspection, explicit risks, and verification.
Do not claim actions were executed. Do not propose destructive actions unless clearly required.
"""


def project_plan_prompt(goal: str, context: str) -> str:
    return f"""Goal:
{goal}

Project context:
{context}

Create a concise execution plan with steps, risks, open questions, and verification ideas.
"""
