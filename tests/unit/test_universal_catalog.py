"""Catalog schema, integrity and declarative contract tests."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from universal_support import REPO_ROOT, load_catalog

from core import CATALOG_SCHEMA_VERSION
from core.catalog import Catalog
from core.dependencies import DependencyCatalog
from core.errors import ManifestError, UnknownExtension
from core.runner import resolve_handler

LEGACY_SLUGS = (
    "archive-browser",
    "audio-tools",
    "clone-repository",
    "column-browser",
    "comic-tools",
    "compress-pdf",
    "cut-dim",
    "deb-installer",
    "dev-tools-minify",
    "dual-panel",
    "duration-column",
    "edit-with",
    "extensions-manager",
    "extract-here",
    "file-tools",
    "folder-color-revival",
    "hidden-dim-all",
    "hidden-dim-icon",
    "move-and-symlink",
    "image-tools",
    "media-converter",
    "merge-pdf",
    "paste-into-file",
    "preview-panel",
    "progress-mirror",
    "search-content",
    "terminal-tools",
    "video-to-audio",
    "video-tools",
    "watermark-pdf",
)


def _extension(**overrides):
    raw = {
        "id": "demo",
        "version": "1.0.0",
        "icon": "application-x-executable",
        "name": {"en": "Demo"},
        "description": {"en": "Demo extension"},
        "selection": {
            "files": True,
            "folders": False,
            "multiple": True,
            "background": False,
        },
        "mime": ["*/*"],
        "dependencies": [],
        "adapters": {"nautilus": "full"},
        "actions": [
            {
                "id": "demo",
                "handler": "core.ops.files:base64",
                "label": {"en": "Demo action"},
                "selection": {
                    "files": True,
                    "folders": False,
                    "multiple": True,
                    "background": False,
                },
            }
        ],
    }
    raw.update(overrides)
    return raw


def _catalog(*extensions):
    return {
        "schema_version": CATALOG_SCHEMA_VERSION,
        "extensions": list(extensions),
    }


class CatalogIntegrityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog()

    def test_loads_every_legacy_extension(self):
        self.assertEqual(30, len(self.catalog))
        for slug in LEGACY_SLUGS:
            self.assertIn(slug, self.catalog.ids)

    def test_revision_is_content_hash(self):
        self.assertEqual(16, len(self.catalog.revision))
        int(self.catalog.revision, 16)

    def test_every_action_handler_is_importable(self):
        for manifest in self.catalog:
            for action in manifest.actions:
                with self.subTest(extension=manifest.id, action=action.id):
                    self.assertTrue(callable(resolve_handler(action.handler)))

    def test_every_declared_dependency_exists(self):
        dependencies = DependencyCatalog.load()
        for manifest in self.catalog:
            declared = (
                manifest.dependencies
                + manifest.optional_dependencies
                + tuple(
                    item
                    for values in manifest.adapter_dependencies.values()
                    for item in values
                )
            )
            for dependency in declared:
                with self.subTest(extension=manifest.id, dependency=dependency):
                    self.assertIn(dependency, dependencies)

    def test_every_action_has_english_label(self):
        for manifest in self.catalog:
            for action in manifest.actions:
                with self.subTest(extension=manifest.id, action=action.id):
                    self.assertTrue(action.label.get("en", "").strip())

    def test_headless_actions_exist(self):
        self.assertGreaterEqual(len(self.catalog.headless()), 10)

    def test_nautilus_keeps_full_support_for_legacy_extensions(self):
        for manifest in self.catalog:
            with self.subTest(extension=manifest.id):
                adapter = manifest.adapters.get("nautilus")
                self.assertIsNotNone(adapter)
                self.assertEqual("full", adapter.support)

    def test_find_action_is_unique_across_catalog(self):
        seen: dict[str, str] = {}
        for manifest in self.catalog:
            for action in manifest.actions:
                owner = seen.setdefault(action.id, manifest.id)
                self.assertEqual(owner, manifest.id, action.id)
                found = self.catalog.find_action(action.id)
                self.assertIsNotNone(found)
                self.assertEqual(manifest.id, found[0].id)

    def test_to_dict_round_trips_through_schema(self):
        payload = self.catalog.to_dict()
        self.assertEqual(CATALOG_SCHEMA_VERSION, payload["schema_version"])
        rebuilt = Catalog.from_dict(
            json.loads(json.dumps(payload)),
            revision=payload["revision"],
            source=Path("<memory>"),
        )
        self.assertEqual(self.catalog.ids, rebuilt.ids)
        self.assertEqual(self.catalog.revision, rebuilt.revision)

    def test_unknown_extension_raises(self):
        with self.assertRaises(UnknownExtension):
            self.catalog.get("does-not-exist")

    def test_unknown_adapter_raises(self):
        with self.assertRaises(ManifestError):
            self.catalog.for_adapter("finder")

    def test_repository_catalog_file_is_valid_json(self):
        raw = json.loads((REPO_ROOT / "catalog" / "extensions.json").read_text(encoding="utf-8"))
        self.assertEqual(CATALOG_SCHEMA_VERSION, raw["schema_version"])
        self.assertEqual(30, len(raw["extensions"]))


class CatalogValidationTest(unittest.TestCase):
    def assert_invalid(self, raw, fragment: str):
        with self.assertRaises(ManifestError) as caught:
            Catalog.from_dict(raw)
        self.assertIn(fragment, caught.exception.message)

    def test_rejects_unknown_schema_version(self):
        self.assert_invalid({"schema_version": 999, "extensions": [_extension()]}, "schema version")

    def test_rejects_empty_catalog(self):
        self.assert_invalid(_catalog(), "non-empty")

    def test_rejects_duplicate_extension(self):
        self.assert_invalid(_catalog(_extension(), _extension()), "duplicate extension id")

    def test_rejects_invalid_slug(self):
        self.assert_invalid(_catalog(_extension(id="Not Valid")), "invalid extension id")

    def test_requires_english_name_and_description(self):
        self.assert_invalid(_catalog(_extension(name={"pt-BR": "Demo"})), "English")

    def test_requires_version(self):
        self.assert_invalid(_catalog(_extension(version=" ")), "version is required")

    def test_rejects_unknown_dependency(self):
        self.assert_invalid(_catalog(_extension(dependencies=["nope"])), "unknown dependency")

    def test_rejects_unknown_adapter(self):
        self.assert_invalid(
            _catalog(_extension(adapters={"finder": "full"})), "unknown adapter"
        )

    def test_rejects_unknown_selection_key(self):
        self.assert_invalid(
            _catalog(_extension(selection={"files": True, "drag": True})),
            "unknown selection keys",
        )

    def test_rejects_non_boolean_selection(self):
        self.assert_invalid(
            _catalog(_extension(selection={"files": "yes"})), "must be boolean"
        )

    def test_rejects_handler_outside_core_ops(self):
        actions = [
            {
                "id": "demo",
                "handler": "os:system",
                "label": {"en": "Demo"},
            }
        ]
        self.assert_invalid(_catalog(_extension(actions=actions)), "invalid handler")

    def test_rejects_invalid_argument_type(self):
        actions = [
            {
                "id": "demo",
                "handler": "core.ops.files:base64",
                "label": {"en": "Demo"},
                "args": [{"name": "value", "type": "shell"}],
            }
        ]
        self.assert_invalid(_catalog(_extension(actions=actions)), "unsupported argument type")

    def test_rejects_choice_without_options(self):
        actions = [
            {
                "id": "demo",
                "handler": "core.ops.files:base64",
                "label": {"en": "Demo"},
                "args": [{"name": "value", "type": "choice"}],
            }
        ]
        self.assert_invalid(_catalog(_extension(actions=actions)), "choice without options")

    def test_rejects_duplicate_action_ids(self):
        action = {
            "id": "demo",
            "handler": "core.ops.files:base64",
            "label": {"en": "Demo"},
        }
        self.assert_invalid(_catalog(_extension(actions=[action, dict(action)])), "duplicate action")

    def test_rejects_action_without_english_label(self):
        actions = [
            {
                "id": "demo",
                "handler": "core.ops.files:base64",
                "label": {"pt-BR": "Demo"},
            }
        ]
        self.assert_invalid(_catalog(_extension(actions=actions)), "English label")

    def test_rejects_conflict_with_unknown_extension(self):
        self.assert_invalid(_catalog(_extension(conflicts=["ghost"])), "unknown extension")

    def test_rejects_recommending_unsupported_adapter(self):
        raw = _extension(
            adapters={"nautilus": "full", "dolphin": "none"},
            recommendation={"dolphin": {"relevance": "recommended"}},
        )
        self.assert_invalid(_catalog(raw), "cannot recommend unsupported adapter")

    def test_rejects_invalid_relevance(self):
        raw = _extension(recommendation={"nautilus": {"relevance": "essential"}})
        self.assert_invalid(_catalog(raw), "invalid relevance")


if __name__ == "__main__":
    unittest.main()
