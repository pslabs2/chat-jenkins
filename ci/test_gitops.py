import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gitops import (
    APPLICATION, COMPONENTS, VALUES, image_updates, read_yaml, release_components,
    repository, snapshot, update_manifests, write_yaml,
)


class GitOpsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.infra = Path(self.tmp.name)
        self.head = "a" * 40
        self.previous = "b" * 40
        self.digest = "sha256:" + "c" * 64

    def onboarded(self):
        values = {"components": {
            name: {"port": 8080, "image": {
                "repository": repository(name), "tag": f"sha-{self.previous}",
                "digest": self.digest,
            }}
            for name in COMPONENTS
        }}
        write_yaml(self.infra / VALUES, values)
        app = self.infra / APPLICATION
        app.parent.mkdir(parents=True)
        app.write_text("kind: Application\n")

    def test_first_release_builds_both(self):
        self.assertEqual(release_components(self.infra, self.head), list(COMPONENTS))

    def test_incomplete_onboarding_fails(self):
        write_yaml(self.infra / VALUES, {})
        with self.assertRaises(RuntimeError):
            snapshot(self.infra)

    def test_only_changed_component(self):
        self.onboarded()
        with patch("gitops.have_commit", return_value=True), patch(
            "gitops.changed", side_effect=lambda base, head, paths: paths == ["frontend/"]
        ):
            self.assertEqual(release_components(self.infra, self.head), ["frontend"])

    def test_no_changes(self):
        self.onboarded()
        with patch("gitops.have_commit", return_value=True), patch(
            "gitops.changed", return_value=False
        ):
            self.assertEqual(release_components(self.infra, self.head), [])

    def test_unknown_history_rebuilds_both(self):
        self.onboarded()
        with patch("gitops.have_commit", return_value=False):
            self.assertEqual(release_components(self.infra, self.head), list(COMPONENTS))

    def test_update_preserves_backend_and_comments(self):
        self.onboarded()
        path = self.infra / VALUES
        path.write_text("# keep this operator comment\n" + path.read_text())
        before = read_yaml(path)["components"]["backend"]
        plan = {"source": self.head, "snapshot": snapshot(self.infra), "release": ["frontend"]}
        (self.infra / "frontend.digest").write_text(self.digest)
        updates = image_updates(plan, self.infra)
        update_manifests(self.infra, plan, updates)
        after = read_yaml(path)
        self.assertEqual(after["components"]["backend"], before)
        self.assertEqual(after["components"]["frontend"]["image"]["tag"], f"sha-{self.head}")
        self.assertIn("# keep this operator comment", path.read_text())

    def test_onboarding_creates_both_manifests(self):
        plan = {"source": self.head, "snapshot": snapshot(self.infra),
                "release": list(COMPONENTS)}
        for component in COMPONENTS:
            (self.infra / f"{component}.digest").write_text(self.digest)
        update_manifests(self.infra, plan, image_updates(plan, self.infra))
        self.assertTrue((self.infra / APPLICATION).exists())
        for name in COMPONENTS:
            self.assertEqual(read_yaml(self.infra / VALUES)["components"][name]["image"]["digest"],
                             self.digest)

    def test_invalid_digest_rejected(self):
        (self.infra / "backend.digest").write_text("latest")
        with self.assertRaises(RuntimeError):
            image_updates({"release": ["backend"], "source": self.head}, self.infra)


if __name__ == "__main__":
    unittest.main()
