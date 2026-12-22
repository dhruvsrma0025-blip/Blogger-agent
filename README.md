# Blogger Agent

A small Python project that publishes a fresh blog post three times a week
(Monday, Wednesday and Friday at 8:00 AM IST) to your Blogger blog. It is
built for an Indian audience and writes in **Hinglish** (Hindi words in
Roman/English letters, mixed with English).

What one run does:

1. Finds today's trending topics from Google Trends India and Google News India.
2. Keeps only headlines related to AI tools, technology, gadgets, apps, coding,
   jobs, internships, exams or education.
3. Asks Groq to write an original 700-1000 word Hinglish post.
4. Adds a relevant landscape image from Pixabay (permanent `cdn.pixabay.com`
   link), with Unsplash as a fallback when `UNSPLASH_ACCESS_KEY` is set.
5. Adds your portfolio link to every alternate post.
6. Publishes to Blogger, or saves a local HTML preview with `--dry-run`.

It runs locally first and is ready for a three-times-a-week GitHub Actions
workflow (Monday, Wednesday and Friday).

---

## Project files

```text
Blogger Agent/
  main.py                 # entry point and flags
  config.py               # .env settings + editable niche keyword list
  topic_finder.py         # Google Trends / News India + Groq fallback
  blog_writer.py          # Groq Hinglish blog generation and validation
  image_fetcher.py        # Pixabay image search
  blogger_publisher.py    # Google OAuth + Blogger API v3
  portfolio.py            # adds the portfolio link to alternate posts
  publish_state.py        # remembers which IST day already got its post
  used_topics.json        # topic history (auto-created if missing)
  portfolio_state.json    # yes/no state for the portfolio link
  last_published.json     # IST date of the last public post (skips duplicate runs)
  output/                 # generated HTML previews
  requirements.txt
  .env.example
  .gitignore
  README.md
  .github/workflows/blogger-post.yml
```

---

## 1. Install Python and the project

Use Python 3.10 or newer. On Windows PowerShell:

```powershell
cd "C:\Users\hp\Desktop\Blogger Agent"
py -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

If PowerShell blocks the activation script, allow it for this terminal only:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
```

---

## 2. Fill in `.env`

The project already includes a `.env` file (if not, run
`Copy-Item .env.example .env`). Open it and replace the placeholder values:

```powershell
notepad .env
```

Example:

```dotenv
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
PIXABAY_API_KEY=your_pixabay_api_key
BLOG_ID=1234567890123456789
NICHE=AI tools, technology news and student career tips for Indian students
PORTFOLIO_URL=https://portfolio-dhruvsrma0025-8249.vercel.app/
GOOGLE_API_KEY=
GOOGLE_CX=
```

`.env` is ignored by Git and must never be committed.

---

## 3. Set up Google OAuth for Blogger

You need a Google Cloud OAuth **Desktop app** client.

1. Go to <https://console.cloud.google.com/> and create or select a project.
2. Open **APIs & Services > Library**, search for **Blogger API v3**, and enable it.
3. Open **APIs & Services > OAuth consent screen**. Choose External (or Internal
   for a Google Workspace account). Add your Google account as a test user if needed.
4. Open **APIs & Services > Credentials > Create Credentials > OAuth client ID**.
5. Choose **Desktop app**, create it, and download the JSON file.
6. Rename the downloaded file to `client_secret.json` and put it in this folder.

Find your Blogger blog ID:

- Open your Blogger dashboard. The URL often looks like
  `https://www.blogger.com/blog/posts/1234567890123456789`.
- The long number is your `BLOG_ID`. Put it in `.env`.

### First login

The first real run opens a browser window. Log in with the Google account that
can edit the blog. Google may show an "unverified app" warning because this is
your own OAuth app. Use **Advanced > Go to ...** and allow access.

The login is saved in `token.json` and refreshed automatically later. Never
commit `token.json`.

The project talks to Google's OAuth and Blogger REST APIs directly with
`requests`, so it does not need the large Google SDK or native cryptography
packages.

---

## 4. Get the API keys

