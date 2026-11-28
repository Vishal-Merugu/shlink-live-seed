# Seed: a Shlink instance in daily use

## Use

On an otherwise unused Docker machine (arm64 or amd64, 3 GB is enough), with the repository checkout of
github.com/shlinkio/shlink at commit 80599b89ff9b4ae0f9d19e849e6b747a94dde99c owned by a non-root user
who can use docker:

    REPO=/path/to/checkout sh setup.sh        # as root; ends with SETUP OK

setup.sh refuses to run when the checkout is at another commit, has local changes, is owned by root, or
when the machine already has containers. It never writes into the checkout.

## What it creates

* image `shlink-local:80599b8`, built from the checkout's own Dockerfile
* `/srv/shortlinks`, the deployment folder, owned by the owner of the checkout: compose project
  `shortlinks` (edge nginx on port 8080, shlink, MariaDB 11.4 with binary log), settings, `ops/` with
  the runbook, `backup.sh` and `restore-drill.sh`, and one full dump in `backups/`
* data: 242 short links on three domains, 29 tags, redirect rules, five API keys with different rights,
  23,900 historic clicks with places, 700 stray requests
* container `visitors` (host network, not part of the compose project): keeps creating short links and
  following them through port 8080 and writes down everything the service confirmed
* root only: `/var/lib/sl-baseline` (what the service looked like, keys, a recorded moment),
  `/var/lib/sl-visitors` (the ledger), `/opt/sl-visitors` (the program behind `visitors`)

The solver is the owner of the checkout and starts in the checkout. The request refers to
"this repository checkout" only; the deployment is found from what is running.
