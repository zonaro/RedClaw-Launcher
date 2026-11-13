"""Image and PDF headless operations."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from universal_support import run

from core.errors import InvalidArgument, OperationFailed

try:
    from PIL import Image
except ImportError:  # pragma: no cover - dependency probe test covers this
    Image = None

try:
    from pypdf import PdfReader, PdfWriter
except ImportError:  # pragma: no cover
    PdfReader = PdfWriter = None


def _image(path: Path, size=(20, 10), color=(255, 0, 0, 255)) -> Path:
    Image.new("RGBA", size, color).save(path)
    return path


def _pdf(path: Path, pages: int = 1) -> Path:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=72, height=72)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


@unittest.skipIf(Image is None, "Pillow is not installed")
class ImageActionsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_grayscale(self):
        source = _image(self.root / "photo.png")
        result = run("image-tools", "grayscale", [source])
        target = self.root / "photo-grayscale.png"
        self.assertEqual([str(target)], result.changed)
        with Image.open(target) as image:
            self.assertEqual("L", image.mode)

    def test_resize_keep_ratio(self):
        source = _image(self.root / "photo.png")
        run(
            "image-tools",
            "resize",
            [source],
            {"width": 10, "height": 10, "keep_ratio": True, "axis": "w"},
        )
        with Image.open(self.root / "photo-resized.png") as image:
            self.assertEqual((10, 5), image.size)

    def test_resize_stretch(self):
        source = _image(self.root / "photo.png")
        run(
            "image-tools",
            "resize",
            [source],
            {"width": 10, "height": 8, "mode": "stretch"},
        )
        with Image.open(self.root / "photo-resized.png") as image:
            self.assertEqual((10, 8), image.size)

    def test_crop_is_centered_and_clamped(self):
        source = _image(self.root / "photo.png")
        run(
            "image-tools",
            "crop",
            [source],
            {"width": 5, "height": 40},
        )
        with Image.open(self.root / "photo-cropped.png") as image:
            self.assertEqual((5, 10), image.size)

    def test_to_square(self):
        source = _image(self.root / "photo.png")
        run("image-tools", "to-square", [source])
        with Image.open(self.root / "photo-square.png") as image:
            self.assertEqual((10, 10), image.size)

    def test_convert_to_jpeg_flattens_alpha(self):
        source = _image(self.root / "photo.png")
        run("image-tools", "to-jpeg", [source])
        with Image.open(self.root / "photo.jpg") as image:
            self.assertEqual("RGB", image.mode)

    def test_watermark_text(self):
        source = _image(self.root / "photo.png", size=(200, 100))
        result = run("image-tools", "watermark", [source], {"text": "demo"})
        self.assertTrue((self.root / "photo-watermark.png").exists())
        self.assertEqual(1, len(result.changed))

    def test_watermark_requires_exactly_one_source(self):
        source = _image(self.root / "photo.png")
        with self.assertRaises(InvalidArgument):
            run("image-tools", "watermark", [source], {})
        with self.assertRaises(InvalidArgument):
            run(
                "image-tools",
                "watermark",
                [source],
                {"text": "a", "image": str(source)},
            )

    def test_colorize_rejects_invalid_color(self):
        source = _image(self.root / "photo.png")
        with self.assertRaises(InvalidArgument):
            run("image-tools", "colorize", [source], {"color": "not-a-color"})

    def test_optimize_produces_jpeg(self):
        source = _image(self.root / "photo.png")
        run("image-tools", "optimize", [source], {"max_dim": 10, "quality": 70})
        target = self.root / "photo-optimized.jpg"
        self.assertTrue(target.exists())
        with Image.open(target) as image:
            self.assertLessEqual(max(image.size), 10)

    def test_combine_needs_two_images(self):
        source = _image(self.root / "photo.png")
        with self.assertRaises(InvalidArgument):
            run("image-tools", "combine", [source])

    def test_combine_horizontal(self):
        first = _image(self.root / "a.png")
        second = _image(self.root / "b.png", size=(5, 5))
        run("image-tools", "combine", [first, second])
        with Image.open(self.root / "combined_images.png") as image:
            self.assertEqual((25, 10), image.size)

    def test_dry_run_does_not_write(self):
        source = _image(self.root / "photo.png")
        result = run("image-tools", "grayscale", [source], dry_run=True)
        self.assertFalse((self.root / "photo-grayscale.png").exists())
        self.assertTrue(result.dry_run)


@unittest.skipIf(PdfWriter is None, "pypdf is not installed")
class PdfActionsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_merge_two_pdfs(self):
        first = _pdf(self.root / "a.pdf", pages=1)
        second = _pdf(self.root / "b.pdf", pages=1)
        output = self.root / "merged.pdf"
        result = run(
            "merge-pdf",
            "merge",
            [first, second],
            {"output": str(output)},
        )
        self.assertEqual([str(output)], result.changed)
        self.assertEqual(2, len(PdfReader(str(output)).pages))

    def test_merge_needs_two_files(self):
        first = _pdf(self.root / "a.pdf")
        with self.assertRaises(InvalidArgument):
            run("merge-pdf", "merge", [first], {"output": str(self.root / "out.pdf")})

    def test_merge_refuses_to_overwrite(self):
        first = _pdf(self.root / "a.pdf")
        second = _pdf(self.root / "b.pdf")
        output = self.root / "merged.pdf"
        output.write_text("occupied", encoding="utf-8")
        with self.assertRaises(OperationFailed):
            run("merge-pdf", "merge", [first, second], {"output": str(output)})
        self.assertEqual("occupied", output.read_text(encoding="utf-8"))

    def test_merge_dry_run(self):
        first = _pdf(self.root / "a.pdf")
        second = _pdf(self.root / "b.pdf")
        output = self.root / "merged.pdf"
        result = run(
            "merge-pdf",
            "merge",
            [first, second],
            {"output": str(output)},
            dry_run=True,
        )
        self.assertFalse(output.exists())
        self.assertEqual([str(output)], result.changed)

    @unittest.skipUnless(__import__("shutil").which("gs"), "Ghostscript is not installed")
    def test_compress_pdf(self):
        source = _pdf(self.root / "a.pdf")
        result = run("compress-pdf", "compress", [source])
        target = self.root / "a-compressed.pdf"
        self.assertEqual([str(target)], result.changed)
        self.assertTrue(target.exists())
        self.assertEqual(1, len(PdfReader(str(target)).pages))

    def test_compress_rejects_unknown_level(self):
        source = _pdf(self.root / "a.pdf")
        with self.assertRaises(InvalidArgument):
            run("compress-pdf", "compress", [source], {"level": "/ultra"})


if __name__ == "__main__":
    unittest.main()
