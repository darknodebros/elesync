"""Packaging invariants. Every check in this file guards something that has
already silently broken once in this project's history.

These run in the base CI job: stdlib only, Python 3.11 compatible
(no tomllib dependency - pyproject is parsed with a regex).
"""

from __future__ import annotations

import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def _load_entry_web():
    """Load scripts/entry_web.py directly so the test isn't shadowed by a
    third-party top-level ``scripts`` package (e.g. pywin32)."""
    path = ROOT / "scripts" / "entry_web.py"
    spec = importlib.util.spec_from_file_location("_test_packaging_scripts_entry_web", path)
    assert spec and spec.loader, f"could not load {path}"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestGuiEntryPoint(unittest.TestCase):
    def test_cancel_unlock_aborts_regular_desktop_launch(self):
        entry = _load_entry_web()
        with (
            mock.patch.object(entry.sys, "argv", ["EleSync.exe"]),
            mock.patch("elesync.crypto.is_encrypted", return_value=True),
            mock.patch("elesync.crypto.available", return_value=True),
            mock.patch.object(entry, "_prompt_for_passphrase", return_value=None) as prompt,
            mock.patch.object(entry.elesync.cli, "main") as main,
        ):
            self.assertEqual(entry.main(), 1)
            prompt.assert_called_once()
            main.assert_not_called()

    def test_explicit_cli_arguments_do_not_start_web_server(self):
        entry_web = _load_entry_web()

        with (
            mock.patch.object(entry_web.sys, "argv", ["EleSync.exe", "--version"]),
            mock.patch.object(entry_web.elesync.cli, "main", return_value=0) as cli_main,
        ):
            self.assertEqual(entry_web.main(), 0)
        cli_main.assert_called_once_with()

    def test_no_arguments_start_the_normal_web_command(self):
        entry_web = _load_entry_web()

        with (
            mock.patch.object(entry_web.sys, "argv", ["EleSync.exe"]),
            mock.patch.object(entry_web.elesync.cli, "main", return_value=0) as cli_main,
        ):
            self.assertEqual(entry_web.main(), 0)
            self.assertEqual(entry_web.sys.argv, ["ele", "web"])
        cli_main.assert_called_once_with()

    def test_portable_marker_uses_relative_vault_after_drive_move(self):
        entry_web = _load_entry_web()
        with tempfile.TemporaryDirectory() as root:
            app = Path(root) / "F" / "EleSync"
            vault = Path(root) / "F" / "EleSyncVault"
            app.mkdir(parents=True)
            vault.mkdir()
            (app / "portable.json").write_text('{"vault_dir":"../EleSyncVault"}')
            with mock.patch.object(entry_web.sys, "executable", str(app / "EleSync.exe")):
                self.assertEqual(entry_web._portable_vault(), vault.resolve())


def _pyproject_version() -> str:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    m = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
    assert m, "version not found in pyproject.toml"
    return m.group(1)


class TestVersionSurfacesAgree(unittest.TestCase):
    def test_readme_version_matches_pyproject(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        m = re.search(r"EleSync is at \*\*([^*]+)\*\*", text)
        self.assertIsNotNone(m, "README status version not found")
        self.assertEqual(m.group(1), _pyproject_version())
        manifest = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], _pyproject_version())
        self.assertEqual(manifest["packages"][0]["version"], _pyproject_version())
        self.assertIn(f"mcp-name: {manifest['name']}", text)

    def test_init_version_matches_pyproject(self):
        text = (ROOT / "elesync" / "__init__.py").read_text(encoding="utf-8")
        m = re.search(r'__version__\s*=\s*["\']([^"\']+)', text)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), _pyproject_version())


