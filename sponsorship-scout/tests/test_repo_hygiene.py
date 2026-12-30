import subprocess
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]


class PublicRepoHygieneTests(unittest.TestCase):
    def test_no_tracked_agents_files(self) -> None:
        if not (REPO_ROOT / ".git").exists():
            self.skipTest("Not inside a git checkout")
        out = subprocess.check_output(
            ["git", "-c", "core.quotePath=false", "ls-files", ".agents"],
            cwd=str(REPO_ROOT),
            text=True,
        ).strip()
        self.assertEqual(
            out,
            "",
            f"Public uk_sponsorship_scraper repo must track ZERO .agents/ files, found:\n{out}",
        )

    def test_gitignore_ignores_agents_directory(self) -> None:
        gitignore_path = REPO_ROOT / ".gitignore"
        self.assertTrue(gitignore_path.exists(), ".gitignore must exist at repo root")
        lines = [line.strip() for line in gitignore_path.read_text(encoding="utf-8").splitlines()]
        self.assertIn(".agents/", lines, ".gitignore must contain '.agents/'")
        self.assertFalse(
            any(line.startswith("!.agents/") for line in lines),
            ".gitignore must not re-include any .agents/ path in this public repo",
        )

    def test_no_internal_operational_markers_in_public_docs_or_sql(self) -> None:
        if not (REPO_ROOT / ".git").exists():
            self.skipTest("Not inside a git checkout")
        tracked = subprocess.check_output(
            ["git", "-c", "core.quotePath=false", "ls-files", "*.md", "*.sql"],
            cwd=str(REPO_ROOT),
            text=True,
        ).splitlines()
        forbidden_markers = (
            "Phase 0 SEO",
            "FinOps Budget",
            "Workers Paid",
            "multi-agent-governance",
        )
        violations: list[str] = []
        for rel_path in tracked:
            path = REPO_ROOT / rel_path
            if not path.is_file():
                continue
            content_lower = path.read_text(encoding="utf-8").lower()
            for marker in forbidden_markers:
                if marker.lower() in content_lower:
                    violations.append(f"{rel_path}: {marker}")
        self.assertEqual(
            violations,
            [],
            "Tracked public docs/SQL files must not contain internal operational/governance markers:\n"
            + "\n".join(violations),
        )


if __name__ == "__main__":
    unittest.main()
