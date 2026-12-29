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


if __name__ == "__main__":
    unittest.main()