- **Groq** (required): create a key at <https://console.groq.com/keys> and put
  it in `GROQ_API_KEY`. You can change `GROQ_MODEL` whenever you want.
- **Pixabay** (recommended): create a key at <https://pixabay.com/api/docs/>
  and put it in `PIXABAY_API_KEY`. If it is empty, posts are still generated,
  just without an image.
- **Unsplash** (optional fallback): create an access key at
  <https://unsplash.com/developers> and put it in `UNSPLASH_ACCESS_KEY`. It is
  used only when Pixabay finds no image.

> **Note on images:** Pixabay's API returns temporary signed links
> (`pixabay.com/get/...`) that expire after a while and then show as broken
> images on Blogger. `image_fetcher.py` avoids those and uses permanent CDN
> links (`cdn.pixabay.com/...` or `images.unsplash.com/...`) instead, plus
> inline styles so the photo fits the post width on any Blogger theme.
- **Google Custom Search** (optional): set `GOOGLE_API_KEY` and `GOOGLE_CX`.
  If both are empty, the project uses Google Trends RSS and Google News RSS
  instead.

---

## 5. Run it

Always run commands from the project folder with the virtual environment active.

### Dry run (no publishing)

```powershell
python main.py --dry-run
```

This finds a topic, writes the post, fetches an image if possible, and saves a
complete HTML preview in `output/`. It does **not** contact Blogger and does
**not** save the topic in `used_topics.json`. Open the newest file in `output/`
in your browser to review it.

### Publish as a draft

```powershell
python main.py --draft
```

The post is created in Blogger as a draft. On the first run, a browser opens
for Google login. The chosen topic is saved after Blogger accepts the draft.

### Publish publicly

```powershell
python main.py
```

On success, the final post URL is printed in the terminal.

### Flags

| Command | What it does |
| --- | --- |
| `python main.py` | Publish a public post |
| `python main.py --draft` | Publish as a Blogger draft |
| `python main.py --dry-run` | Save HTML only; no Blogger request |
| `python main.py --auth-only` | Refresh the Google token only; no post |
| `python main.py --dry-run --draft` | Dry run wins; nothing is published |

---

## 6. Customise the topics

Open `config.py` to change what counts as your niche.

- `NICHE` in `.env` is the description given to the AI.
- `NICHE_KEYWORDS` is the editable filter list. A trending headline is used only
  if it contains one of these words or phrases. English and Hindi (Devanagari)
  keywords are supported. Add words like new AI tools, gadgets or exam names.
- `FALLBACK_SEARCH_QUERIES` is used only when no trending headline matches.
  Each query should contain 2-3 niche keywords. The run makes at most
  `MAX_TOPIC_SEARCHES` (2) searches.
- `TRENDING_GEO = "IN"` reads Google Trends for India. Change it only if you
  want another country.

How the topic finder works:

1. Reads Google Trends India, Google News India (English) and Google News India
   (Hindi). No API key needed.
2. Filters headlines with `NICHE_KEYWORDS` and skips topics already in
   `used_topics.json`.
3. If nothing matches, tries up to two Google News RSS searches. If
   `GOOGLE_API_KEY` and `GOOGLE_CX` are set, the second search uses Google
   Custom Search.
4. If everything fails, asks Groq for one fresh topic idea.

The blog is always written in **Roman-script Hinglish**. The prompt and the
validation in `blog_writer.py` reject Devanagari and require a title, 4-6 H2
sections, a short FAQ, a conclusion, 3-5 labels, an English image keyword, and
roughly 700-1000 words (a 100-word margin on both sides is accepted because
AI models cannot count words exactly). The AI is told to use trending news only as inspiration and not
to invent facts or statistics.

---

## 7. How the topic history works

`used_topics.json` stores topics that were already published (or saved as
drafts). The topic finder skips them. The file is created automatically if it
is missing.

Do not delete it unless you intentionally want to allow old topics again. If the
file is corrupted, the project moves it to `used_topics.corrupt.json` and starts
a new list.

A topic is saved only after Blogger accepts the post or draft. Failed publishes
do not use up a topic.

