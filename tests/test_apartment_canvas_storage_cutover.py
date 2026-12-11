"""Synthetic regressions against the maintained private-package source (#217)."""
import ast
import copy
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import subprocess
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "scripts" / "apartment_canvas_hd"


def source_function(filename, name):
    tree = ast.parse((SOURCE / filename).read_text(encoding="utf-8-sig"))
    return next(node for node in tree.body
                if isinstance(node, ast.FunctionDef) and node.name == name)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class CopiedEncoderFrames(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.frame = self.root / "render-s04" / "0001"
        self.frame.mkdir(parents=True)
        self.original = self.frame / "color.png"
        self.original.write_bytes(b"synthetic exact frame bytes")
        self.record = {"frame": 1, "files": {"color.png": digest(self.original)}}
        self.write_record()
        self.target = self.root / "encode-inputs" / "calibrated" / "0001.png"
        self.target.parent.mkdir(parents=True)
        scope = {"ROOT": self.root, "END": 1, "WINDOWS": {"opening": (1,)},
                 "frame_file": lambda samples, n: self.original,
                 "frame_dir": lambda samples, n: self.frame,
                 "sha": digest, "json": json, "os": os}
        node = source_function("media.py", "commands")
        exec(compile(ast.Module(body=[node], type_ignores=[]), "media.py", "exec"), scope)
        self.prepare = scope["commands"]

    def write_record(self):
        (self.frame / "frame.json").write_text(json.dumps(self.record), encoding="utf-8")

    def test_equal_copy_is_accepted_without_hard_link(self):
        shutil.copyfile(self.original, self.target)
        self.assertFalse(os.path.samefile(self.original, self.target))
        self.prepare("prepare-full")
        self.assertEqual(self.target.read_bytes(), self.original.read_bytes())

    def test_wrong_copy_is_rejected(self):
        self.target.write_bytes(b"different frame")
        with self.assertRaises(AssertionError):
            self.prepare("prepare-full")

    def test_same_size_wrong_copy_is_rejected(self):
        self.target.write_bytes(b"X" * self.original.stat().st_size)
        with self.assertRaises(AssertionError):
            self.prepare("prepare-full")

    def test_source_hash_is_still_required(self):
        shutil.copyfile(self.original, self.target)
        self.record["files"]["color.png"] = "0" * 64
        self.write_record()
        with self.assertRaises(AssertionError):
            self.prepare("prepare-full")

    def test_source_frame_index_is_still_required(self):
        self.record["frame"] = 2
        self.write_record()
        with self.assertRaises(AssertionError):
            self.prepare("prepare-full")

    def test_new_encoder_frame_uses_existing_hard_link_behavior(self):
        self.prepare("prepare-full")
        self.assertTrue(os.path.samefile(self.original, self.target))
        self.prepare("prepare-full")

    def test_extra_encoder_file_is_rejected(self):
        shutil.copyfile(self.original, self.target)
        (self.target.parent / "extra.png").write_bytes(b"unexpected")
        with self.assertRaises(AssertionError):
            self.prepare("prepare-full")

    def test_sample_copied_frame_is_accepted(self):
        target = self.root / "encode-inputs" / "opening-s04" / "0001.png"
        target.parent.mkdir(parents=True)
        shutil.copyfile(self.original, target)
        self.prepare("prepare-sample")


class ExactLegacyManifestTranslation(unittest.TestCase):
    def setUp(self):
        self.root = PureWindowsPath(r"C:\Work\ApartmentCanvasData\local-neutral-interaction-hd")
        self.legacy = PureWindowsPath(r"C:\Work\home-hub-project\apartment-canvas")
        self.manifest = {
            "source": {"path": str(self.root.parent / "prior" / "calibrated.mp4"),
                       "prior_seal": str(self.root.parent / "prior" / "SHA256SUMS.txt"),
                       "sha256": "source-hash"},
            "reference_scene": {"path": str(self.root.parent / "scene" / "scene.blend"),
                                "sha256": "scene-hash"},
            "decoder": {"backend": "OpenCV FFmpeg", "version": "pinned"},
            "video": {"path": "media/calibrated.mp4", "sha256": "video-hash", "frames": 96},
            "posters": {"overview": {"sha256": "poster-hash"}},
        }
        main = source_function("prepare_media.py", "main")
        start = next(i for i, node in enumerate(main.body)
                     if isinstance(node, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == "previous_root"
                             for t in node.targets))
        end = next(i for i in range(start, len(main.body))
                   if isinstance(main.body[i], ast.Assert))
        self.comparison = compile(ast.Module(body=main.body[start:end + 1], type_ignores=[]),
                                  "prepare_media.py", "exec")

    def translated_input(self):
        recorded = copy.deepcopy(self.manifest)
        for section, field in (("source", "path"), ("source", "prior_seal"),
                               ("reference_scene", "path")):
            suffix = PureWindowsPath(recorded[section][field]).relative_to(self.root.parent)
            recorded[section][field] = str(self.legacy / suffix)
        return recorded

    def compare(self, recorded):
        scope = {"Path": PureWindowsPath, "ROOT": self.root,
                 "recorded": recorded, "manifest": self.manifest}
        exec(self.comparison, scope)

    def test_exact_three_legacy_fields_are_accepted(self):
        recorded = self.translated_input()
        self.compare(recorded)
        self.assertEqual(recorded, self.manifest)

    def test_current_paths_are_accepted(self):
        self.compare(copy.deepcopy(self.manifest))

    def test_mixed_current_and_legacy_fields_are_accepted(self):
        recorded = self.translated_input()
        recorded["source"]["path"] = self.manifest["source"]["path"]
        self.compare(recorded)

    def test_different_path_is_not_broadly_rebased(self):
        for path in (r"C:\elsewhere\prior\calibrated.mp4",
                     str(self.legacy / "wrong-sibling" / "calibrated.mp4"),
                     str(self.legacy / "prior" / "different.mp4"),
                     r"C:\Users\Anthony\Documents\home-hub-project\apartment-canvas\prior\calibrated.mp4"):
            with self.subTest(path=path):
                recorded = self.translated_input()
                recorded["source"]["path"] = path
                with self.assertRaises(AssertionError):
                    self.compare(recorded)

    def test_hashes_decoder_and_metadata_remain_exact(self):
        for section, field in (("source", "sha256"), ("reference_scene", "sha256"),
                               ("decoder", "version"), ("video", "sha256"),
                               ("video", "frames")):
            with self.subTest(section=section, field=field):
                recorded = self.translated_input()
                recorded[section][field] = "changed"
                with self.assertRaises(AssertionError):
                    self.compare(recorded)

    def test_poster_difference_is_rejected(self):
        recorded = self.translated_input()
        recorded["posters"]["overview"]["sha256"] = "changed"
        with self.assertRaises(AssertionError):
            self.compare(recorded)

    def test_extra_content_is_rejected(self):
        recorded = self.translated_input()
        recorded["unexpected"] = True
        with self.assertRaises(AssertionError):
            self.compare(recorded)


class LauncherRootContract(unittest.TestCase):
    def test_source_guard_precedes_all_output_and_uses_no_old_root(self):
        text = (SOURCE / "run.ps1").read_text(encoding="utf-8-sig")
        self.assertNotIn(r"home-hub-project\apartment-canvas", text)
        self.assertLess(text.index("no legacy-root fallback"), text.index("function Status"))
        self.assertIn("$a -ne 'C:\\Work\\ApartmentCanvasData'", text)
        self.assertIn("$LASTEXITCODE -ne 0", text)

    @unittest.skipUnless(os.name == "nt" and os.environ.get("USERNAME") == "WDAGUtilityAccount",
                         "Active launch refusal runs only in protected Windows Sandbox")
    def test_wrong_root_refuses_without_writing_stage_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            launch = Path(tmp) / "run.ps1"
            shutil.copyfile(SOURCE / "run.ps1", launch)
            result = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                                     "-File", str(launch), "-Stage", "sample-check"],
                                    capture_output=True, text=True, timeout=30)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("no legacy-root fallback", result.stdout + result.stderr)
            self.assertFalse((Path(tmp) / "stages.log").exists())


if __name__ == "__main__":
    unittest.main()