# Homebrew formula template for the Apple Silicon standalone CLI.
# Copy this file into a tap (for example darknodebros/homebrew-elesync) after
# each GitHub release. Fill in version and the SHA-256 of ele-macos from the
# release SHA256SUMS file. See RELEASING.md.
class Elesync < Formula
  desc "Local-first AI project workspace with shared MCP context"
  homepage "https://elesync.dev/"
  version "1.26.0"
  license "Apache-2.0"

  on_macos do
    on_arm do
      url "https://github.com/darknodebros/elesync/releases/download/v#{version}/ele-macos",
          using: :nounzip
      sha256 "0000000000000000000000000000000000000000000000000000000000000000"
    end
    on_intel do
      odie "The standalone EleSync macOS binary is Apple Silicon only. Install with: pipx install elesync"
    end
  end

  on_linux do
    url "https://github.com/darknodebros/elesync/releases/download/v#{version}/ele-linux",
        using: :nounzip
    sha256 "0000000000000000000000000000000000000000000000000000000000000000"
  end

  def install
    binary = OS.mac? ? "ele-macos" : "ele-linux"
    bin.install binary => "ele"
  end

  def caveats
    <<~EOS
      Start the local dashboard with:
        ele web
      Then open http://127.0.0.1:7477
      The vault stays on this computer. See https://github.com/darknodebros/elesync
    EOS
  end

  test do
    assert_match version.to_s, shell_output("#{bin}/ele --version")
  end
end
