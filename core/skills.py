"""Progressive-disclosure skills registry. Review-before-persist for auto-created skills."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Optional

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None  # type: ignore


@dataclass
class SkillBundle:
    name: str
    description: str
    content: str
    references: list[str]


class SkillRegistry:
    SKILLS_DIR = os.path.expanduser("~/.apple-cider/skills/")

    def __init__(self, skills_dir: Optional[str] = None):
        self.skills_dir = skills_dir or self.SKILLS_DIR
        os.makedirs(self.skills_dir, exist_ok=True)
        self._summaries: list[dict] = []
        self._load_summaries()

    def _load_summaries(self) -> None:
        self._summaries = []
        if not os.path.isdir(self.skills_dir):
            return
        for name in os.listdir(self.skills_dir):
            skill_path = os.path.join(self.skills_dir, name, "SKILL.md")
            if os.path.exists(skill_path):
                fm = self._parse_frontmatter(skill_path)
                self._summaries.append(fm)

    def list_summaries(self) -> list[dict]:
        return list(self._summaries)

    def view(self, name: str) -> Optional[SkillBundle]:
        skill_dir = os.path.join(self.skills_dir, name)
        skill_path = os.path.join(skill_dir, "SKILL.md")
        if not os.path.exists(skill_path):
            return None
        with open(skill_path, encoding="utf-8") as f:
            raw = f.read()
        frontmatter, content = self._split_frontmatter(raw)
        refs = self._load_references(skill_dir)
        return SkillBundle(
            name=frontmatter.get("name", name),
            description=frontmatter.get("description", ""),
            content=content,
            references=refs,
        )

    def create_from_trajectory(
        self,
        name: str,
        trajectory: list[dict],
        review_required: bool = True,
    ) -> dict:
        distilled = self._distill_trajectory(name, trajectory)
        if review_required:
            pending = os.path.join(self.skills_dir, "_pending")
            os.makedirs(pending, exist_ok=True)
            path = os.path.join(pending, f"{name}.md")
            with open(path, "w", encoding="utf-8") as f:
                f.write(distilled)
            return {"status": "queued_for_review", "path": path}

        skill_path = os.path.join(self.skills_dir, name, "SKILL.md")
        os.makedirs(os.path.dirname(skill_path), exist_ok=True)
        with open(skill_path, "w", encoding="utf-8") as f:
            f.write(distilled)
        self._load_summaries()
        return {"status": "persisted", "path": skill_path}

    def _parse_frontmatter(self, path: str) -> dict:
        with open(path, encoding="utf-8") as f:
            raw = f.read()
        fm, _ = self._split_frontmatter(raw)
        return fm

    def _split_frontmatter(self, raw: str) -> tuple[dict, str]:
        match = re.match(r"^---\n(.*?)\n---\n(.*)", raw, re.DOTALL)
        if not match:
            return {"name": "unknown", "description": ""}, raw
        if yaml is None:
            return {"name": "unknown", "description": ""}, match.group(2)
        fm = yaml.safe_load(match.group(1)) or {}
        return fm, match.group(2)

    def _load_references(self, skill_dir: str) -> list[str]:
        refs_dir = os.path.join(skill_dir, "references")
        if not os.path.isdir(refs_dir):
            return []
        return [os.path.join(refs_dir, f) for f in os.listdir(refs_dir)]

    def _distill_trajectory(self, name: str, trajectory: list[dict]) -> str:
        tool_calls = [t for t in trajectory if t.get("type") == "tool_call"]
        lines = [
            f"- {t.get('name', '?')}: {str(t.get('result', ''))[:200]}"
            for t in tool_calls
        ]
        body = "\n".join(lines) if lines else "(no tool calls)"
        return (
            f"---\nname: {name}\n"
            f"description: Distilled from {len(tool_calls)} tool calls\n---\n\n{body}\n"
        )
