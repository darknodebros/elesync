# Homebrew formula template for the Apple Silicon standalone CLI.
# Copy this file into a tap (for example darknodebros/homebrew-elesync) after
# each GitHub release. Fill in version and the SHA-256 hashes for ele-macos
# and ele-linux from the published release SHA256SUMS file. See RELEASING.md.
class Elesync < Formula
  desc "Local-first AI project workspace with shared MCP context"
  homepage "https://elesync.dev/"
  version "1.27.0"
  license "Apache-2.0"

  on_macos do
    on_arm do
      url "https://github.com/darknodebros/elesync/releases/download/v#{version}/ele-macos",
          using: :nounzip
      # Digest of ele-macos from the published v1.27.0 SHA256SUMS file.
      sha256 "bd191bf1e8a31f4cf93978ce6ec1ab231ee97db209a95b135409a4bb3e05bead"
    end
    on_intel do
      odie "The standalone EleSync macOS binary is Apple Silicon only. Install with: pipx install elesync"
    end
  end

  on_linux do
    on_intel do
      url "https://github.com/darknodebros/elesync/releases/download/v#{version}/ele-linux",
          using: :nounzip
      # Digest of ele-linux from the published v1.27.0 SHA256SUMS file.
      sha256 "5c63984a392a4a48fdc6ae1379a164b81f6e3787eda12cca2f3af207ec5acfdd"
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
