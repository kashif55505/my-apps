# Bob Prime reel post — observed step by step (LD 2 / page Vaxony, 14-Dec-2026 01:18–01:23, total ~4 min)

| # | Bob status text | What happens in LDPlayer |
|---|---|---|
| 1 | Lauching emulator | LD 2 window opens, boot progress bar (~10 s) |
| 2 | Connecting device | Android home, ADB connect |
| 3 | Check internet | Bob's own app **BobIP II** starts; asks Superuser (root) -> "Remember forever"; toast "Superuser granted to Shell". Writes /sdcard/Download/bob_ip.txt (IP + location) — Bob reads IP/city (Houston, US) from it |
| 4 | Superuser forever / Check Facebook | Files app (Downloads) briefly shows bob_ip.txt, bob_clipper..., LD-2.png |
| 5 | Open Facebook | com.facebook.katana launched |
| 6 | Facebook home | waits until home feed is loaded |
| 7 | Check profile -> Scaning for Vaxony -> Switching to Vaxony | Profile switcher, page chosen; FB splash "Switching to Vaxony..." then toast "Switched to Vaxony". Bob moves LD window small to top-left corner |
| 8 | Check reel button -> Facebook home | back on home (as page) |
| 9 | Loading files | Bob pushes ONE video from D:\Content\Vaxony into LD folder **BOBVIDEO**; "Create reel" screen opens (Camera/Music/Templates/Drafts; Gallery) |
| 10 | Selecting folder | gallery dropdown "Gallery" -> "BOBVIDEO" (only that video), taps it |
| 11 | Check duplicate | editor screen (Audio/Edit/Effects/Text/Stickers/Next) — Bob checks file not posted before (duplicate guard) |
| 12 | Describe and hastags | "Reel Settings" screen; keyboard = **ADB Keyboard (ON)** (types unicode/emoji) |
| 13 | Entering post title | caption from .txt typed: title line + description ("Apple · Android 😭😭 / Lo siento es que no hay debate") |
| 14 | Share reel | taps "Share now" -> back to home, "Uploading reel... Keep Facebook open." |
| 15 | Checking reel post -> Facebook uploading | waits on home while upload bar runs (~35 s) |
| 16 | (done) | toast "Your reel is published. There was no detected risk of muting or blocking due to copyright issues." |
| 17 | Facebook home | new reel visible as "Your story"/reel |
| 18 | Load dashboard | opens Professional/Creator Dashboard (Vaxony, followers, Posts 1/7, Stories 1/14) — reads Reach/Followers/Engage for the report |
| 19 | Load monetize -> Check monetize tools | Monetize screen ("How do you want to earn?" Subscribers) — fills Monetize column |
| 20 | Close all apps | |
| 21 | Close emulator | LD quits |
| 22 | Auto Stop -> Auto Stop All | run finished (timer stopped ~4:30) |

Notes for our app:
- Needs root (Superuser) for BobIP / file ops; ADB Keyboard IME for caption typing.
- Video pushed to its own album folder (BOBVIDEO) so gallery shows only that file -> pick first item.
- After upload: wait for "Your reel is published" toast, then read dashboard + monetize, then close apps + LD.

## Second watch (14-Dec 23:55, LD 2 Vaxony, Bob v1.6.41) — exact differences vs our failed run
Bob status sequence: Load profile -> Open Facebook -> Check post caption -> Loading files -> Selecting folder ->
Check duplicate -> Select a video file -> Selecting a file -> Describe and hastags -> Entering post title -> Share reel ->
Facebook home -> Uploading reel -> "Finishing complete" -> Check notification -> Extract dashboard info -> Load monetize ->
Check monetize tools -> Close all apps -> Close emulator -> Auto Stop.
1. Create reel is opened from HOME -> "Reels" sub-tab (next to "Stories" under "What's on your mind") -> "Create reel" tile.
   (We used top "+"/Create -> Reel: that composer gave a GREY "Share now".)
2. Gallery dropdown list: Gallery, Videos, Photos, Facebook, BOBVIDEO -> picks BOBVIDEO, taps the only video.
3. Editor: bottom bar Audio/Edit/Effects/Text/Stickers + blue round arrow labelled "Next" (bottom-right) -> tapped.
4. Reel Settings opens with "Share now" ALREADY BLUE (before any typing).
5. Caption: the same text goes into the DESCRIPTION ("Describe your reel...") AND into the TITLE ("Add title") on top.
   Text = video file name without extension (e.g. "Chatty rice bowl before digging in").
6. After Share: home shows "Uploading reel... Keep Facebook open"; Bob opens the PAGE PROFILE (Vaxony, Reel creator,
   followers/posts) while uploading = verifies it is really on the page; then home toast
   "Your reel is published..." / "Your reel is uploaded! You can view it now or in the Reels tab on your profile."
7. Then Creator Dashboard (followers 13, Posts 1/10, Stories 1/14), Monetize page, close apps, close LD.
8. LD window size: Bob arranges LD small at top-left (~360x640 view) — Danish says this size is best; keep it.
