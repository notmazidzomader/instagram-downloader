<p align="center">
  <img src="docs/banner.png" alt="Contact Sheet. Save Instagram profiles, posts, reels, stories and your saved posts to your PC." width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0B5563?style=flat-square" alt="Windows 10 and 11">
  <img src="https://img.shields.io/badge/install-not%20needed-0B5563?style=flat-square" alt="No installation needed">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11 or newer">
  <img src="https://img.shields.io/badge/Qt%20for%20Python-6.12-41CD52?style=flat-square&logo=qt&logoColor=white" alt="Qt for Python 6.12">
  <a href="https://codeberg.org/mikf/gallery-dl"><img src="https://img.shields.io/badge/engine-gallery--dl-F0AC00?style=flat-square" alt="Powered by gallery-dl"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--2.0-8E2F1B?style=flat-square" alt="GPL-2.0 licence"></a>
</p>

<!--
  Live badges. Once the repository is public, replace OWNER/REPO with yours
  and move these two lines into the block above:

  <a href="../../releases/latest"><img src="https://img.shields.io/github/v/release/OWNER/REPO?style=flat-square&color=0B5563" alt="Latest release"></a>
  <img src="https://img.shields.io/github/downloads/OWNER/REPO/total?style=flat-square&color=0B5563" alt="Downloads">
-->

<p align="center">
  A small Windows app that keeps your own copy of what's on Instagram:<br>
  a whole profile, a single post, or everything you've saved.
</p>

<p align="center">
  <a href="../../releases/latest"><img src="docs/download.png" alt="Download for Windows" width="300"></a>
</p>

<p align="center">
  <a href="#get-started">Get started</a> &nbsp;&nbsp;
  <a href="#what-you-can-paste">What you can paste</a> &nbsp;&nbsp;
  <a href="#questions">Questions</a> &nbsp;&nbsp;
  <a href="#run-it-from-source">Run from source</a>
</p>

![Typing a username and watching the whole profile arrive as a grid of thumbnails](docs/demo-profile.gif)

<sub>All recordings show the real app with made-up accounts and generated artwork. They're sped up: the app normally waits 6 to 12 seconds between requests.</sub>

## What it does

- **Whole profiles.** Posts, reels, stories, highlights, profile picture and bio, plus reposts and tagged posts if you want them.
- **Single posts.** Paste a link and get every photo and video in it.
- **Your saved posts and reposts.** One button each. Saved collections work too.
- **Full quality.** Photos in the largest size on offer, and high-resolution video with its sound.
- **Stop and continue.** Close the app halfway through and pick up later without downloading anything twice.
- **Tidy files.** Sorted into folders, dated by the day they were posted, with captions saved as text.
- **Your password stays yours.** You log in on Instagram's own page. The app only keeps the sign-in cookie, encrypted on your PC.
- **Updates its own engine.** When Instagram changes something, one click fetches the fix. No new `.exe` needed.

## Get started

1. **Download** `ContactSheet.exe` from the [latest release](../../releases/latest) and double-click it. There's nothing to install.
2. If Windows shows a blue **"Windows protected your PC"** notice, choose **More info**, then **Run anyway**. It appears because the file isn't signed.
3. Choose **Sign in** and log in to Instagram. Full profiles and stories usually need this. Some single posts may work without it.
4. **Paste a link or type a username**, choose what to save, and press **Download**.

Your files land in `Pictures\Instagram`, unless you pick another folder.

> [!TIP]
> Try a single post first, then a small profile. That way you'll know everything works before you start on a big one.

## What you can paste

| You paste | You get |
|---|---|
| `@name` or a profile link | The whole profile |
| A post or reel link | That post, with every photo and video in it |
| A story or highlight link | That story or highlight |
| A link to someone's reposts tab | Everything they've reposted |
| A link to one of your saved collections | That collection |

Paste several at once if you like. They run one after another.

### One post

![Pasting a post link and getting its three files](docs/demo-post.gif)

### Everything you've saved

![Pressing My saved posts, then Download](docs/demo-saved.gif)

### Stop now, continue later

![Stopping a profile halfway, then pressing Continue](docs/demo-continue.gif)

### Light or dark, to match Windows

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshot-dark.png">
  <img src="docs/screenshot-light.png" alt="The main window while it downloads a profile">
</picture>

## Where your files go

