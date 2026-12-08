# Maveric Pulse

Plans WhatsApp channel posts, writes drafts with Claude or Gemini from your own library, and reminds you to publish. It can put a post into your channel's message box in WhatsApp Web, but it **never presses Send**: you check it and send it yourself.

**Risk to know about:** filling WhatsApp Web from an app is automation, which WhatsApp's rules do not allow. The account could be restricted or banned. **Copy text** and pasting by hand avoids that.

## First-time setup

1. **Settings**: check the channel name (exactly as WhatsApp shows it), add your channel link, choose Claude or Gemini, and paste that provider's API key.
   - Claude key: <https://platform.claude.com> (API use is billed separately from a claude.ai subscription).
   - Gemini key: <https://aistudio.google.com>. On the free tier Google may use and review what you send.
2. **Library**: add your material.
   - **Add images or videos...** imports many flyers, banners and videos at once.
   - **New offer, code or link** for offers, referral codes, links and **Business info** (your services and contact details, included in every AI draft).
   - Set **Valid till** on offers. Expired items are hidden from the AI, and posts using them cannot be scheduled or copied.

## Contacts and groups

1. **Contacts > Import contacts**: Excel, CSV, text or phone (.vcf) files. Only 10-digit Indian mobile numbers are accepted, and skipped rows are listed. Tick the box if these people have already agreed to join.
2. **Log in to WhatsApp** and scan the QR code once.
3. If WhatsApp cannot find numbers, select them, click **Save for phone (.vcf)** and import that file on your phone first.
4. Search or filter, select people and click **Add to group**.
   - **Split into numbered groups** fills Name 1, Name 2... with the number of people you set, and creates missing groups.
   - **Most in this run** limits one run. Do a **Trial run** first.
   - Only **Agreed** contacts are added, up to 30 a day. Run it again another day to continue.
5. **Put channel invite into this group**, check it and press **Send**.
6. **Invite one by one**: for sending the link personally, using WhatsApp's own `wa.me` chat link.
7. If someone asks you to stop, mark **Do not contact**.

**Open reports folder** shows `group_report.csv` (what happened to each number) and, after a failed run, `error.png`.

Group members can see each other's numbers. Adding people from an app is automation, which WhatsApp's rules do not allow, even when they agreed.

Contacts are saved in `Documents\Maveric Pulse\contacts.json` and are never sent to the AI. They are personal data: do not share or commit that folder.

## Use

1. Click **Fill next 7 days** (Mon, Tue, Thu, Fri, Sat).
2. Open a draft, click **Write with AI**, choose the library items and click **Write the draft**.
3. Read it. Check every price, date, code and link against the original, edit, then **Schedule reminder**.
4. Keep the app open (minimised is fine). A pop-up appears when a post is due.
5. Click **Put into WhatsApp**. A Chrome or Edge window opens on your channel with the text and image filled in. The first time, scan the QR code with your phone.
6. Check it there and press **Send**.
7. Back in the app, click **Mark as posted**.

If the app cannot find the channel, open it yourself in that window and click **Put into WhatsApp** again. The text is also copied, so Ctrl+V always works.

Tick **Contains a referral link** on any post with a referral link, so the disclosure line is added. AI drafts made from a referral item are ticked for you.

## Community and repeating posts

- **Community:** add its name in Settings, then choose **Post to**: Channel, Community, or both. With both, there is one button for each, and you press Send each time. The community and channel need different names.
- **Repeat:** every day, week or month. When you click **Mark as posted**, the next copy is scheduled. If its offer will have expired or it still has blanks, it is saved as a draft and the app says why. Deleting the waiting copy stops the series.

Nothing is ever sent automatically.

## What is sent to the AI

Only the library items you choose (plus Business info), up to 4 of their images, and your instruction. Videos are not sent, so describe them in **Details**. Never put contact lists or other personal data in the library.

## Where things are saved

Everything is in `Documents\Maveric Pulse`: `posts.json`, `library.json`, the `library` folder (copies of your media) and `keys.dat` (API keys, encrypted for your Windows account). Back up that folder.

The WhatsApp Web login is kept separately in `%LOCALAPPDATA%\MavericPulse\browser`. To remove it, log out the linked device on your phone.

## Updates

The app checks this repository's latest GitHub release when it opens and every 4 hours, and offers **Update now** when there is a newer version (also under **Settings > Check for updates**). It installs only if the release's `stable.json` is signed with the publisher's key and the installer matches its checksum.

To publish an update: raise `VERSION` in `version.py`, commit and push, run `.\build_installer.ps1`, then `python release.py "What changed"`.

The signing key is `%USERPROFILE%\.maveric_pulse\update_private.pem`. Back it up somewhere private. If it is lost, installed copies cannot be updated and must be reinstalled; if someone else gets it **and** access to the GitHub account, they could push software to your users.

## Run or build

```
pip install -r requirements.txt
python app.py      (Windows 11 with Chrome or Edge)
build_exe.bat      (needs: pip install pyinstaller)
.uild_installer.ps1   (also needs Inno Setup 6)
```
