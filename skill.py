from pathlib import Path

import yaml

from capability import Capability


# ── Skill capability ──────────────────────────────────────────────────────────
class Skill(Capability):
    """A local skill: a directory with a SKILL.md. Activating it returns the
    instructions; it exposes no tools of its own (it drives via execute_command)."""

    kind = "skill"

    def __init__(self, name: str, description: str, directory: str, skill_md: str):
        self.name = name
        self.description = description
        self.directory = directory
        self.skill_md = skill_md
        self.active = False  # per-turn: set by activate(), cleared by reset()

    def activate(self) -> str:
        self.active = True
        content = Path(self.skill_md).read_text()
        return f"[Skill directory: {self.directory}]\n\n{content}"

    def reset(self) -> None:
        self.active = False


# ── Discovery ─────────────────────────────────────────────────────────────────
def discover_skills(skills_dir: Path) -> dict[str, Skill]:
    """Scan skills_dir for subdirectories with a SKILL.md; return {name: Skill}
    parsed from each SKILL.md's YAML frontmatter."""
    skills: dict[str, Skill] = {}
    if not skills_dir.is_dir():
        return skills
    for child in sorted(skills_dir.iterdir()):
        if not child.is_dir():
            continue
        skill_md = child / "SKILL.md"
        if not skill_md.exists():
            continue
        content = skill_md.read_text()
        if not content.startswith("---"):
            continue
        parts = content.split("---", 2)
        if len(parts) < 3:
            continue
        try:
            fm = yaml.safe_load(parts[1])
        except yaml.YAMLError:
            continue
        name = fm.get("name", child.name)
        skills[name] = Skill(
            name=name,
            description=fm.get("description", ""),
            directory=str(child.resolve()),
            skill_md=str(skill_md.resolve()),
        )
    return skills