`portfolio_state.json` works the same way for the portfolio link: it stores
whether the next post should include the link, and it is flipped only after
Blogger accepts a post.

---

## 8. Portfolio link in alternate posts

`PORTFOLIO_URL` in `.env` (default in `config.py`) is added as a small footer
link to one published post, skipped in the next, then added again, and so on.

`portfolio_state.json` stores whether the next post should include the link:

```json
{
  "include_in_next_post": true
}
```

The state flips only after Blogger accepts the post, so a failed publish does
not break the pattern. Commit `portfolio_state.json` together with
`used_topics.json` if you publish from GitHub Actions (the included workflow
does this automatically). Delete the file to restart with the link enabled.

---

## 9. GitHub Actions (Mon/Wed/Fri automation)

The ready-to-use workflow is at `.github/workflows/blogger-post.yml`. Its main
run is every **Monday, Wednesday and Friday at 02:30 UTC (08:00 IST)** and it
can also be started manually from the Actions tab.

GitHub scheduled runs are best-effort and can be delayed by hours or dropped,
especially at busy times. So the workflow has one primary slot at **08:00 IST**
and backup slots every 30 minutes at off-peak minutes: **08:20, 08:50, 09:20,
09:50, 10:20, 10:50 and 11:20 IST**. To keep that safe, `last_published.json`
stores the IST date of the last public post, and the script also checks Blogger
for a live post from today. If today's post is already live, backup runs exit
immediately without publishing a duplicate. The publish step also retries once
on temporary failures. The workflow commits `last_published.json` together with
`used_topics.json` and `portfolio_state.json` after every successful run.

### On-time trigger (recommended)

GitHub's own cron can still run late, so for a post at exactly 08:00 IST use an
external trigger that starts the workflow with `workflow_dispatch`:

- **This PC (Windows):** the Task Scheduler task `Blogger Agent - Trigger 8AM
  Post` runs `trigger_workflow.ps1` every Mon/Wed/Fri at 08:00 and 08:30 IST
  (and catches up after a missed start if the PC was off). It calls
  `gh workflow run blogger-post.yml -R dhruvsrma0025-blip/Blogger-agent --ref main`.
- **Works even when the PC is off:** create a free account at
  <https://cron-job.org>, create a fine-grained GitHub token (repo
  `Blogger-agent` only, permission **Actions: Read and write**), and add a cron
  job (Mon/Wed/Fri 08:00, timezone Asia/Kolkata):
  - URL: `https://api.github.com/repos/dhruvsrma0025-blip/Blogger-agent/actions/workflows/blogger-post.yml/dispatches`
  - Method: `POST`
  - Headers: `Authorization: Bearer <fine-grained-token>`, `Accept: application/vnd.github+json`, `Content-Type: application/json`
  - Body: `{"ref":"main"}`

Extra triggers are safe: `main.py` skips the run if today's post is already live.

### Push the project to GitHub

```powershell
git init
git add .
git commit -m "Initial Blogger Agent"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO.git
git push -u origin main
```

Before committing, confirm that `.env`, `client_secret.json`, and `token.json`
are not staged. `.gitignore` already excludes them.

### Add repository secrets

In GitHub: **Settings > Secrets and variables > Actions > New repository secret**.

Add:

| Secret | Value |
| --- | --- |
| `GROQ_API_KEY` | Your Groq key |
| `GROQ_MODEL` | Example: `openai/gpt-oss-120b` (optional) |
| `PIXABAY_API_KEY` | Your Pixabay key |
| `UNSPLASH_ACCESS_KEY` | Optional; Unsplash fallback key |
| `BLOG_ID` | Your Blogger blog ID |
| `NICHE` | Your niche description (optional; defaults in `config.py`) |
| `PORTFOLIO_URL` | Your portfolio link (optional; defaults in `config.py`) |
| `GOOGLE_CLIENT_ID` | OAuth client ID from your Desktop app |
| `GOOGLE_CLIENT_SECRET` | OAuth client secret from your Desktop app |
| `GOOGLE_REFRESH_TOKEN` | Refresh token (created by your first local login) |
| `CLIENT_SECRET_JSON` | Optional; entire contents of `client_secret.json` |
| `TOKEN_JSON` | Optional; entire contents of `token.json` |
| `GOOGLE_API_KEY` | Optional |
| `GOOGLE_CX` | Optional |

