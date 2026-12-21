"""Exercise contribution checks in a throwaway Git repository."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from casa import audit


class Review(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(audit, "ROOT", self.root))
        audit.git("init", "-q")
        audit.git("config", "user.name", "Test Editor")
        audit.git("config", "user.email", "test@example.invalid")
        audit.git("config", "commit.gpgSign", "false")
        self.file = "docs/portable-assets.md"
        self.commit("Original guide")
        self.base = audit.revision("HEAD")

    def commit(self, content, name=None, subject="Update guide"):
        dest = self.root / (name or self.file)
        dest.parent.mkdir(exist_ok=True)
        dest.write_text(content + "\n")
        audit.git("add", "--", str(dest))
        audit.git("commit", "-qm", subject, "-m", "Verification: fixture")

    def test_history(self):
        self.commit("Casa Games")
        self.commit("Portable assets")
        audit.audit(self.base)
        with self.assertRaisesRegex(ValueError, "marker"):
            audit.audit(self.base, "HEAD", [self.file])

    def test_metadata(self):
        self.commit("Portable assets", subject="Test on /Users/example/private")
        with self.assertRaisesRegex(ValueError, "metadata"):
            audit.audit(self.base, "HEAD", [self.file])

    def test_local_terms(self):
        local = self.root / ".git/info/contribution-terms"
        local.parent.mkdir(exist_ok=True)
        local.write_text("Example Project\n")
        self.commit("Example project")
        with self.assertRaisesRegex(ValueError, "marker") as caught:
            audit.audit(self.base, "HEAD", [self.file])
        self.assertNotIn("example project", str(caught.exception).lower())

    def test_branch_name(self):
        self.commit("Portable assets")
        audit.git("branch", "casa/example")
        with self.assertRaisesRegex(ValueError, "branch name"):
            audit.audit(self.base, "casa/example", [self.file])

    def test_scope(self):
        self.commit("Node Dawn runs on Metal")
        audit.audit(self.base, "HEAD", [self.file])
        self.commit("local", name="casa/example.py")
        audit.audit(self.base)
        with self.assertRaisesRegex(ValueError, "unexpected path"):
            audit.audit(self.base, "HEAD", [self.file])
        self.commit("replacement", name="prisma")
        with self.assertRaisesRegex(ValueError, "unexpected path"):
            audit.audit(self.base)
