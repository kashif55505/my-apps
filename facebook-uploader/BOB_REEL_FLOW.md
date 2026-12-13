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
