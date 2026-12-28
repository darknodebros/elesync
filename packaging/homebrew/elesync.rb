# Homebrew formula template for the Apple Silicon standalone CLI.
# Copy this file into a tap (for example darknodebros/homebrew-elesync) after
# each GitHub release. Fill in version and the SHA-256 hashes for ele-macos
# and ele-linux from the published release SHA256SUMS file. See RELEASING.md.
class Elesync < Formula
  desc "Local-first AI project workspace with shared MCP context"
  homepage "https://elesync.dev/"
  version "1.26.1"
  license "Apache-2.0"

  on_macos do
    on_arm do
      url "https://github.com/darknodebros/elesync/releases/download/v#{version}/ele-macos",
          using: :nounzip
      # Digest of ele-macos from the published v1.26.1 SHA256SUMS file.
      sha256 "86b04d22a0dc1d3a01423f22e0c498c61e8ed600898b72d7ade04b8b13549612"
    end
    on_intel do
      odie "The standalone EleSync macOS binary is Apple Silicon only. Install with: pipx install elesync"
    end
  end

  on_linux do
    on_intel do
      url "https://github.com/darknodebros/elesync/releases/download/v#{version}/ele-linux",
          using: :nounzip
      # Digest of ele-linux from the published v1.26.1 SHA256SUMS file.
      sha256 "24f394669e1bd5fdcb3423b8247c47b36a4ed4a67b6a4e7b44c9ad90380f9628"
    end
    on_arm do
      odie "The standalone EleSync Linux binary is x86-64 only. Install with: pipx install elesync"
    end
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
