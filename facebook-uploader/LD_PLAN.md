# LDPlayer mode for Facebook Uploader — Bob Prime feature map (explored 2026-12-13)

Bob Prime v1.6.40 Pro at `C:\Bob Prime Pro` (PyQt, runs as admin). LDPlayer9 at `C:/leidian/LDPlayer9`.
Data: `C:\Bob Prime Pro\Bob System\` → `bob.config` (ACTIVE per LD, REELS_SCHEDULE, device_groups),
`.data/accounts/acc_N.config` (per LD: uid, mail, pass, 2fa, name, ip_location, primary_location,
creation_date, birthday, sex, followers, ld_name, cookies, device json), `.data/pages/page_N.config`
(per LD: reels{page name: settings}), `.data/bob.db` (sqlite: ACC_ACTIVE 276 rows, PAGE_POST 94 rows with
post_reel_folder e.g. D:/Content/<page>, post_time [[h,m]], post_flags), `backup/` (account_login_session/<uid>.tar,
account_login_devices/<uid>.tar, device, email_inbox, page_login_session, profile_pic), `app.config` (OP settings).
Groups: USA 0-69, Philippines 70-149, USA new 150-200, UAE 200-230, Nepal 231-252, USA 253-269. 271 LDs.

## Main window
- Left: Play / Stop, timer, Running Devices list (No, Emulator, ID, Activity). Bottom: grid, Emails, API, Emu Group, Logs, ?.
- Top right: Account Manager (green), Page Manager (red flag), Find LDPlayer, Save.

### Devices tab
LDPlayer Location, System Location, Load Devices, App (pick Facebook / Instagram APK).
Number of running (8), Wait after Boot (20), Between Start (20), CPU Accel, NVIDIA GPU.
Table: ID, Emulator, Mac, Bridging, Model, Manufacturer, Android ID, IMEI, GPS…
Row menu: Open; Device Info ▸ View/Backup/Restore/Delete; Settings ▸ Network bridging; Manage LDPlayer ▸
Add new / Add batch / Delete / Install-Update APK/XAPK; Restart; Close.
Emulator Setting: Check IP, GPS/Timezone, Block IP; Auto advanced config (Display 540x960 DPI240, CPU 3, RAM 3072M);
Arrange LDplayer (6 per row, auto fit, screen); Run at Startup after N s; Auto Stop at time (+Shutdown);
Clear cache every N runs (200); Clear FB user data if > 900 MB; Clear Disk if > N GB; Close all emulators when stop.

### Active tab
Check Notification (n), Scroll New Feed (a–b min), Check Stories, Scroll Videos, Scroll Reels, Confirm Friends (n),
Add Friends (n), Reaction on Post (n), Check message (+Reply spintax), Create Post Check-In (+Photo folder),
Create Story (folder), Comments on Post (text), Share post to groups (+Profile links), Number of Active Loop,
View Posts Settings, Active Between (time–time), Shutdown PC when finish, Install APK, Check Primary Location,
Facebook App number, Auto Switch Profile. Right list: Enable Active, Select All, LD checkboxes, range from–to.
LD menu: Open, Select/Unselect, Group select ▸, Action run ▸ Pull account/page name, Device Info, Manage LDPlayer ▸, Restart, Close.

### Auto Post tab
Enable Schedule Post, Enable Post When Run (+Shutdown PC). LD list (checkbox). Add/Delete/Edit page, Page List per LD.
Page Setup: Enable Post, Page Name, App. Sub-tabs Reel / Photo / Story / Video / Status:
caption (from file / spintax), Audio, AI label, Hashtags (from file only), Folder + count, posts per run, Wait s,
Random, Delete after post, Collaborators (+n), Groups share n. Story: links, audio. Status: AI prompt.
Comment on post (Reel/Photo/Video). Schedule rows: type icons (reel/photo/story/video/text) + Time; Add Time;
weekdays Everyday/Mon..Sun; Dashboard check; Post Table.
Post Table Viewer: No, Time, LD, Page, App, Status, Reels x|y + folder, Photo, Story, Video, Status, Mon..Sun, Group;
filters (sort, show all, groups), Export. Row menu: Select/Unselect, Multiple select, Add to group, Bulk Edit ▸
(Auto Post, Add Audio/Music, Post Random File), Open Folder ▸ (Reel/Photo/Story/Video), Select folder ▸,
Paste folder paths ▸, Paste files to ▸, Schedule options, Run post ▸ (Run now / Run schedule today), Open LDPlayer.
Totals: Total 94, Issues 21, Enabled 24.

### Manage tab
Emulator Manager: active batch, Add new emulator (n, copy from), Backup to, Restore from, Remove, Shutdown when finish.
Facebook Manager: Auto pull account/page name (+clear), FB Login (file), Account/Page name, Create Pages, Shutdown.

## Account Manager (271 IDs, Checkpoint 18)
Basic: No, LD, App, Name, UID, Email, Email2, Pass, 2FA, Primary Location, Creation Date, IP Location, Status,
Last Update, Group. Detail adds VPN, PF, Ctry, Fri, DoB, Sex, Posts, Cookies, Token. Filters: groups, sort by LD, search.
Buttons: + / delete, Profiles (opens backup/account_login_session), Devices (backup/account_login_devices).
Row menu: Open LDPlayer, Select/Unselect, Select to ▸ Set info table, Multiple select ▸ (Checkpoints, Suspended,
Locked, Live, Die, By group), Multiple unselect, Open in Browser, Account info ▸ (Edit, Delete, Add to group,
Export UID, Export Full, Remove login session files), Copy info ▸ (UID, Password, 2FA, Email, Profile pictures,
Full info), VPN Connection ▸ (Set OpenVPN, Set Proxy, Nothing, No VPN, VPN Manager), More settings ▸
(Add to Auto Post, View Posts), Manage LDPlayer ▸ (Create, Delete), Action run ▸ (Check live, Login, Backup login
session, Remove contacts, Account recovery, Enable 2FA, Share post, View Posts, Active, Create Instagram,
Professional mode on/off, Friends ▸ Add by UID/Link, Groups ▸ Join by ID/Link / by keywords, Pages ▸ Create /
Follow-Unfollow, Log out devices), Close LDPlayer.
Set Info tab: Sex, Profile Picture, Cover Photo, New Name, New Email, Workplace, College, City; menu: Clear Info,
Paste clipboard ▸ (Name, Email, Workplace, College, City), Select File ▸ (Profile pic, Cover), Auto Generate ▸, Run set info.

## Page Manager (94 pages, Issues 21, Monetize 19)
Basic: No, LD, Page Name, ID, App, Followers, Monetization, Reach, Status, Last Update, Group. Detail adds Posts, $$$, PF,
Ctry, Cookies, profile pic. Set Info: Profile Picture, Cover, Bio, Email, Address (City).
Row menu: Open LDPlayer, Select/Unselect, Select to, Multiple select ▸ By group, Add to group, Export ▸ (Selected, Full),
Copy info, View Page, Remove ▸ (Page from list, Page UID, Monetize status, Status), Run Page ▸ (Check Dashboard,
Delete All Posts, Share post, Join Group by ID/Link, Join by Keywords, Reviews, Page settings ▸ Audience age
restrictions, Blocklist filter (hide comment)), Close LDPlayer.

## Other windows
Emails (Email Manager: email/password list, get code), API (captcha, SMS, AI keys; auto: suspended selfie, login),
Emu Group (devices list / groups / members, Active list, Schedule list), Logs (same layout as our Logs page).

## Will NOT build
captcha/SMS solving APIs, suspended selfie appeals, View Posts (mass react/comment on links), auto DMs to strangers,
Account recovery automation.

## Build order (Danish wants it inside Facebook Uploader)
1. LD control + settings (Devices tab equivalent), groups.
2. Import from Bob (accounts, pages, schedule, groups) — read files on the PC.
3. Auto Post (Reel first, then photo/video/story) with schedule, Post Table, report log.
4. Active on LD.
5. Account/Page manager tables for LD IDs, LD backup/restore.

## Danish ke daily upload pages (Bob log 13-Dec-2026, 3 reels each)
Jab Danish kahe "daily wale pages select karo" to sirf ye 24 select karne hain:
LD4 Wave Rage, LD4 ClayPop, LD5 Mixorapops, LD9 Lucía Cortés, LD10 Jezalitan,
LD11 Clay Creations, LD12 Mateo Diego, LD13 Ena Vukic, LD15 Riley Eloise,
LD15 Crafty Pops, LD15 MemeToons, LD16 Blaze Leo, LD17 Claycraft,
LD18 BrainRot World, LD20 Teo-Salazar, LD22 Lia Navarro, LD28 Arisabellini,
LD31 Fiolunita, LD32 Giulia Bella, LD35 Rosi valen, LD37 Kiara Montiel,
LD39 Lucasia, LD42 Ema Jovanovic, LD47 Ecazaedelam
Testing: Danish khud aik page batayega, sirf us par post (pehle poochna).

## Bob daily setup snapshot (14-Dec-2026 01:05) — restore after tests
Ticked IDs (28): 4 5 9 10 11 12 13 15 16 17 18 20 21 22 28 31 32 34 35 37 39 42 43 44 45 46 47 82
Enabled pages: 4 Olivia Ava, Wave Rage, ClayPop | 5 Mixorapops | 9 Lucía Cortés | 10 Jezalitan |
11 Clay Creations | 12 Mateo Diego | 13 Ena Vukic | 15 Crafty Pops, MemeToons, Riley Eloise | 16 Blaze Leo |
17 Claycraft | 18 BrainRot World | 20 Teo-Salazar | 22 Lia Navarro | 28 Arisabellini | 31 Fiolunita |
32 Giulia Bella | 35 Rosi valen | 37 Kiara Montiel | 39 Lucasia | 42 Ema Jovanovic | 47 Ecazaedelam |
82 Epic Moments Zone, Hollow Pine. (21,34,43,44,45,46 ticked but no page enabled.)
Backup copy on PC: Downloads\Bob_backup_2026-12-14 (bob.config + bob_daily_snapshot.json)

## Next update notes (Danish, 14-Dec 19:31)
- Delete All Posts dialog: add an "ALL posts" choice (delete every post on the page, not only N latest).
- Still to add from Bob Pages menu: Share post, Join by Keywords, Reviews, Page settings.
- Post-reel: open Dashboard + Monetize like Bob and fill Reach/Followers/Monetize in report.
- LDPlayer runs must also show in the left-side Logs page (each LD run = its own batch in the dropdown, one line per page: LD no, page, IP, Reel Post, OK/Error, Posted x|y, Files) — today they only show in the LDPlayer Report tab.
- LDPlayer Report tab = same as Logs page: checkbox, No., Timestamp, LD, Account/Page, IP Location, Activity, Status,
  Error, Posted, Files, Monetize, Reach, Followers, Engage, Page Status (+ everything else Logs has: search, run
  dropdown, delete, logs folder). Every ▶ run (Active run, page upload run, Run Page task) = its own separate log in the dropdown;
  latest run selected by default.
- Report rows: monetized pages = GREEN row like Logs page. Report table must fill the whole page (wide columns, like Logs).
- Page Manager + Auto Post tables: open up to full right side, wider columns (no squeezed small columns).
- Active tab: make it a bit bigger.
- Devices tab: LD/ID table must use full width (right side was empty) with ID details like Bob Account Manager:
  No, LD, Name, UID, Email, Password, 2FA, Primary Location, Creation Date, IP Location, Status, Last Update, Group,
  + detail: PF (profile pic yes/no), Country, Fri (friends count), DOB, Gender. Skip: App, Posts, Cookies, Token.
- Green "Accounts" button currently only jumps to Devices tab -> build a real Account Manager tab (like Bob green window /
  like our Page Manager): all LD IDs with the detail columns above, group filter, search, totals (Checkpoint count),
  right-click menu (Open/Close LD, select, groups, export, copy, remove, etc.).
- FIX Page Manager right-click: if the right-clicked row is NOT ticked, act only on it (+ highlighted rows), not on
  other ticked rows. Today _ldp_pm_sel = checked ∪ selected ∪ {row} -> could run on extra ticked pages.
- Rule (Danish): anything NOT selected must never be included in an action. Right-click acts only on the clicked row
  (or on the rows the user selected together with it) — applies to ALL LD tables (Devices, Auto Post, Page Manager, Accounts).
- Devices > Emulator Setting panel: a bit bigger (not too much), move slightly left; checkboxes bigger with a clear
  WHITE tick on a visible box so on/off is obvious (same for all LD checkboxes).
- Account Manager (green Accounts button) must show EVERYTHING Bob keeps per ID (.data/accounts/acc_N.config, key com.facebook.katana):
  no, id (LD), ld_name, name, uid, mail, mail2, pass, 2fa, primary_email, primary_location, creation_date, ip_location,
  status, update (last update), group, location_prediction (= Ctry), profile_pic_url (= PF: show picture/✔),
  followers (= Fri column in Bob), birthday (DOB), sex (Gender), audience_mode, device (manufacturer/model).
  Hide cookies / tokens / session keys / fingerprint. Import must copy all of these.

## TEST 14-Dec 23:47 (v2.029) — FAILED, fix before any more real runs
- LD1 Millie Diaries: video picked from DKVIDEO, editor opened, our code did NOT find "Next" (it is an icon/desc button,
  fallback tap missed) -> stuck -> next file force-stopped FB -> "Could not switch to page" (Switch profile not found). 0|3.
- LD2 Emma Ava: caption typed, but "Share now" stays GREY/disabled (also when tapped by hand) -> stuck on Reel Settings.
  Bob typed "post title" + description; check what enables Share (title? keyboard focus? video processing?).
- Rules for fix: on any stuck step STOP that page (no force-stop + retry next file), report clear error; never loop files.
- Need uiautomator XML dumps of: editor screen (Next button), Reel Settings (Share now enabled vs disabled), profile switcher.
Live log of that run:
  LD1: IP ok -> "scanning for Millie Diaries" -> "switching to Millie Diaries" -> video 1: "Create reel screen not found"
       -> video 2: FB force-stopped/reopened -> switcher: Switch now/Switch to/Switch Profile/Switch profile not found
       -> "Could not switch" -> reel 0/3 -> LD closed.
  LD2: "already on page: Vaxony" (WEAK check — may be wrong, must verify real active profile) -> tapped Next ->
       tapped Share now (button disabled) -> stuck in "Facebook uploading" wait.
- BUG: pressing ■ Stop in our LDPlayer page does NOT close the running LDPlayer (LD 2 stayed open). Stop must quit every LD that this run opened (and force-stop FB).

## AdsPower (Danish 15-Dec 00:05)
- Danish installing AdsPower on his PC. Study all its options (profiles, fingerprint, proxy, groups, RPA, API) and
  COMPARE with our Facebook Uploader browser (per-ID Chromium profile + fingerprint + WireGuard tunnel) -> tell which is better.
- Goal: build the same kind of tool for YOUTUBE work (AdsPower-like profile manager), reuse our browser engine.

## Danish 15-Dec 04:05 — LDPlayer Active tab must match browser "ACTIVITIES" panel
Add to LD Active (same as browser mode): Check message (+Reply text box), Comments on Post (+comment text),
ID info (Detect name/DOB/gender/location, Check primary location, Turn ON Professional mode),
Posts & story (Check-in post + Photo folder, Photo post + folder, Create story N + folder),
Groups (Join groups N + list, Active in groups N + like/comment ticks, Post in groups), Number of running.
Keep existing: notifications, feed, stories, videos, reels, confirm/add friends, reactions, delay, loops.

## 15-Dec early morning — Active test (LD 0-5) — notes
- Active kaam ab har LD par random order me (mix). Pauses me halka scroll (khara nahi rehta).
- Photo/check-in post: caption AI se (photo dekh kar), photo ka file naam nahi. Flow: Select photos -> gallery 'Select photo' -> composer -> caption -> 'Location. 3 of 6' (IP city pehle) -> Next -> Post settings -> SHARE.
- Active sirf personal profile par: page par switch ho to 'Open profile switcher' se personal par wapas (LD1 Millie, LD2 Vaxony, LD4 ClayPop, LD5 Mixorapops pages par the).
- Logs/Report: har LD ki Active line me sab kaam (Posted column) + galtiyan (Error column).
- Same IP warning: LD4 = LD0 (142.111.152.57) us run me. IP har launch par badalta hai (rotating proxy).
- Messenger app LDs par install nahi -> 'Check message' skip hota hai. Install karna ho to Danish se poochna.
- Join groups: group list khali hai -> 'no group list given'.
- Primary location: Bob wali value use hoti hai (FB app me Accounts Center URL se nahi khulta).
- Info scrape ne naam bigaad diye the (utf-8 bug) — theek kiye: 0 Nav Navyred, 1 Olivia Linda, 2 Emma Ava, 3 Patricia Miaba, 4 Olivia Ava, 5 Amanda Susan. Ab info naam overwrite nahi karta.
- Auto-update ab LD run ke beech restart nahi karta. Devices ticks restart ke baad yaad rehte hain.
- NAHI banaya: 'sirf larkon ko friend request' (gender-targeted adds). Confirm sab ki hoti hai.
# Bob Active watch 15-Dec 10:19 — IDs 6-10, settings: notif3, feed2-3, stories1-1, videos2-4, reels1-3, confirm20, add2, react2, msg2+reply {Hi|Hey|Holla}{emoji}, checkin1 photo Downloads/philippines, story OFF, comment1 'good, I agree with you', primary loc ON, Auto Switch Profile ON, loop1
10:19 Run. 3 LD ek saath (6,7,8), BobIP check pehle (BobIP II app), phir FB.
10:20 Start par: Menu (≡) -> Settings & privacy -> (primary location / meta account) ; "sleep mode" popup aaya -> OK dabaya.
10:20 LD7: Friends tab (bottom nav) -> Requests 'Confirm' screen. LD8: Home feed tez scroll, post khol kar comments dekhe.
10:20 LD6: Menu -> Marketplace khola (Age confirmation screen) -> back -> Menu (Friends, Creator Dashboard, Meta AI, Marketplace, Groups, See more, Settings) -> Reels tab (bottom nav) reel dekh raha.
10:20 LD7: story tray me kisi ki story kholi (Yousaf Bouzyan) -> next story tap.
Har 3-5 sec screen badalti hai — kabhi khara nahi. Bottom nav tabs use karta hai (Home, Reels, Friends, Marketplace/Dashboard, Notifications, Profile).
10:21 LD6: Reels tab — har reel 3-8 sec, swipe up. LD8: feed scroll, 'People you may know' card dikha. LD7: story viewer se 'create a story with music' gallery khul gaya (shayad galat swipe) — phir wapas.
Danish: sirf marketplace nahi — Bob jo bhi screen kholta hai (menu items, marketplace, groups, reels, friends, notifications, profile, settings) wo sab hamare Active me bhi random explore ho.
10:21 LD6 Reels: ek reel par 15-20 sec bhi rukta hai (flower reel 3 frames same), reel par Like (blue thumb 269->270) kiya. LD7: Menu khola (Friends, Creator Dashboard, Dating, Meta AI, Marketplace, See more, Help, Settings) -> phir Reels tab. LD8: feed scroll, PYMK card se aage, post par ruk kar comments.
Speed: feed me har swipe ~3-5 sec, kabhi post par 5-10 sec rukna.
10:22 Bob 5 LD ek saath (6-10) — Running Devices activity: 'Watching reel', 'Checking newfeed', 'Not now'.
10:22 LD10 CHECK-IN POST (Bob):
  - Photo BOBPHOTO album me push (folder Downloads/philippines). Gallery -> album dropdown -> BOBPHOTO.
  - CAPTION = PHOTO FILE KA NAAM (e.g. 'Waterfront Elegance in Manila Bay - Copy 5'). Danish: caption photo naam se (agar naam IMG_ jaisa ho to AI).
  - Check-in: 'at Houston Ballet-Wortham Theatre Center' (Houston place, IP city).
  - Audience screen 'Who can see your post?' -> PUBLIC chun kar 'Done'. Danish: POST HAMESHA PUBLIC.
  - Final review 'New post' -> blue 'Post' button (neeche).
  - Post ke baad New post gallery dobara khol kar BOBPHOTO dekha (photo saaf karna?) -> Home.
10:23 LD8 'Friend suggestions' -> 'Add a profile picture' screen aaya (FB prompt) -> X/back se band karke Home.
10:24 CHECK MESSAGE (LD9): Home header ka Messenger icon (top-right, badge) -> FB ke andar Messages (Messenger app install nahi chahiye) -> 'Enter your PIN to restore your chats' -> SKIP (top right) -> 'Are you sure?' -> YES. Phir chats list.
10:24 LD7: video post khola (comment box 'Add a comment...'), Watching video. LD10/LD8: Watching story — story viewer, right tap next, 'Send message' box par react hearts.
LD10: story viewer me upar swipe se 'create a story with music' gallery khulta hai — Bob ise bhi kholta (shayad 'Check folder'/story).
Activity names Bob: Watching reel, Watching video, Watching story, Facebook home, Checking newfeed, Friend suggestions, Check folder, Not now, Go to menu, Facebook status.
10:24 LD9 PIN screen ('Enter your PIN to restore your chats') par ~15 sec ruka, PIN nahi dala -> Back -> Notifications tab.
   (Pehle LD par SKIP -> 'Are you sure?' YES dabaya tha.) Hamara: PIN screen aaye to SKIP -> YES; na ho to Back. PIN kabhi nahi dalna.
10:24 LD9 'View notification [2]': Notifications tab -> notifications kholna (count dikhata hai [n]), 'Show more' (see more/less card) dabaya -> toast.
   Notifications me friend request 'Confirm' bhi wahin se ho sakta.
10:24 LD10 'Added a friend': Friends tab -> 'Friend requests' (Confirm) + 'People you may know' -> 'Add friend' (2). Home feed ke PYMK card me bhi 'Add friend'.
10:24 LD8: 'Let's build some momentum' (Creator assistant/Professional) screen khula — dekh kar wapas.
10:25 LD8 MESSAGES: FB Messages me chat list -> ek purani chat kholi (friend 'Emmaunel Edel', pehle se 'Hello, Caroline!') -> 'Type a message' -> ADB Keyboard se reply 'Hi 😎' (spintax {Hi|Hey|Holla}{emoji}) -> send (blue arrow). Phir doosri chat 'Reading message' (Lewis John...) -> 'Type a message...' -> reply. Sirf maujooda chats (friends) me reply — naye logon ko DM nahi.
   Activity: 'Reading message', 'Type a message'.
10:25 LD9 POST: 'Loading files' -> 'Check folder' -> 'Select a photo' (New post gallery, Gallery dropdown) -> composer 'New post' (Music, People, Location, Feeling) -> 'Next' (neeche blue).
10:25 LD6/LD7: video post par 'Add a comment...' box wala video viewer — Watching video (Video tab/feed video full screen).
10:25-26 LD9 POST: 'Location selected' -> composer: caption (photo naam) + 'Houston Downtown' check-in -> Next -> preview 'New post' (blue Post neeche) -> 'Who can see your post?' audience screen (Friends selected tha) -> Bob Public nahi chun raha, audience<->preview me ghoom raha ('Not now'), 1 min se zyada. BOB KI KAMZORI.
   Hamara: audience screen par 'Public' radio tap -> 'Done' -> 'Post'. Danish: hamesha PUBLIC.
10:26 LD8 'Confirmed a friend', 'Check duplicate' (post se pehle check karta hai ke same photo pehle to nahi lagi).
10:26 LD8 POST (doosra composer version): 'Create post' screen — chips: 'Public ▾', 'Album', 'Off', 'AI label off'; caption + 'at Houston Grand Opera'; Next upar-right blue. Post -> Home par 'Posting... Keep Facebook open' -> 'Finishing upload photo' -> feed me post dikhi ('Caroline Lisa is at Houston Grand Opera, Just now').
   Activities: 'Check post caption' (post ke baad feed/profile me caption match karta), 'Finishing upload photo', 'Check duplicate'.
10:26 LD9 audience loop ke baad 'Check post caption' -> 'Loading files' (dobara koshish?).
10:27 Notification: kisi notification ke '...' -> sheet (Show more / Show less / Delete / Turn off) -> 'Show more' -> toast 'You'll see more notifications like this'. 'View notification [n]' = n notifications kholna.
10:27 Add friend ke baad us bande ki profile bhi kholi (Lydia Agutu — 'Cancel request' dikhta).
Popups jo Bob sambhalta: 'You're in sleep mode' -> OK; 'Add a profile picture' -> X; Marketplace 'Age confirmation' -> back; Messenger PIN -> SKIP/YES ya back; 'Let's build some momentum' -> back.
Popups jo Bob sambhalta: 'You're in sleep mode' -> OK; 'Add a profile picture' -> X; Marketplace 'Age confirmation' -> back; Messenger PIN -> SKIP/YES ya back; 'Let's build some momentum' -> back.
10:29 'Watching video': feed ke 'Reels' section / video post par tap -> full-screen vertical video viewer ('Add a comment...' neeche), har 5-10 sec swipe up. Prompt 'Are you interested in this reel? Interested / Not interested' bhi aata.
10:29 LD6 feed me post par Like (fish post blue thumb). Bob 10+ min se chal raha, sab LD active.