```
Pictures\Instagram\
└── name\
    ├── Posts\             2026-12-20_SHORTCODE_01.jpg, and a .txt with the caption
    ├── Reels\
    ├── Stories\
    ├── Highlights\Title\
    ├── Reposts\           author_2026-12-20_SHORTCODE.jpg
    ├── Saved\             the same, with a folder for each collection
    ├── Tagged\
    └── Profile picture\   the picture, and Bio.txt
```

Each file's modified date is the day it was posted. `Reposts` and `Saved` hold other people's posts, so their file names start with the author's name.

## How long it takes

The app waits 6 to 12 seconds between requests to Instagram. One request covers 12 posts, so **1,000 posts means about 13 minutes of waiting**, plus the time to download the files. Reels that aren't on the main grid, most reposts and most tagged posts need one request each.

> [!IMPORTANT]
> Please leave this pace alone. Going faster is what gets accounts blocked.

To refresh a profile you already have, set **How far back** to **Only what's new**. It stops as soon as it reaches posts you already have.

## Questions

<details>
<summary><b>Is my Instagram password safe?</b></summary>
<br>

You type it into Instagram's own page, in a small browser window inside the app. The app doesn't read or store it. What it keeps is the cookie that says you're signed in, encrypted for your Windows account. **Account**, then **Sign out** deletes it from your PC.

</details>

<details>
<summary><b>It stopped working. What now?</b></summary>
<br>

Instagram changes often, so press **Update engine** first. If that doesn't help, press **Show log** and [open an issue](../../issues) with what it says.

</details>

<details>
<summary><b>Instagram says I'm doing too much, or wants to confirm it's me</b></summary>
<br>

Stop for a few hours. If Instagram asks for a check, complete it in your normal browser. Then press **Continue** in the app. Everything saved so far stays saved.

</details>

<details>
<summary><b>Can it download private profiles?</b></summary>
<br>

Only those you can already see: the account you sign in with has to follow them.

</details>

<details>
<summary><b>The sign-in page gives me trouble</b></summary>
<br>

Sign in to instagram.com in Firefox, then choose **Sign in** and **Use my Firefox sign-in**. A `cookies.txt` file exported from another browser works too.

</details>

<details>
<summary><b>Does it work on Mac or Linux?</b></summary>
<br>

The `.exe` is for Windows only. The source also runs on Linux. Mac is untested.

</details>

<details>
<summary><b>How do I remove it?</b></summary>
<br>

Delete `ContactSheet.exe` and the folder `%LOCALAPPDATA%\ContactSheet`. Your downloads stay where they are.

</details>

## Run it from source

You need 64-bit Python 3.11 or newer. In a terminal in this folder:

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

**To build the `.exe` yourself**, carry on in the same terminal:

```
pip install pyinstaller
pyinstaller ContactSheet.spec
```

The result is `dist\ContactSheet.exe`. Use Python from [python.org](https://www.python.org/downloads/) rather than Anaconda, which adds a lot of unneeded files.

<details>
<summary><b>How the code is organised</b></summary>
<br>

| File | What it does |
|---|---|
| `app.py` | Starts the window, or the background worker with `--worker` |
| `contactsheet/window.py` | The main window |
| `contactsheet/sheet.py` | The thumbnail grid |
| `contactsheet/jobs.py` | The queue, and reading the worker's progress |
| `contactsheet/worker.py` | Downloads through gallery-dl, in its own process |
| `contactsheet/engine.py` | Finds and updates gallery-dl and yt-dlp |
| `contactsheet/signin.py` | The sign-in browser |
| `contactsheet/session.py` | Encrypts and stores the sign-in cookie |
| `contactsheet/targets.py` | Understands links and usernames |

</details>

## Please use it kindly

- What people post belongs to them. Ask before you republish it.
- Instagram's terms don't allow automated downloading, and heavy use can get an account limited for a while.
- This project isn't connected to Instagram or Meta.

## Licence and thanks

[GPL-2.0](LICENSE), the same as [gallery-dl](https://codeberg.org/mikf/gallery-dl), which does the downloading. The `.exe` also contains [yt-dlp](https://github.com/yt-dlp/yt-dlp), [Qt for Python](https://pyside.org), [FFmpeg](https://ffmpeg.org) and the [Schibsted Grotesk](https://github.com/schibsted/schibsted-grotesk) typeface, each under its own licence.
