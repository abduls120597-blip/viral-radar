# YouTube Viral Radar: setup (about 20 minutes, one time only)

The radar runs on **GitHub Actions**, GitHub's free cloud computers. It scans YouTube every 6 hours
(one report a day at about 6pm Dubai time, with silent number checks every 6 hours) even when your laptop is off, saves the history,
updates your dashboard and sends the report to Telegram.

What it costs: nothing, except an optional Anthropic API key for better ideas (see step 4).

---

## 1. Put the project on GitHub
1. Sign in at github.com (or create a free account).
2. Click **+ → New repository**. Name it `viral-radar`, choose **Public**, then click **Create repository**.
   (Public is needed for the free dashboard website. It only holds public YouTube numbers, never your keys.)
3. On the new repo page click **uploading an existing file**, then drag in **everything inside** the unzipped
   `viral-radar` folder, including the `.github` folder. Click **Commit changes**.
   - Check that `.github/workflows/radar.yml` appears in the repo. If Windows hid the `.github` folder,
     turn on View → Show → Hidden items in File Explorer and drag it in again.

## 2. Get a YouTube Data API key (free)
1. Go to console.cloud.google.com and create a project (any name, e.g. "Viral Radar").
2. Search for **YouTube Data API v3** → **Enable**.
3. Go to **APIs & Services → Credentials → Create credentials → API key**. Copy it.
4. Click the key → **API restrictions → Restrict key → YouTube Data API v3** → Save.
   The free quota is 10,000 units a day. The radar uses about 1,650 per scan, about 6,600 a day.

## 3. Create your Telegram bot (free)
1. In Telegram, open **@BotFather**, send `/newbot`, pick a name. It gives you a **bot token**.
2. Open your new bot and press **Start** (otherwise it can't message you).
3. Open **@userinfobot** and press Start. It replies with your **Id**, a number. That's your chat ID.

## 4. Optional: Anthropic API key for proper ideas
Without it, the "Content opportunities" use built-in templates. With it, Claude writes an idea, title,
hook and structure for each video. Create a key at console.anthropic.com → API keys and add a few dollars
of credit; each scan sends one small request to Claude Haiku, a few cents a day.

## 5. Add your keys as GitHub secrets (never paste them anywhere else)
In your repo: **Settings → Secrets and variables → Actions → New repository secret**. Add:

| Name | Value |
|---|---|
| `YOUTUBE_API_KEY` | key from step 2 |
| `TELEGRAM_BOT_TOKEN` | token from step 3 |
| `TELEGRAM_CHAT_ID` | Id number from step 3 |
| `ANTHROPIC_API_KEY` | optional, step 4 |

Optional email copy (Gmail): `SMTP_HOST` = `smtp.gmail.com`, `SMTP_PORT` = `587`, `SMTP_USER` = your Gmail,
`SMTP_PASSWORD` = a Gmail **app password** (Google Account → Security → App passwords), `EMAIL_TO` = where to send it.

## 6. Turn on the dashboard and permissions
1. **Settings → Pages** → Source: **Deploy from a branch** → Branch **main**, folder **/docs** → Save.
   Your dashboard will be at `https://YOUR-USERNAME.github.io/viral-radar/`.
2. **Settings → Actions → General** → Workflow permissions: **Read and write permissions** → Save.

## 7. Run the first scan
**Actions** tab → **Viral Radar scan** → **Run workflow**. After 1–3 minutes you get the Telegram report,
and the dashboard fills in. From then on it runs by itself every 6 hours.

---

## Everyday use
- **Change what it searches:** edit `config.yaml` on GitHub (pencil icon). Keep 18 searches or fewer.
- **Scan right now:** Actions → Viral Radar scan → Run workflow.
- **If a scan fails:** you get a Telegram message with a link, and the next scan tries again automatically.
  GitHub also emails you.

## Good to know
- **Growth numbers need two scans.** The first scan has no "since last scan" data; it uses average views per hour instead.
- **Shorts** are detected by length (3 minutes or under), because the API doesn't label Shorts.
- **Subscriber counts** are rounded by YouTube, and some channels hide them. Hidden numbers are shown as "Not public"
  and left out of the score rather than guessed.
- **"What's happening"** comes from each video's title, description and tags. Nothing watches the videos.
- GitHub may start a scheduled scan a few minutes late when it's busy.
- GitHub pauses schedules in repos with no activity for 60 days. Each scan commits its results, which counts as activity.

## How the score works (0–100)
| Factor | Weight | Full marks at |
|---|---|---|
| Views per hour (since last scan when available) | 25 | 100K/h |
| Growth speeding up vs last scan | 20 | 4x faster |
| Views vs subscribers | 20 | 100x subscribers |
| Views vs the channel's normal videos (median of its last ~12 uploads, adjusted for age) | 20 | ~30x normal |
| Engagement (likes + comments ÷ views) | 10 | 8% |
| Freshness | 5 | under 24h old |

Missing data is left out and the other weights are scaled up. Videos under 2,000 views are marked down as noise.
- **BREAKING OUT:** score 72+ and speeding up, or 10x the channel's normal, or 5x its subscribers.
- **RISING:** score 55+ and not slowing down.
- **EMERGING:** 48 hours old or younger, with a score of 42+.

A video already reported is only sent again if it moves up a class or its views per hour grow 1.5x since it was reported.
