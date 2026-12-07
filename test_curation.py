import io
import json
import os
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import app
import curation


class CurationTests(unittest.TestCase):
    def setUp(self):
        self.manifest = {
            "categories": [
                {
                    "id": "earth",
                    "localizedNameKey": "AerialCategoryEarth",
                    "subcategories": [
                        {
                            "id": "space",
                            "localizedNameKey": "AerialSubcategorySpace",
                        }
                    ],
                }
            ],
            "assets": [
                {
                    "id": "aerial-1",
                    "accessibilityLabel": "Night sky",
                    "localizedNameKey": "NightSky",
                    "categories": ["earth"],
                    "subcategories": ["space"],
                    "previewImage": "https://example.test/night-sky.jpg",
                    "url-1080-SDR": "https://example.test/preview.mov",
                    "url-4K-SDR-240FPS": "https://example.test/full.mov",
                },
                {
                    "id": "aerial-2",
                    "accessibilityLabel": "Unavailable",
                    "categories": ["earth"],
                    "subcategories": [],
                },
                {
                    "id": "aerial-1",
                    "accessibilityLabel": "Duplicate",
                    "categories": [],
                    "subcategories": [],
                },
            ],
        }

    def test_gallery_assets_use_labels_categories_preview_and_unique_ids(self):
        assets = curation.get_gallery_assets(self.manifest)

        self.assertEqual(len(assets), 2)
        self.assertEqual(assets[0]["name"], "Night sky")
        self.assertEqual(assets[0]["categories"], ["Earth"])
        self.assertEqual(assets[0]["subcategories"], ["Space"])
        self.assertEqual(
            assets[0]["preview_image"],
            "https://example.test/night-sky.jpg",
        )
        self.assertEqual(
            assets[0]["preview_url"], "https://example.test/preview.mov"
        )
        self.assertEqual(
            assets[0]["download_url"], "https://example.test/full.mov"
        )
        self.assertTrue(assets[0]["downloadable"])
        self.assertFalse(assets[1]["downloadable"])

    def test_video_sizes_are_loaded_from_head_content_length(self):
        response = mock.MagicMock()
        response.headers = {"Content-Length": "123456789"}
        response.__enter__.return_value = response
        url = "https://example.test/full.mov"

        with mock.patch.object(
            curation.requests, "head", return_value=response
        ) as head:
            size = curation._remote_video_size(url)

        self.assertEqual(size, 123456789)
        head.assert_called_once_with(
            url, timeout=(5, 15), allow_redirects=True
        )
        response.raise_for_status.assert_called_once()

    def test_video_size_requires_content_length(self):
        response = mock.MagicMock()
        response.headers = {}
        response.__enter__.return_value = response

        with mock.patch.object(curation.requests, "head", return_value=response):
            with self.assertRaisesRegex(ValueError, "Video size is unavailable"):
                curation._remote_video_size("https://example.test/full.mov")

    def test_video_sizes_are_loaded_lazily_and_not_exposed_in_page_data(self):
        assets = curation.get_gallery_assets(self.manifest)

        page = curation._gallery_html(assets, {"aerial-1"}, "test-token")

        self.assertIn('fetch(`/size/${encodeURIComponent(item.id)}`)', page)
        self.assertIn("new IntersectionObserver", page)
        self.assertNotIn("https://example.test/full.mov", page)
        self.assertIn("const totalSize = selectedAssets.reduce(", page)
        self.assertIn("Calculating total size", page)
        self.assertIn("Size unavailable for", page)

    def test_gallery_uses_local_cached_image_route(self):
        assets = curation.get_gallery_assets(self.manifest)

        page = curation._gallery_html(assets, {"aerial-1"}, "test-token")

        self.assertIn("item.has_preview_image", page)
        self.assertIn("`/preview/${encodeURIComponent(item.id)}`", page)
        self.assertNotIn("https://example.test/night-sky.jpg", page)

    def test_gallery_metadata_includes_subcategories(self):
        assets = curation.get_gallery_assets(self.manifest)

        page = curation._gallery_html(assets, {"aerial-1"}, "test-token")

        self.assertIn(
            "const metadata = [...item.categories, ...item.subcategories];",
            page,
        )
        self.assertIn('metadata.join(" · ")', page)

    def test_gallery_details_fill_each_card_height(self):
        assets = curation.get_gallery_assets(self.manifest)

        page = curation._gallery_html(assets, {"aerial-1"}, "test-token")

        self.assertIn(
            "article { display: flex; flex-direction: column;",
            page,
        )
        self.assertIn(".details { display: block; flex: 1;", page)

    def test_gallery_selection_does_not_use_checkboxes(self):
        assets = curation.get_gallery_assets(self.manifest)

        page = curation._gallery_html(assets, {"aerial-1"}, "test-token")

        self.assertNotIn('checkbox.type = "checkbox"', page)
        self.assertIn('document.createElement("button")', page)
        self.assertIn("toggleSelection(item, card, details, previewSelection)", page)
        self.assertNotIn("Click to add to shuffle", page)
        self.assertNotIn("Selected · Click to remove", page)

    def test_command_f_focuses_gallery_search(self):
        assets = curation.get_gallery_assets(self.manifest)

        page = curation._gallery_html(assets, {"aerial-1"}, "test-token")

        self.assertIn('placeholder="Search name or ID (⌘F)"', page)
        self.assertIn('aria-keyshortcuts="Meta+F"', page)
        self.assertIn('event.key.toLowerCase() === "f"', page)
        self.assertIn("event.preventDefault();", page)
        self.assertIn("search.focus();", page)
        self.assertIn("search.select();", page)

    def test_video_preview_loads_only_after_click(self):
        assets = curation.get_gallery_assets(self.manifest)
        page = curation._gallery_html(assets, {"aerial-1"}, "test-token")

        self.assertIn('video.preload = "none"', page)
        self.assertIn("video.src = item.preview_url", page)
        self.assertIn("playVideoPreview(preview, item)", page)
        self.assertIn('previewSelection.className = "preview-select"', page)
        self.assertIn("previewSelection?.addEventListener", page)
        self.assertIn("play.className = `preview-trigger", page)
        self.assertEqual(
            assets[0]["preview_url"],
            "https://example.test/preview.mov",
        )

        only_4k_asset = curation.get_gallery_assets(
            {
                "assets": [
                    {
                        "id": "only-4k",
                        "previewImage": "https://example.test/preview.jpg",
                        curation.FOUR_K_URL_KEY: "https://example.test/full.mov",
                    }
                ]
            }
        )
        self.assertEqual(
            only_4k_asset[0]["preview_url"],
            "https://example.test/full.mov",
        )
        only_4k_page = curation._gallery_html(
            only_4k_asset, set(), "test-token"
        )
        self.assertIn('item.has_preview_image', only_4k_page)
        self.assertIn("playVideoPreview(preview, item)", only_4k_page)

    def test_gallery_has_selected_and_unselected_filters(self):
        assets = curation.get_gallery_assets(self.manifest)

        page = curation._gallery_html(assets, {"aerial-1"}, "test-token")

        self.assertIn('id="selection-filter"', page)
        self.assertIn('<option value="selected">Selected only</option>', page)
        self.assertIn('<option value="unselected">Unselected only</option>', page)
        self.assertIn('selectionFilter.addEventListener("change", render)', page)

    def test_gallery_copies_and_shows_platform_sync_command_after_save(self):
        assets = curation.get_gallery_assets(self.manifest)
        sync_command = "sudo .venv/bin/python app.py --sync"

        page = curation._gallery_html(
            assets,
            {"aerial-1"},
            "test-token",
            sync_command=sync_command,
        )

        self.assertIn(f'const syncCommand = "{sync_command}";', page)
        self.assertIn("navigator.clipboard.writeText(syncCommand)", page)
        self.assertIn("Sync command copied to clipboard", page)
        self.assertIn("${syncCommand}", page)
        self.assertIn("Automatic clipboard copy was unavailable", page)
        self.assertIn("function markSelectionChanged()", page)
        self.assertIn("saveButton.disabled = saving", page)
        self.assertIn('fetch("/close"', page)
        self.assertIn('document.createElement("button")', page)
        self.assertIn("details.append(title, meta);", page)
        self.assertIn(
            'details.className = item.downloadable ? "details clickable" : "details";',
            page,
        )

    def test_preview_images_are_cached_after_first_fetch(self):
        class FakeResponse:
            headers = {"Content-Type": "image/png"}
            content = b"fake png data"

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return None

            def raise_for_status(self):
                return None

            def iter_content(self, chunk_size):
                yield self.content

        with tempfile.TemporaryDirectory() as directory:
            with (
                mock.patch.object(
                    curation, "data_directory", return_value=Path(directory)
                ),
                mock.patch.object(
                    curation.requests,
                    "get",
                    return_value=FakeResponse(),
                ) as get,
            ):
                first = curation._load_preview_image(
                    "https://example.test/preview.png"
                )
                second = curation._load_preview_image(
                    "https://example.test/preview.png"
                )

        self.assertEqual(first, (b"fake png data", "image/png"))
        self.assertEqual(second, first)
        get.assert_called_once_with(
            "https://example.test/preview.png",
            stream=True,
            timeout=(5, 30),
        )

    def test_preview_cache_preserves_mime_type_without_url_extension(self):
        class FakeResponse:
            headers = {"Content-Type": "image/jpeg"}

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return None

            def raise_for_status(self):
                return None

            def iter_content(self, chunk_size):
                yield b"jpeg data"

        with tempfile.TemporaryDirectory() as directory:
            with (
                mock.patch.object(
                    curation, "data_directory", return_value=Path(directory)
                ),
                mock.patch.object(
                    curation.requests,
                    "get",
                    return_value=FakeResponse(),
                ) as get,
            ):
                url = "https://example.test/preview"
                first = curation._load_preview_image(url)
                second = curation._load_preview_image(url)

        self.assertEqual(first, (b"jpeg data", "image/jpeg"))
        self.assertEqual(second, first)
        get.assert_called_once()

    def test_preview_download_stops_when_image_exceeds_size_limit(self):
        chunks_read = 0

        class FakeResponse:
            headers = {"Content-Type": "image/png"}

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return None

            def raise_for_status(self):
                return None

            def iter_content(self, chunk_size):
                nonlocal chunks_read
                for _ in range(
                    curation.MAX_PREVIEW_IMAGE_BYTES // chunk_size
                ):
                    chunks_read += 1
                    yield b"x" * chunk_size
                chunks_read += 1
                yield b"x"

        with tempfile.TemporaryDirectory() as directory:
            with (
                mock.patch.object(
                    curation, "data_directory", return_value=Path(directory)
                ),
                mock.patch.object(
                    curation.requests,
                    "get",
                    return_value=FakeResponse(),
                ),
            ):
                with self.assertRaisesRegex(
                    ValueError, "Preview image is too large"
                ):
                    curation._load_preview_image(
                        "https://example.test/preview.png"
                    )

        self.assertEqual(
            chunks_read,
            curation.MAX_PREVIEW_IMAGE_BYTES
            // curation.PREVIEW_IMAGE_CHUNK_SIZE
            + 1,
        )

    def test_preview_images_are_refetched_after_one_week(self):
        class FakeResponse:
            headers = {"Content-Type": "image/png"}
            content = b"refreshed png data"

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return None

            def raise_for_status(self):
                return None

            def iter_content(self, chunk_size):
                yield self.content

        with tempfile.TemporaryDirectory() as directory:
            with (
                mock.patch.object(
                    curation, "data_directory", return_value=Path(directory)
                ),
                mock.patch.object(
                    curation.requests,
                    "get",
                    return_value=FakeResponse(),
                ) as get,
            ):
                cache_path = curation._preview_cache_path(
                    "https://example.test/preview.png"
                )
                cache_path.parent.mkdir(parents=True)
                cache_path.write_bytes(b"old png data")
                stale_time = time.time() - curation.PREVIEW_CACHE_MAX_AGE_SECONDS - 1
                os.utime(cache_path, (stale_time, stale_time))

                first = curation._load_preview_image(
                    "https://example.test/preview.png"
                )
                second = curation._load_preview_image(
                    "https://example.test/preview.png"
                )

        self.assertEqual(first, (b"refreshed png data", "image/png"))
        self.assertEqual(second, first)
        get.assert_called_once_with(
            "https://example.test/preview.png",
            stream=True,
            timeout=(5, 30),
        )

    def test_selection_persists_ids_and_ignores_removed_assets(self):
        assets = curation.get_gallery_assets(self.manifest)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "selection.json"
            self.assertEqual(
                curation.load_selected_ids(path, assets), {"aerial-1"}
            )
            curation.save_selection(path, {"aerial-1", "removed-id"})

            self.assertEqual(
                curation.load_selected_ids(path, assets), {"aerial-1"}
            )
            self.assertEqual(
                curation.read_selection_ids(path), {"aerial-1", "removed-id"}
            )
            self.assertEqual(
                json.loads(path.read_text(encoding="utf-8"))["version"], 1
            )

    def test_sync_state_round_trips(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sync-state.json"
            state = {
                "aerial-1": {
                    "source_id": "aerial-2",
                    "size": 42,
                    "mtime_ns": 123,
                }
            }

            curation.save_sync_state(path, state)

            self.assertEqual(curation.load_sync_state(path), state)

    def test_apfs_clone_is_independent_and_detects_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.mov"
            destination = Path(directory) / "managed.mov"
            source.write_bytes(b"selected aerial")

            app._copy_with_apfs_clone(str(source), str(destination))

            self.assertEqual(destination.read_bytes(), source.read_bytes())
            stat = destination.stat()
            state = {
                "source_id": "aerial-1",
                "size": stat.st_size,
                "inode": stat.st_ino,
                "mtime_ns": stat.st_mtime_ns,
            }
            self.assertTrue(app._file_matches_state(destination, state, "aerial-1"))
            destination.write_bytes(b"replacement data")
            os.utime(
                destination,
                ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000),
            )
            self.assertFalse(app._file_matches_state(destination, state, "aerial-1"))

    def test_build_download_plan_counts_only_remaining_bytes(self):
        sizes = {
            "https://example.test/complete.mov": 10,
            "https://example.test/partial.mov": 10,
            "https://example.test/new.mov": 5,
        }
        assets = [
            {
                "id": "complete",
                "url-4K-SDR-240FPS": "https://example.test/complete.mov",
            },
            {
                "id": "partial",
                "url-4K-SDR-240FPS": "https://example.test/partial.mov",
            },
            {
                "id": "new",
                "url-4K-SDR-240FPS": "https://example.test/new.mov",
            },
        ]
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            (destination / "complete.mov").write_bytes(b"x" * 10)
            (destination / "partial.mov.downloading").write_bytes(b"x" * 3)
            with mock.patch.object(
                app, "_remote_file_size", side_effect=lambda url: sizes[url]
            ):
                plan = app._build_download_plan(assets, directory)

        self.assertEqual(plan["complete"]["remaining_size"], 0)
        self.assertEqual(plan["partial"]["remaining_size"], 7)
        self.assertEqual(plan["new"]["remaining_size"], 5)

    def test_start_download_uses_aggregate_progress_total(self):
        asset = {
            "id": "selected",
            "url-4K-SDR-240FPS": "https://example.test/selected.mov",
        }
        plan = {
            "selected": {"remote_size": 30, "remaining_size": 20}
        }
        progress = mock.Mock()
        with tempfile.TemporaryDirectory() as directory:
            with (
                mock.patch.object(app.tqdm, "tqdm", return_value=progress) as tqdm,
                mock.patch.object(
                    app, "download_aerials_parallel", return_value=None
                ) as download,
            ):
                errors = app.start_download_of_aerials_list(
                    [asset],
                    destination_directory=directory,
                    download_plan=plan,
                )

        self.assertEqual(errors, [])
        self.assertEqual(tqdm.call_args.kwargs["total"], 20)
        self.assertIn("{postfix}", tqdm.call_args.kwargs["bar_format"])
        self.assertIn("{rate_fmt}", tqdm.call_args.kwargs["bar_format"])
        self.assertNotIn("{remaining}", tqdm.call_args.kwargs["bar_format"])
        self.assertNotIn("{elapsed}", tqdm.call_args.kwargs["bar_format"])
        self.assertEqual(download.call_args.args[3:6], (30, progress, 20))
        self.assertFalse(download.call_args.args[6].is_set())
        progress.close.assert_called_once()

    def test_remaining_time_uses_whole_minutes_and_hours(self):
        self.assertEqual(app._format_remaining_time(1), "1 m left")
        self.assertEqual(app._format_remaining_time(65), "2 m left")
        self.assertEqual(app._format_remaining_time(3600), "1 h 00 m left")
        self.assertEqual(app._format_remaining_time(3661), "1 h 02 m left")
        self.assertEqual(app._format_remaining_time(None), "estimating...")

    def test_download_updates_shared_progress_by_downloaded_bytes(self):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.iter_content.return_value = [b"abc", b"def"]
        progress = mock.Mock()
        progress.format_dict = {"rate": 1.0, "total": 6, "n": 3}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "video.mov"
            with (
                mock.patch.object(
                    app.requests, "get", return_value=response
                ) as get,
                mock.patch.object(app.tqdm, "tqdm") as per_video_progress,
            ):
                app.download_aerial(
                    "https://example.test/video.mov",
                    str(path),
                    "Video",
                    total_size=6,
                    overall_progress=progress,
                )
            downloaded_data = path.read_bytes()

        self.assertEqual(downloaded_data, b"abcdef")
        self.assertEqual(
            [call.args[0] for call in progress.update.call_args_list], [3, 3]
        )
        per_video_progress.assert_not_called()
        get.assert_called_once()

    def test_download_stops_between_chunks_and_keeps_partial_file(self):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.iter_content.return_value = [b"abc", b"def"]
        progress = mock.Mock()
        progress.format_dict = {"rate": 1.0, "total": 6, "n": 0}
        cancellation_event = threading.Event()
        progress.update.side_effect = lambda _: cancellation_event.set()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "video.mov.downloading"
            with (
                mock.patch.object(
                    app.requests, "get", return_value=response
                ) as get,
                mock.patch.object(app.tqdm, "tqdm") as per_video_progress,
            ):
                completed = app.download_aerial(
                    "https://example.test/video.mov",
                    str(path),
                    "Video",
                    total_size=6,
                    overall_progress=progress,
                    cancellation_event=cancellation_event,
                )
            partial_data = path.read_bytes()

        self.assertFalse(completed)
        self.assertEqual(partial_data, b"abc")
        self.assertEqual(
            [call.args[0] for call in progress.update.call_args_list], [3]
        )
        self.assertEqual(get.call_args.kwargs["timeout"], (5, 30))
        per_video_progress.assert_not_called()

    def test_download_batch_signals_workers_on_keyboard_interrupt(self):
        asset = {
            "id": "selected",
            "accessibilityLabel": "Selected",
            "url-4K-SDR-240FPS": "https://example.test/selected.mov",
        }
        worker_started = threading.Event()
        worker_cancellation_events = []

        def wait_for_cancellation(*args):
            cancellation_event = args[-1]
            worker_cancellation_events.append(cancellation_event)
            worker_started.set()
            cancellation_event.wait(timeout=2)

        def interrupt_after_worker_starts(_):
            self.assertTrue(worker_started.wait(timeout=1))
            raise KeyboardInterrupt

        with (
            mock.patch.object(
                app, "download_aerials_parallel", side_effect=wait_for_cancellation
            ),
            mock.patch.object(
                app, "as_completed", side_effect=interrupt_after_worker_starts
            ),
            tempfile.TemporaryDirectory() as directory,
            self.assertRaises(KeyboardInterrupt),
        ):
            app.start_download_of_aerials_list(
                [asset], destination_directory=directory
            )

        self.assertEqual(len(worker_cancellation_events), 1)
        self.assertTrue(worker_cancellation_events[0].is_set())

    def test_sync_exits_when_downloads_and_mappings_are_up_to_date(self):
        manifest = {
            "categories": [],
            "assets": [
                {
                    "id": "selected",
                    "accessibilityLabel": "selected",
                    "categories": [],
                    "subcategories": [],
                    "url-4K-SDR-240FPS": "https://example.test/selected.mov",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            selection_path = root / "selection.json"
            library = root / "library"
            managed = root / "managed"
            state_path = root / "sync-state.json"
            library.mkdir()
            managed.mkdir()
            curation.save_selection(selection_path, {"selected"})
            (library / "selected.mov").write_bytes(b"selected")
            managed_file = managed / "selected.mov"
            managed_file.write_bytes(b"selected")
            stat = managed_file.stat()
            curation.save_sync_state(
                state_path,
                {
                    "selected": {
                        "source_id": "selected",
                        "size": stat.st_size,
                        "inode": stat.st_ino,
                        "mtime_ns": stat.st_mtime_ns,
                    }
                },
            )
            with (
                mock.patch.object(
                    curation, "selection_path", return_value=selection_path
                ),
                mock.patch.object(
                    curation, "library_directory", return_value=library
                ),
                mock.patch.object(
                    curation, "selection_state_path", return_value=state_path
                ),
                mock.patch.object(app, "AERIAL_FOLDER_PATH", str(managed)),
                mock.patch.object(app, "IS_LEGACY", False),
                mock.patch.object(
                    app,
                    "_build_download_plan",
                    return_value={
                        "selected": {
                            "remote_size": 8,
                            "remaining_size": 0,
                        }
                    },
                ),
                mock.patch.object(
                    app, "start_download_of_aerials_list"
                ) as download,
                mock.patch("builtins.input") as prompt,
            ):
                output = io.StringIO()
                with redirect_stdout(output):
                    result = app.sync_curated_aerials(manifest)

        self.assertTrue(result)
        prompt.assert_not_called()
        download.assert_not_called()
        self.assertIn("Nothing to sync", output.getvalue())

    def test_sync_prompts_to_delete_unselected_library_files(self):
        manifest = {
            "categories": [],
            "assets": [
                {
                    "id": asset_id,
                    "accessibilityLabel": asset_id,
                    "categories": [],
                    "subcategories": [],
                    "url-4K-SDR-240FPS": f"https://example.test/{asset_id}.mov",
                }
                for asset_id in ("selected", "unselected")
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            selection_path = root / "selection.json"
            library = root / "library"
            managed = root / "managed"
            state_path = root / "sync-state.json"
            library.mkdir()
            managed.mkdir()
            curation.save_selection(selection_path, {"selected"})
            (library / "selected.mov").write_bytes(b"selected")
            unselected_file = library / "unselected.mov"
            unselected_file.write_bytes(b"unselected")
            partial_file = library / "unselected.mov.downloading"
            partial_file.write_bytes(b"partial")
            managed_file = managed / "selected.mov"
            managed_file.write_bytes(b"selected")
            selected_stat = managed_file.stat()
            unselected_managed_file = managed / "unselected.mov"
            unselected_managed_file.write_bytes(b"selected")
            unselected_stat = unselected_managed_file.stat()
            curation.save_sync_state(
                state_path,
                {
                    "selected": {
                        "source_id": "selected",
                        "size": selected_stat.st_size,
                        "inode": selected_stat.st_ino,
                        "mtime_ns": selected_stat.st_mtime_ns,
                    },
                    "unselected": {
                        "source_id": "selected",
                        "size": unselected_stat.st_size,
                        "inode": unselected_stat.st_ino,
                        "mtime_ns": unselected_stat.st_mtime_ns,
                    }
                },
            )
            expected_space = app._format_size(
                (
                    unselected_file.stat().st_blocks
                    + partial_file.stat().st_blocks
                )
                * 512
            )
            with (
                mock.patch.object(
                    curation, "selection_path", return_value=selection_path
                ),
                mock.patch.object(
                    curation, "library_directory", return_value=library
                ),
                mock.patch.object(
                    curation, "selection_state_path", return_value=state_path
                ),
                mock.patch.object(app, "AERIAL_FOLDER_PATH", str(managed)),
                mock.patch.object(app, "IS_LEGACY", False),
                mock.patch.object(
                    app,
                    "_build_download_plan",
                    return_value={
                        "selected": {
                            "remote_size": 8,
                            "remaining_size": 0,
                        }
                    },
                ),
                mock.patch.object(
                    app, "start_download_of_aerials_list"
                ) as download,
                mock.patch(
                    "builtins.input",
                    return_value="y",
                ) as prompt,
            ):
                output = io.StringIO()
                with redirect_stdout(output):
                    result = app.sync_curated_aerials(manifest)

        self.assertTrue(result)
        prompt.assert_called_once_with(
            "Delete 1 unselected video from the private library and free up to "
            f"{expected_space}? [y/N]: "
        )
        download.assert_not_called()
        self.assertFalse(unselected_file.exists())
        self.assertFalse(partial_file.exists())
        self.assertIn(
            f"up to {expected_space} of disk space reclaimed).",
            output.getvalue(),
        )

    def test_sync_still_prompts_when_mapping_needs_repair_without_downloads(self):
        manifest = {
            "categories": [],
            "assets": [
                {
                    "id": "selected",
                    "accessibilityLabel": "selected",
                    "categories": [],
                    "subcategories": [],
                    "url-4K-SDR-240FPS": "https://example.test/selected.mov",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            selection_path = root / "selection.json"
            library = root / "library"
            managed = root / "managed"
            state_path = root / "sync-state.json"
            curation.save_selection(selection_path, {"selected"})
            library.mkdir()
            (library / "selected.mov").write_bytes(b"selected")
            managed.mkdir()
            with (
                mock.patch.object(
                    curation, "selection_path", return_value=selection_path
                ),
                mock.patch.object(
                    curation, "library_directory", return_value=library
                ),
                mock.patch.object(
                    curation, "selection_state_path", return_value=state_path
                ),
                mock.patch.object(app, "AERIAL_FOLDER_PATH", str(managed)),
                mock.patch.object(app, "IS_LEGACY", False),
                mock.patch.object(
                    app,
                    "_build_download_plan",
                    return_value={
                        "selected": {
                            "remote_size": 8,
                            "remaining_size": 0,
                        }
                    },
                ),
                mock.patch.object(
                    app, "start_download_of_aerials_list"
                ) as download,
                mock.patch("builtins.input", return_value="n") as prompt,
            ):
                output = io.StringIO()
                with redirect_stdout(output):
                    result = app.sync_curated_aerials(manifest)

        self.assertFalse(result)
        prompt.assert_called_once_with("Apply this shuffle setup? [y/N]: ")
        download.assert_not_called()
        self.assertIn(
            "No download data needs to be transferred.", output.getvalue()
        )
        self.assertIn(
            "Selection changed; refreshing the installed shuffle files.",
            output.getvalue(),
        )

    def test_sync_reshuffles_excluded_ids_when_selection_changes(self):
        selected_ids = {"selected-a", "selected-b", "new-selected"}
        asset_ids = ("selected-a", "selected-b", "new-selected", "unselected")
        manifest = {
            "categories": [],
            "assets": [
                {
                    "id": asset_id,
                    "accessibilityLabel": asset_id,
                    "categories": [],
                    "subcategories": [],
                    "url-4K-SDR-240FPS": f"https://example.test/{asset_id}.mov",
                }
                for asset_id in asset_ids
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            selection_path = root / "selection.json"
            library = root / "library"
            managed = root / "managed"
            state_path = root / "sync-state.json"
            library.mkdir()
            managed.mkdir()
            curation.save_selection(selection_path, selected_ids)

            old_sources = {
                "selected-a": "selected-a",
                "selected-b": "selected-b",
                "new-selected": "selected-a",
                "unselected": "selected-a",
            }
            old_state = {}
            for asset_id, source_id in old_sources.items():
                contents = source_id.encode()
                managed_file = managed / f"{asset_id}.mov"
                managed_file.write_bytes(contents)
                stat = managed_file.stat()
                old_state[asset_id] = {
                    "source_id": source_id,
                    "size": stat.st_size,
                    "inode": stat.st_ino,
                    "mtime_ns": stat.st_mtime_ns,
                }
            for asset_id in selected_ids:
                (library / f"{asset_id}.mov").write_bytes(asset_id.encode())
            curation.save_sync_state(state_path, old_state)

            def fake_clone(source, destination):
                Path(destination).write_bytes(Path(source).read_bytes())

            download_plan = {
                asset_id: {"remote_size": 8, "remaining_size": 0}
                for asset_id in selected_ids
            }
            with (
                mock.patch.object(
                    curation, "selection_path", return_value=selection_path
                ),
                mock.patch.object(
                    curation, "library_directory", return_value=library
                ),
                mock.patch.object(
                    curation, "selection_state_path", return_value=state_path
                ),
                mock.patch.object(app, "AERIAL_FOLDER_PATH", str(managed)),
                mock.patch.object(app, "IS_LEGACY", False),
                mock.patch.object(
                    app, "_build_download_plan", return_value=download_plan
                ),
                mock.patch.object(
                    app, "start_download_of_aerials_list", return_value=[]
                ),
                mock.patch.object(
                    app.random, "choice", return_value={"id": "new-selected"}
                ),
                mock.patch.object(app, "_copy_with_apfs_clone", side_effect=fake_clone),
            ):
                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertTrue(
                        app.sync_curated_aerials(manifest, assume_yes=True)
                    )
            updated_state = curation.load_sync_state(state_path)
            self.assertEqual(
                updated_state["unselected"]["source_id"], "new-selected"
            )
            self.assertIn(
                "Selection changed; reshuffling 1 unselected 4K slot across "
                "3 selected videos.",
                output.getvalue(),
            )
            self.assertIn("Updating 2 aerial file(s)...", output.getvalue())
            self.assertEqual(
                (managed / "unselected.mov").read_bytes(),
                (library / "new-selected.mov").read_bytes(),
            )

    def test_sync_restores_selected_videos_and_replaces_excluded_slots(self):
        manifest = {
            "categories": [],
            "assets": [
                {
                    "id": asset_id,
                    "accessibilityLabel": asset_id,
                    "categories": [],
                    "subcategories": [],
                    "url-4K-SDR-240FPS": f"https://example.test/{asset_id}.mov",
                }
                for asset_id in ("selected", "excluded-a", "excluded-b")
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            selection_path = root / "selection.json"
            library = root / "library"
            managed = root / "managed"
            state_path = root / "sync-state.json"
            curation.save_selection(selection_path, {"selected"})

            def fake_download(
                assets, destination_directory=None, download_plan=None
            ):
                self.assertEqual(download_plan["selected"]["remote_size"], 8)
                destination = Path(destination_directory)
                destination.mkdir(parents=True, exist_ok=True)
                for asset in assets:
                    (destination / f"{asset['id']}.mov").write_bytes(
                        asset["id"].encode()
                    )
                return []

            with (
                mock.patch.object(curation, "selection_path", return_value=selection_path),
                mock.patch.object(curation, "library_directory", return_value=library),
                mock.patch.object(curation, "selection_state_path", return_value=state_path),
                mock.patch.object(app, "AERIAL_FOLDER_PATH", str(managed)),
                mock.patch.object(app, "IS_LEGACY", False),
                mock.patch.object(app, "start_download_of_aerials_list", side_effect=fake_download),
                mock.patch.object(
                    app,
                    "_build_download_plan",
                    return_value={
                        "selected": {
                            "remote_size": 8,
                            "remaining_size": 8,
                        }
                    },
                ),
            ):
                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertTrue(
                        app.sync_curated_aerials(manifest, assume_yes=True)
                    )
                self.assertIn(
                    "Download required: 8 B across 1 video(s).",
                    output.getvalue(),
                )
                selected_data = (managed / "selected.mov").read_bytes()
                self.assertEqual(selected_data, b"selected")
                self.assertEqual((managed / "excluded-a.mov").read_bytes(), selected_data)
                self.assertEqual((managed / "excluded-b.mov").read_bytes(), selected_data)

                saved_state = curation.load_sync_state(state_path)
                self.assertEqual(saved_state["excluded-a"]["source_id"], "selected")
                os.unlink(managed / "excluded-a.mov")
                self.assertTrue(app.sync_curated_aerials(manifest, assume_yes=True))
                self.assertEqual((managed / "excluded-a.mov").read_bytes(), selected_data)
                self.assertEqual(
                    curation.load_sync_state(state_path)["excluded-a"]["source_id"],
                    "selected",
                )


if __name__ == "__main__":
    unittest.main()