class TestReadmeInstallPath(unittest.TestCase):
    """A stranger must be able to install from the docs alone. Before EleSync
    reached PyPI the README led with a PyPI command that could not work; once
    it was published, the docs still said it was not on PyPI. The source
    instructions also cloned `elesync` then changed into `EleSync`, which
    fails on case-sensitive file systems."""

    @classmethod
    def setUpClass(cls):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        cls.install = text[text.index("## Install\n") : text.index("## First import\n")]
        cls.setup = (ROOT / "SETUP.md").read_text(encoding="utf-8")

    def test_readme_installs_from_pypi_and_the_mcp_registry_name(self):
        self.assertIn("pipx install elesync\n", self.install)
        self.assertIn("uvx --from elesync elesync", self.install)
        manifest = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
        self.assertIn(manifest["name"], self.install)

    def test_setup_guide_installs_from_pypi(self):
        self.assertIn("pip install elesync\n", self.setup)
        self.assertNotIn("EleSync-master.zip", self.setup)

    def test_docs_do_not_say_elesync_is_missing_from_pypi(self):
        for name, text in (("README.md", self.install), ("SETUP.md", self.setup)):
            with self.subTest(doc=name):
                self.assertNotRegex(text, r"(?i)not on PyPI")

    def test_clone_folder_matches_repository_name(self):
        clone = re.search(r"git clone \S+/([^/\s]+?)(?:\.git)?\n(cd \S+)", self.install)
        self.assertIsNotNone(clone, "source install instructions not found")
        assert clone is not None  # for mypy
        self.assertEqual(clone.group(2), f"cd {clone.group(1)}")


