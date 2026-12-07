"""One real Jev call, printed and saved to docs/api-probes/. Costs a fraction of a cent.

    uv run python -m scripts.probe_jev
"""

import json

from app.llm.jev import JevJudge, line_question, read_choice
from app.rules.types import POLine
from app.settings import ROOT, get_settings

settings = get_settings().model_copy(update={"external_calls": "record"})
candidates = (
    POLine(1, "base_rate", "Linehaul Chicago to Dallas"),
    POLine(2, "base_rate", "Linehaul Chicago to Atlanta"),
)
body = line_question(settings.jev_model, "Line haul CHI-DAL, load 4471", candidates)
response = JevJudge(settings).decide(body)

print(json.dumps(response, indent=2))
print("read as:", read_choice(response, candidates))
out = ROOT / "docs" / "api-probes" / "openrouter-jev.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps({"request": body, "response": response}, indent=2), encoding="utf-8")
print("saved", out)
