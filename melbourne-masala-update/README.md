# Melbourne Masala: automatic Instagram posts

This project runs for free on GitHub. Every day it:

1. **Collects** upcoming Melbourne events into `data/events.csv` from:
   - Ticketmaster (Indian music, comedy, festivals, cricket, AFL)
   - **Instagram accounts** you choose: Claude reads each new post's caption and poster
   - **Websites** you choose (temples, associations, ticket pages)
2. **Waits for your approval**: nothing is posted until you change `approved` from `no` to `yes`.
3. **Designs** the post image in the Melbourne Masala style (1080×1350).
4. **Writes the caption** with Claude, using only the facts in the list.
5. **Posts** to Instagram twice a day (about 9:45 am and 6:15 pm Melbourne time), one event each time, soonest event first.
6. **Refreshes** your Instagram token twice a month so it never expires.

You can also add events yourself, such as temple events, community functions and anything not on Ticketmaster.

---

## One-time setup (about 30 minutes)

### 1. Put the project on GitHub

1. Sign up or log in at **github.com**.
2. Click **+** (top right) → **New repository**.
   - Name: `melbourne-masala`
   - Choose **Public**. This is required because Instagram downloads the post images from the repository. Your keys stay secret (see step 2) and only event information is public.
   - Click **Create repository**.
3. On the new repository page, click **uploading an existing file**.
4. Unzip `melbourne-masala.zip` on your computer, open the folder, select **everything inside it** and drag it onto the GitHub page. Then click **Commit changes**.
   - ⚠️ Make sure the `.github` folder is uploaded too: it holds the automation. On a Mac it is hidden in Finder, so press **Cmd + Shift + .** to show it. After uploading, check that you can see `.github/workflows` in the repository.

### 2. Add your secret keys

In your repository go to **Settings → Secrets and variables → Actions → New repository secret**. Add each of these (name on the left, exactly as written):

| Secret name | What to paste | Where to get it |
|---|---|---|
| `IG_ACCESS_TOKEN` | Your Instagram access token | Meta dashboard → API setup with Instagram login → Generate token (you did this already) |
| `IG_USER_ID` | The `user_id` number you saw in the browser check | Step 2 of our earlier chat |
| `ANTHROPIC_API_KEY` | Claude API key | **console.anthropic.com** → API keys → Create key. You need to add a few dollars of credit. Captions cost well under a cent each. This is separate from a Claude.ai subscription. |
| `TICKETMASTER_API_KEY` | Ticketmaster "Consumer Key" | **developer.ticketmaster.com** → Get your API key → sign up → My Apps → copy the Consumer Key (free) |
| `GH_PAT` | A GitHub token that lets the robot update the Instagram token | See below |

**Making `GH_PAT`:** GitHub → your profile picture → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
- Name: `melbourne-masala-token-refresh`
- Expiration: **Custom**, 1 year from today (set a calendar reminder to renew it)
- Repository access: **Only select repositories** → `melbourne-masala`
- Permissions → Repository permissions → **Secrets: Read and write**
- Generate, copy it, and save it as the `GH_PAT` secret.

Never paste any of these keys into chats, screenshots or files in the repository.

### 3. Let the robot save changes

**Settings → Actions → General → Workflow permissions** → choose **Read and write permissions** → **Save**.

### 4. Test with a preview (posts nothing)

1. Go to the **Actions** tab. If asked, click **I understand my workflows, go ahead and enable them**.
2. Click **Post to Instagram** on the left → **Run workflow** → leave **Preview only** ticked → **Run workflow**.
3. Open the run when it finishes (green tick):
   - "Check Instagram connection" should say `Connected to Instagram as @yourhandle`.
   - The **Summary** page shows the caption Claude wrote.
   - Under **Artifacts**, download `preview-images` to see the post image.

### 5. Your first real post

Run **Post to Instagram** again, this time **untick Preview only**. It posts the welcome post (the first row of `data/events.csv`). Check your Instagram 🎉

From now on it runs by itself.

---

## Everyday use: approving and adding events

