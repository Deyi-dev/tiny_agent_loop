from pathlib import Path

import yaml


# ── Phase 1: Skill Discovery ──────────────────────────────────────────────────
def discover_skills(skills_dir: Path) -> dict:
    """Scan skills_dir for subdirectories with SKILL.md.
    Returns {name: {name, description, dir, skill_md}} from YAML frontmatter."""
    skills = {}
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
        skills[name] = {
            "name": name,
            "description": fm.get("description", ""),
            "dir": str(child.resolve()),
            "skill_md": str(skill_md.resolve()),
        }
    return skills