class TestStaticAssetsShipped(unittest.TestCase):
    """The dashboard and login JS/CSS live in ``elesync/static/`` and are served
    at runtime from the installed package. If they are not declared as
    package-data, the wheel ships an app whose every page 404s for its own
    script and stylesheet — the same 'green build, broken artifact' failure that
    shipped assetless releases from v1.7.4 to v1.10.0."""

    EXPECTED = ("dashboard.js", "dashboard.css", "login.js", "login.css")

    def test_static_files_exist(self):
        static = ROOT / "elesync" / "static"
        for name in self.EXPECTED:
            self.assertTrue((static / name).is_file(), f"missing static asset: {name}")

    def test_pyproject_declares_static_as_package_data(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn(
            "[tool.setuptools.package-data]",
            text,
            "static assets must be declared as package-data or they won't ship",
        )
        setuptools = text.split("[tool.setuptools]", 1)[1]
        setuptools = re.split(r"\n\[", setuptools, maxsplit=1)[0]
        self.assertIn(
            '"elesync.static"',
            setuptools,
            "the static package must be listed explicitly when packages are configured manually",
        )
        block = text.split("[tool.setuptools.package-data]", 1)[1]
        # Stop at the next table header so we only inspect this section.
        block = re.split(r"\n\[", block, maxsplit=1)[0]
        self.assertIn("static/*.js", block, "package-data must include static/*.js")
        self.assertIn("static/*.css", block, "package-data must include static/*.css")


class TestRootAllowlistsAgree(unittest.TestCase):
    """The repo root is guarded in two places and they must not drift.

    ci.yml's "No stray root-level files" step fails the build when an
    unexpected entry appears at the root. .gitignore's root default-deny
    stops such an entry reaching a commit at all. The first is the backstop,
    the second is the fence -- but a root entry added to only one of them
    either breaks CI for every later commit (added to neither) or becomes
    silently uncommittable (added to ci.yml alone). Assert they agree.
    """

    def _ci_allowlist(self) -> set[str]:
        text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        match = re.search(r"allowed=\$\(cat << 'EOF'\n(.*?)\n\s*EOF", text, re.DOTALL)
        self.assertIsNotNone(match, "could not locate the root allowlist heredoc in ci.yml")
        assert match is not None  # for mypy
        return {line.strip() for line in match.group(1).splitlines() if line.strip()}

    def _gitignore_allowlist(self) -> set[str]:
        text = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("\n/*\n", text, ".gitignore is missing the root default-deny marker `/*`")
        tail = text.split("\n/*\n", 1)[1]
        return {line[2:].rstrip("/") for line in tail.splitlines() if line.startswith("!/")}

    def test_ci_and_gitignore_root_allowlists_match(self):
        ci = self._ci_allowlist()
        ignore = self._gitignore_allowlist()
        self.assertEqual(
            ci,
            ignore,
            "root allowlists disagree -- in ci.yml only: "
            f"{sorted(ci - ignore)}; in .gitignore only: {sorted(ignore - ci)}",
        )

    def test_allowlist_matches_the_actual_tree(self):
        """Every allowlisted entry should exist; a stale name hides a real stray."""
        missing = sorted(n for n in self._ci_allowlist() if not (ROOT / n).exists())
        self.assertEqual(missing, [], f"allowlisted root entries that no longer exist: {missing}")


class TestPythonVersionMetadata(unittest.TestCase):
    """Package metadata must not understate what is actually supported.

    The classifiers stopped at 3.13 while CI had already been testing 3.14 for some time,
    so the project advertised less support than it shipped. Tie the two lists
    together so the classifier list can't silently fall behind the matrix.
    """

    def _ci_matrix(self) -> set[str]:
        text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        match = re.search(r"python-version:\s*\[([^\]]+)\]", text)
        self.assertIsNotNone(match, "could not find the python-version matrix in ci.yml")
        assert match is not None  # for mypy
        return set(re.findall(r"\d+\.\d+", match.group(1)))

    def _classifier_versions(self) -> set[str]:
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        return set(re.findall(r"Programming Language :: Python :: (\d+\.\d+)", text))

    def test_classifiers_cover_every_tested_python(self):
        matrix = self._ci_matrix()
        classifiers = self._classifier_versions()
        self.assertEqual(
            matrix,
            classifiers,
            "python support metadata is out of sync -- tested but unadvertised: "
            f"{sorted(matrix - classifiers)}; advertised but untested: "
            f"{sorted(classifiers - matrix)}",
        )

    def test_requires_python_matches_the_lowest_tested_version(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        match = re.search(r'requires-python\s*=\s*">=(\d+\.\d+)"', text)
        self.assertIsNotNone(match, "requires-python must be a >=X.Y floor")
        assert match is not None  # for mypy
        lowest = min(self._ci_matrix(), key=lambda v: tuple(map(int, v.split("."))))
        self.assertEqual(
            match.group(1),
            lowest,
            "requires-python floor disagrees with the lowest Python CI tests",
        )


class TestReadmeStatusCounts(unittest.TestCase):
    """The README's Status line advertises a test count. Keep it honest.

    The count is the number of tests *collected* by unittest discovery, not
    the runner's "Ran N" line: in an environment missing a dependency,
    some tests are filtered out of the run, so the ran-count varies by
    environment while the collected count does not.
    """

    @staticmethod
    def _count(suite: unittest.TestSuite) -> int:
        n = 0
        for item in suite:
            if isinstance(item, unittest.TestSuite):
                n += TestReadmeStatusCounts._count(item)
            else:
                n += 1
        return n

    def test_readme_test_count_matches_collected_suite(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        matches = re.findall(r"\((\d+) tests", readme)
        self.assertEqual(
            len(matches),
            1,
            "README should state the test count exactly once (the Status line); "
            f"found {len(matches)} occurrences",
        )
        advertised = int(matches[0])

        # Mirror however THIS run imported the test modules, so discovery
        # reuses the already-imported modules instead of importing every
        # test module a second time under a different name.
        if __name__.startswith("tests."):
            top_level = ROOT
        else:
            top_level = ROOT / "tests"
        suite = unittest.TestLoader().discover(
            start_dir=str(ROOT / "tests"), top_level_dir=str(top_level)
        )
        collected = self._count(suite)

        self.assertEqual(
            advertised,
            collected,
            f"README Status line says {advertised} tests but discovery collects "
            f"{collected}. Update the README (RELEASING.md: version surfaces).",
        )


class TestLandingPage(unittest.TestCase):
    """The public site is one self-contained page that points visitors at the
    official repository so they can download EleSync. It used to be a
    description-only holding page with no way to get the product."""

    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "index.html").read_text(encoding="utf-8")
        path = ROOT / "scripts" / "verify_site.py"
        spec = importlib.util.spec_from_file_location("_test_packaging_verify_site", path)
        assert spec and spec.loader, f"could not load {path}"
        cls.verify_site = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.verify_site)

    def test_advisory_destinations_are_exact(self):
        repo = "https://github.com/darknodebros/elesync"
        record = "https://www.cve.org/CVERecord?id=CVE-2026-86001"
        contact = "mailto:hello@elesync.dev"
        approved = (
            f"{repo}/releases/latest",
            f"{repo}/blob/master/docs/security/CVE-2026-86001.md",
            f"{repo}/blob/master/SECURITY.md",
            record,
            contact,
        )
        for url in approved:
            with self.subTest(url=url):
                self.assertIn(f'href="{url}"', self.html)
                self.assertEqual(self.verify_site.check_source(f'<a href="{url}">' + self.html), [])

        for url in (
            f"{repo}/releases/latest?redirect=evil",
            f"{repo}/blob/main/SECURITY.md",
            "https://github.com/darknodebros/elesync-docs/blob/master/docs/security/CVE-2026-86001.md",
            f"{repo}-fork/releases/latest",
            record.replace("86001", "86002"),
            record.replace("cve.org", "cve.org.example"),
            f"{record}&extra=1",
            f"{contact}?bcc=other@example.com",
            "mailto:other@elesync.dev",
        ):
            for quote in ('"', "'", ""):
                with self.subTest(url=url, quote=quote):
                    html = self.html + f"<a href={quote}{url}{quote}>link</a>"
                    self.assertTrue(self.verify_site.check_source(html))

    def test_page_passes_the_source_check(self):
        self.assertEqual(self.verify_site.check_source(self.html), [])
        for stale in ("optional encryption", "Vaults are <b>plaintext</b> by default"):
            self.assertTrue(self.verify_site.check_source(self.html + stale))
        self.assertTrue(
            self.verify_site.check_source(
                self.html.replace("existing plaintext vaults", "older data")
            )
        )

    def test_deployment_publishes_only_the_page(self):
        self.assertFalse((ROOT / "vercel.json").exists())
        pages = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
        self.assertIn("cp index.html _site/", pages)
        self.assertIn("cp CNAME _site/", pages)

    def test_page_media_exists_and_is_published(self):
        pages = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
        for media in self.verify_site.SITE_MEDIA:
            with self.subTest(media=media):
                self.assertTrue((ROOT / media).is_file(), f"{media} is missing")
                self.assertIn(media, pages, f"pages.yml does not publish {media}")
                self.assertIn(f'"{media}"', self.html, f"index.html does not use {media}")

    def test_link_preview_image_exists_and_is_published(self):
        pages = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
        share = self.verify_site.SHARE_IMAGE.removeprefix(self.verify_site.SITE_URL)
        self.assertTrue((ROOT / share).is_file(), f"{share} is missing")
        self.assertIn(share, pages, f"pages.yml does not publish {share}")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"]({share})](https://elesync.dev/#demo)", readme)

    def test_ci_runs_the_source_check(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("python scripts/verify_site.py --check-source index.html", ci)

    def test_source_check_rejects_scripts_resources_and_foreign_links(self):
        ok = (
            '<meta property="og:image" '
            'content="https://elesync.dev/docs/media/elesync-demo-thumb.jpg">'
            '<p>Free and open-source</p><a href="https://github.com/darknodebros/elesync/releases/latest">'
            "Download</a>"
        )
        self.assertEqual(self.verify_site.check_source(ok), [])
        self.assertEqual(self.verify_site.check_source(ok + '<a href="#install">Install</a>'), [])
        own_video = (
            '<video controls poster="docs/media/elesync-demo-poster.jpg" '
            'src="docs/media/elesync-demo.mp4"></video>'
        )
        self.assertEqual(self.verify_site.check_source(ok + own_video), [])
        for bad in (
            ok.replace('property="og:image"', 'property="og:x"'),
            ok + '<meta property="og:video" content="https://tracker.example/v.mp4">',
            ok + '<meta name="twitter:image" content="http://elesync.dev.evil.example/a.jpg">',
            ok + '<video src="https://cdn.example/demo.mp4"></video>',
            ok + '<video src="docs/media/other.mp4"></video>',
            ok + '<video poster="https://tracker.example/p.jpg"></video>',
            ok + "<img src=https://tracker.example/pixel.gif>",
            ok + '<img srcset="https://tracker.example/a.png 2x">',
            ok + '<a href="#">top</a>',
            ok + '<a href="//evil.example#x">x</a>',
            ok + '<a href="javascript:alert(1)">x</a>',
            ok + "<script>alert(1)</script>",
            ok + '<img src="https://tracker.example/pixel.gif">',
            ok + '<link rel="stylesheet" href="https://github.com/darknodebros/elesync/x.css">',
            ok + '<a href="https://evil.example/elesync">mirror</a>',
            ok + '<a href="https://github.com/darknodebros/elesync-fake">fork</a>',
            ok + '<a href="https://codesign.example/">Code signing</a>',
            ok + '<a href="https://github.com/darknodebros/elesync-docs">docs fork</a>',
            "<p>missing download link</p>",
        ):
            with self.subTest(bad=bad):
                self.assertNotEqual(self.verify_site.check_source(bad), [])

    def test_page_keeps_the_product_description(self):
        self.assertIn("private AI workspace", self.html)
        self.assertIn("local-first AI workspace", self.html)
        self.assertEqual(self.html.count("<main>"), 1)

    def test_download_pages_keep_unsigned_windows_guidance(self):
        self.assertIn("isn&rsquo;t code-signed yet", self.html)
        self.assertIn("SHA256SUMS", self.html)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        setup = (ROOT / "SETUP.md").read_text(encoding="utf-8")
        self.assertIn("The installer is not code-signed yet", readme)
        self.assertIn("The installer is not code-signed yet", setup)
        self.assertIn("More info", readme)
        self.assertIn("More info", setup)


class TestPyInstallerSpec(unittest.TestCase):
    """Guards on the build spec, which CI only exercises during a release.

    A broken spec doesn't fail here or on a push — it fails inside the release
    pipeline after a tag has been pushed, and a burned tag can't be reused
    because immutable releases are on. So the invariants that are cheap to
    assert get asserted here instead.
    """

    @classmethod
    def setUpClass(cls):
        cls.spec = (ROOT / "scripts" / "elesync.spec").read_text(encoding="utf-8")

    def test_spec_is_valid_python(self):
        import ast

        ast.parse(self.spec)

    def test_windows_is_a_onedir_build(self):
        self.assertIn('_ONEDIR = sys.platform == "win32"', self.spec)
        self.assertIn("COLLECT(", self.spec)

    def test_exclude_binaries_is_tied_to_onedir(self):
        """The flag that actually makes onedir work.

        Dropping a.binaries/a.datas from EXE is not sufficient: without
        exclude_binaries, EXE still emits a onefile executable at dist/ele and
        COLLECT then dies creating a directory at the same path. That failure
        only appears during a real build, which is why it's pinned here.
        """
        self.assertIn("exclude_binaries=_ONEDIR", self.spec)

    def test_mac_workers_use_app_bundle_without_finder_events(self):
        self.assertIn('_GUI_ONEDIR = _ONEDIR or sys.platform == "darwin"', self.spec)
        self.assertIn("exclude_binaries=_GUI_ONEDIR", self.spec)
        self.assertIn("BUNDLE(\n        coll_gui,", self.spec)
        self.assertNotIn("argv_emulation=True", self.spec)

    def test_dashboard_static_assets_are_bundled(self):
        self.assertIn(
            'STATIC_DATAS = [(str(ROOT / "elesync" / "static"), "elesync/static")]',
            self.spec,
        )
        self.assertEqual(
            self.spec.count("datas=STATIC_DATAS"),
            2,
            "both the standalone CLI and GUI must bundle dashboard CSS/JS",
        )

    def test_upx_stays_disabled(self):
        # UPX packing is a top AV heuristic trigger — the thing this build
        # shape exists to avoid. Re-enabling it would undo the point.
        self.assertIn("upx=False", self.spec)
        self.assertNotIn("upx=True", self.spec)


class TestLicenseMetadata(unittest.TestCase):
    """Package metadata, LICENSE, README and the Windows version resource must
    agree that EleSync is Apache-2.0."""

    def test_pyproject_uses_pep639_license_metadata(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertRegex(
            text,
            r'(?m)^license\s*=\s*"Apache-2.0"\s*$',
            "use a PEP 639 SPDX license expression instead of deprecated table metadata",
        )
        self.assertRegex(
            text,
            r'(?m)^license-files\s*=\s*\["LICENSE"\]\s*$',
            "include the Apache License 2.0 text in distributions",
        )
        license_classifiers = re.findall(r'"(License :: [^"]+)"', text)
        self.assertEqual(
            license_classifiers,
            [],
            "setuptools 84 rejects License classifiers when a PEP 639 SPDX expression is set",
        )
        self.assertIn('Homepage = "https://elesync.dev/"', text)
        self.assertIn('Repository = "https://github.com/darknodebros/elesync"', text)

    def test_metadata_and_readme_position_open_source(self):
        """Landing copy and README must present EleSync as free and open-source."""
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        status = re.findall(r'"(Development Status :: [^"]+)"', text)
        self.assertEqual(status, ["Development Status :: 5 - Production/Stable"])
        self.assertNotIn("public beta", text.lower())
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        intro = readme[: readme.index("## The five-minute path")]
        self.assertIn("Free & open-source (Apache-2.0)", intro)
        self.assertNotIn("public beta", readme.lower())
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("public beta", html.lower())
        self.assertIn("Apache-2.0", html)

    def test_license_is_apache_2(self):
        text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("Apache License", text)
        self.assertIn("Version 2.0, January 2004", text)
        self.assertIn("Copyright 2026 Alphanymous", text)
        self.assertNotIn("EleSync Public Beta License", text)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Apache License 2.0", readme)
        license_section = readme.split("## License", 1)[1]
        self.assertIn("Apache License 2.0", license_section)
        self.assertNotIn("proprietary software", license_section.lower())

    def test_windows_exe_copyright_matches_license(self):
        spec = (ROOT / "scripts" / "elesync.spec").read_text(encoding="utf-8")
        match = re.search(r'"LegalCopyright",\s*"([^"]+)"', spec)
        self.assertIsNotNone(match, "LegalCopyright not found in scripts/elesync.spec")
        assert match is not None  # for mypy
        self.assertNotIn("MIT", match.group(1))
        self.assertIn(match.group(1), (ROOT / "LICENSE").read_text(encoding="utf-8"))


class TestTrackedTextEncoding(unittest.TestCase):
    """UTF-8 text re-saved through a legacy Windows code page turned em dashes
    into mojibake in pyproject.toml (shipped in the package summary), ci.yml
    and .gitignore, and left byte-order marks on LICENSE and SECURITY.md.
    Check every tracked text file so it cannot creep back in."""

    # UTF-8 bytes decoded as cp1252/latin-1: lead bytes 0xC2/0xC3 followed by
    # a continuation byte, the 0xE2 0x80 punctuation prefix, or C1 controls.
    MOJIBAKE = re.compile("[\u00c2\u00c3][\u0080-\u00bf]|\u00e2\u20ac|[\u0080-\u009f]")
    # Fixtures that reproduce third-party exports byte for byte.
    EXEMPT_PREFIXES = ("tests/sample_data/",)

    @classmethod
    def setUpClass(cls):
        import subprocess

        try:
            out = subprocess.run(
                ["git", "ls-files", "-z"],
                cwd=ROOT,
                capture_output=True,
                check=True,
            ).stdout
        except (OSError, subprocess.CalledProcessError):
            raise unittest.SkipTest("not a git checkout") from None
        cls.files: dict[str, str] = {}
        for name in out.decode("utf-8").split("\0"):
            if not name or name.startswith(cls.EXEMPT_PREFIXES):
                continue
            path = ROOT / name
            if not path.is_file():
                continue
            data = path.read_bytes()
            if b"\0" in data:
                continue
            try:
                cls.files[name] = data.decode("utf-8")
            except UnicodeDecodeError:
                continue
        if not cls.files:
            raise unittest.SkipTest("no tracked text files found")

    def test_no_byte_order_marks(self):
        offenders = sorted(name for name, text in self.files.items() if text.startswith("\ufeff"))
        self.assertEqual(offenders, [])

    def test_no_mojibake(self):
        offenders = []
        for name, text in self.files.items():
            for number, line in enumerate(text.splitlines(), 1):
                if self.MOJIBAKE.search(line):
                    offenders.append(f"{name}:{number}: {line.strip()[:80]}")
        self.assertEqual(offenders, [])
