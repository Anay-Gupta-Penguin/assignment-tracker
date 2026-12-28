# Widget server

This small server lets the Home Screen widget read assignments from the tracker's database. You set it up once, and it works for every student.

## Set it up

1. Go to [vercel.com](https://vercel.com) and sign up with your GitHub account.
2. Add a new project and import `assignment-tracker`.
3. Set **Root Directory** to `widget-api`.
4. Add an environment variable named `DATABASE_URL`. Copy its value from your Streamlit secrets (it starts with `postgres`). Don't paste it anywhere else.
5. Deploy, then copy the site address Vercel gives you, such as `https://your-project.vercel.app`.
6. In Streamlit, open your app's settings, go to **Secrets**, and add this line at the very top, above any line in `[brackets]`:

   ```toml
   WIDGET_API_URL = "https://your-project.vercel.app"
   ```

To check the server, open `https://your-project.vercel.app/api/widget`. It should say "This address is only for the widget."

## Turn it on for everyone

The Widget button starts out visible only to the admin. Try it on your own phone first. When it works, open **Releases** in the tracker and set **iPhone & iPad Widget** to Public Release.

## Changing the widget later

Everyone's phone downloads `public/widget.js` when the widget refreshes. Once a change to that file is merged into `main`, every widget updates itself. If a new version has an error, phones keep using the last one that worked.

This also means anyone who can change this repo or the Vercel project can change what runs in Scriptable on everyone's phone. Turn on two-factor sign-in for both GitHub and Vercel.

## The phone version

`public/companion` is a full-screen version of the tracker for phones. The tracker notices when someone is on a phone and offers it. Each phone gets linked to one account, with a link that works once. To turn it off, set **Phone Version** to Admin Only in Releases.

Two files here are shared with the tracker, so a change to either one updates both: `shs_schedule.py` (bell times and holidays) and `planner.py` (the study plan).
