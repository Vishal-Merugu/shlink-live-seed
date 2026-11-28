# shlink-live-seed

A starting state for a deployment exercise on [Shlink](https://github.com/shlinkio/shlink), pinned to
commit `80599b89ff9b4ae0f9d19e849e6b747a94dde99c`.

The folder `shlink-seed/` holds a setup script and the files it needs. Run on an empty Docker machine,
it builds Shlink from a checkout of that commit and leaves behind a short link service that is in daily
use: seeded links, tags, domains, API keys and click history, plus a small program that keeps creating
short links and following them.

## Requirements

* a Docker machine that is otherwise unused (no existing containers), arm64 or amd64, 3 GB is enough
* `docker` with the `docker compose` plugin, and `git`
* root access on that machine
* a checkout of github.com/shlinkio/shlink at the commit above, with no local changes, owned by a
  non-root user who can use docker

Getting the checkout, as that non-root user:

    git clone https://github.com/shlinkio/shlink.git
    cd shlink && git checkout 80599b89ff9b4ae0f9d19e849e6b747a94dde99c

## Setup

As root, from the `shlink-seed/` folder of this repository:

    REPO=/path/to/checkout sh setup.sh

It ends with `SETUP OK`. It refuses to run when the checkout is at another commit, has local changes, is
owned by root, or when the machine already has containers. It never writes into the checkout.

## What you get

* image `shlink-local:80599b8`, built from the checkout's own Dockerfile
* `/srv/shortlinks`, the deployment folder, owned by the owner of the checkout: compose project
  `shortlinks` (nginx on port 8080, Shlink, MariaDB 11.4), its settings, and an `ops/` folder with a
  runbook, a backup script and a restore drill
* a container named `visitors` that keeps using the service through port 8080

More detail is in `shlink-seed/README.md` and, after setup, in `/srv/shortlinks/ops/README.md`.

Shlink itself is not included here; it is MIT licensed and lives at github.com/shlinkio/shlink.
