import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest
import zipfile


REPO = Path(__file__).resolve().parents[1]


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="dotfiles-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.target = self.root / "target"
        self.target.mkdir()
        (self.root / "work").mkdir()
        self.env = dict(os.environ, INSTALL_SCRIPT=str(REPO / "install.sh"),
                        TEST_ROOT=str(self.root), NVIM_LOG_FILE=str(self.root / "nvim.log"))

    def run_bash(self, code, success=True):
        result = subprocess.run(
            ["bash", "-c", 'set -euo pipefail\nsource "$INSTALL_SCRIPT"\n'
             'INSTALL_HOME="$TEST_ROOT/target"\nWORK_DIR="$TEST_ROOT/work"\n' + code],
            env=self.env, cwd=self.root, text=True, capture_output=True,
        )
        if success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def nvim_archive(self, exit_code=0, corrupt=False):
        archive = self.root / "nvim.tar.gz"
        if corrupt:
            archive.write_bytes(b"not an archive")
            return
        binary = f"#!/bin/sh\necho fixture-neovim\nexit {exit_code}\n".encode()
        with tarfile.open(archive, "w:gz") as tar:
            for platform in ("linux", "macos"):
                for cpu in ("x86_64", "arm64"):
                    entry = tarfile.TarInfo(f"nvim-{platform}-{cpu}/bin/nvim")
                    entry.size = len(binary)
                    entry.mode = 0o755
                    tar.addfile(entry, io.BytesIO(binary))

    def old_binary(self, name="nvim"):
        binary = self.target / ".local/bin" / name
        binary.parent.mkdir(parents=True, exist_ok=True)
        binary.write_text("original binary")
        return binary

    def checkout(self):
        checkout = self.target / "Dotfiles with spaces"
        checkout.mkdir()
        shutil.copy(REPO / ".stow-local-ignore", checkout)
        for file in (".zshrc", ".tmux.conf", ".config/nvim/init.lua",
                     ".config/alacritty/alacritty.toml", ".config/nvim/lazy-lock.json",
                     ".config/private/state", ".git/config", ".agents/local",
                     "README.md", "install.sh", "tests/test_install.py"):
            path = checkout / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(file)
        return checkout

    def test_source_has_no_installation_side_effects(self):
        self.run_bash(":")
        self.assertEqual(list(self.target.iterdir()), [])
        self.assertEqual(list((self.root / "work").iterdir()), [])

    def test_supported_platforms_and_aliases(self):
        for os_name, platform in (("Linux", "linux"), ("Darwin", "macos")):
            for arch, cpu in (("x86_64", "x86_64"), ("amd64", "x86_64"),
                              ("arm64", "arm64"), ("aarch64", "arm64")):
                with self.subTest(os=os_name, arch=arch):
                    self.run_bash(f'OS={os_name}; ARCH={arch}; detect_platform\n'
                                  f'[[ "$PLATFORM-$CPU" == {platform}-{cpu} ]]')
        self.run_bash("OS=FreeBSD; detect_platform", success=False)
        self.run_bash("OS=Linux; ARCH=riscv64; detect_platform", success=False)

    def test_list_handles_comments_crlf_and_unterminated_line(self):
        (self.root / "list").write_bytes(b" # comment\r\n\n curl # inline\r\n\tgit\t\r\nnpm")
        result = self.run_bash('read_list "$TEST_ROOT/list"')
        self.assertEqual(result.stdout.splitlines(), ["curl", "git", "npm"])

    def test_apt_updates_only_once_and_stops_on_failure(self):
        result = self.run_bash('PACKAGE_MANAGER=apt\nrun_as_root() { printf "%s\\n" "$*"; }\n'
                               'install_package curl\ninstall_package git')
        self.assertEqual(result.stdout.count("apt-get update"), 1)
        self.assertIn("apt-get install -y git", result.stdout)
        result = self.run_bash('PACKAGE_MANAGER=apt\nrun_as_root() { return 42; }\n'
                               'install_package curl\necho UNEXPECTED', success=False)
        self.assertNotIn("UNEXPECTED", result.stdout)

    def test_brew_maps_npm_and_reports_install_failure(self):
        result = self.run_bash('PACKAGE_MANAGER=brew\nbrew() {\n'
                               'if [[ "$1" == list ]]; then return 1; fi\n'
                               'printf "%s\\n" "$*"\n}\ninstall_package npm')
        self.assertIn("install node", result.stdout)
        self.run_bash('PACKAGE_MANAGER=brew\nbrew() { return 42; }\n'
                      'install_package npm', success=False)

    def test_linux_package_manager_selection(self):
        for executable, manager, command in (("apt-get", "apt", "apt-get install -y git"),
                                             ("pacman", "pacman", "pacman -S --noconfirm --needed git"),
                                             ("dnf", "dnf", "dnf install -y git")):
            with self.subTest(manager=manager):
                result = self.run_bash(f'OS=Linux\nhave() {{ [[ "$1" == {executable} ]]; }}\n'
                                       'run_as_root() { printf "%s\\n" "$*"; }\n'
                                       f'setup_package_manager\n[[ "$PACKAGE_MANAGER" == {manager} ]]\n'
                                       'install_package git')
                self.assertIn(command, result.stdout)
        self.run_bash('OS=Linux\nhave() { return 1; }\nsetup_package_manager', success=False)

    def test_nvim_install_and_repeat_for_all_release_platforms(self):
        self.nvim_archive()
        original = self.old_binary()
        for platform in ("linux", "macos"):
            for cpu in ("x86_64", "arm64"):
                with self.subTest(platform=platform, cpu=cpu):
                    self.run_bash(f'PLATFORM={platform}; CPU={cpu}\n'
                                  'download_release_asset() { cp "$TEST_ROOT/nvim.tar.gz" "$4"; }\n'
                                  'install_neovim\n"$INSTALL_HOME/.local/bin/nvim" --version')
                    self.assertTrue(original.is_symlink())
                    self.assertTrue(original.resolve().is_file())
        self.assertFalse(list(original.parent.glob(".nvim-link.*")))

    def test_nvim_failures_preserve_existing_installation_and_clean_staging(self):
        original = self.old_binary()
        for failure in ("download", "archive", "runtime"):
            with self.subTest(failure=failure):
                self.nvim_archive(exit_code=1 if failure == "runtime" else 0,
                                  corrupt=failure == "archive")
                download = 'return 22' if failure == "download" else 'cp "$TEST_ROOT/nvim.tar.gz" "$4"'
                self.run_bash('PLATFORM=linux; CPU=x86_64\n'
                              f'download_release_asset() {{ {download}; }}\ninstall_neovim', success=False)
                self.assertEqual(original.read_text(), "original binary")
                self.assertEqual(list((self.target / ".local/opt").iterdir()), [])

    def test_release_checksum_is_verified_before_using_payload(self):
        payload = b"release payload"
        (self.root / "payload").write_bytes(payload)
        metadata = {"assets": [{"name": "asset.gz", "browser_download_url": "https://example.invalid/asset.gz",
                                "digest": "sha256:" + hashlib.sha256(payload).hexdigest()}]}
        metadata_path = self.root / "metadata.json"
        metadata_path.write_text(json.dumps(metadata))
        code = 'download() {\ncase "$1" in\nhttps://api.github.com/*) cp "$TEST_ROOT/metadata.json" "$2";;\n' \
               '*) cp "$TEST_ROOT/payload" "$2";;\nesac\n}\n' \
               'download_release_asset owner/repo latest asset.gz "$WORK_DIR/download"'
        self.run_bash(code)
        self.run_bash('have() { [[ "$1" != sha256sum ]] && command -v "$1" >/dev/null; }\n' + code)
        (self.root / "payload").write_bytes(b"tampered")
        result = self.run_bash(code, success=False)
        self.assertIn("Checksum mismatch", result.stderr)
        metadata["assets"][0]["digest"] = None
        metadata_path.write_text(json.dumps(metadata))
        result = self.run_bash(code, success=False)
        self.assertIn("No SHA-256 digest", result.stderr)
        metadata["assets"] = []
        metadata_path.write_text(json.dumps(metadata))
        self.run_bash(code, success=False)

    def test_tree_sitter_runtime_failure_preserves_old_binary(self):
        original = self.old_binary("tree-sitter")
        (self.root / "tree-sitter.gz").write_bytes(gzip.compress(b"#!/bin/sh\nexit 1\n"))
        self.run_bash('PLATFORM=linux; CPU=x86_64\n'
                      'download_release_asset() { cp "$TEST_ROOT/tree-sitter.gz" "$4"; }\n'
                      'install_tree_sitter', success=False)
        self.assertEqual(original.read_text(), "original binary")
        self.assertFalse(list(original.parent.glob(".tree-sitter.*")))

    def test_tree_sitter_uses_upstream_asset_names(self):
        self.old_binary("tree-sitter")
        (self.root / "tree-sitter.gz").write_bytes(gzip.compress(b"#!/bin/sh\necho tree-sitter-fixture\n"))
        for platform in ("linux", "macos"):
            for cpu, asset_cpu in (("x86_64", "x64"), ("arm64", "arm64")):
                with self.subTest(platform=platform, cpu=cpu):
                    self.run_bash(f'PLATFORM={platform}; CPU={cpu}\n'
                                  'download_release_asset() {\n'
                                  f'[[ "$3" == tree-sitter-{platform}-{asset_cpu}.gz ]]\n'
                                  'cp "$TEST_ROOT/tree-sitter.gz" "$4"\n}\ninstall_tree_sitter\n'
                                  '"$INSTALL_HOME/.local/bin/tree-sitter" --version')

    def test_stow_links_flat_checkout_and_preserves_local_data_on_repeat(self):
        self.checkout()
        code = 'DOTFILES_DIR="$INSTALL_HOME/Dotfiles with spaces"\nstow_dotfiles'
        self.run_bash(code)
        self.assertTrue((self.target / ".zshrc").is_symlink())
        self.assertTrue((self.target / ".config/nvim/init.lua").is_symlink())
        self.assertFalse((self.target / ".config").is_symlink())
        for name in (".config/private", ".config/nvim/lazy-lock.json", ".git", ".agents", "README.md", "tests"):
            self.assertFalse((self.target / name).exists(), name)
        local_data = self.target / ".config/other/state"
        local_data.parent.mkdir()
        local_data.write_text("local application data")
        self.run_bash(code)
        self.assertEqual(local_data.read_text(), "local application data")

    def test_existing_folded_config_symlink_is_preserved(self):
        checkout = self.checkout()
        (self.target / ".config").symlink_to(Path(checkout.name) / ".config")
        self.run_bash('DOTFILES_DIR="$INSTALL_HOME/Dotfiles with spaces"\nstow_dotfiles')
        self.assertTrue((self.target / ".config").is_symlink())
        self.assertTrue((self.target / ".config/private/state").exists())

    def test_absolute_config_symlink_is_preserved_on_conflict(self):
        checkout = self.checkout()
        (self.target / ".config").symlink_to(checkout / ".config")
        self.run_bash('DOTFILES_DIR="$INSTALL_HOME/Dotfiles with spaces"\nstow_dotfiles', success=False)
        self.assertTrue((self.target / ".config").is_symlink())
        self.assertTrue((self.target / ".config/private/state").exists())

    def test_stow_conflict_leaves_existing_files_untouched(self):
        self.checkout()
        existing = self.target / ".zshrc"
        existing.write_text("existing config")
        self.run_bash('DOTFILES_DIR="$INSTALL_HOME/Dotfiles with spaces"\n'
                      'stow_dotfiles --simulate', success=False)
        self.assertEqual(existing.read_text(), "existing config")
        self.assertFalse((self.target / ".tmux.conf").exists())

    def test_fonts_use_platform_directory_and_skip_completed_installs(self):
        with zipfile.ZipFile(self.root / "font.zip", "w") as archive:
            archive.writestr("fixture.ttf", b"font")
        for os_name, font_dir in (("Linux", ".local/share/fonts"), ("Darwin", "Library/Fonts")):
            with self.subTest(os=os_name):
                code = f'OS={os_name}\nunset XDG_DATA_HOME\n' \
                       'download() { cp "$TEST_ROOT/font.zip" "$2"; }\nfc-cache() { :; }\ninstall_nerd_fonts'
                self.run_bash(code)
                self.assertTrue((self.target / font_dir / "Meslo/fixture.ttf").is_file())
                self.run_bash(f'OS={os_name}\nunset XDG_DATA_HOME\n'
                              'download() { return 42; }\nfc-cache() { :; }\ninstall_nerd_fonts')


if __name__ == "__main__":
    unittest.main()
