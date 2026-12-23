# TicketHunter
Phone notification when a theatre opens booking on District or BookMyShow.
Free: GitHub Actions (public repository), GitHub Pages and the ntfy app.

## One-time setup (owner)
1. Create a **public** GitHub repository, for example `TicketHunter`.
2. Upload everything in this folder, including the hidden `.github` folder
   (on a Mac press Cmd+Shift+. to show it).
3. Settings > Pages > Deploy from a branch > `main`, folder `/docs`.
4. Actions tab: enable workflows if asked, open TicketHunter, press **Run workflow** once.

Your app: `https://YOUR-USERNAME.github.io/TicketHunter/`

## Limits
- Push notifications, not SMS.
- Each user needs a free GitHub account. Alerts and notification codes are public.
- Scheduled runs can be late, sometimes by a lot.
- GitHub turns off schedules after 60 days without repository activity.
- The booking sites can block GitHub's servers (BookMyShow is likely to) or change
  their pages. You get a "cannot check" notification when a page cannot be read.
- Check the sites' terms, and GitHub's rules on Actions use, before sharing widely.
- At most 3 open alerts per user and 30 in total.
