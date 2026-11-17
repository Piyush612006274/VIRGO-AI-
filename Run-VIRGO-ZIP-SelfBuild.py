"""Run one isolated Virgo self-build experiment from a reviewed source ZIP."""

import difflib
import json
import os
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT / "VIRGO_SOURCE_REVIEW_2026-11-12.zip"
EXPERIMENT = ROOT / "data" / "self-build-zip-experiment"
EXPERIMENT.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(ARCHIVE) as package:
    for member in package.infolist():
        target = (EXPERIMENT / member.filename).resolve()
        if not target.is_relative_to(EXPERIMENT.resolve()):
            raise ValueError("ZIP entry escapes experiment directory")
        package.extract(member, EXPERIMENT)

source = EXPERIMENT / "VIRGO_FULL_SOURCE_PACKAGE" / "VIRGO AI1"
sys.path.insert(0, str(ROOT / "VIRGO AI1" / "Backend"))
sys.path.insert(0, str(ROOT / "VIRGO AI1" / "Frontend"))
from launch import configure

configure()
os.environ["VIRGO_TEACHER_DATA_DIR"] = str(EXPERIMENT / "teacher-data")
from virgo.capabilities.agents.self_build_cycle import SelfBuildCycle
from virgo.providers.llm.gemini_provider import GeminiLLMProvider
from virgo.providers.llm.virgo_slm_provider import VirgoSLMProvider

relative = "Backend/virgo/capabilities/learning/teacher_examples.py"
cycle = SelfBuildCycle(
    source,
    EXPERIMENT / "capabilities.json",
    VirgoSLMProvider(ROOT / "VIRGO AI1" / "Database" / "models" / "virgo-slm"),
    GeminiLLMProvider(model="gemini-3.8-flash", fallback_models=("gemini-3-flash-preview",)),
)
memory = cycle.inspect()
print(f"Virgo inspected {len(memory['files'])} source files", flush=True)
try:
    candidate = cycle.prepare(
        "Upgrade the teacher example recorder by adding a step_count field derived from the recorded tool steps. Preserve pending review and secret filtering. Change only this file.",
        relative,
        user_requested=True,
    )
except Exception as error:
    report = {"status": "failed", "error": str(error)[:3000], "attempts": cycle.last_errors}
else:
    before = (source / relative).read_text(encoding="utf-8")
    diff = "".join(difflib.unified_diff(before.splitlines(True), candidate.proposed_content.splitlines(True), fromfile="current", tofile="candidate"))
    (EXPERIMENT / "candidate.diff").write_text(diff, encoding="utf-8")
    report = {"status": candidate.status, "provider": candidate.provider, "checks": candidate.checks,
              "attempts": cycle.last_errors, "diff": str(EXPERIMENT / "candidate.diff")}
(EXPERIMENT / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False), flush=True)
