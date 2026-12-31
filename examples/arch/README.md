# Install LintLang on Arch Linux

This source recipe builds LintLang 1.0.1 from the SHA-256-pinned PyPI source
archive and installs it as a pacman package. Use the recipe in this repository.
The AUR and official Arch package indexes returned zero `lintlang` matches when
checked on December 14, 2026.

## Install and run the first scan

On an up-to-date Arch system with `base-devel` and Git installed, build as a
regular user. `makepkg` verifies the source checksum before building and uses
pacman to install the package. Review the [recipe](PKGBUILD) before running it.

```sh
git clone https://github.com/hermes-labs-ai/lintlang.git
cd lintlang/examples/arch
makepkg --verifysource
makepkg --syncdeps --install
pacman -Qo /usr/bin/lintlang
lintlang --version
lintlang scan --fail-on fail -- ../../samples/clean_config.yaml
```

Expect pacman to report `lintlang` as the owner of `/usr/bin/lintlang` and the
sample scan to pass. If another installation precedes the Arch package on your
`PATH`, use `/usr/bin/lintlang` to run the pacman-managed executable directly.

## Check subsequent edits

From your own project root, rerun the gate after changing agent instructions.

```sh
lintlang scan --discover . --fail-on fail
```

The gate exits 1 on high or critical findings. Fix the flagged instructions and
rerun the same command. The scan runs locally without model calls.

## Rebuild after updates

From `lintlang/examples/arch`, pull recipe updates and rebuild to replace the
installed package. This also rebuilds against the current system Python after a
Python minor-version upgrade.

```sh
git pull --ff-only
makepkg --verifysource
makepkg --force --cleanbuild --syncdeps --install
```

If `makepkg` reports a `python-yaml` dependency mismatch, inspect the installed
version with `pacman -Q python-yaml` and check the bounds in the recipe. LintLang
1.0.1 requires PyYAML 6.0.3, 6.0.4 or 6.0.5. If the installed LintLang package
blocks a full `pacman -Syu` upgrade, remove it with `sudo pacman -R lintlang`
and finish the system upgrade. While the system package falls outside the
required range, use uv to run the pinned release in an isolated environment
from your project root.

```sh
sudo pacman -S --needed uv
uvx --from lintlang==1.0.1 lintlang scan --discover . --fail-on fail
```

See the [Arch Python packaging guidelines](https://wiki.archlinux.org/title/Python_package_guidelines)
and the [LintLang source release on PyPI](https://pypi.org/project/lintlang/1.0.1/).