All events live in **`data/events.csv`**. On GitHub (works on your phone's browser too), open the file and click the **pencil ✏️** to edit. When done, click **Commit changes**.

- **Approve** a collected event: change `no` to `yes` in the `approved` column.
- **Skip** an event: leave it as `no`, or delete the line.
- **Add your own event**: add a new line at the bottom. Columns, in order:

```
id,approved,posted,category,title,date,time,venue,price,ticket_url,details,image_url,source,ig_media_id,posted_at
```

Example:

```
diwali-2027-carrum,yes,,temple,Diwali Celebrations at Shiva Vishnu Temple,2027-10-30,5 pm,"Shiva Vishnu Temple, Carrum Downs",Free entry,https://example.org,"Fireworks, prasad and cultural program",,manual,,
```

Rules:
- `id`: any short unique name, no spaces (e.g. `diwali-2027-carrum`).
- `date`: always `YYYY-MM-DD`, e.g. `2027-10-30`.
- `category`: one of `indian_music`, `comedy`, `temple`, `festival`, `cricket`, `afl`, `other` (each has its own colour).
- If any text contains a comma, wrap it in "double quotes", like the venue above.
- Leave `posted`, `ig_media_id` and `posted_at` empty. The robot fills them in.
- `image_url` (optional): a public JPEG link to use instead of the designed template, e.g. an official poster the promoter **gave you permission** to use.

Only events in the **next 30 days** are posted, nearest first. Past events are skipped automatically.

---

## Watching Instagram accounts and websites

The list of sources is **`data/sources.csv`**. Add one line per source:

```
type,source,category,name,follow
instagram,dollarsdreams.au,,,
website,https://www.hsvshivavishnutemple.org.au/allevent/,temple,Shiva Vishnu Temple Carrum Downs,
website,https://drytickets.com.au/,indian_music,DryTickets,melbourne
```

- `type`: `instagram` or `website`
- `source`: the Instagram username (without @) or the full link to the **events page** of a website
- `category` (optional): used when Claude can't tell, e.g. `temple` for a temple website
- `name` (optional): shown as "Via …" in captions for website events (Instagram events say "Via @username")
- `follow` (optional, websites only): for ticket sites whose front page only shows summaries. The reader opens every link on that site whose address contains this word (e.g. `melbourne`) and reads the full event page (up to 25 a day).

How it works:
- **Instagram:** each day it reads the account's latest posts. Claude looks at the caption **and the poster image** and pulls out any upcoming Melbourne event. Recaps, giveaways and old posts are skipped. Each post is only read once (remembered in `data/seen.json`, which you can ignore).
- **Websites:** if the page has built-in event data it is read directly; otherwise Claude reads the page, but only when it has changed since last time.
- Events found this way arrive as `approved = no` with the organiser in the `credit` column. Check them, then approve as usual.
- Only **Business or Creator** Instagram accounts can be read. Personal accounts show as "cannot be found".

**Extra secrets needed** (Settings → Secrets and variables → Actions):

| Secret name | What to paste |
|---|---|
| `FB_READ_TOKEN` | The token from your **Melbourne Masala Reader** app (Graph API Explorer → Extend Access Token) |
| `IG_BUSINESS_ID` | The `instagram_business_account` id (starts with 1784…) from `me/accounts?fields=name,instagram_business_account` |

**Facebook pages** can't be read automatically: Meta only allows it after a strict business review. Add the organiser's Instagram account or ticket page instead.

**If `FB_READ_TOKEN` stops working** (the collect run's summary says it has expired): make a new token in the Graph API Explorer the same way, click Extend Access Token, and update the secret. A long-lived user token lasts about 60 days, so set a reminder.

---

## Changing things

Under **Settings → Secrets and variables → Actions → Variables** you can add:

| Variable | Default | What it does |
|---|---|---|
| `IG_HANDLE` | `@melbourne.masala` | Handle shown on the images and captions |
| `POSTS_PER_RUN` | `1` | Posts per run (it runs twice a day) |

- **Search words** for the collector: edit `data/search_terms.csv` (keyword, category).
- **Posting times**: edit the `cron` lines in `.github/workflows/post.yml` (times are UTC; Melbourne is UTC+11 in summer and UTC+10 in winter).
- **Look of the image**: `mm/poster.py`. **Caption style**: the instructions at the top of `mm/captions.py`.

## If something goes wrong

- **A run has a red ❌**: open it and read the step that failed. GitHub also emails you.
- **"Instagram connection FAILED"**: the token expired or was revoked. Generate a new one in the Meta dashboard and update the `IG_ACCESS_TOKEN` secret.
- **"Image never became reachable"**: the repository must be **Public**.
- **Nothing posted**: check that some rows have `approved` = `yes`, an empty `posted` column, and a date within the next 30 days.
- GitHub pauses scheduled runs in repositories with no activity for 60 days. The robot's own commits normally keep it active, but if runs stop, open the Actions tab and re-enable them.

## Files

```
mm/post.py            posts the next approved events
mm/collect.py         finds new events (runs all the readers below)
mm/sources.py         reads the Instagram accounts and websites in data/sources.csv
mm/read_instagram.py  fetches other accounts' posts
mm/read_web.py        fetches websites
mm/extract.py         Claude reads a post or page and pulls out events
mm/check_reader.py    tests that each Instagram source can be read
mm/poster.py          draws the post image
mm/captions.py        writes captions with Claude
mm/instagram.py       talks to Instagram
mm/refresh_token.py   keeps the Instagram token alive
mm/check.py           tests the Instagram connection
data/events.csv       the event list (you edit this)
data/search_terms.csv the collector's Ticketmaster search words
data/sources.csv      Instagram accounts and websites to watch (you edit this)
data/seen.json        posts already read (automatic)
docs/posts/           post images (Instagram downloads them from here)
```

Fonts: Poppins and Yeseva One, under the SIL Open Font License (see `assets/fonts`).
