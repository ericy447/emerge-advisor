# emerge-advisor

A minimalist, read-only diagnostic wrapper for Gentoo's `emerge`.

It runs `emerge` transparently and appends actionable fix suggestions when a command fails—without ever modifying `/etc/portage` automatically.

## Features
- **Zero dependencies**: Pure Python standard library (`Python >= 3.9`), 3 files total.
- **Read-only**: Never touches system files; only prints commands for you to review and run.
- **Transparent**: Passes `--help`, `--version`, and all arguments straight through to `emerge`.
- **Handles common failures**:
  - Unaccepted licenses (`package.license`)
  - Missing keywords (`package.accept_keywords`)
  - Required USE changes (`package.use`)
  - Masked packages (`package.unmask`)
  - Slot conflicts, circular dependencies, hard blocks, file collisions, and fetch restrictions

## Installation

```bash
git clone [https://github.com/ericy447/emerge-advisor.git](https://github.com/ericy447/emerge-advisor.git)
cd emerge-advisor
sudo ./install.sh
```
This installs emerge-advisor (and its short alias emadv) under /usr/local/bin.

To uninstall:
```bash
sudo ./install.sh uninstall
```
Usage

Run emadv anywhere you would run emerge:
```bash
sudo emadv -av app-emulation/virtualbox
sudo emadv -uDN @world
```
Optional: Use as a drop-in alias

Add this to your ~/.bashrc (or /root/.bashrc):
```bash
alias emerge='emadv'
```
