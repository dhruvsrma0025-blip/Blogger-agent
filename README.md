# Blogger Agent

A small Python project that publishes one fresh blog post per day to your
Blogger blog. It is built for an Indian audience and writes in **Hinglish**
(Hindi words in Roman/English letters, mixed with English).

What one run does:

1. Finds today's trending topics from Google Trends India and Google News India.
2. Keeps only headlines related to AI tools, technology, gadgets, apps, coding,
   jobs, internships, exams or education.
3. Asks Groq to write an original 700-1000 word Hinglish post.
4. Adds a relevant landscape image from Pixabay.
5. Publishes to Blogger, or saves a local HTML preview with `--dry-run`.

It runs locally first and is ready for a daily GitHub Actions workflow.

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
  used_topics.json        # topic history (auto-created if missing)
  output/                 # generated HTML previews
  requirements.txt
  .env.example
  .gitignore
  README.md
  .github/workflows/daily.yml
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
GROQ_MODEL=llama-3.3-70b-versatile
PIXABAY_API_KEY=your_pixabay_api_key
BLOG_ID=1234567890123456789
NICHE=AI tools, technology news and student career tips for Indian students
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
700-1000 words. The AI is told to use trending news only as inspiration and not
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

---

## 8. GitHub Actions (daily automation)

The ready-to-use workflow is at `.github/workflows/daily.yml`. It runs daily at
**03:30 UTC (09:00 IST)** and can also be started manually from the Actions tab.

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
| `GROQ_MODEL` | Example: `llama-3.3-70b-versatile` (optional) |
| `PIXABAY_API_KEY` | Your Pixabay key |
| `BLOG_ID` | Your Blogger blog ID |
| `NICHE` | Your niche description (optional; defaults in `config.py`) |
| `CLIENT_SECRET_JSON` | The entire contents of `client_secret.json` |
| `TOKEN_JSON` | The entire contents of `token.json` (created by your first local login) |
| `GOOGLE_API_KEY` | Optional |
| `GOOGLE_CX` | Optional |

The workflow writes `client_secret.json` and `token.json` from the two JSON
secrets, runs `python main.py`, and commits the updated `used_topics.json` back
to the repository.

### Manual test

1. Push the workflow file.
2. Open the **Actions** tab.
3. Select **Daily Blogger Post**.
4. Click **Run workflow**.

If the login token stops working later, run the project locally again with
`python main.py --draft`, then replace the `TOKEN_JSON` secret with the new
`token.json` contents.

**Note:** GitHub scheduled workflows can be delayed by GitHub. The time is a
target, not a guarantee. Branch protection rules can also block the final commit
of `used_topics.json`.

---

## 9. Troubleshooting

| Problem | Fix |
| --- | --- |
| `GROQ_API_KEY is missing` | Fill it in `.env` |
| `client_secret.json was not found` | Download the Desktop OAuth client JSON and rename it |
| `invalid_grant` or token errors | Delete `token.json`, run `python main.py --draft` again, and update `TOKEN_JSON` if using Actions |
| Blogger 403 | Enable Blogger API, add your account as an OAuth test user, and check that it can edit the blog |
| Blogger 404 | Check `BLOG_ID` |
| Groq 401 | Check the key |
| Groq model error | Check `GROQ_MODEL` in `.env` |
| No image | Check `PIXABAY_API_KEY` or try a different keyword; publishing continues without an image |
| No matching trending topic | The app automatically tries Google News searches, then Groq |
| Bad JSON from the AI | The code retries automatically; run again if all attempts fail |
| PowerShell activation blocked | Run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` |

---

## 10. Security notes

- Never commit `.env`, `client_secret.json`, or `token.json`.
- Never paste real keys into chat, screenshots, issues, or commits.
- If a key is exposed, revoke it and create a new one.
- Keep the GitHub repository private if you are unsure, but the secrets are
  still protected by GitHub Secrets.

---

## 11. How one run works

```text
main.py
  -> topic_finder.find_topic()
       -> Google Trends + Google News India feeds
       -> niche keyword filter + used topics check
       -> up to 2 Google News searches (or Custom Search)
       -> Groq topic idea only if all searches fail
  -> blog_writer.write_blog()
  -> image_fetcher.fetch_image()
  -> save output/YYYY-MM-DD-slug.html
  -> blogger_publisher.publish_post()   (unless --dry-run)
  -> topic_finder.save_used_topic()
```
