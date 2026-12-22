# HaRM on winget

`winget install ZomBeatz.ZomsHaRM` works once Microsoft has accepted HaRM's first version. That one is handed in by hand; after that, `.github/workflows/after-release.yml` opens the pull request for each release.

## Once: hand in the first version

1. After a release is published, run `python3 scripts/winget-manifest.py 0.3.8` with its version. It makes `dist/winget/ZomBeatz/ZomsHaRM/<version>/`.
2. In the ZomBeatz fork of [winget-pkgs](https://github.com/ZomBeatz/winget-pkgs), press **Sync fork**, open `manifests/z`, then **Add file > Upload files**.
3. Drag the `ZomBeatz` folder from `dist/winget/` onto the page. Choose **Create a new branch**, then **Propose changes** and **Create pull request**. The title is `New package: ZomBeatz.ZomsHaRM version 0.3.8`.
4. Microsoft's checks run by themselves, and a person approves it.

## Once: let releases do it from then on

1. On GitHub, open **Settings > Developer settings > Personal access tokens > Tokens (classic) > Generate new token (classic)**. Tick `public_repo` and `workflow`, and pick an expiry date. (The action doesn't take the newer fine-grained tokens. `workflow` lets it keep the fork up to date.)
2. In the Zoms-HaRM repository, open **Settings > Secrets and variables > Actions > New repository secret**. Name it `WINGET_TOKEN` and paste the token.

Without the secret, that step is skipped. If a release's winget step failed, run **After a release** again from the Actions tab with the release's tag.
