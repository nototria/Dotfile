import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shlex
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
                     ".config/fish/config.fish", ".config/fish/functions/fish_prompt.fish",
                     ".config/fish/fish_variables", ".config/ghostty/config.ghostty",
                     ".config/ghostty/state", ".config/.DS_Store", "cleanup.sh",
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
                result = self.run_bash('PLATFORM=linux; CPU=x86_64\n'
                                       f'download_release_asset() {{ {download}; }}\ninstall_neovim', success=False)
                if failure == "download":
                    self.assertEqual(result.returncode, 22, result.stderr)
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
        for name in (".tmux.conf", ".config/nvim/init.lua", ".config/fish/config.fish",
                     ".config/fish/functions/fish_prompt.fish", ".config/ghostty/config.ghostty"):
            self.assertTrue((self.target / name).is_symlink(), name)
        self.assertFalse((self.target / ".config").is_symlink())
        for name in (".config/private", ".config/nvim/lazy-lock.json", ".git", ".agents", "README.md", "tests",
                     ".zshrc", ".config/fish/fish_variables", ".config/ghostty/state", ".config/.DS_Store", "cleanup.sh"):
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
        existing = self.target / ".config/fish/config.fish"
        existing.parent.mkdir(parents=True)
        existing.write_text("existing config")
        self.run_bash('DOTFILES_DIR="$INSTALL_HOME/Dotfiles with spaces"\n'
                      'stow_dotfiles --simulate', success=False)
        self.assertEqual(existing.read_text(), "existing config")
        self.assertFalse((self.target / ".tmux.conf").exists())

    def test_installer_uses_fish_and_does_not_generate_shell_startup_files(self):
        packages = (REPO / "requirements.txt").read_text().splitlines()
        self.assertIn("fish", packages)
        self.assertIn("zoxide", packages)
        self.assertNotIn("zsh", packages)
        fzf = self.target / ".fzf/install"
        fzf.parent.mkdir()
        fzf.write_text('#!/bin/sh\necho "$*"\n')
        fzf.chmod(0o755)
        result = self.run_bash('OS=Linux\nhave() { return 1; }\nclone_if_missing() { :; }\ninstall_fzf')
        self.assertEqual(result.stdout.strip(), "--bin")
        self.run_bash('OS=Linux\nbrew() { return 42; }\ninstall_ghostty')

    def test_fzf_reuses_homebrew_and_compatible_linux_installs(self):
        mocks = ('clone_if_missing() { exit 1; }\n'
                 'install_package() { echo "$1"; }\n')
        result = self.run_bash(mocks + 'OS=Darwin\ninstall_fzf')
        self.assertEqual(result.stdout.strip(), "fzf")
        self.run_bash(mocks + 'OS=Linux\nfzf() { [[ "$1" == --fish ]]; }\ninstall_fzf')
        self.assertFalse((self.target / ".fzf").exists())

    def test_tmux_installer_matches_config_and_skips_existing_plugins(self):
        plugins = [shlex.split(line)[3] for line in (REPO / ".tmux.conf").read_text().splitlines()
                   if line.startswith("set -g @plugin ")]
        self.assertIn("tmux-plugins/tmux-resurrect", plugins)
        self.assertEqual(plugins[-1], "tmux-plugins/tmux-continuum")
        self.run_bash('git() { [[ "$1" == clone ]] || return 1\n'
                      '    mkdir -p "$5/.git"\n    echo "$4" >> "$TEST_ROOT/clones"\n}\n'
                      'tmux() { exit 1; }\ninstall_tmux_plugins\ninstall_tmux_plugins')
        self.assertCountEqual((self.root / "clones").read_text().splitlines(),
                              [f"https://github.com/{name}.git" for name in plugins])
        for name in plugins:
            self.assertTrue((self.target / ".tmux/plugins" / Path(name).name / ".git").is_dir())

    @unittest.skipUnless(shutil.which("fish"), "requires fish")
    def test_fish_preserves_tool_paths_and_stays_quiet_in_scripts(self):
        for name in (".fzf/bin", ".local/bin", "perl5/bin", "cuda/bin", "riscv/riscv-gnu-toolchain"):
            (self.target / name).mkdir(parents=True)
        self.run_bash("stow_dotfiles")
        env = dict(self.env, HOME=str(self.target), XDG_CONFIG_HOME=str(self.target / ".config"),
                   XDG_DATA_HOME=str(self.target / ".local/share"), XDG_CACHE_HOME=str(self.target / ".cache"),
                   CUDA_HOME=str(self.target / "cuda"), LD_LIBRARY_PATH="/other/lib", PERL5LIB="/other/perl")
        result = subprocess.run(["fish", "-c", """
            source "$HOME/.config/fish/config.fish"
            test "$EDITOR" = nvim; and test "$VISUAL" = nvim; or exit 1
            for dir in .fzf/bin .local/bin perl5/bin cuda/bin riscv/riscv-gnu-toolchain
                contains -- "$HOME/$dir" $PATH; or exit 2
            end
            test "$LD_LIBRARY_PATH" = "$HOME/cuda/lib64:/other/lib"; or exit 3
            test "$PERL5LIB" = "$HOME/perl5/lib/perl5:/other/perl"; or exit 4
            test "$PATH[1]" = "$HOME/.local/bin"; or exit 5
        """], env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout + result.stderr, "")

    @unittest.skipUnless(shutil.which("fish"), "requires fish")
    def test_fish_reorders_inherited_paths_on_reload(self):
        for name in (".fzf/bin/fzf", "brew/bin/fzf", ".local/bin/nvim", "brew/bin/nvim"):
            tool = self.target / name
            tool.parent.mkdir(parents=True, exist_ok=True)
            tool.touch(mode=0o755)
        env = dict(self.env, HOME=str(self.target), HOMEBREW_PREFIX=str(self.target / "brew"),
                   FISH_CONFIG=str(REPO / ".config/fish/config.fish"))
        result = subprocess.run(["fish", "--no-config", "-c", """
            set -gx PATH "$HOME/.fzf/bin" "$HOMEBREW_PREFIX/bin" $PATH "$HOME/.local/bin"
            source "$FISH_CONFIG"
            source "$FISH_CONFIG"
            test (command -s nvim) = "$HOME/.local/bin/nvim"; or exit 1
            test (command -s fzf) = "$HOMEBREW_PREFIX/bin/fzf"; or exit 2
            test (count (string match -- "$HOME/.local/bin" $PATH)) -eq 1; or exit 3
        """], env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("fish"), "requires fish")
    def test_remote_copy_forwards_multiline_utf8_as_one_osc52_sequence(self):
        # Capture an artificial terminal's output without accessing the real clipboard.
        payload = ("first line\n第二行\n" * 10).encode()
        env = dict(self.env, HOME=str(self.target), SSH_CONNECTION="test",
                   COPY_FUNCTION=str(REPO / ".config/fish/functions/copy.fish"))
        (self.target / "input").write_bytes(payload)
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        result = subprocess.run(
            ["fish", "--no-config", "-c", 'source "$COPY_FUNCTION"; cat "$HOME/input" | copy'],
            env=env, stdin=slave, stdout=slave, stderr=subprocess.PIPE, timeout=5,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        os.set_blocking(master, False)
        self.assertEqual(os.read(master, 4096), b"\x1b]52;c;" + base64.b64encode(payload) + b"\x07")

    def test_login_shell_is_opt_in_and_skips_an_existing_fish_login(self):
        mocks = (
            'OS=Linux\ncommand() { [[ "$*" == "-v fish" ]]; echo /usr/bin/fish; }\n'
            'getent() { echo "name:x:1:1::/home/name:$current"; }\n'
            'chsh() { echo "$*"; }\n'
            'run_as_root() { echo "unexpected privilege request" >&2; return 1; }\n'
            'grep() { [[ "$*" == "-Fxq /usr/bin/fish /etc/shells" ]]; }\n'
        )
        result = self.run_bash(mocks + 'current=/bin/sh\nCHANGE_SHELL=0 change_shell_to_fish\n'
                               'current=/usr/bin/fish\nCHANGE_SHELL=1 change_shell_to_fish')
        self.assertEqual(result.stdout, "")
        result = self.run_bash(mocks + 'current=/bin/sh\nCHANGE_SHELL=1 change_shell_to_fish')
        self.assertEqual(result.stdout.strip(), "-s /usr/bin/fish " + subprocess.check_output(
            ["id", "-un"], text=True).strip())

    def run_cleanup(self, *args):
        return subprocess.run(
            ["bash", str(REPO / "cleanup.sh"), *args], text=True, capture_output=True, check=True,
            env=dict(self.env, HOME=str(self.target), DOTFILES_DIR=str(self.target / "Dotfiles with spaces"),
                     XDG_STATE_HOME=str(self.target / ".local/state")),
        )

    def test_cleanup_previews_then_archives_and_is_repeatable(self):
        checkout = self.checkout()
        rc = self.target / ".zshrc"
        rc.symlink_to(Path(checkout.name) / ".zshrc")
        omz = self.target / ".oh-my-zsh"
        subprocess.run(["git", "init", "-q", str(omz)], check=True)
        subprocess.run(["git", "-C", str(omz), "remote", "add", "origin",
                        "https://github.com/ohmyzsh/ohmyzsh.git"], check=True)
        (omz / "oh-my-zsh.sh").touch()
        (omz / "custom").mkdir()
        (omz / "custom/plugin").write_text("user customization")
        (self.target / ".fzf.zsh").write_text("# Setup fzf\n")
        (self.target / ".zcompdump-host-5.9").write_text("#files: 123\n")
        (self.target / ".zcompdump-host-5.9.zwc").touch()
        keep = (".zsh_history", ".zprofile", ".zshrc.bak", ".fzf/bin/fzf",
                ".config/fish/config.fish", ".zcompdump-not-a-cache")
        for name in keep:
            file = self.target / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("keep")
        preview = self.run_cleanup().stdout
        self.assertIn("Would archive", preview)
        self.assertTrue(rc.is_symlink())
        self.assertTrue(omz.exists())
        backups = self.target / ".local/state/dotfiles"
        self.assertFalse(backups.exists())
        self.run_cleanup("--apply")
        backup, = backups.iterdir()
        self.assertEqual(backup.stat().st_mode & 0o777, 0o700)
        self.assertFalse(rc.is_symlink())
        self.assertTrue((backup / ".zshrc").is_symlink())
        self.assertTrue((checkout / ".zshrc").exists())
        self.assertEqual((backup / ".oh-my-zsh/custom/plugin").read_text(), "user customization")
        for name in (".fzf.zsh", ".zcompdump-host-5.9", ".zcompdump-host-5.9.zwc"):
            self.assertTrue((backup / name).exists())
        for name in keep:
            self.assertEqual((self.target / name).read_text(), "keep")
        self.run_cleanup("--apply")
        self.assertEqual(list(backups.iterdir()), [backup])

    def test_cleanup_leaves_unmanaged_startup_files_and_symlinks_alone(self):
        self.checkout()
        rc = self.target / ".zshrc"
        rc.write_text("unrelated")
        (self.target / ".fzf.zsh").write_text("# Setup fzf\n")
        self.run_cleanup("--apply")
        self.assertEqual(rc.read_text(), "unrelated")
        rc.unlink()
        rc.symlink_to("another checkout/.zshrc")
        self.run_cleanup("--apply")
        self.assertTrue(rc.is_symlink())
        self.assertTrue((self.target / ".fzf.zsh").exists())

    def test_cleanup_handles_stale_stow_links_after_checkout_update(self):
        checkout = self.checkout()
        (checkout / ".zshrc").unlink()
        rc = self.target / ".zshrc"
        for target in (Path(checkout.name) / ".zshrc", checkout / ".zshrc"):
            with self.subTest(target=target):
                rc.symlink_to(target)
                self.assertIn("Would archive", self.run_cleanup().stdout)
                self.assertTrue(rc.is_symlink())
                self.run_cleanup("--apply")
                self.assertFalse(rc.is_symlink())
        rc.symlink_to(checkout / ".other")
        self.run_cleanup("--apply")
        self.assertTrue(rc.is_symlink())

    def test_cleanup_compares_copied_zshrc_with_git_after_deletion(self):
        checkout = self.checkout()
        def git(*args):
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                            "-c", "commit.gpgSign=false", "-C", str(checkout), *args], check=True)

        # The checkout fixture includes a placeholder in place of a Git config.
        (checkout / ".git/config").unlink()
        git("init", "-q")
        git("add", ".zshrc")
        git("commit", "-qm", "Add shell config")
        rc = self.target / ".zshrc"
        shutil.copy(checkout / ".zshrc", rc)
        original = rc.read_text()
        (checkout / ".zshrc").unlink()
        git("commit", "-qam", "Retire shell config")
        rc.write_text(original + " user changes")
        self.run_cleanup("--apply")
        self.assertEqual(rc.read_text(), original + " user changes")
        rc.write_text(original)
        self.run_cleanup("--apply")
        self.assertFalse(rc.exists())
        backup, = (self.target / ".local/state/dotfiles").iterdir()
        self.assertEqual((backup / ".zshrc").read_text(), original)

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