The workflow runs `python main.py` and commits the updated `used_topics.json`,
`portfolio_state.json` and `last_published.json` back to the repository. Use
either the three `GOOGLE_*` secrets or the two JSON secrets for login; you do
not need both.

### Manual test

1. Push the workflow file.
2. Open the **Actions** tab.
3. Select **Blogger Post (Mon/Wed/Fri)**.
4. Click **Run workflow**. For a safe test that does not publish anything,
   tick **Test run only** (it runs `python main.py --dry-run`).

If the login token stops working later, run `python main.py --auth-only` locally,
then update the `GOOGLE_REFRESH_TOKEN` (or `TOKEN_JSON`) secret with the new
value. No draft or post is created by this command.

**Note:** GitHub scheduled workflows can be delayed by GitHub (sometimes by
hours on busy days). The time is a target, not a guarantee. That is why the
workflow has backup slots through 11:20 IST, why the external trigger above is
recommended for exact 08:00 IST posting, and why runs skip the day once a live
post already exists. Branch protection rules can also block the final commit of
`used_topics.json`, `portfolio_state.json` and `last_published.json`.

---

## 10. Troubleshooting

| Problem | Fix |
| --- | --- |
| `GROQ_API_KEY is missing` | Fill it in `.env` |
| `client_secret.json was not found` | Download the Desktop OAuth client JSON and rename it, or set the three `GOOGLE_*` values in `.env` |
| `invalid_grant` or token errors | Run `python main.py --auth-only` again, then update `GOOGLE_REFRESH_TOKEN` (or `TOKEN_JSON`) if using Actions |
| Blogger 403 | Enable Blogger API, add your account as an OAuth test user, and check that it can edit the blog |
| Blogger 404 | Check `BLOG_ID` |
| Groq 401 | Check the key |
| Groq model error | Check `GROQ_MODEL` in `.env` |
| No image | Check `PIXABAY_API_KEY` (and optional `UNSPLASH_ACCESS_KEY`) or try a different keyword; publishing continues without an image |
| Images not visible on Blogger | Old posts used expiring `pixabay.com/get/` links. New posts use permanent `cdn.pixabay.com` / `images.unsplash.com` links after the image fix |
| No matching trending topic | The app automatically tries Google News searches, then Groq |
| Bad JSON from the AI | The code retries automatically; run again if all attempts fail |
| Scheduled post did not run | GitHub cron can be delayed by hours or dropped; backups run every 30 min from 08:20 to 11:20 IST. For exact 08:00 IST use the Task Scheduler task or the cron-job.org trigger (see section 9), or start it from **Actions > Run workflow** |
| A second run posts nothing | It is working: `last_published.json` / the Blogger check skipped a duplicate post for the same IST day |
| Want another post on the same day | Delete `last_published.json` locally, or trigger a run on a day with no live post |
| PowerShell activation blocked | Run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` |

---

## 11. Security notes

- Never commit `.env`, `client_secret.json`, or `token.json`.
- Never paste real keys into chat, screenshots, issues, or commits.
- If a key is exposed, revoke it and create a new one.
- Keep the GitHub repository private if you are unsure, but the secrets are
  still protected by GitHub Secrets.

---

## 12. How one run works

```text
main.py
  -> publish_state / Blogger check: skip if today's post is already live
  -> topic_finder.find_topic()
       -> Google Trends + Google News India feeds
       -> niche keyword filter + used topics check
       -> up to 2 Google News searches (or Custom Search)
       -> Groq topic idea only if all searches fail
  -> blog_writer.write_blog()
  -> image_fetcher.fetch_image()
  -> portfolio.should_include() / portfolio.build_html()
  -> save output/YYYY-MM-DD-slug.html
  -> blogger_publisher.publish_post()   (unless --dry-run)
  -> publish_state.mark_published_today()   (public posts only)
  -> topic_finder.save_used_topic()
  -> portfolio.mark_published()
```
